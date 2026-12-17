"""Automatic background indexing (opt-in): after a query that finds the tests without vectors,
``dbug query`` may start one detached ``dbug index`` and answer without waiting for it.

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
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

from doodlebug import cache as cache_mod
from doodlebug.errors import UsageError

ENV_SWITCH = "DOODLEBUG_AUTO_INDEX"
COOLDOWN_SECONDS = 600.0  # after a failed, killed or no-progress build, no new one for this long
CHILD_BUSY_TIMEOUT = 30.0  # seconds a child's cache write waits for a lock (queries wait 0.2)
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


def env_switch(env: dict | None = None) -> bool | None:
    """``DOODLEBUG_AUTO_INDEX``: True for 1, False for 0, None when unset; anything else is an
    error (so a typo never silently leaves a CPU-heavy feature on or off)."""
    raw = (os.environ if env is None else env).get(ENV_SWITCH)
    if raw is None or raw == "":
        return None
    if raw not in ("0", "1"):
        raise UsageError(f"bad {ENV_SWITCH} {raw!r}: use 1 or 0")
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
        OMP_NUM_THREADS=threads, MKL_NUM_THREADS=threads, HF_HUB_OFFLINE="1", **{ENV_SWITCH: "0"}
    )
    return env


def spawn_child(argv: list[str], env: dict[str, str], cwd: Path, log: Path, lock_fd: int) -> int:
    """Start the detached child: its own session, no stdin, output to the log, the lock
    descriptor passed on (and nothing else). The child never passes it further: its own
    subprocesses (git) are started with ``close_fds``."""
    with open(log, "wb") as out:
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
