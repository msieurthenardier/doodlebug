# Squawk 0022: Test the waiter's live CPU and memory readers

**Status**: completed
**Type**: servicing
**Severity**: routine
**Reported**: 2026-12-23
**Completed**: 2026-12-23

## Report
Every test of the background child injects its CPU and memory readings, so the code that reads them from
the system has no automated test. Only Flight 5's one real run covered it. Add a small Linux-only test
that the readers return plausible values and that the sampling thread stops.

From the [Flight 05 debrief](../missions/02-learn-from-test-runs/flights/05-switch-and-background/flight-debrief.md).

## Evidence
- `src/doodlebug/waiter.py`: `_reading`, `_memory`, `system_inputs`, and the thread started when
  `sampler_thread` is true.
- `tests/test_waiter.py` passes `sampler_thread=False` and replaces `system_inputs`.

## Corrective Action
Added two Linux-only tests to `tests/test_waiter.py` (and `import threading`). Neither starts a
child or lowers the test process's priority; no source file changed.

- `test_the_live_readers_give_plausible_values`: `system_inputs` gives a positive clock rate;
  available memory is above 1/512 of physical memory (a value left in kB is at most 1/1024) and
  at most physical memory; `_reading` returns eight non-negative tick
  counts that advance, this process's system time (not user time), and a share from 0 to 1.
- `test_the_sampling_thread_reads_the_system_and_stops`: with the two intervals shortened,
  `Control`'s thread takes a real sample on its own and ends after exit.

Every wait has a 10 s limit. Files touched: `tests/test_waiter.py`.

## Verification
- `uv run pytest tests/test_waiter.py -k 'live_readers or sampling_thread'`: 2 passed; the calls
  take under 0.1 s.
- Broken on purpose in `waiter.py`, one at a time, each made a test fail: memory returned as 0;
  memory scaled by `1024**2` instead of `1024` (above physical memory); user time in place of system
  time; constant tick counts; the stop event never set; the thread never sampling. `waiter.py` was restored and is unchanged.
- Review found that the first floor (1 MB) let a missing `* 1024` pass. With the floor at
  `total // 512`, `* 1024` was removed from `waiter._memory`:
  `test_the_live_readers_give_plausible_values` failed on `16768663552 // 512 < 12302072`
  (`tests/test_waiter.py`: 1 failed, 31 passed). Restored (`git diff main --
  src/doodlebug/waiter.py` is empty): 32 passed.
- 25 repeated runs at load average 22 to 23: 0 failures.

## Sign-Off
**Reviewer**: Reviewer agent (Sonnet), independent of the Developer
**Verdict**: confirmed
**Branch**: `squawk/turnaround-2026-12-23`
