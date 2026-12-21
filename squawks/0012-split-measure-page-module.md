# Squawk 0012: Move the measure page into its own module

**Status**: completed
**Type**: servicing
**Severity**: routine
**Reported**: 2026-12-21
**Completed**: 2026-12-21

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
- New `src/doodlebug/measure_html.py`: the page code moved verbatim out of `measure.py` (`_CSS`,
  the `_e`/`_r2`/`_pct`/... helpers, `_DEFS`, `_verdict_html`, `_numbers_html`, `_paired_html`,
  `_split_html`, `_coverage_html`, `_case_row`, and `render_html`). It imports the standard
  library plus `GROUP_NAMES`, `MIN_KEYS`, `RANKERS`, `RESAMPLES`, `VERDICT_EVAL_CASES`,
  `VERDICT_EVAL_KEYS`, `VERDICT_TRAIN_LABELS`, `budget_notes` and `budgets` from `doodlebug.measure`.
- `src/doodlebug/measure.py`: page section removed (1,834 lines down to about 1,260); the unused
  `html` import dropped. No re-export.
- `src/doodlebug/cli.py`: imports `measure_html` and calls `measure_html.render_html`.
- `tests/test_measure_html.py` (new): the page helpers and render tests moved from
  `tests/test_measure.py`; the one `render_html` call left in `test_measure.py` points at the new module.
- `tests/test_measure.py`: the layering test now checks both modules (renamed
  `test_measure_and_its_page_import_no_runstate_change_report_or_pipeline`; the page module is
  also barred from `engine`).
- `CLAUDE.md`: one sentence on `measure_html.py` in the `measure.py` paragraph.
- CLAUDE.md: stale render phrase corrected, during the 0011 edit.

## Verification (results)
- `uv run pytest --collect-only -q`: 952 tests before and after.
- `DOODLEBUG_RUN_LABEL=agent:developer uv run pytest -m "not slow" -q -x`: all passed (950 executions recorded).
- `uv run ruff check . && uv run ruff format --check .`: clean.
- `render_html` on four hand-built reports (the test fake report, keyword-only, computed, n=7) gives byte-identical output before and after (`diff` empty).
- `uv run dbug measure --keyword-only --html <file>` wrote a page (exit 0).

## Verification (plan)
- `uv run pytest -m "not slow"` with the same test count, and `uv run ruff check . && uv run ruff
  format --check .`.
- `dbug measure --html` on doodlebug gives the same page text.

## Sign-Off
Independent Reviewer (Sonnet), batch review of the 2026-12-21 turnaround: `[HANDOFF:confirmed]`. behaviour unchanged; the test count reconciles; the layering test covers both modules. Non-blocking: the page module's layering test forbids five modules rather than asserting its exact import set (candidate squawk). Branch `squawk/turnaround-2026-12-21`.
