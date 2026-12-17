"""Automatic background indexing: the decision (pure, with an injected lock, clock and spawner),
the files it keeps, the notes, and one real detached build on the tiny model."""

import contextlib
import json
import os
import signal
import sqlite3
import threading
import time
from pathlib import Path

import pytest

from doodlebug import background as bg
from doodlebug import cache as cache_mod
from doodlebug import engine, semantic
from doodlebug.background import Info, Request, State
from doodlebug.cache import Cache
from doodlebug.errors import UsageError
from doodlebug.pipeline import refresh, vectors
from tests.conftest import TINY_REPO, TINY_REV

NOW = 1_000_000.0


def req(tmp_path, **kw):
    base = dict(
        repo_root=tmp_path / "r",
        tree="a" * 40,
        config_path=tmp_path / "r" / "doodlebug.toml",
        scope="expensive",
        model=(TINY_REPO, TINY_REV),
        vectors="none",
        with_vectors=0,
        cache_writable=True,
        auto_index=True,
    )
    return Request(**{**base, **kw})


class Fakes:
    """An injected lock and spawner: records what would have been started."""

    def __init__(self, locked=False):
        self.locked, self.spawned, self.fds, self.fail = locked, [], [], False

    def acquire(self, path):
        if self.locked:
            return None
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(path, os.O_RDWR | os.O_CREAT)
        self.fds.append(fd)
        return fd

    def spawn(self, argv, env, cwd, log, fd):
        if self.fail:
            raise OSError("no fork")
        self.spawned.append((argv, env, cwd, fd))
        return 4242

    def start(self, request, env=None, now=NOW):
        return bg.start(
            request, env=env or {}, clock=lambda: now, acquire=self.acquire, spawn=self.spawn
        )

    def fd_open(self, fd):
        try:
            os.fstat(fd)
        except OSError:
            return False
        return True


@pytest.mark.parametrize(
    "kw, last, expect",
    [
        ({"switch": False}, None, None),
        ({"is_posix": False}, None, "unsupported"),
        ({"vectors": "complete"}, None, None),
        ({"cache_writable": False}, None, None),
        ({"vectors": "partial"}, None, "spawn"),
        ({}, None, "spawn"),
        ({"locked": True}, State(started=NOW - 1), "running"),
        ({}, State(started=NOW - 5, finished=NOW - 4, exit=1), "cooling_down"),
        ({}, State(started=NOW - 5), "cooling_down"),  # killed: started, never finished
        ({}, State(started=NOW - 5000, finished=NOW - 4990, exit=1), "spawn"),  # expired
        ({}, State(started=NOW + 99, finished=NOW + 100, exit=1), "spawn"),  # a future stamp
        ({}, State(NOW - 5, NOW - 4, 0, None, 3, 7), "spawn"),  # clean, made progress
        ({}, State(NOW - 5, NOW - 4, 0, None, 3, 3), "cooling_down"),  # clean, no progress
        ({}, State(started=NOW - 5, finished=NOW - 4, exit=0), "cooling_down"),  # no counts
    ],
)
def test_decision_table(kw, last, expect):
    probed = []
    args = dict(switch=True, is_posix=True, vectors="none", cache_writable=True)
    locked = kw.pop("locked", False)
    args.update(kw)

    def probe():
        probed.append(1)
        return locked, last

    assert bg.decide(**args, probe=probe, now=NOW) == expect
    assert bool(probed) == (expect in ("spawn", "running", "cooling_down"))  # cheap checks first


def test_switch_precedence_and_spawn_arguments(tmp_path):
    f = Fakes()
    assert f.start(req(tmp_path, auto_index=False)) is None and not f.spawned  # off by default
    assert (
        f.start(req(tmp_path, auto_index=False), {"DOODLEBUG_AUTO_INDEX": "1"}).state == "started"
    )
    assert f.start(req(tmp_path), {"DOODLEBUG_AUTO_INDEX": "0"}) is None  # env beats config
    argv, env, cwd, fd = f.spawned[0]
    assert argv[1:4] == ["-I", "-m", "doodlebug"] and argv[4] == "index"
    assert argv[argv.index("--repo") + 1] == str(tmp_path / "r")
    assert argv[argv.index("--config") + 1] == str(tmp_path / "r" / "doodlebug.toml")
    assert argv[argv.index("--rev") + 1] == "a" * 40 and "--all" not in argv
    assert argv[-2] == "--background" and argv[-1].endswith(".json") and cwd == tmp_path / "r"
    assert env["DOODLEBUG_AUTO_INDEX"] == "0" and env["HF_HUB_OFFLINE"] == "1"
    assert int(env["OMP_NUM_THREADS"]) >= 1 and env["MKL_NUM_THREADS"] == env["OMP_NUM_THREADS"]
    assert not f.fd_open(fd)  # the parent never keeps the lock descriptor
    state = bg.read_state(Path(argv[-1]))
    assert state.started == NOW and state.finished is None and state.with_vectors_before == 0
    wt = req(tmp_path, tree="worktree", scope="all")
    f.start(wt, {"DOODLEBUG_AUTO_INDEX": "1"}, now=NOW + 99999)
    assert "--rev" not in f.spawned[-1][0] and "--all" in f.spawned[-1][0]


def test_bad_switch_value_is_an_error(tmp_path):
    with pytest.raises(UsageError):
        bg.env_switch({"DOODLEBUG_AUTO_INDEX": "yes"})
    assert bg.env_switch({}) is None and bg.env_switch({"DOODLEBUG_AUTO_INDEX": ""}) is None


def test_cooldown_after_a_failed_run_and_failed_spawn_rolls_back(tmp_path):
    f, on = Fakes(), {"DOODLEBUG_AUTO_INDEX": "1"}
    r = req(tmp_path)
    assert f.start(r, on).state == "started"
    paths = bg.paths_for(r)
    # the child died without finishing: the lock is free, so it is a failed run, cooling down
    info = f.start(r, on, now=NOW + 60)
    assert info.state == "cooling_down" and info.until == NOW + bg.COOLDOWN_SECONDS
    assert info.log == str(paths.log) and len(f.spawned) == 1
    bg.write_state(paths.state, State(NOW, NOW + 1, 0, None, 0, 5))
    assert f.start(r, on, now=NOW + 60).state == "started"  # a clean run with progress clears it
    before = paths.state.read_bytes()
    f.fail = True
    assert f.start(r, on, now=NOW + 99999) is None  # Popen failed: no spawn, state rolled back
    assert paths.state.read_bytes() == before and not any(f.fd_open(fd) for fd in f.fds[-1:])
    paths.state.write_text("{not json")  # unreadable state counts as a failed run
    stamp = paths.state.stat().st_mtime
    assert bg.cooldown_until(bg.read_state(paths.state), stamp + 1) == stamp + bg.COOLDOWN_SECONDS


def test_a_held_lock_is_running_and_status_probes_without_creating(tmp_path):
    r = req(tmp_path)
    paths = bg.paths_for(r)
    assert bg.probe_status(r) == {"state": "idle", "log": None}
    assert not paths.lock.parent.exists()  # status created nothing
    held = bg.acquire_lock(paths.lock)  # a real build's lock
    try:
        spawned = []
        info = bg.start(r, env={"DOODLEBUG_AUTO_INDEX": "1"}, spawn=lambda *a: spawned.append(a))
        assert info.state == "running" and not spawned
        paths.log.write_text("log")
        before = sorted(os.listdir(paths.lock.parent))
        assert bg.probe_status(r) == {"state": "running", "log": str(paths.log)}
        assert sorted(os.listdir(paths.lock.parent)) == before
    finally:
        os.close(held)
    assert bg.probe_status(r)["state"] == "idle"


def test_platform_and_unwritable_cache_never_spawn(tmp_path, monkeypatch):
    f, on = Fakes(), {"DOODLEBUG_AUTO_INDEX": "1"}
    assert f.start(req(tmp_path, cache_writable=False), on) is None
    cache_file = tmp_path / "cache"
    cache_file.write_text("a file, not a directory")  # the lock directory cannot be created
    assert bg.start(req(tmp_path), env=on, spawn=f.spawn) is None
    monkeypatch.setattr(bg, "posix", lambda: False)
    assert f.start(req(tmp_path), on) == Info(None, note=bg.UNSUPPORTED_NOTE) and not f.spawned


# --- the engine: when the hook is asked and what the answer says -------------------------------
def test_notes_and_json_for_each_background_state(semrepo, monkeypatch):
    monkeypatch.setenv("DOODLEBUG_AUTO_INDEX", "1")  # the hook is only asked when the switch is on
    seen = []

    def hook_for(info):
        def hook(request):
            seen.append(request)
            return info

        return hook

    def q(info, **kw):
        return engine.search("cart", repo=semrepo, background=hook_for(info), **kw).to_dict()

    d = q(None)
    assert d["index"]["background"] is None and len(seen) == 1
    r = seen[0]
    assert (r.vectors, r.tree, r.scope, r.cache_writable, r.auto_index) == (
        "none", "worktree", "expensive", True, False,
    )  # fmt: skip
    assert "no vectors yet; run `dbug index`" in d["notes"][0]
    d = q(Info("started", "/log"))
    assert d["index"]["background"] == "started"
    assert d["notes"][0] == "vectors are being built in the background; ranked on keywords only"
    d = q(Info("cooling_down", "/log", NOW))
    assert "no vectors yet; run `dbug index`" in d["notes"][0]
    assert "the last background build failed or made no progress; see /log" in d["notes"][1]
    # other-key vectors: the note stands for the rebuild
    engine.index(repo=semrepo)
    cache = Cache.open()
    other = cache.vector_key(
        (TINY_REPO, "f" * 40, *semantic.vector_spec(TINY_REPO, TINY_REV)[2:]), True
    )
    cache.conn.execute("UPDATE vec_done SET key = ?", (other,))  # as if built by another model
    cache.close()
    d = q(Info("started", "/log"))
    assert "built with another model or settings; being rebuilt in the background" in d["notes"][0]
    # not asked: complete vectors, --keyword-only, mode = keyword
    n = len(seen)
    engine.index(repo=semrepo)  # rebuilds under the current key
    assert q(Info("running"))["index"]["background"] is None
    assert q(Info("running"), keyword_only=True)["index"]["background"] is None
    assert len(seen) == n  # the hook ran for neither


def test_partial_note_says_the_rest_are_being_built(semrepo, monkeypatch):
    monkeypatch.setenv("DOODLEBUG_AUTO_INDEX", "1")
    engine.index(repo=semrepo)
    from tests.conftest import commit

    commit(semrepo, {"tests/e2e/test_new.py": "def test_new():\n    pass\n"})
    d = engine.search(
        "cart", repo=semrepo, refresh_budget=0, background=lambda r: Info("running", "/l")
    ).to_dict()
    assert d["index"]["vectors"] == "partial" and d["index"]["background"] == "running"
    assert any("the rest are being built in the background" in n for n in d["notes"])


def test_the_bg_request_patch_target_is_where_background_looks_it_up(semrepo, monkeypatch):
    """The "off means untouched" test patches ``vectors._bg_request`` to fail if it is touched;
    that proves nothing unless the patch sits where ``_background`` looks the name up, so with
    the switch on, the same patch is reached."""
    monkeypatch.setenv("DOODLEBUG_AUTO_INDEX", "1")
    reached = []
    monkeypatch.setattr(vectors, "_bg_request", lambda *a: reached.append(a))  # None: no hook
    hook = lambda r: pytest.fail("the hook ran")  # noqa: E731
    d = engine.search("cart", repo=semrepo, background=hook).to_dict()
    assert len(reached) == 1 and d["index"]["background"] is None
    assert engine.status(repo=semrepo)["background"] == {"state": "idle", "log": None}
    assert len(reached) == 2  # `status` looks it up through the same module


def test_off_means_untouched_and_index_never_starts_one(semrepo, tmp_path, monkeypatch, capsys):
    from doodlebug import cli

    d = engine.search("cart", repo=semrepo).to_dict()  # the library never spawns
    assert d["index"]["background"] is None
    monkeypatch.delenv("DOODLEBUG_AUTO_INDEX", raising=False)

    def boom(*a, **k):
        pytest.fail("touched while the switch is off")

    monkeypatch.setattr(vectors, "_bg_request", boom)
    monkeypatch.setattr(bg, "paths_for", boom)
    monkeypatch.setattr(bg, "spawn_child", boom)
    hook = lambda r: pytest.fail("the hook ran")  # noqa: E731
    out = engine.search("cart", repo=semrepo, rev="HEAD", background=hook).to_dict()
    assert out["index"]["background"] is None
    monkeypatch.undo()
    monkeypatch.setattr(bg, "spawn_child", boom)
    monkeypatch.setenv("DOODLEBUG_AUTO_INDEX", "1")
    assert cli.main(["index", "--repo", str(semrepo)]) == 0  # `index` has no hook
    assert not (tmp_path / "cache" / "auto").exists()
    capsys.readouterr()
    assert cli.main(["status", "--repo", str(semrepo)]) == 0
    st = json.loads(capsys.readouterr().out)
    assert st["background"] == {"state": "idle", "log": None}
    monkeypatch.setenv("DOODLEBUG_AUTO_INDEX", "maybe")
    assert cli.main(["query", "cart", "--keyword-only", "--repo", str(semrepo)]) == 2
    assert "DOODLEBUG_AUTO_INDEX" in json.loads(capsys.readouterr().out)["error"]


def test_prune_spares_a_held_or_current_lock_and_bad_state_is_a_failed_run(tmp_path):
    f, on = Fakes(), {"DOODLEBUG_AUTO_INDEX": "1"}
    r = req(tmp_path)
    paths = bg.paths_for(r)
    old = NOW - 2 * bg.STATE_MAX_AGE
    stale = paths.lock.parent / "stale.json"
    stale.parent.mkdir(parents=True)
    stale.write_text("{}")
    os.utime(stale, (old, old))
    held_other = paths.lock.parent / "other.lock"
    fd_other = bg.acquire_lock(held_other)
    free_other = paths.lock.parent / "free.lock"
    free_other.write_text("")
    for x in (held_other, free_other, stale):
        os.utime(x, (old, old))
    cur = bg.acquire_lock(paths.lock)  # a real build for this key holds its lock...
    os.utime(paths.lock, (old, old))  # ...and flock never touched the mtime
    try:
        os.close(cur)  # (released so the fake can take it as a fresh spawn would)
        assert f.start(r, on, now=NOW).state == "started"
        assert paths.lock.exists() and held_other.exists()
        assert not stale.exists() and not free_other.exists()
    finally:
        os.close(fd_other)
    # a real held lock, backdated: a second query reports running and nothing is pruned
    real = bg.acquire_lock(paths.lock)
    try:
        os.utime(paths.lock, (old, old))
        assert bg.start(r, env=on, clock=lambda: NOW, spawn=f.spawn).state == "running"
        assert paths.lock.exists() and bg.probe_status(r)["state"] == "running"
    finally:
        os.close(real)
    # tampered state never raises: non-numeric fields are a failed run
    for text in ('{"started": "x"}', '{"finished": [1]}', '{"exit": true, "started": 5}'):
        paths.state.write_text(text)
        assert bg.cooldown_until(bg.read_state(paths.state), time.time() + 1) is not None
        assert bg.start(r, env=on, clock=time.time, spawn=f.spawn).state == "cooling_down"
    paths.state.unlink()
    assert bg.start(r, env=on, spawn=lambda *a: (_ for _ in ()).throw(TypeError("None"))) is None


# --- the child's cache: it waits for a write lock and never degrades silently ------------------
def test_child_waits_for_a_write_lock_instead_of_degrading(tmp_path):
    Cache.open().close()  # the file exists
    other = sqlite3.connect(cache_mod.cache_path(), isolation_level=None, check_same_thread=False)
    other.execute("BEGIN IMMEDIATE")
    release = threading.Timer(0.5, lambda: other.execute("COMMIT"))
    release.start()
    try:
        child = Cache.open(busy_timeout=10)  # the open itself must also wait
        key = child.vector_key((TINY_REPO, TINY_REV, "c", "cpu", "fp32", 1), create=True)
        child.store_vectors(key, "b", "p", [(0, 1, b"\0\0")])
        assert child.degraded is None and key != -1
        child.vector_scope([("b", "p")])
        assert child.vector_done(key) == {("b", "p")}
        child.close()
    finally:
        release.join()
        other.close()


def test_background_build_stops_before_the_model_when_the_cache_is_unwritable(
    semrepo, tmp_path, monkeypatch
):
    blocker = tmp_path / "not-a-dir"
    blocker.write_text("x")
    monkeypatch.setenv("DOODLEBUG_CACHE", str(blocker))
    monkeypatch.setattr(semantic, "load", lambda *a: pytest.fail("the model was loaded"))
    out = engine.index(repo=semrepo, background=True)
    assert out["cache"]["saved"] is False and out["vectors"] == "none"
    assert "nowhere to save" in " ".join(out["notes"])


def test_refresh_stops_and_skips_units_done_elsewhere(semrepo):
    from doodlebug import discover as disc
    from doodlebug import git
    from doodlebug.config import load, locate

    repo = git.open_repo(semrepo)
    cfg = load(locate(repo, None))
    tests = list(disc.discover(repo, cfg, None).tests.values())
    units = refresh._units(tests)
    cache = Cache.open()
    refresh._refresh(repo, cache, tests)
    model, _ = refresh._load_model(cfg)
    key = cache.vector_key(semantic.vector_spec(cfg.model_repo, cfg.model_revision), create=True)
    clock = iter(range(0, 1000, 31))  # every look at the clock is 31 s later
    done: set = set()
    out = refresh._refresh_vectors(
        repo, cache, key, model, tests, done, budget=None, clock=lambda: next(clock),
        reread_done=lambda: set(units[:2]),
    )  # fmt: skip
    assert out.blobs == len(units) - 2 and done >= set(units[:2])  # two came from elsewhere
    stopped: set = set()
    out = refresh._refresh_vectors(
        repo, cache, key, model, tests, stopped, budget=None, stop=lambda: True
    )
    assert out.blobs == 0
    cache.close()


# --- one real detached build -------------------------------------------------------------------
def test_real_detached_build_completes(semrepo, tmp_path, monkeypatch):
    monkeypatch.setenv("DOODLEBUG_AUTO_INDEX", "1")
    pids = []

    def recording_spawn(*a):
        pids.append(bg.spawn_child(*a))
        return pids[-1]

    holder = {}

    def hook(request):
        holder["req"] = request
        return bg.start(request, env={"DOODLEBUG_AUTO_INDEX": "1"}, spawn=recording_spawn)

    try:
        d = engine.search("cart", repo=semrepo, background=hook).to_dict()
        assert d["index"]["background"] == "started" and d["index"]["vectors"] == "none"
        paths = bg.paths_for(holder["req"])
        deadline = time.monotonic() + 60
        free = None
        while time.monotonic() < deadline and free is None:  # finished, and the process gone
            state = bg.read_state(paths.state)
            if state and state.finished is not None:
                free = bg.acquire_lock(paths.lock)
            time.sleep(0.25)
        assert free is not None
        os.close(free)
        assert state.exit == 0 and state.with_vectors_after == 3
        assert state.with_vectors_before == 0 and state.pid == pids[0]
        assert "background build, pid" in paths.log.read_text()
        assert str(paths.log).startswith(str(tmp_path / "cache"))
        again = engine.search("cart", repo=semrepo, background=hook).to_dict()
        assert again["index"]["vectors"] == "complete" and again["index"]["background"] is None
        assert again["query"]["mode"] == "fused"
    finally:
        for pid in pids:  # the child leads its own session and process group
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(pid, signal.SIGKILL)
            with contextlib.suppress(ChildProcessError):  # reap it (it is our direct child)
                for _ in range(200):
                    if os.waitpid(pid, os.WNOHANG)[0]:
                        break
                    time.sleep(0.05)
