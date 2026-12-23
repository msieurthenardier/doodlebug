# Squawk 0021: Share a trained run between the heavy Flight 5 tests

**Status**: open
**Type**: servicing
**Severity**: routine
**Reported**: 2026-12-23
**Completed**: —

## Report
The quick tier went from 88 s to 113 s in Flight 5, which used up squawk 0015's saving. Several tests in
`tests/test_active.py` and `tests/test_waiter.py` each run a whole train, index and switch on the tiny
model. Share a run where they only read its result, or mark the heaviest `slow`. Drop no assertion.

From the [Flight 05 debrief](../missions/02-learn-from-test-runs/flights/05-switch-and-background/flight-debrief.md).

## Evidence
- `test_active.py` 14.7 s (20 tests) and `test_waiter.py` 11.8 s (30 tests); the slowest take about 3 s.
- `tests/test_train.py:shared_run` is the pattern squawk 0015 set.
