"""What a background training child decides (Flight 5, DD7, DD8): whether a training is due, when
the machine is idle enough to start one, when it is too busy to go on, and the order of the wait.

Everything outside is passed in (``Inputs`` and the callables of ``wait_and_train``), so the tests
drive it with a fake clock and no sleep. It starts no process; ``background.py`` does, and holds
the files.
"""

from __future__ import annotations

import contextlib
import os
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from doodlebug.errors import FitDropped, TrainingStopped

MIN_NEW_FAILURES = 5  # failures the last attempt did not see
MIN_INTERVAL = 24 * 3600.0  # seconds after an attempt before the next
IDLE_SHARE = 0.20  # foreground CPU share under which the machine is idle
BUSY_SHARE = 0.40  # ... and at or above which a working child stops
START_SECONDS, START_SAMPLES = 60.0, 10  # idle samples in a row before a training starts
BUSY_SECONDS = 30.0  # a sample while working
RESUME_SECONDS = 120.0  # calm time before work resumes
MARKER_SECONDS = 5.0  # how often a working child looks for run markers
MIN_MEMORY = 8 * 1024**3  # MemAvailable to start
MAX_SECONDS = 12 * 3600.0  # of waiting, and of a run


def due(failures: set[str], attempt: dict | None, now: float) -> bool:
    """At least 5 failures the last attempt did not see, and 24 hours since it finished (since it
    started, for a killed one). A stamp in the future counts as expired."""
    attempt = attempt if isinstance(attempt, dict) else {}  # a hand-edited file
    ref = None
    for key in ("finished", "started"):
        with contextlib.suppress(TypeError, ValueError):
            ref = datetime.fromisoformat(attempt.get(key)).timestamp()
            break
    if ref is not None and ref <= now < ref + MIN_INTERVAL:
        return False
    seen = attempt.get("seen")
    seen = {s for s in seen if isinstance(s, str)} if isinstance(seen, list) else set()
    return len(failures - seen) >= MIN_NEW_FAILURES


# --- the CPU signal ----------------------------------------------------------------------------
@dataclass(frozen=True)
class Reading:
    """``/proc/stat``'s cpu line (ticks) and this process's own system time (seconds, children
    included)."""

    ticks: tuple[int, ...]  # user nice system idle iowait irq softirq steal
    own_system: float


def parse_stat(text: str) -> tuple[int, ...]:
    for line in text.splitlines():
        fields = line.split()
        if fields and fields[0] == "cpu":
            ticks = [int(x) for x in fields[1:9]]
            return tuple(ticks + [0] * (8 - len(ticks)))  # guest time is already in user and nice
    raise ValueError("no cpu line")


def foreground_share(before: Reading, after: Reading, hz: int) -> float | None:
    """The share of the CPUs that other, not low-priority work used between two readings: user,
    system, irq and softirq over the total, leaving out ``nice``, less this process's own system
    time (which Linux does not count as nice). None when no tick passed."""
    delta = [b - a for a, b in zip(before.ticks, after.ticks, strict=True)]
    total = sum(delta)
    if total <= 0:
        return None
    user, _nice, system, _idle, _iowait, irq, softirq, _steal = delta
    own = (after.own_system - before.own_system) * hz
    return min(1.0, max(0.0, (user + system + irq + softirq - own) / total))


class IdleCount:
    """The start rule: idle samples in a row, with no run marked."""

    def __init__(self) -> None:
        self.count = 0

    def update(self, share: float | None, marked: bool) -> bool:
        if marked or (share is not None and share >= IDLE_SHARE):
            self.count = 0
        elif share is not None:
            self.count += 1
        return self.count >= START_SAMPLES


class BusyState:
    """Busy while working: a marker, or a sample at 40% or more; over after 2 minutes of samples
    under 20% with no marker."""

    def __init__(self) -> None:
        self.busy = False
        self.calm = 0.0

    def update(self, share: float | None, seconds: float, marked: bool) -> None:
        """``share`` of the last ``seconds``, or None when this is no new sample."""
        if marked or (share is not None and share >= BUSY_SHARE):
            self.busy, self.calm = True, 0.0
        elif self.busy and share is not None:
            self.calm = self.calm + seconds if share < IDLE_SHARE else 0.0
            if self.calm >= RESUME_SECONDS:
                self.busy = False


# --- the outside ---------------------------------------------------------------------------------
@dataclass
class Inputs:
    clock: Callable[[], float]  # monotonic
    now: Callable[[], float]  # wall
    sleep: Callable[[float], None]
    reading: Callable[[], Reading]
    memory: Callable[[], int]  # MemAvailable, bytes
    marked: Callable[[], bool]
    lower_priority: Callable[[], None]
    hz: int = 100
    sampler_thread: bool = True


def _reading() -> Reading:
    import resource

    with open("/proc/stat") as f:
        ticks = parse_stat(f.read())
    own = sum(
        resource.getrusage(who).ru_stime for who in (resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN)
    )
    return Reading(ticks, own)


def _memory() -> int:
    with open("/proc/meminfo") as f:
        for line in f:
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) * 1024
    return 0


def lower_priority() -> None:
    """nice 19 and ``SCHED_IDLE``, before any thread starts (they inherit both)."""
    with contextlib.suppress(OSError, AttributeError):
        os.nice(19)
    with contextlib.suppress(OSError, AttributeError):
        os.sched_setscheduler(0, os.SCHED_IDLE, os.sched_param(0))


def system_inputs(marked: Callable[[], bool]) -> Inputs:
    return Inputs(
        clock=time.monotonic,
        now=time.time,
        sleep=time.sleep,
        reading=_reading,
        memory=_memory,
        marked=marked,
        lower_priority=lower_priority,
        hz=os.sysconf("SC_CLK_TCK"),
    )


def log(message: str) -> None:
    """A line of the child's log (its stderr)."""
    print(f"doodlebug training {time.strftime('%Y-%m-%d %H:%M:%S')}: {message}", file=sys.stderr)
    sys.stderr.flush()


def _percent(share: float | None) -> str:
    return "not measured" if share is None else f"{share:.0%}"


# --- while working -------------------------------------------------------------------------------
class Control:
    """The brakes of a running training: ``check`` before each fit step, ``wait`` after a dropped
    fit, ``pace`` before each encoded text. A sampling thread keeps the busy state current while
    a long piece of work runs; every call looks too."""

    def __init__(self, inputs: Inputs, phase: Callable[[str], None]) -> None:
        self.inputs, self.phase = inputs, phase
        self.deadline = inputs.clock() + MAX_SECONDS
        self.state = BusyState()
        self.share: float | None = None  # the last sample
        self._lock = threading.Lock()
        self._last = inputs.reading()
        self._sampled = self._looked = inputs.clock()
        self._marked = inputs.marked()
        self._done = threading.Event()

    def __enter__(self) -> Control:
        if self.inputs.sampler_thread:
            threading.Thread(target=self._sample, daemon=True).start()
        return self

    def __exit__(self, *exc) -> None:
        self._done.set()

    def _sample(self) -> None:
        while not self._done.wait(MARKER_SECONDS):
            with contextlib.suppress(Exception):
                self.tick()

    def tick(self) -> None:
        with self._lock:
            now = self.inputs.clock()
            share, seconds = None, 0.0
            if now - self._looked >= MARKER_SECONDS:
                self._marked, self._looked = self.inputs.marked(), now
            if now - self._sampled >= BUSY_SECONDS:
                reading = self.inputs.reading()
                share = foreground_share(self._last, reading, self.inputs.hz)
                if share is not None:
                    seconds = now - self._sampled
                    self._last, self._sampled = reading, now
                    self.share = share
            self.state.update(share, seconds, self._marked)

    def _why(self) -> str:
        marked = ", a test run is marked" * self._marked
        return f"foreground {_percent(self.share)}{marked}"

    def _expired(self) -> None:
        if self.inputs.clock() >= self.deadline:
            raise TrainingStopped

    def check(self) -> None:
        self._expired()
        self.tick()
        if self.state.busy:
            log(f"busy: the fit is dropped ({self._why()})")
            raise FitDropped

    def wait(self) -> None:
        self._expired()
        self.tick()
        if not self.state.busy:
            return
        self.phase("paused")
        log(f"paused ({self._why()})")
        while self.state.busy:
            self.inputs.sleep(MARKER_SECONDS)
            self._expired()
            self.tick()
        self.phase("training")
        log("resumed")

    def pace(self) -> None:
        self.wait()


# --- the wait ------------------------------------------------------------------------------------
def wait_and_train(
    inputs: Inputs,
    *,
    phase: Callable[[str], None],
    gone: Callable[[], str | None],
    is_due: Callable[[], bool],
    acquire: Callable[[], int | None],
    train: Callable[[Control], None],
) -> str:
    """Wait until a training is due and the machine idle, take the training lock and call
    ``train``. ``gone()`` says why to give up (the repository or config gone, the switch off).
    Returns what ended it: "trained", "not due", "gave up" or ``gone()``'s reason."""
    if why := gone():
        return why
    if not is_due():
        return "not due"
    phase("waiting")
    log("waiting for an idle machine")
    deadline = inputs.clock() + MAX_SECONDS
    idle = IdleCount()
    last = inputs.reading()
    while True:
        inputs.sleep(START_SECONDS)
        if why := gone():
            return why
        if inputs.clock() >= deadline:
            return "gave up"
        reading = inputs.reading()
        share = foreground_share(last, reading, inputs.hz)
        if share is not None:
            last = reading
        marked, memory = inputs.marked(), inputs.memory()
        ready = idle.update(share, marked)
        log(
            f"foreground {_percent(share)}, {idle.count} of {START_SAMPLES} idle samples, "
            f"{memory / 1024**3:.1f} GB available{', a test run is marked' * marked}"
        )
        if not ready or memory < MIN_MEMORY:
            continue
        fd = acquire()
        if fd is None:
            continue  # another training runs: keep waiting
        try:
            if inputs.memory() < MIN_MEMORY or inputs.marked():
                continue
            if not is_due():
                return "not due"
            phase("training")
            log("training")
            with Control(inputs, phase) as control:
                train(control)
            return "trained"
        finally:
            os.close(fd)
