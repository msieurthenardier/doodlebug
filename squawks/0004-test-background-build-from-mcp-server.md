# Squawk 0004: Test a background index build started from the MCP server

**Status**: open
**Type**: servicing
**Severity**: routine
**Reported**: 2026-12-17
**Completed**: —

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
*(written at completion)*

## Verification
*(written at completion)*: one fast test runs `dbug mcp` over stdio on `semrepo` with
`DOODLEBUG_AUTO_INDEX=1`, using the tiny model and a scratch cache.
- `search_tests` reports `index.background` `started`.
- The build then completes, and a later call reports vectors present.
- Every stdout line stays JSON-RPC throughout.
