# Squawk 0005: README notes for the MCP server: first index time, `repo` reach, one call at a time, upgrading

**Status**: open
**Type**: servicing
**Severity**: routine
**Reported**: 2026-12-17
**Completed**: —

## Report
Sortie 01's HAT and debrief found operational facts the README does not state:
- **The first index takes minutes on CPU.** 259 browser test files took 491 s, in 3487 chunks.
- **The `search_tests` argument `repo` can name any local repository.** It reaches only what
  doodlebug already reads locally: a config, git trees, the cache.
- **The server runs one tool call at a time** (one lock). A first fused call, about 2 s,
  delays `index_status`.
- **Upgrading** is a new tag plus `uv tool install --reinstall ...@vX.Y.Z`, and Claude Code
  sessions must be restarted to pick up the new server.

Raised in Sortie 01's debrief.

## Evidence
- `README.md`: the "Use from a coding agent (MCP)" section (line 204) and "Add doodlebug to a
  project" (line 243) state none of the above.
- The figures come from `sorties/01-doodlebug-on-a-real-project/flight-log.md`, Leg 3.

## Corrective Action
*(written at completion)*

## Verification
*(written at completion)*: the README states the four points, and
`tests/test_docs.py` still passes.
