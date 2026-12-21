# Squawk 0014: A test where recall@k and hit@k differ

**Status**: open
**Type**: servicing
**Severity**: routine
**Reported**: 2026-12-21
**Completed**: —

## Report
Every scored case on real data has exactly one label, so recall@k equals hit@k everywhere. The
owner asked about it in the Flight 03 HAT. No test shows the two diverging on a case with
several labels.
- Add a hand-built case with two rankable labels, one inside the top k and one outside.
- Assert that recall@k is 0.5 and hit@k is 1, in `case_scores` and through `group_summary`.

Optionally, add one sentence to `docs/interface.md`'s `dbug measure` section: the two coincide
when each case has one label. From the Flight 03 debrief ([debrief](../missions/02-learn-from-test-runs/flights/03-measure/flight-debrief.md)).

## Evidence
- `src/doodlebug/measure.py`: `case_scores` and `group_summary`.
- `tests/test_measure.py`: the worked example (ranks [1, 7, None]) covers a case with one
  rankable label inside the top k and one not returned. Add a case whose two labels are both
  returned, at ranks either side of k, to pin the divergence at the group level.

## Corrective Action
*(written at completion)*

## Verification
- `uv run pytest tests/test_measure.py`, then ruff check and format.

## Sign-Off
*(written at completion)*
