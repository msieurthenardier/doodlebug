# Squawk 0012: Move the measure page into its own module

**Status**: open
**Type**: servicing
**Severity**: routine
**Reported**: 2026-12-21
**Completed**: —

## Report
`src/doodlebug/measure.py` is 1,834 lines with four jobs: cases and queries, the pure metric,
the run, and the HTML page. The page (about 570 lines, `render_html` and its helpers) is already
a pure function of the report and shares no state with scoring. Move it to
`src/doodlebug/measure_html.py`, with `render_html` its one public entry point, and split the
render tests to match. No behaviour change. From the Flight 03 debrief ([debrief](../missions/02-learn-from-test-runs/flights/03-measure/flight-debrief.md),
Recommendation 3).

## Evidence
- `src/doodlebug/measure.py` — "# --- the page (flight DD9): a pure function of the report" (about
  line 1264) through `render_html` (about line 1781).
- `cli.py` calls `measure.render_html`. Update it, and the layering test in
  `tests/test_measure.py`, so the new module imports no `engine`, `runstate`, `change`,
  `report` or `pipeline`.
- CLAUDE.md's `measure.py` paragraph names its imports. Add a line for the new module.

## Corrective Action
*(written at completion)*

## Verification
- `uv run pytest -m "not slow"` with the same test count, and `uv run ruff check . && uv run ruff
  format --check .`.
- `dbug measure --html` on doodlebug gives the same page text.

## Sign-Off
*(written at completion)*
