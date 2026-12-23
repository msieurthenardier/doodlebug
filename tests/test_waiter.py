"""Background training (Flight 5, DD5-DD9, DD11): the starter, the locks, what is due, idle and
busy, the brakes, run markers, status, and the child from start to switch. No test starts a child
or sleeps: the outside (clock, CPU readings, memory, markers) is passed in."""

from __future__ import annotations

import ast
import gc
import json
import os
import sqlite3
import subprocess
import sys
import threading
import time
import weakref
from datetime import UTC, datetime
from pathlib import Path

import pytest

from doodlebug import (
    active,
    background,
    cache,
    cli,
    engine,
    git,
    models,
    semantic,
    train,
    waiter,
)
from doodlebug import config as config_mod
from doodlebug.errors import FitDropped, TrainingStopped, UsageError
from tests.conftest import CONFIG, TINY_REPO, TINY_REV, commit, with_tiny_model
from tests.test_active import fake_fit
from tests.test_train import CFG, _build_world, _examples

ON = {"DOODLEBUG_AUTO_TRAIN": "1"}
OTHER = "b" * 40


def _cfg(root, auto=True) -> config_mod.Config:
    (root / "doodlebug.toml").write_text(CONFIG + f"[train]\nauto = {str(auto).lower()}\n")
    return config_mod.load(root / "doodlebug.toml")


# --- config and the switch -----------------------------------------------------------------------
def test_the_switch_config_environment_and_ci():
    head = 'version = 1\n[[tests]]\npaths = ["t/**"]\n[train]\n'
    assert config_mod.parse(head + "auto = true\n").train_auto
    assert not config_mod.parse(head).train_auto
    for bad in ('auto = "yes"\n', "epochs = 3\n"):
        with pytest.raises(config_mod.ConfigError):
            config_mod.parse(head + bad)
    assert background.training_switch(True, {}) and not background.training_switch(False, {})
    assert background.training_switch(False, ON)
    assert not background.training_switch(True, {"DOODLEBUG_AUTO_TRAIN": "0"})
    assert not background.training_switch(True, {**ON, "CI": "true"})
    with pytest.raises(UsageError, match="DOODLEBUG_AUTO_TRAIN"):
        background.training_switch(True, {"DOODLEBUG_AUTO_TRAIN": "yes"})


# --- the starter ---------------------------------------------------------------------------------
def test_the_parent_spawns_one_child_and_cools_down_after_one_that_tried_nothing(repo, monkeypatch):
    spawned = []
    monkeypatch.setattr(background, "spawn_training", lambda *a: spawned.append(a))
    cfg = _cfg(repo, auto=False)
    ask = lambda: pytest.fail("the project was asked")  # noqa: E731
    assert background.start_training(repo, cfg, ask, env={}) is None
    assert background.start_training(repo, cfg, ask, env={**ON, "CI": "1"}) is None
    with monkeypatch.context() as other:
        other.setattr(sys, "platform", "darwin")
        assert background.start_training(repo, cfg, ask, env=ON) is None
    assert not list(background.auto_dir().glob("train*"))

    cfg = _cfg(repo)
    paths = background.training_paths(OTHER)

    def start(now):
        return background.start_training(repo, cfg, lambda: OTHER, env={}, clock=lambda: now)

    assert start(1000.0) == "started"
    argv, env, cwd, log, _ = spawned[0]
    assert argv[3:5] == ["doodlebug", "train"] and argv[-3:] == ["--all", "--background",
                                                               str(paths.state)]  # fmt: skip
    assert (env["DOODLEBUG_AUTO_TRAIN"], env["DOODLEBUG_AUTO_INDEX"]) == ("0", "0")
    assert env["OMP_WAIT_POLICY"] == "PASSIVE" and int(env["OMP_NUM_THREADS"]) >= 1
    assert cwd == repo and log == paths.log
    assert background.child_env()["DOODLEBUG_AUTO_TRAIN"] == "0"  # the index child too
    state = background.read_json(paths.state)
    assert (state["started"], state["attempted"], state["by"]) == (1000.0, False, "config")

    held = background.acquire_lock(paths.lock)  # the child is there
    assert start(1001.0) == "running"
    os.close(held)
    # killed: no finish, so the ten minutes start when it is noticed
    assert start(5000.0) == "cooling_down" and start(5599.0) == "cooling_down"
    assert start(5600.0) == "started"
    # a clean exit and a crash both stamp a finish (the child's `finally`)
    background.update_training_state(paths.state, finished=9000.0)
    assert start(9599.0) == "cooling_down" and start(9600.0) == "started"
    background.update_training_state(paths.state, finished=20000.0, attempted=True)
    assert start(20001.0) == "started"
    assert len(spawned) == 4

    def broken(*a):
        raise OSError("no more processes")

    monkeypatch.setattr(background, "spawn_training", broken)
    background.update_training_state(paths.state, finished=1.0, attempted=True)
    assert start(30000.0) is None and start(30001.0) == "cooling_down"


def test_query_record_and_mcp_ask_once_and_nothing_else_does(repo, tmp_path, monkeypatch, capsys):
    spawned = []
    monkeypatch.setattr(background, "spawn_training", lambda *a: spawned.append(a))
    _cfg(repo)
    commit(repo)
    junit = tmp_path / "j.xml"
    junit.write_text('<testsuite><testcase classname="a" name="b"/></testsuite>')
    root = ["--repo", str(repo)]

    def run(*argv):
        code = cli.main([*argv, *root])
        out = capsys.readouterr().out
        return code, json.loads(out)

    def forget():
        for f in background.auto_dir().glob("train-*.json"):
            f.unlink()

    assert run("query", "cart")[0] == 0 and len(spawned) == 1
    forget()
    assert run("record", str(junit))[0] == 0 and len(spawned) == 2
    forget()
    pytest.importorskip("mcp")
    from tests.test_mcp_server import call

    call(repo, "search_tests", {"query": "cart"})
    assert len(spawned) == 3
    # nothing else asks (the autouse spawn fails the test if anything does)
    monkeypatch.setattr(background, "spawn_training", lambda *a: pytest.fail("asked"))
    monkeypatch.setenv("DOODLEBUG_AUTO_TRAIN", "1")
    forget()
    engine.search("cart", repo=repo)
    for argv in (["index"], ["status"], ["begin", "--out-state", str(tmp_path / "s.json")]):
        assert run(*argv)[0] == 0
    # a starter that fails changes neither output nor status
    monkeypatch.setattr(background, "training_paths", lambda p: 1 / 0)
    assert run("query", "cart")[0] == 0
    # a bad value: `query` and `mcp` fail up front, `record` records and says so
    monkeypatch.setenv("DOODLEBUG_AUTO_TRAIN", "maybe")
    assert run("query", "cart")[0] == 2 and run("mcp")[0] == 2
    code, out = run("record", str(junit))
    assert code == 0 and out["written"] and "DOODLEBUG_AUTO_TRAIN" in out["notes"][-1]


# --- the live readers ----------------------------------------------------------------------------
def _until(done, seconds=10.0):
    deadline = time.monotonic() + seconds
    while not done():
        assert time.monotonic() < deadline, "not within the time limit"
        time.sleep(0.01)


@pytest.mark.skipif(sys.platform != "linux", reason="reads /proc")
def test_the_live_readers_give_plausible_values():
    inputs = waiter.system_inputs(lambda: False)
    assert inputs.hz > 0
    total = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    # a value left in kB (meminfo's unit) is at most total / 1024, so the floor catches it
    assert total // 512 < inputs.memory() <= total

    def system_time():
        t = os.times()
        return t.system + t.children_system

    low = system_time()
    first = inputs.reading()
    assert low - 0.05 <= first.own_system <= system_time() + 0.05
    assert len(first.ticks) == 8 and min(first.ticks) >= 0
    # the counters move (their sum: iowait alone can step back)
    _until(lambda: sum(inputs.reading().ticks) > sum(first.ticks))
    share = waiter.foreground_share(first, inputs.reading(), inputs.hz)
    assert share is not None and 0.0 <= share <= 1.0


@pytest.mark.skipif(sys.platform != "linux", reason="reads /proc")
def test_the_sampling_thread_reads_the_system_and_stops(monkeypatch):
    monkeypatch.setattr(waiter, "MARKER_SECONDS", 0.01)
    monkeypatch.setattr(waiter, "BUSY_SECONDS", 0.05)
    before = set(threading.enumerate())
    with waiter.Control(waiter.system_inputs(lambda: False), lambda phase: None) as control:
        (sampler,) = set(threading.enumerate()) - before
        _until(lambda: control.share is not None)  # nothing else calls `tick` here
        assert 0.0 <= control.share <= 1.0
    sampler.join(timeout=10)
    assert not sampler.is_alive()


# --- the training lock and leftovers --------------------------------------------------------------
def test_one_training_at_a_time_and_a_probe_does_not_refuse_it(repo, monkeypatch, capsys):
    project = models.project_id(git.open_repo(repo))
    monkeypatch.setattr(train, "train", lambda *a, **k: {"stubbed": True})
    leftover = cache.models_dir() / project / ".fit-killed"
    leftover.mkdir(parents=True)
    waiting = background.acquire_lock(background.training_paths(project).lock)
    assert cli.main(["train", "--repo", str(repo)]) == 0  # a child only waits
    os.close(waiting)
    assert not leftover.exists()  # swept under the training lock
    held = background.acquire_training(OTHER)
    assert background.training_holder() == {"project": OTHER, "pid": os.getpid()}
    capsys.readouterr()
    assert cli.main(["train", "--repo", str(repo)]) == 2
    err = capsys.readouterr().err
    assert "another training is running" in err and f"kill {os.getpid()}" in err
    # the holder lets go during the retries, as a status probe would
    os.close(background.acquire_training(OTHER, sleep=lambda s: os.close(held)))
    assert background.training_holder() is None

    lock = background.training_lock_path()
    os.utime(lock, (0, 0))
    background._prune(lock.parent, time.time())
    assert lock.exists()


def test_the_sweep_takes_leftovers_and_no_model(tmp_path):
    root = cache.models_dir() / OTHER
    for name in (".tmp-1", ".tomb-x-1", ".fit-abc", "a" * 64):
        (root / name).mkdir(parents=True)
    (root / active.POINTER).write_text("{}")
    assert models.sweep() == 3
    assert sorted(p.name for p in root.iterdir()) == ["a" * 64, active.POINTER]


# --- when it is due ------------------------------------------------------------------------------
def test_due_needs_five_new_failures_and_a_day():
    now = datetime(2026, 1, 10, tzinfo=UTC).timestamp()

    def at(seconds):
        return datetime.fromtimestamp(now - seconds, UTC).isoformat()

    five = set("abcde")
    assert waiter.due(five, None, now) and not waiter.due(set("abcd"), None, now)
    old = {"started": at(100_000), "finished": at(86_400), "seen": ["a"]}
    assert waiter.due(set("abcdef"), old, now) and not waiter.due(five, old, now)
    assert not waiter.due(five, {"finished": at(86_399), "seen": []}, now)
    assert not waiter.due(five, {"started": at(3600), "finished": None}, now)  # killed
    assert waiter.due(five, {"started": at(90_000), "finished": None}, now)
    assert waiter.due(five, {"finished": at(-3600)}, now)  # a stamp in the future
    assert waiter.due(five, {"finished": "junk", "started": 3, "seen": "junk"}, now)


# --- idle, busy ----------------------------------------------------------------------------------
def test_the_foreground_share_leaves_out_nice_and_our_own_system_time():
    text = "cpu  100 50 30 800 10 5 5 0 7 7\ncpu0 1 1 1 1 1 1 1 1\n"
    assert waiter.parse_stat(text) == (100, 50, 30, 800, 10, 5, 5, 0)
    zero = waiter.Reading((0,) * 8, 1.0)
    after = waiter.Reading((100, 500, 60, 330, 0, 5, 5, 0), 1.4)  # 40 ticks of it our system
    assert waiter.foreground_share(zero, after, 100) == pytest.approx((100 + 60 + 10 - 40) / 1000)
    assert waiter.foreground_share(after, after, 100) is None


def test_the_start_rule_and_the_busy_rule():
    idle = waiter.IdleCount()
    assert not any(idle.update(0.1, False) for _ in range(9))
    assert idle.update(0.19, False)
    for share, marked in ((0.2, False), (0.0, True)):
        assert not idle.update(share, marked) and idle.count == 0
    idle.update(0.1, False)
    idle.update(None, False)  # no tick passed: skipped
    assert idle.count == 1

    b = waiter.BusyState()
    b.update(0.39, 30, False)
    assert not b.busy
    b.update(0.40, 30, False)
    assert b.busy
    for share in (0.1, 0.1, 0.1, 0.3, 0.1, 0.1, 0.1):  # one that is not calm starts again
        b.update(share, 30, False)
    assert b.busy
    b.update(None, 0, False)
    b.update(0.1, 30, False)
    assert not b.busy
    b.update(None, 0, True)  # a marker alone
    assert b.busy


class Fake:
    """The outside world: a clock that only sleeping moves, and an idle machine by default."""

    def __init__(self, marked=lambda: False):
        self.t, self.user, self.idle, self.load = 0.0, 0, 0, 0.0
        self.mem, self.mark, self.events = 16 * 1024**3, marked, []
        self.on_sleep = lambda: None

    def sleep(self, seconds):
        self.t += seconds
        self.user += int(seconds * 100 * self.load)
        self.idle += int(seconds * 100 * (1 - self.load))
        self.on_sleep()

    def inputs(self) -> waiter.Inputs:
        return waiter.Inputs(
            clock=lambda: self.t,
            now=lambda: 1_000_000.0 + self.t,
            sleep=self.sleep,
            reading=lambda: waiter.Reading((self.user, 0, 0, self.idle, 0, 0, 0, 0), 0.0),
            memory=lambda: self.mem,
            marked=lambda: self.mark(),
            lower_priority=lambda: self.events.append("lower"),
            sampler_thread=False,
        )


def _wait(fake, *, gone=lambda: None, due=(), locks=(), train_=lambda control: None):
    phases, asked = [], []
    due, locks = iter(due), iter(locks)

    def acquire():
        asked.append(fake.t)
        return os.open(os.devnull, os.O_RDONLY) if next(locks, True) else None

    got = waiter.wait_and_train(
        fake.inputs(), phase=phases.append, gone=gone, is_due=lambda: next(due, True),
        acquire=acquire, train=train_,
    )  # fmt: skip
    return got, phases, asked


def test_the_wait_starts_after_ten_idle_minutes_and_gives_up():
    fake = Fake()
    assert _wait(fake) == ("trained", ["waiting", "training"], [600.0])
    fake = Fake()
    fake.load = 0.5
    fake.on_sleep = lambda: setattr(fake, "load", 0.5 if fake.t < 120 else 0.0)
    assert _wait(fake)[2] == [720.0]  # one busy sample starts the count again
    fake = Fake()
    fake.on_sleep = lambda: setattr(fake, "mem", 16 * 1024**3 if fake.t >= 900 else 2**30)
    assert _wait(fake)[2] == [900.0]
    fake = Fake(marked=lambda: True)
    assert _wait(fake)[:2] == ("gave up", ["waiting"]) and fake.t == waiter.MAX_SECONDS
    assert _wait(Fake(), locks=[False, False, True])[2] == [600.0, 660.0, 720.0]
    assert _wait(Fake(), due=[False])[:2] == ("not due", [])
    assert _wait(Fake(), due=[True, False])[:2] == ("not due", ["waiting"])  # checked again
    assert _wait(Fake(), gone=lambda: "gone")[:2] == ("gone", [])
    fake = Fake()
    assert _wait(fake, gone=lambda: "off" if fake.t > 100 else None)[0] == "off"


def test_a_running_training_drops_pauses_resumes_and_stops():
    marked = [False]
    fake = Fake(marked=lambda: marked[0])
    phases = []
    with waiter.Control(fake.inputs(), phases.append) as control:
        control.check()
        control.pace()
        assert phases == [] and fake.t == 0
        fake.load = 0.6
        fake.sleep(30)
        with pytest.raises(FitDropped):
            control.check()
        fake.load = 0.0
        control.wait()
        assert phases == ["paused", "training"] and fake.t == 30 + 120
        marked[0] = True
        fake.sleep(5)
        with pytest.raises(FitDropped):
            control.check()
        with pytest.raises(TrainingStopped):  # from a pause: the marker never goes
            control.pace()
        assert fake.t >= waiter.MAX_SECONDS
        with pytest.raises(TrainingStopped):  # and from a fit
            control.check()
    assert not issubclass(FitDropped, Exception) and not issubclass(TrainingStopped, Exception)


def test_a_dropped_fit_frees_the_model_and_restarts_from_the_base(tiny, tmp_path, monkeypatch):
    from transformers import AutoModel

    monkeypatch.setattr(train, "EPOCHS", 2)
    made, seen = [], []
    real = AutoModel.from_pretrained

    def load(*a, **kw):
        model = real(*a, **kw)
        made.append(weakref.ref(model))
        return model

    monkeypatch.setattr(AutoModel, "from_pretrained", load)

    def check():
        seen.append(len(made))
        if len(seen) == 2:
            raise FitDropped

    def wait():
        seen.append(("waited", made[0]() is None))

    gc.disable()  # only `fit`'s own collect may free it
    try:
        got = train.fit(
            _examples(), TINY_REPO, TINY_REV, "cpu", tmp_path / "o", check=check, wait=wait
        )
    finally:
        gc.enable()
    assert seen == [1, 1, ("waited", True), 2, 2] and got["steps"] == 2


def test_encoding_pauses_with_no_transaction_open(semrepo):
    engine.index(repo=semrepo, keyword_only=True)
    other = sqlite3.connect(cache.cache_path(), timeout=0, isolation_level=None)
    calls = []

    def pacer():
        other.execute("BEGIN IMMEDIATE")  # raises when a write is open
        other.execute("ROLLBACK")
        calls.append(1)

    semantic.set_pacer(pacer)
    try:
        engine.index(repo=semrepo)
    finally:
        semantic.set_pacer(None)
        other.close()
    assert len(calls) == 3


def test_the_busy_floor_is_over_what_a_caller_asks_and_ends(semrepo, monkeypatch):
    asked = []
    real = cache.Cache._open_rw.__func__

    def spy(cls, path, busy_timeout=cache.BUSY_TIMEOUT):
        asked.append(busy_timeout)
        return real(cls, path, busy_timeout)

    monkeypatch.setattr(cache.Cache, "_open_rw", classmethod(spy))
    with cache.busy_floor(cache.CHILD_BUSY_TIMEOUT):
        engine.index(repo=semrepo, keyword_only=True)  # background=False passes 0.2
    engine.index(repo=semrepo, keyword_only=True)
    engine.search("cart", repo=semrepo, keyword_only=True)
    assert asked == [30.0, 0.2, 0.2]


def test_the_device_is_cuda_only_with_enough_free(monkeypatch):
    torch = pytest.importorskip("torch")
    for has, free, want in ((True, 3 * 1024**3, "cuda"), (True, 2**30, "cpu"), (False, 0, "cpu")):
        monkeypatch.setattr(torch.cuda, "is_available", lambda has=has: has)
        monkeypatch.setattr(torch.cuda, "mem_get_info", lambda free=free: (free, free))
        assert train.background_device() == want


def test_the_priority_is_lowered(monkeypatch):
    calls = []
    monkeypatch.setattr(os, "nice", lambda n: calls.append(("nice", n)))
    monkeypatch.setattr(os, "sched_setscheduler", lambda p, policy, x: calls.append(policy))
    waiter.lower_priority()
    assert calls == [("nice", 19), os.SCHED_IDLE]


# --- run markers ---------------------------------------------------------------------------------
def test_markers_from_begin_and_record_and_their_age(repo, tmp_path, capsys):
    state = tmp_path / "state.json"
    assert not background.run_marked()
    assert cli.main(["begin", "--repo", str(repo), "--out-state", str(state)]) == 0
    marker = background.marker_path(os.path.realpath(state))
    assert marker.is_file() and background.run_marked()
    now = marker.stat().st_mtime
    assert background.run_marked(now - 60) and background.run_marked(now + 7199)
    assert not background.run_marked(now + 7201) and not background.run_marked(now - 7201)
    bad = tmp_path / "bad.xml"
    bad.write_text("<nope")  # recording fails: the marker goes all the same
    assert cli.main(["record", str(bad), "--state", str(state), "--repo", str(repo)]) == 2
    assert not marker.exists()
    assert not cache.cache_path().exists()
    marker.parent.rmdir()
    marker.parent.write_text("in the way")  # a marker that cannot be written fails nothing
    state.unlink()
    assert cli.main(["begin", "--repo", str(repo), "--out-state", str(state)]) == 0


def test_a_new_marker_deletes_day_old_ones_only():
    old, recent = background.write_marker("old"), background.write_marker("recent")
    (old.parent / "dir").mkdir()
    for path, age in ((old, 86500), (recent, 80000), (old.parent / "dir", 86500)):
        os.utime(path, (time.time() - age,) * 2)
    new = background.write_marker("new")
    assert sorted(p.name for p in new.parent.iterdir()) == sorted([recent.name, new.name, "dir"])


def test_the_pytest_hook_marks_every_run_but_a_collect_only_one(repo):
    from tests import recording

    for kwargs, marks in (({"env": {}}, True), ({"env": {"DOODLEBUG_RECORD": "0"}}, True),
                          ({"env": {}, "collect_only": True}, False)):  # fmt: skip
        rec = recording.Recorder(repo, **kwargs)
        rec.start()
        assert background.run_marked() is marks
        rec.finish()
        assert not background.run_marked()


# --- status --------------------------------------------------------------------------------------
def test_status_says_what_training_is_doing(repo, monkeypatch):
    project = models.project_id(git.open_repo(repo))
    paths = background.training_paths(project)
    ask = lambda: project  # noqa: E731

    def status(auto=True, now=1000.0):
        return background.training_status(auto, ask, env={}, now=now)

    assert status()["state"] == "idle" and status(auto=False)["state"] == "off"
    assert not background.auto_dir().exists()  # nothing created
    background.write_json(paths.state, {"phase": "waiting", "pid": os.getpid(), "finished": None,
                                        "started": 900.0, "attempted": False})  # fmt: skip
    # a phase is believed only while the lock is held: this child died, so the ten minutes run
    assert status()["state"] == "cooling_down"
    child = background.acquire_lock(paths.lock)
    assert status()["state"] == "waiting" and status()["pid"] == os.getpid()
    training = background.acquire_training(project)
    for phase in ("training", "paused"):
        background.update_training_state(paths.state, phase=phase)
        assert status()["state"] == phase and status(auto=False)["state"] == phase
    os.close(child)
    assert status()["state"] == "training"  # a foreground run of this project
    os.close(training)
    other = background.acquire_training(OTHER)
    assert status()["state"] == "cooling_down"  # and not another's
    os.close(other)
    background.update_training_state(paths.state, finished=990.0)
    paths.log.write_text("x")
    got = status()
    assert (got["state"], got["until"], got["log"]) == ("cooling_down", 1590.0, str(paths.log))
    assert engine.status(repo=repo)["training"]["background"]["state"] == "off"


# --- attempts ------------------------------------------------------------------------------------
def test_the_two_writers_of_last_train_keep_each_others_part(repo):
    project = models.project_id(git.open_repo(repo))
    active.write_attempt(project, {"started": "s", "outcome": "failed", "failure": "boom"})
    st = engine.status(repo=repo)["training"]
    assert st["latest"] is None and st["attempt"]["failure"] == "boom"
    active.write_last_train(project, {"finished": "f", "gate": None})
    active.write_attempt(project, {"started": "t"})
    assert active.read_last_train(project) == {
        "finished": "f", "gate": None, "attempt": {"started": "t"},
    }  # fmt: skip


def test_an_attempt_that_cannot_be_recorded_trains_nothing(tmp_path, tiny, monkeypatch):
    repo, cfg = _build_world(tmp_path / "world")
    monkeypatch.setattr(train, "plan", lambda *a, **k: pytest.fail("trained"))

    def full(*a):
        raise OSError("disk full")

    monkeypatch.setattr(active, "write_attempt", full)
    with pytest.raises(train.DoodlebugError, match="nothing is trained"):
        train.train(repo, cfg, scope="all")
    for kw in ({"scope": "all", "until": "2030-01-01"},):  # not an attempt: it goes on
        with pytest.raises(pytest.fail.Exception, match="trained"):
            train.train(repo, cfg, **kw)


# --- the child -----------------------------------------------------------------------------------
@pytest.fixture
def child(tmp_path, tiny, monkeypatch):
    """A repository with records and [train] auto, the fake fit, a fake outside, and the state
    file as the parent leaves it."""
    repo, _ = _build_world(tmp_path / "world")
    config = with_tiny_model(CFG) + 'use = "trained"\n[train]\nauto = true\n'
    (repo.root / "doodlebug.toml").write_text(config)
    project = models.project_id(repo)
    paths = background.training_paths(project)
    background.write_json(paths.state, {"started": 1.0, "attempted": False, "by": "config"})
    fake = Fake()
    monkeypatch.setattr(waiter, "system_inputs", lambda marked: fake.inputs())
    monkeypatch.setattr(waiter, "MIN_NEW_FAILURES", 1)
    monkeypatch.setattr(train, "TRAIN_MIN_EXAMPLES", 2)
    floors, fits = [], []

    def fit(examples, *a, **brakes):
        floors.append(cache._busy_floor)
        fits.append(sorted(brakes))
        fake.events.append("fit")
        return fake_fit(examples, *a)

    monkeypatch.setattr(train, "fit", fit)
    phases = []
    real = background.update_training_state

    def update(path, **changes):
        if changes.get("phase"):
            phases.append(changes["phase"])
        real(path, **changes)

    monkeypatch.setattr(background, "update_training_state", update)
    argv = ["train", "--repo", str(repo.root), "--all", "--background", str(paths.state)]
    return SimpleChild(repo, project, paths, fake, phases, floors, fits, argv)


class SimpleChild:
    def __init__(self, repo, project, paths, fake, phases, floors, fits, argv):
        self.repo, self.project, self.paths, self.fake = repo, project, paths, fake
        self.phases, self.floors, self.fits, self.argv = phases, floors, fits, argv

    def pointer(self):
        return active.read_pointer(self.project)[0]

    def attempt(self):
        return active.read_last_train(self.project).get("attempt")


def test_the_child_waits_trains_indexes_and_switches(child, capsys):
    assert cli.main(child.argv) == 0
    out = capsys.readouterr()
    assert child.fake.events == ["lower", "fit", "fit"] and child.fake.t == 600
    assert child.phases == ["waiting", "training"]
    assert child.fits == [["check", "wait"]] * 2 and child.floors == [30.0, 30.0]
    assert cache._busy_floor == 0 and semantic._pacer is None
    attempt = child.attempt()
    assert attempt["outcome"] == "trained" and attempt["finished"] and attempt["seen"]
    assert child.pointer()["revision"] == active.read_last_train(child.project)["shipped"]
    assert "pointer moved" in out.err and "ended: trained" in out.err and out.out == ""
    state = background.read_json(child.paths.state)
    assert state["attempted"] and state["finished"] and state["phase"] is None
    assert background.training_holder() is None
    # the same failures again: not due, no attempt, ten minutes off
    background.write_json(child.paths.state, {"started": 2.0, "attempted": False, "by": "config"})
    assert cli.main(child.argv) == 0 and "ended: not due" in capsys.readouterr().err
    assert child.attempt() == attempt
    assert not background.read_json(child.paths.state)["attempted"]


@pytest.mark.slow
def test_the_child_stops_at_its_time_limit_during_indexing(child, monkeypatch, capsys):
    (child.repo.root / "tests/e2e/test_late.py").write_text("def test_late():\n    pass\n")
    real = engine.index

    def late(**kw):
        if kw.get("background"):
            child.fake.t += waiter.MAX_SECONDS
        return real(**kw)

    monkeypatch.setattr(engine, "index", late)
    assert cli.main(child.argv) == 0
    assert "ended: stopped" in capsys.readouterr().err
    assert child.attempt()["outcome"] == "stopped" and child.pointer() is None
    assert semantic._pacer is None and background.training_holder() is None


def test_the_child_with_too_few_examples_trains_nothing(child, monkeypatch, capsys):
    monkeypatch.setattr(train, "TRAIN_MIN_EXAMPLES", 20)
    active.write_last_train(child.project, {"finished": "before", "gate": None})
    assert cli.main(child.argv) == 0
    assert "nothing trained: 2 of 20" in capsys.readouterr().err
    assert child.fits == [] and child.pointer() is None
    assert child.attempt()["outcome"] == "too_few_examples"
    assert active.read_last_train(child.project)["finished"] == "before"


def test_the_child_without_the_base_model_never_waits(child, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path / "nothing"))
    assert cli.main(child.argv) == 0
    assert "cannot train" in capsys.readouterr().err
    assert child.phases == [] and child.attempt() is None and child.fake.t == 0


def test_the_child_in_a_bare_repository_never_waits(child, tmp_path, capsys):
    bare = tmp_path / "bare.git"
    subprocess.run(["git", "clone", "-q", "--bare", str(child.repo.root), str(bare)], check=True)
    config = ["--config", str(child.repo.root / "doodlebug.toml")]
    assert cli.main([*child.argv, "--repo", str(bare), *config]) == 0
    assert "bare repository" in capsys.readouterr().err
    assert child.phases == [] and child.attempt() is None and child.fake.t == 0


@pytest.mark.parametrize("what", ["switched off", "config gone"])
def test_a_waiting_child_leaves_without_an_attempt(child, capsys, what):
    config = child.repo.root / "doodlebug.toml"

    def act():
        if what == "switched off":
            config.write_text(config.read_text().replace("auto = true", "auto = false"))
        else:
            config.unlink()

    child.fake.on_sleep = act
    assert cli.main(child.argv) == 0
    want = "[train] auto is off" if what == "switched off" else "config is gone"
    assert want in capsys.readouterr().err
    assert child.phases == ["waiting"] and child.attempt() is None and child.fake.t == 60


def test_a_failed_training_is_an_attempt_and_moves_nothing(child, monkeypatch, capsys):
    def broken(*a, **k):
        raise RuntimeError("the fit broke")

    monkeypatch.setattr(train, "fit", broken)
    assert cli.main(child.argv) == 1
    assert "ended: failed: RuntimeError: the fit broke" in capsys.readouterr().err
    attempt = child.attempt()
    assert attempt["outcome"] == "failed" and "the fit broke" in attempt["failure"]
    assert child.pointer() is None and background.read_json(child.paths.state)["attempted"]
    assert semantic._pacer is None and cache._busy_floor == 0


# --- layering ------------------------------------------------------------------------------------
def test_waiter_starts_no_process_and_train_does_not_import_the_starter():
    src = Path(waiter.__file__).parent

    def imported(name):
        out = set()
        for node in ast.walk(ast.parse((src / name).read_text())):
            if isinstance(node, ast.ImportFrom) and node.module:
                out |= {node.module} | {f"{node.module}.{a.name}" for a in node.names}
            elif isinstance(node, ast.Import):
                out |= {a.name for a in node.names}
        return out

    assert {n for n in imported("waiter.py") if n.startswith("doodlebug")} == {
        "doodlebug.errors", "doodlebug.errors.FitDropped", "doodlebug.errors.TrainingStopped",
    }  # fmt: skip
    assert "subprocess" not in imported("waiter.py")
    assert not {"doodlebug.background", "doodlebug.waiter"} & imported("train.py")
    spawners = {p.name for p in src.rglob("*.py") if "subprocess.Popen" in p.read_text()}
    assert spawners == {"background.py", "git.py"}
