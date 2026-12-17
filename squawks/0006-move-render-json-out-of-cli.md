# Squawk 0006: Move `render_json` out of `cli.py`

**Status**: open
**Type**: servicing
**Severity**: routine
**Reported**: 2026-12-17
**Completed**: —

## Report
`mcp_server.py` imports `render_json` from `cli.py`, so the server module depends on the
command-line module. That is the reverse of the usual direction: the CLI is the leaf. There is
no cycle today, because `cli` imports the server lazily. Moving the function to a small neutral
module keeps the two front ends independent. The output must not change. Raised in Sortie 01's
debrief by the Developer and the Architect.

## Evidence
- `src/doodlebug/cli.py:173`: `def render_json(obj: dict) -> str:`; `cli.py:180`: `_dump`
  writes it.
- `src/doodlebug/mcp_server.py:21`: `from doodlebug.cli import render_json`.

## Corrective Action
*(written at completion)*

## Verification
*(written at completion)*. The checks:
- the existing CLI and MCP tests pass unchanged, including the byte-equal `index_status` test;
- `mcp_server.py` no longer imports `doodlebug.cli`;
- `import doodlebug` still loads neither `mcp` nor `anyio` nor `pydantic`.
