# Squawk 0010: Cut the git-building cost of the runstate tests

**Status**: open
**Type**: servicing
**Severity**: routine
**Reported**: 2026-12-19
**Completed**: —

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
*(written at completion)*

## Verification
- `uv run pytest` passes in full.
- `uv run pytest -m "not slow"` is timed twice, before and after, and reported.
- The test count changes only where cases were merged, each listed.

## Sign-Off
*(written at completion)*
