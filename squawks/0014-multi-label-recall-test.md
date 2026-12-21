# Squawk 0014: A test where recall@k and hit@k differ

**Status**: completed
**Type**: servicing
**Severity**: routine
**Reported**: 2026-12-21
**Completed**: 2026-12-21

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
- `tests/test_measure.py`: new `test_recall_and_hit_differ_on_a_case_with_two_returned_labels`.
  It takes k from `measure.budgets(25)` for `@10` (no hard-coded k), builds a case with labels at
  ranks k and k+1, and asserts recall 0.5 and hit 1.0 in `case_scores` and in `group_summary`;
  it also shows the two equal (0.5) when each case has one label.
- `docs/interface.md` (`dbug measure`, The metric): one sentence saying recall and hit coincide
  when every case has one label. No metric code changed.

## Verification
- `uv run pytest -m "not slow" -q -x`: all passed, 956 executions recorded, 67 s wall.
- `uv run ruff check .`: all checks passed; `ruff format --check .`: 154 files already formatted.
- `uv run pytest tests/test_measure.py`, then ruff check and format.

## Sign-Off
Independent Reviewer (Sonnet), batch review of the 2026-12-21 turnaround: `[HANDOFF:confirmed]`. the group-level divergence is new coverage; the `case_scores` assertion partly repeats the worked example (non-blocking). Branch `squawk/turnaround-2026-12-21`.
