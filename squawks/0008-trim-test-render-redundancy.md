# Squawk 0008: drop the redundant checks in `tests/test_render.py`

**Status**: completed
**Type**: servicing
**Severity**: routine
**Reported**: 2026-12-18
**Completed**: 2026-12-21

## Report
Squawk 0006's review and the Flight 1 (Mission 02) debrief noted two redundant checks:
- `test_mcp_server_does_not_import_cli` asserts the same thing twice.
- `test_cli_uses_the_same_function` (an identity check) overlaps the check that the CLI and MCP
  give the same output.

Neither costs measurable time. They are noise.

## Evidence
- `tests/test_render.py:32-33`: `assert "doodlebug.cli" not in names` and then
  `assert "doodlebug.cli" not in {n for n in names if n}`, the same check on a filtered copy.
- `tests/test_render.py::test_cli_uses_the_same_function`: `assert cli.render_json is
  render.render_json`. The CLI and MCP outputs are already compared in
  `tests/test_mcp_server.py`.

## Corrective Action
In `tests/test_render.py`: removed the second, filtered-copy assert from
`test_mcp_server_does_not_import_cli`, and removed `test_cli_uses_the_same_function`. The parity
test `tests/test_mcp_server.py::test_search_tests_equals_the_engine_and_the_command` does compare
the MCP output with the `dbug query` stdout (parsed JSON and the indent-2 text format), so it
covers the CLI's use of `render_json`.

## Verification
Ran `uv run pytest tests/test_render.py tests/test_mcp_server.py tests/test_cli.py -q`: passed (16 tests). Ran `DOODLEBUG_RUN_LABEL=agent:developer uv run pytest -m "not slow" -q -x`: passed, 957 executions, 1m10s. Ran `uv run ruff check .` (all checks passed) and `ruff format --check .` (154 files formatted).

## Sign-Off
Independent Reviewer (Sonnet), batch review of the 2026-12-21 turnaround: `[HANDOFF:confirmed]`. the removed identity check is covered by `tests/test_mcp_server.py::test_search_tests_equals_the_engine_and_the_command` and `::test_index_status_equals_the_command`. Branch `squawk/turnaround-2026-12-21`.
