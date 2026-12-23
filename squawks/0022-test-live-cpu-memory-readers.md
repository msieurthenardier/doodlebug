# Squawk 0022: Test the waiter's live CPU and memory readers

**Status**: open
**Type**: servicing
**Severity**: routine
**Reported**: 2026-12-23
**Completed**: —

## Report
Every test of the background child injects its CPU and memory readings, so the code that reads them from
the system has no automated test. Only Flight 5's one real run covered it. Add a small Linux-only test
that the readers return plausible values and that the sampling thread stops.

From the [Flight 05 debrief](../missions/02-learn-from-test-runs/flights/05-switch-and-background/flight-debrief.md).

## Evidence
- `src/doodlebug/waiter.py`: `_reading`, `_memory`, `system_inputs`, and the thread started when
  `sampler_thread` is true.
- `tests/test_waiter.py` passes `sampler_thread=False` and replaces `system_inputs`.
