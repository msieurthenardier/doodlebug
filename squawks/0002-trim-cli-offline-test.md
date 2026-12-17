# Squawk 0002: Trim the 7.9 s end-to-end CLI test

**Status**: completed
**Type**: servicing
**Severity**: routine
**Reported**: 2026-12-14
**Completed**: 2026-12-14

## Report
`test_cli_index_status_query_offline_with_empty_stderr` takes about 7.9 s, about a quarter of the
fast suite (137 tests, ~31 s). It runs `index`, `status` and `query` as real subprocesses, each
paying Python and torch import cost. It must stay: it is the only end-to-end check of the
offline guard and of empty stderr on success. Raised in Flight 2's debrief.

## Evidence
- `tests/test_semantic.py::test_cli_index_status_query_offline_with_empty_stderr` (line ~470)
- `uv run pytest -m "not slow" --durations=15` on 2026-12-14: 7.9 s, the slowest test.

## Corrective Action
Measured first: python and `dbug status` cost ~0.1 s per subprocess; the cost is the torch import
and encoding in the three subprocesses that load the model (`index` 2.8 s, `query` 2.8 s, the
library call ~2.7 s). The first embedding now runs in-process (`engine.index(repo=semrepo)`; torch
is already imported by the suite's other tests, so it is nearly free there), and asserts the same
`vectors == "complete"` and `chunks_embedded > 4`. The CLI `index` stays a subprocess under the
guard with empty stderr, but as `--keyword-only` (no model load, ~0.1 s, asserts exit 0, empty
stderr, `chunks_embedded == 0`). `status`, the model-loading `query` and the library call stay
subprocesses, unchanged. Trade-off: the CLI `index` run no longer exercises the vector-embedding
path under the offline guard; `query` and the library call still do (they load the model).
Test-only change.

## Verification
Before (`uv run pytest -m "not slow" --durations`): 7.9 to 8.5 s call. After: 5.51 s call in the
full fast suite (5.74 s run alone). Full `uv run pytest -m "not slow" -q`: all pass; ruff check and
format check clean.

## Sign-Off
**Reviewer**: Reviewer agent (Sonnet), batch review of 0001–0003
**Verdict**: confirmed
**Commit**: `squawk: turnaround 2026-12-14` on `flight/02-index-and-query`
