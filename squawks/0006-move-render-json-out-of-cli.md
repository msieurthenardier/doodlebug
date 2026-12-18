# Squawk 0006: Move `render_json` out of `cli.py`

**Status**: completed
**Type**: servicing
**Severity**: routine
**Reported**: 2026-12-17
**Completed**: 2026-12-18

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
`render_json` moved unchanged to the new `src/doodlebug/render.py`. `cli.py` imports it from there
(and no longer imports `json`); `mcp_server.py` imports it from `doodlebug.render` instead of
`doodlebug.cli`. CLAUDE.md names no location for it, so it needed no change.

## Verification
Test-first: `tests/test_render.py` (3 tests) was written first and failed on the old code
(recorded: `test-records/branch-flight-01-legs-5-6-1a9fbdc1-20261218t042245z-9e96c4ce.json`, entries
for tests/test_render.py `new: true`, stored diff `changes/9f8c8144...diff`). After the move: it passes
(recorded), the fast suite passes (573 executions, recorded), ruff check and format are clean, and
`import doodlebug` loads no `mcp`, `anyio` or `pydantic`. The checks:
- the existing CLI and MCP tests pass unchanged, including the byte-equal `index_status` test;
- `mcp_server.py` no longer imports `doodlebug.cli`;
- `import doodlebug` still loads neither `mcp` nor `anyio` nor `pydantic`.

## Sign-off
- Reviewer: `[HANDOFF:confirmed]` on 2026-12-18. The function moved unchanged. `mcp_server` no
  longer imports `doodlebug.cli`. `import doodlebug` loads no mcp, anyio or pydantic.
- Two optional low notes were not acted on:
  - a repeated assert in `tests/test_render.py`;
  - the first test restates the one-line implementation.
- It was done test-first as Flight 01 Leg 6's recorded red-first run. The run is in
  `test-records/`, with the new tests marked `new: true`.
