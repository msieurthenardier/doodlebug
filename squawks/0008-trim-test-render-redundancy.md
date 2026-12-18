# Squawk 0008: drop the redundant checks in `tests/test_render.py`

**Status**: open
**Type**: servicing
**Severity**: routine
**Reported**: 2026-12-18
**Completed**: —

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
*(written at completion)*

## Verification
*(written at completion)*: the second assert is removed. The identity test is removed, or kept
with a one-line reason if the parity test does not cover the CLI's use of `render_json`.
`uv run pytest tests/test_render.py tests/test_mcp_server.py tests/test_cli.py` passes.
