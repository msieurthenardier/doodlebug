# Squawk 0013: One copy of the "which tests are in scope" rule

**Status**: open
**Type**: servicing
**Severity**: routine
**Reported**: 2026-12-21
**Completed**: —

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
*(written at completion)*

## Verification
- The new direct test, plus the existing scope and measure tests.
- `uv run pytest -m "not slow"`, ruff check and format.

## Sign-Off
*(written at completion)*
