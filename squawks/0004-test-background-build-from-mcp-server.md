# Squawk 0004: Test a background index build started from the MCP server

**Status**: completed
**Type**: servicing
**Severity**: routine
**Reported**: 2026-12-17
**Completed**: 2026-12-21

## Report
`dbug mcp` passes the CLI's background hook to `engine.search`, so with automatic indexing on, a
`search_tests` call can start a detached `dbug index`. No test or run has exercised this path:
- In Sortie 01 Leg 1 there was no model in the scratch cache, so no build started.
- In the HAT, automatic indexing stayed off.

It is the same spawn code `dbug query` uses and tests, but a long-lived stdio server is where a
surprise would show: an inherited descriptor on the protocol stream, a zombie, or lock
contention. Raised in Sortie 01's debrief.

## Evidence
- `src/doodlebug/mcp_server.py:105`: `background=background.start`.
- `tests/test_background.py:391` `test_real_detached_build_completes` covers the CLI path only,
  using `semrepo`, the tiny model.
- `background.py:spawn_child`: `stdin=DEVNULL`, stdout to the log, `start_new_session=True`,
  default `close_fds`.

## Corrective Action
Added `tests/test_mcp_server.py::test_a_background_build_from_the_server_completes_without_touching_the_stream`
(plus imports `contextlib`, `signal`, `time`, `Path`). It runs a real `dbug mcp` stdio subprocess on
`semrepo` (tiny model, scratch cache) with `DOODLEBUG_AUTO_INDEX=1`; no source change.

## Verification
- New test: passes, about 5.5 s call (the CLI sibling is unmarked, so this one is too). It asserts:
  the first `search_tests` reports `index.background` `started` with vectors `none`; later calls
  reach vectors `complete` in `fused` mode; `index_status` works; the build's state file has
  `exit` 0; the child pid is not a zombie (checked in `/proc`); every stdout line is JSON-RPC; no
  traceback on stderr; clean exit on stdin EOF.
- `DOODLEBUG_RUN_LABEL=agent:developer uv run pytest -m "not slow" -q -x`: all passed (957 executions), 1m15s.
- `uv run ruff check .` and `ruff format --check .`: clean.

## Sign-Off
Independent Reviewer (Sonnet), batch review of the 2026-12-21 turnaround: `[HANDOFF:confirmed]`. real stdio server test; no leak or write outside temp dirs; about 5.5 s unmarked, like its CLI sibling. Branch `squawk/turnaround-2026-12-21`.
