# Squawk 0021: Share a trained run between the heavy Flight 5 tests

**Status**: completed
**Type**: servicing
**Severity**: routine
**Reported**: 2026-12-23
**Completed**: 2026-12-23

## Report
The quick tier went from 88 s to 113 s in Flight 5, which used up squawk 0015's saving. Several tests in
`tests/test_active.py` and `tests/test_waiter.py` each run a whole train, index and switch on the tiny
model. Share a run where they only read its result, or mark the heaviest `slow`. Drop no assertion.

From the [Flight 05 debrief](../missions/02-learn-from-test-runs/flights/05-switch-and-background/flight-debrief.md).

## Evidence
- `test_active.py` 14.7 s (20 tests) and `test_waiter.py` 11.8 s (30 tests); the slowest take about 3 s.
- `tests/test_train.py:shared_run` is the pattern squawk 0015 set.

## Corrective Action
Marked two tests `slow`; none was shared. The four tests that run a whole train are four different
runs: a foreground train at the default scope, one with `--until`, the background child (which
always trains scope `all`) and a child stopped during indexing. Sharing the two successful ones was
tried and backed out: the foreground test asserts that the recorded scope is `expensive`, which the
child's run cannot show. The two edge-path runs are now `slow`; one successful foreground run and
one successful child run stay in the quick tier. No assertion was removed.

Files touched (the two marker lines only; the other additions in `test_active.py` are squawk
0020's):
- `tests/test_active.py`: `@pytest.mark.slow` on
  `test_train_until_leaves_the_pointer_and_indexes_nothing_for_it`.
- `tests/test_waiter.py`: `@pytest.mark.slow` on
  `test_the_child_stops_at_its_time_limit_during_indexing`.

## Verification
All with `DOODLEBUG_RECORD=0`.
- `uv run pytest tests/test_active.py tests/test_waiter.py`: before, 50 passed in 25.95 s; after,
  quick part 48 passed in 20.16 s, and `-m slow` 2 passed in 8.79 s. The full suite runs the same
  tests as before.
- `uv run pytest -m "not slow"`, before and after alternated on the same tree apart from these two
  test files: 123.06 s (1102 passed) then 113.12 s (1100 passed), load 4 to 6. A second pair ran
  under heavy outside load (217.69 s and 268.22 s, load 19 to 23) and says nothing. Earlier single
  runs: 115.04 s before, 122.87 s after.
- So the saving is about 6 s, the time of the two tests, roughly 5% of the quick tier; whole-run
  noise here is as large as that. It does not recover the 25 s the tier gained in Flight 5: much of
  the rest is in other files (`test_mcp_server.py` and `test_background.py` have some of the
  slowest tests).

## Sign-Off
**Reviewer**: Reviewer agent (Sonnet), independent of the Developer
**Verdict**: confirmed
**Branch**: `squawk/turnaround-2026-12-23`
