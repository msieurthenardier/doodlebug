# Squawk 0009: One table of the stored-change size limits

**Status**: completed
**Type**: servicing
**Severity**: routine
**Reported**: 2026-12-19
**Completed**: 2026-12-21

## Report
The limits that shape a stored change are spread across three modules. Their reasons are only in
flight prose: Flight 02's DD2, DD3, DD9, DD10 and DD14. Several depend on each other. In
particular, `WIDEN_TO` is tied to the roughly 30 KB a training query reads, and the per-key
budget assumes diffs of 18-64 KB. From the Flight 02 debrief ([debrief](../missions/02-learn-from-test-runs/flights/02-usable-stored-changes/flight-debrief.md), Recommendation
2).

Add one table to `docs/interface.md`. Each row gives a constant, its value, what it bounds, and
what it depends on. Add a short comment block beside the constants in code that points to the
table. Values do not change.

## Evidence
- `src/doodlebug/change.py`: `CAP`, `PER_FILE`, `TEST_RESERVE`, `WIDEN_TO`, `WIDEN_LEVELS`,
  `MAX_MANIFEST`.
- `src/doodlebug/runstate.py`: `MAX_DIFF`, `MAX_SCAN`, `SCAN_BUDGET`, `CHUNK_SCAN`,
  `MAX_DIFF_FILES`.
- `src/doodlebug/results.py`: `MAX_ENTRIES`, `MAX_EXCEPT`, `MAX_TRACE`, `KEY_CHANGE_BUDGET`
  (about line 2224, far from the others).

## Corrective Action
- `docs/interface.md`: a "The size limits" table (constant with module, value, what it bounds,
  what it depends on) in "The tested state and the stored change", after "The key budget". It
  covers the 15 constants of the three modules (`MAX_MANIFEST_ENTRIES` is named in a cell). Values
  were read from the code; dependencies cite the code or Flight 02's DD2, DD3, DD9, DD10, DD14.
- `src/doodlebug/change.py`, `runstate.py`, `results.py` (three places there: with `MAX_ENTRIES`,
  with `MAX_TRACE`, with `KEY_CHANGE_BUDGET`): a one-line comment pointing to the table. No value
  or name changed.

## Verification
- Every constant in the table matches the code.
- `uv run ruff check . && uv run ruff format --check .`.
- No value changes, so the test suite is unchanged.

### Run
- `uv run pytest -m "not slow" -q -x`: all passed, 72 s.
- `uv run ruff check . && uv run ruff format --check .`: clean (154 files formatted).
- Table rows are wider than 100 columns in places (a Markdown table row cannot wrap).

## Sign-Off
Independent Reviewer (Sonnet), batch review of the 2026-12-21 turnaround: `[HANDOFF:confirmed]`. every table value matches the code; no line-number citations in the doc. Branch `squawk/turnaround-2026-12-21`.
