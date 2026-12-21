# Squawk 0005: README notes for the MCP server: first index time, `repo` reach, one call at a time, upgrading

**Status**: completed
**Type**: servicing
**Severity**: routine
**Reported**: 2026-12-17
**Completed**: 2026-12-21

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
Added an "Operational notes" block of four bullets to `README.md`, in "Use from a coding agent (MCP)" after the error paragraph: first index time (example measurement, about 8 minutes for about 260 test files, 3,487 chunks, CPU; no consumer named), `repo` reach, one call at a time (checked against the `threading.Lock` in `src/doodlebug/mcp_server.py`, `_guarded`), and upgrading with the README's install command rerun with `--force` and the new tag (`uv tool install --force --torch-backend cpu "doodlebug[semantic,mcp] @ git+...@vX.Y.Z"`; the README documents no other upgrade form) plus restarting Claude Code sessions.

## Verification
The README states the four points. `uv run pytest tests/test_docs.py -q`: 4 passed. `pytest -m "not slow" -q -x`: all passed (957 executions), 71 s. `ruff check .` and `ruff format --check .`: clean.

## Sign-Off
Independent Reviewer (Sonnet), batch review of the 2026-12-21 turnaround: `[HANDOFF:confirmed]`. all four notes consistent with the code; the upgrade command is the install command plus `--force`. Branch `squawk/turnaround-2026-12-21`.
