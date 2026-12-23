"""Automatic background indexing (opt-in): after a query that finds the tests without vectors,
``dbug query`` may start one detached ``dbug index`` and answer without waiting for it.

The second half of this module starts and describes background training (``[train] auto``), and
holds the run markers that make it wait.

The switch is ``[index] auto`` in the config, overridden by ``DOODLEBUG_AUTO_INDEX=1|0``; the
default is off. Only the CLI passes a hook into ``engine.search``; the library never spawns.

One build runs at a time per key (repository, tree, scope, config, model). The *parent* takes an
exclusive ``flock`` on the key's lock file and hands the descriptor to the child, which keeps it
for its whole life: a running build is "the lock is held", a dead child frees it, and there is no
stale lock. The state file (written by temp file plus ``os.replace``) records the last run for the
cooldown and for ``dbug status``; it never decides "running". Lock, state and log live under
``<cache dir>/auto/``. POSIX only (``fcntl`` is imported lazily); elsewhere the feature is a no-op.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import stat
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

from doodlebug import cache as cache_mod
from doodlebug import config as config_mod
from doodlebug.errors import UsageError

ENV_SWITCH = "DOODLEBUG_AUTO_INDEX"
TRAIN_ENV_SWITCH = "DOODLEBUG_AUTO_TRAIN"
COOLDOWN_SECONDS = 600.0  # after a failed, killed or no-progress build, no new one for this long
CHILD_BUSY_TIMEOUT = cache_mod.CHILD_BUSY_TIMEOUT  # a child's cache write wait (queries: 0.2)
DONE_REREAD_SECONDS = 30.0  # how often a child looks for units that queries embedded meanwhile
STATE_MAX_AGE = 30 * 86400.0
UNSUPPORTED_NOTE = "automatic background indexing is not supported on this platform"


@dataclass(frozen=True)
class Request:
    """What the decision needs to know about one query's answer."""

    repo_root: Path
    tree: str  # the resolved tree id, or "worktree"
    config_path: Path | None
    scope: str  # the effective scope
    model: tuple[str, str]
    vectors: str  # "none" | "partial" | "complete"
    with_vectors: int
    cache_writable: bool
    auto_index: bool  # the config's `[index] auto`


@dataclass(frozen=True)
class Info:
    """The outcome for one query: ``state`` is started, running, cooling_down or None."""

    state: str | None
    log: str | None = None
    until: float | None = None  # when a cooldown ends (epoch seconds)
    note: str | None = None


@dataclass(frozen=True)
class State:
    started: float | None = None
    finished: float | None = None
    exit: int | None = None
    pid: int | None = None
    with_vectors_before: int | None = None
    with_vectors_after: int | None = None


@dataclass(frozen=True)
class Paths:
    lock: Path
    state: Path
    log: Path


def env_switch(env: dict | None = None, name: str = ENV_SWITCH) -> bool | None:
    """``DOODLEBUG_AUTO_INDEX`` (or ``name``): True for 1, False for 0, None when unset; anything
    else is an error (so a typo never silently leaves a CPU-heavy feature on or off)."""
    raw = (os.environ if env is None else env).get(name)
    if raw is None or raw == "":
        return None
    if raw not in ("0", "1"):
        raise UsageError(f"bad {name} {raw!r}: use 1 or 0")
    return raw == "1"


def switch_on(auto_index: bool, env: dict | None = None) -> bool:
    """The effective switch: the environment overrides the config's ``[index] auto``."""
    value = env_switch(env)
    return auto_index if value is None else value


def posix() -> bool:
    return os.name == "posix"


# --- the decision (pure) -----------------------------------------------------------------------
def cooldown_until(last: State | None, now: float) -> float | None:
    """When the cooldown after ``last`` ends, or None when there is none. A clean run (exit 0 with
    ``finished``) that made progress (more tests with vectors after than before) clears it; a
    failed, killed or unreadable one, or a clean one with no progress (or a missing count: never
    a respawn loop), holds it for ten minutes; a stamp in the future counts as expired. Ten
    minutes for no progress too: a stuck unit makes every rerun load the model for nothing."""
    if last is None:
        return None
    if last.exit == 0 and last.finished is not None:
        before, after = last.with_vectors_before, last.with_vectors_after
        if before is not None and after is not None and after > before:
            return None
    ref = last.finished or last.started or 0.0
    if ref > now:
        return None
    until = ref + COOLDOWN_SECONDS
    return until if until > now else None


def decide(
    *,
    switch: bool,
    is_posix: bool,
    vectors: str,
    cache_writable: bool,
    probe: Callable[[], tuple[bool, State | None]],
    now: float,
) -> str | None:
    """One of "spawn", "running", "cooling_down", "unsupported" or None (do nothing). ``probe``
    (lock held?, last state) touches the file system, so it runs only once the cheap conditions
    hold."""
    if not switch:
        return None
    if not is_posix:
        return "unsupported"
    if vectors not in ("none", "partial") or not cache_writable:
        return None
    locked, last = probe()
    if locked:
        return "running"
    if cooldown_until(last, now) is not None:
        return "cooling_down"
    return "spawn"


# --- files -------------------------------------------------------------------------------------
def paths_for(req: Request) -> Paths:
    parts = (
        str(cache_mod.cache_path()),
        str(req.repo_root),
        req.tree,
        req.scope,
        *req.model,
        str(req.config_path),
    )
    name = hashlib.sha1("\0".join(parts).encode("utf-8", "surrogateescape")).hexdigest()[:20]
    d = cache_mod.cache_dir() / "auto"
    return Paths(d / f"{name}.lock", d / f"{name}.json", d / f"{name}.log")


def read_state(path: Path) -> State | None:
    """The state file; None when missing; unreadable counts as a failed run (never raises)."""
    try:
        raw = path.read_bytes()
    except OSError:
        return None
    try:
        data = json.loads(raw)
        vals = {}
        for k in State.__dataclass_fields__:
            v = data.get(k)
            if v is not None and (isinstance(v, bool) or not isinstance(v, int | float)):
                raise ValueError(f"bad state field {k}")
            vals[k] = v
        return State(**vals)
    except (ValueError, TypeError, AttributeError):
        try:
            stamp = path.stat().st_mtime
        except OSError:
            stamp = time.time()
        return State(started=stamp, finished=stamp, exit=1)


def write_state(path: Path, state: State) -> None:
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".state-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(asdict(state), f)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def acquire_lock(path: Path) -> int | None:
    """Create and exclusively lock the file without waiting: its descriptor, or None when another
    holder has it."""
    import fcntl

    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(fd)
        return None
    except BaseException:
        os.close(fd)
        raise
    return fd


def _lock_held(path: Path) -> bool:
    """Read-only probe: is the lock held? Creates nothing (a missing file is not held)."""
    import fcntl

    try:
        fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC)
    except OSError:
        return False
    try:
        fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    except OSError:
        return False
    finally:
        os.close(fd)
    return False


def _prune(directory: Path, now: float, keep: frozenset[Path] = frozenset()) -> None:
    """Delete old state, log and lock files, never the current key's and never a held lock
    (``flock`` does not touch mtime, so a live build's lock can look ancient)."""
    for f in directory.iterdir():
        with contextlib.suppress(OSError):
            # training's files are never an index build's: unlinking an unheld lock while
            # another process opens it would leave two holders
            if f.name.startswith("train") or f.name == "runs":
                continue
            if f in keep or now - f.stat().st_mtime <= STATE_MAX_AGE:
                continue
            if f.suffix == ".lock" and _lock_held(f):
                continue
            f.unlink()


# --- spawning ----------------------------------------------------------------------------------
def child_argv(req: Request, paths: Paths) -> list[str]:
    assert req.config_path is not None
    argv = [sys.executable, "-I", "-m", "doodlebug", "index", "--repo", str(req.repo_root)]
    argv += ["--config", str(Path(req.config_path).resolve())]
    if req.tree != "worktree":
        argv += ["--rev", req.tree]
    if req.scope == "all":
        argv.append("--all")
    return argv + ["--background", str(paths.state)]


def child_env() -> dict[str, str]:
    env = dict(os.environ)
    threads = str(max(1, (os.cpu_count() or 2) // 2))
    env.update(
        OMP_NUM_THREADS=threads,
        MKL_NUM_THREADS=threads,
        HF_HUB_OFFLINE="1",
        **{ENV_SWITCH: "0", TRAIN_ENV_SWITCH: "0"},
    )
    return env


def spawn_child(
    argv: list[str], env: dict[str, str], cwd: Path, log: Path, lock_fd: int, mode: str = "wb"
) -> int:
    """Start the detached child: its own session, no stdin, output to the log, the lock
    descriptor passed on (and nothing else). The child never passes it further: its own
    subprocesses (git) are started with ``close_fds``."""
    with open(log, mode) as out:
        proc = subprocess.Popen(
            argv,
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            close_fds=True,
            pass_fds=(lock_fd,),
        )
    return proc.pid


def start(
    req: Request,
    *,
    env: dict | None = None,
    clock: Callable[[], float] = time.time,
    acquire: Callable[[Path], int | None] = acquire_lock,
    spawn: Callable[[list[str], dict, Path, Path, int], int] = spawn_child,
) -> Info | None:
    """Decide and, when it is time, start one background build. Never raises for file-system
    trouble and never writes outside the cache directory: ``None`` means nothing happened."""
    switch = switch_on(req.auto_index, env)
    if req.config_path is None or not switch:
        return None
    paths = paths_for(req)
    now = clock()
    held: list[int] = []

    def probe() -> tuple[bool, State | None]:
        fd = acquire(paths.lock)
        if fd is not None:
            held.append(fd)
        return fd is None, read_state(paths.state)

    try:
        action = decide(
            switch=switch,
            is_posix=posix(),
            vectors=req.vectors,
            cache_writable=req.cache_writable,
            probe=probe,
            now=now,
        )
        if action is None:
            return None
        if action == "unsupported":
            return Info(None, note=UNSUPPORTED_NOTE)
        log = str(paths.log)
        if action == "running":
            return Info("running", log)
        last = read_state(paths.state)
        if action == "cooling_down":
            return Info("cooling_down", log, cooldown_until(last, now))
        _prune(paths.lock.parent, now, frozenset((paths.lock, paths.state, paths.log)))
        write_state(paths.state, State(started=now, with_vectors_before=req.with_vectors))
        try:
            spawn(child_argv(req, paths), child_env(), req.repo_root, paths.log, held[0])
        except (OSError, ValueError, TypeError):  # no spawn: roll the state back
            if last is None:
                with contextlib.suppress(OSError):
                    paths.state.unlink()
            else:
                write_state(paths.state, last)
            return None
        return Info("started", log)
    except (OSError, ValueError, TypeError):
        return None
    finally:
        for fd in held:  # the parent never keeps the lock: the child has its own descriptor
            with contextlib.suppress(OSError):
                os.close(fd)


def probe_status(req: Request, now: float | None = None) -> dict:
    """``dbug status``'s view: running, cooling_down or idle, and the log. Read-only."""
    try:
        paths = paths_for(req)
        if posix() and _lock_held(paths.lock):
            state = "running"
        elif cooldown_until(read_state(paths.state), now or time.time()) is not None:
            state = "cooling_down"
        else:
            state = "idle"
        return {"state": state, "log": str(paths.log) if paths.log.exists() else None}
    except OSError:
        return {"state": "idle", "log": None}


# --- the child ---------------------------------------------------------------------------------
def run_child(state_path: str, work: Callable[[], dict], emit: Callable[[dict], None]) -> int:
    """Run in the detached child (``dbug index --background``): lower priority, a log header, the
    state file updated at the end whatever happens. Exit 1 when the cache could not be written."""
    with contextlib.suppress(OSError, AttributeError):
        os.nice(10)
    path = Path(state_path)
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    sys.stderr.write(f"doodlebug background build, pid {os.getpid()}, started {stamp}\n")
    sys.stderr.flush()
    prev = read_state(path) or State(started=time.time())
    _update(path, prev, pid=os.getpid())
    code, after = 1, None
    try:
        result = work()
        emit(result)
        after = result.get("with_vectors")
        code = 0 if result["cache"]["saved"] else 1
        if code:
            sys.stderr.write("doodlebug: background build stopped: the cache cannot be written\n")
        return code
    finally:
        _update(path, read_state(path) or prev, finished=time.time(), exit=code,
                with_vectors_after=after)  # fmt: skip


def _update(path: Path, base: State, **changes) -> None:
    with contextlib.suppress(OSError):
        write_state(path, State(**{**asdict(base), **changes}))


# --- background training (Flight 5, DD6-DD8) ----------------------------------------------------
# One waiting child per project (``auto/train-<project>.lock``, its state and log beside it) and
# one training per cache root (``auto/training.lock``, its holder in ``auto/training.json``).
# ``waiter.py`` holds what the child decides; this section holds the files and the one spawn.
TRAIN_COOLDOWN_SECONDS = 600.0  # after a child that ended without recording an attempt
MARKER_MAX_AGE = 2 * 3600.0  # seconds a run marker counts, in either direction of the clock
MARKER_KEEP = 86400.0  # seconds after which a new marker deletes a left-over one
LOG_MAX = 256 * 1024  # bytes of a training log kept when the next child is started
LOCK_TRIES, LOCK_WAIT = 5, 0.05  # a status probe holds a lock for an instant


def auto_dir() -> Path:
    return cache_mod.cache_dir() / "auto"


def training_paths(project: str) -> Paths:
    d = auto_dir()
    stem = f"train-{project}"
    return Paths(d / f"{stem}.lock", d / f"{stem}.json", d / f"{stem}.log")


def training_lock_path() -> Path:
    return auto_dir() / "training.lock"


def read_json(path: Path) -> dict | None:
    """A small JSON object, or None when there is none or it cannot be read."""
    try:
        data = json.loads(path.read_bytes())
    except (OSError, ValueError, RecursionError):
        return None
    return data if isinstance(data, dict) else None


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".state-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def update_training_state(path: Path, **changes) -> None:
    with contextlib.suppress(OSError):
        write_json(path, {**(read_json(path) or {}), **changes})


def acquire_training(project: str, sleep: Callable[[float], None] = time.sleep) -> int | None:
    """The machine's training lock, with ``project`` and this pid written beside it; None while
    another training holds it. Close the descriptor to release."""
    for attempt in range(LOCK_TRIES):
        fd = acquire_lock(training_lock_path())
        if fd is not None:
            try:
                write_json(auto_dir() / "training.json", {"project": project, "pid": os.getpid()})
            except OSError:
                pass
            return fd
        if attempt + 1 < LOCK_TRIES:
            sleep(LOCK_WAIT)
    return None


def training_holder() -> dict | None:
    """Who is training, or None when nothing is. The record is believed only while the lock is
    held. Read-only."""
    if not posix() or not _lock_held(training_lock_path()):
        return None
    return read_json(auto_dir() / "training.json") or {}


def training_switch(auto: bool, env: dict | None = None) -> bool:
    """The effective switch: never under ``CI``, else ``DOODLEBUG_AUTO_TRAIN``, else the
    config's ``[train] auto``."""
    env = dict(os.environ) if env is None else env
    value = env_switch(env, TRAIN_ENV_SWITCH)
    if env.get("CI"):
        return False
    return auto if value is None else value


def linux() -> bool:
    return sys.platform.startswith("linux")


def training_cooldown(state: dict | None, now: float) -> float | None:
    """When the ten minutes after a child that recorded no attempt end, else None. A child that
    recorded one is followed by another at once, which finds itself not due."""
    if not state or state.get("attempted"):
        return None
    ref = state.get("finished") or state.get("started")
    if not isinstance(ref, int | float) or ref > now:
        return None
    until = ref + TRAIN_COOLDOWN_SECONDS
    return until if until > now else None


def training_argv(root: Path, config_path: Path, state: Path) -> list[str]:
    return [
        sys.executable, "-I", "-m", "doodlebug", "train", "--repo", str(root),
        "--config", str(config_path), "--all", "--background", str(state),
    ]  # fmt: skip


def training_env() -> dict[str, str]:
    return {
        **child_env(),
        "OMP_WAIT_POLICY": "PASSIVE",
        "DOODLEBUG_CACHE": str(cache_mod.cache_dir().resolve()),
    }


def spawn_training(argv: list[str], env: dict[str, str], cwd: Path, log: Path, lock_fd: int) -> int:
    """``spawn_child`` for a training, whose log is appended to (kept short)."""
    with contextlib.suppress(OSError):
        if log.stat().st_size > LOG_MAX:
            log.write_bytes(log.read_bytes()[-LOG_MAX // 2 :])
    return spawn_child(argv, env, cwd, log, lock_fd, mode="ab")


def start_training(
    root: Path,
    config: config_mod.Config,
    project: Callable[[], str],
    *,
    env: dict | None = None,
    clock: Callable[[], float] = time.time,
) -> str | None:
    """Start the project's waiting child when the switch is on and none is there or cooling down:
    "started", "running", "cooling_down", or None (off, or nothing could be done). ``project`` is
    asked only with the switch on. Never raises, and never writes outside the cache directory."""
    fd = None
    try:
        env = dict(os.environ) if env is None else env
        if not training_switch(config.train_auto, env) or not linux() or config.path is None:
            return None
        paths = training_paths(project())
        fd = acquire_lock(paths.lock)
        if fd is None:
            return "running"
        now = clock()
        state = read_json(paths.state)
        if state and not state.get("attempted") and not state.get("finished"):
            state = {**state, "finished": now}  # it was killed: the ten minutes start here
            write_json(paths.state, state)
        if training_cooldown(state, now) is not None:
            return "cooling_down"
        by = "env" if env_switch(env, TRAIN_ENV_SWITCH) else "config"
        write_json(
            paths.state,
            {"started": now, "finished": None, "attempted": False, "phase": "waiting", "by": by},
        )
        argv = training_argv(Path(root).resolve(), config.path.resolve(), paths.state)
        try:
            spawn_training(argv, training_env(), Path(root), paths.log, fd)
        except (OSError, ValueError, TypeError):
            update_training_state(paths.state, finished=now)
            return None
        return "started"
    except Exception:  # noqa: BLE001 - a starter never changes the command's result
        return None
    finally:
        if fd is not None:
            with contextlib.suppress(OSError):
                os.close(fd)


def start_training_after_search(answer: dict, project: Callable[[Path], str]) -> str | None:
    """``start_training`` for a query's answer, which names the repository and the config. The
    config is read only when the environment leaves the switch to it."""
    try:
        if os.environ.get("CI") or env_switch(name=TRAIN_ENV_SWITCH) is False:
            return None
        path = answer["config"]["path"]
        if path is None:
            return None
        root = Path(answer["repo"]["root"])
        config = config_mod.load(Path(path).resolve())
    except Exception:  # noqa: BLE001 - a starter never changes the command's result
        return None
    return start_training(root, config, lambda: project(root))


def training_status(
    auto: bool, project: Callable[[], str], *, env: dict | None = None, now: float | None = None
) -> dict:
    """Status's ``training.background``: ``state`` (off, idle, waiting, training, paused or
    cooling_down), the log, when a cooldown ends and the pid. Read-only: it creates no file, and
    asks for the project only when some training file exists."""
    out: dict = {"state": "idle", "log": None, "until": None, "pid": None}
    try:
        on = training_switch(auto, env) and linux()
    except UsageError:
        on = False
    try:
        if posix() and auto_dir().is_dir() and any(auto_dir().glob("train*")):
            paths = training_paths(project())
            out["log"] = str(paths.log) if paths.log.exists() else None
            state = read_json(paths.state) or {}
            phase = state.get("phase")
            holder = training_holder()
            waiting = _lock_held(paths.lock)
            now = time.time() if now is None else now
            if holder is not None and paths == training_paths(str(holder.get("project"))):
                mine = waiting and state.get("pid") == holder.get("pid")
                out["state"] = phase if mine and phase == "paused" else "training"
                out["pid"] = holder.get("pid")
                return out
            if waiting and not state.get("finished"):
                out["state"] = "waiting"
                out["pid"] = state.get("pid")
                return out
            if on and (until := training_cooldown(state, now)) is not None:
                out.update(state="cooling_down", until=until)
                return out
    except Exception:  # noqa: BLE001 - status never fails over a training's files
        pass
    if not on:
        out["state"] = "off"
    return out


# --- run markers (DD8) -------------------------------------------------------------------------
def marker_path(key: str) -> Path:
    name = hashlib.sha1(key.encode("utf-8", "surrogateescape")).hexdigest()[:20]
    return auto_dir() / "runs" / name


def write_marker(key: str) -> Path | None:
    """Mark a test run as going on, for every project's training; None when it cannot be written.
    Written whatever the switch says."""
    try:
        path = marker_path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"{os.getpid()}\n")
    except (OSError, ValueError):
        return None
    _prune_markers(path.parent, time.time())
    return path


def _prune_markers(directory: Path, now: float) -> None:
    """Delete the markers of runs that never ran ``record --state``, a day later."""
    with contextlib.suppress(OSError):
        for f in directory.iterdir():
            with contextlib.suppress(OSError):  # another run may delete it first
                st = f.lstat()
                if stat.S_ISREG(st.st_mode) and now - st.st_mtime > MARKER_KEEP:
                    f.unlink()


def remove_marker(path: Path | None) -> None:
    if path is not None:
        with contextlib.suppress(OSError):
            path.unlink()


def run_marked(now: float | None = None) -> bool:
    """Is a run marked? A marker older than two hours does not count, nor one that far in the
    future (the clock can step back a little, and then a fresh marker is a few seconds ahead)."""
    now = time.time() if now is None else now
    try:
        for f in (auto_dir() / "runs").iterdir():
            with contextlib.suppress(OSError):
                if abs(now - f.stat().st_mtime) < MARKER_MAX_AGE:
                    return True
    except OSError:
        pass
    return False
