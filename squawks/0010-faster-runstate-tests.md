# Squawk 0010: Cut the git-building cost of the runstate tests

**Status**: completed
**Type**: servicing
**Severity**: routine
**Reported**: 2026-12-19
**Completed**: 2026-12-21

## Report
The suite takes 69.5 s for 872 tests. It was 61.0 s at Flight 01 and 32.7 s at Mission 01
Flight 3. The growth is many mid-sized cases that each build their own git repo, not one slow
test. From the Flight 02 debrief ([debrief](../missions/02-learn-from-test-runs/flights/02-usable-stored-changes/flight-debrief.md), Recommendation 5).

Two changes:
- share prebuilt repos across the git-building cases in `tests/test_runstate.py`, using
  module-scoped fixtures copied per test where a test mutates the repo;
- trim the end-to-end truncation cases whose rule `tests/test_change.py` already pins purely.

No assertion is lost, and the `.git` before-and-after safety check stays.

## Evidence
Flight 02 Developer debrief, per-file setup and call time against Flight 01:
- `test_runstate.py`: 17.8 s (was 13.6 s);
- `test_summary.py`: 5.7 s (was 2.1 s);
- `test_query.py`: 8.6 s (was 7.4 s).

Nothing new takes over 1.2 s. Run `uv run pytest --durations=15 -q` to see it.

## Corrective Action
No change made. `tests/test_runstate.py` already shares one repo: the module-scoped `_template`
fixture builds the default repo once and `proj` copies it per test. The remaining direct
`make_repo` calls cost about 17 ms each (copying costs about 3 ms), 12 calls in all, so sharing
them would save about 0.2 s. The `_wide_repo` cases are the same order. Trimming truncation cases
was not attempted: the saving would be a few tenths of a second and needs exact coverage matches.
The saving is far under the 3 s threshold, so it is closed with no change (Flight Director, after the review) (the file is dominated by many small cases, 166 tests, each
0.2 s or less).

## Verification
Measured only, no change: `DOODLEBUG_RECORD=0 uv run pytest tests/test_runstate.py -q` gives
166 passed in 14.1 s (Flight 3 debrief: 15.9 s, 93 timed). Slowest case 0.67 s.

Original criteria:
- `uv run pytest` passes in full.
- `uv run pytest -m "not slow"` is timed twice, before and after, and reported.
- The test count changes only where cases were merged, each listed.

## Sign-Off
Independent Reviewer (Sonnet), batch review of the 2026-12-21 turnaround: `[HANDOFF:confirmed]`. claim verified: `tests/test_runstate.py` already has a module-scoped `_template` repo that `proj` copies per test (since Flight 01). The remaining saving is about 0.2 s, so it was closed with no change. Branch `squawk/turnaround-2026-12-21`.
