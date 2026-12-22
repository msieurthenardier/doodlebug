# Squawk 0018: Name each cost-table row's record set

**Status**: open
**Type**: servicing
**Severity**: routine
**Reported**: 2026-12-22

## Report
The "Training cost" table in `docs/interface.md` gives measured rows for the-one (CPU and GPU)
and doodlebug. It does not name each row's `--until` or `cases_digest`, and doodlebug's own
records grow with every pytest session.
- Add both to each row, or a footnote: the-one `--all` with no `--until`, digest `521862cc…`;
  doodlebug `--until 2026-12-22T07:52:33Z`, digest `41b6585d…`.
- State that CPU fits were deterministic on one host with torch 2.11, which is an observation,
  not a guarantee.

From the [Flight 04 debrief](../missions/02-learn-from-test-runs/flights/04-train-and-compare/flight-debrief.md)
(Documentation).

## Evidence
- `docs/interface.md`: the "Training cost" paragraph and table (about line 1189).
- The flight log's Leg 4 entry and the "Leg 4 follow-up: GPU cost" entry carry the runs' JSON
  paths. `cases_digest` is in each report.
