# Squawk 0013: One copy of the "which tests are in scope" rule

**Status**: completed
**Type**: servicing
**Severity**: routine
**Reported**: 2026-12-21
**Completed**: 2026-12-21

## Report
The rule "rank every test when `scope == "all"` or no entry is expensive, else the expensive
tier" is written twice: in `pipeline/prepare._prepare` and in `measure.effective_scope`. They
must agree, or measure's unrankable reasons and its scope line go wrong. Today only a per-tree
cross-check in `measure()` and an indirect test guard that.
- Make one helper (for example `config.effective_scope(config, scope)`) that both call.
- Give it a direct parametrised test for its three outcomes: `--all`, no expensive entry, and
  expensive only.

From the Flight 03 debrief ([debrief](../missions/02-learn-from-test-runs/flights/03-measure/flight-debrief.md)).

## Evidence
- `src/doodlebug/pipeline/prepare.py`, `_prepare`: `effective = "all" if scope == "all" or not
  has_expensive else "expensive"`.
- `src/doodlebug/measure.py`, `effective_scope`: the same expression, with a docstring naming
  `prepare._prepare`'s rule.

## Corrective Action
`config.effective_scope(config, scope)` is the one copy of the rule. `pipeline/prepare._prepare` now calls it (it still computes `has_expensive` for the `no_expensive` note). `measure.py` lost its own `effective_scope` and imports the config one, so `measure.effective_scope` still resolves for `test_ids_at` and the `run.effective_scope` field; no JSON or engine contract change.

## Verification
- The new direct test, plus the existing scope and measure tests.
- `uv run pytest -m "not slow"`, ruff check and format.

Results:
- New `tests/test_config.py::test_effective_scope`: 5 parametrised cases (all, no expensive with None/"expensive", expensive with None/"expensive"), passing.
- `uv run pytest -m "not slow" -q -x`: all passed, 73 s.
- `uv run ruff check .` clean; `uv run ruff format --check .` clean.


## Sign-Off
Independent Reviewer (Sonnet), batch review of the 2026-12-21 turnaround: `[HANDOFF:confirmed]`. `config.effective_scope` is the one rule, called from `prepare._prepare` and `measure`; the direct test covers 5 cases. Branch `squawk/turnaround-2026-12-21`.
