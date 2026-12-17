# Leg: hat-the-one

**Status**: completed
**Flight**: [doodlebug on a real project](../flight.md)
**Kind**: interactive (HAT). The owner performs and judges each step; the Flight Director guides
one step at a time. Code fixes go to a spawned Developer; features go to the fix-vs-feature gate.

## Objective

With the owner:
- install the tagged doodlebug 0.1.0 from GitHub;
- register its MCP server in Claude Code;
- set up a plain clone of the-one with a committed `doodlebug.toml` and built vectors;
- watch a Claude Code agent there ask doodlebug which browser tests a change touches and choose
  tests from the answer;
- look at doodlebug's picks beside the-one's `make gate` query picks.

## Context

- **Design decisions:** sortie DD6 (install and tag), DD7 (registration) and DD8 (the-one).
- **Legs 1 and 2** are committed in `d8c888d` (PR #4). The tag is made on `main` after PR #4
  merges.
- **the-one's working tree has uncommitted changes** and is never touched. All the-one work
  happens in a plain `git clone` outside every project tree, and the-one's own `CLAUDE.md`
  rules apply there:
  - edits made only with Edit or Write;
  - tests run only through `scripts/run-tests.sh` with its lane and environment rules.

## Acceptance Criteria (verification steps, one at a time)

1. [x] **Merge and tag.** PR #4 is merged by the owner. On the owner's approval, tag `v0.1.0`
   on `main` and push the tag.
2. [x] **Install.** `uv tool install --torch-backend cpu "doodlebug[semantic,mcp] @
   git+ssh://git@github.com/msieurthenardier/doodlebug@v0.1.0"` succeeds in the owner's real
   tool directory.
   - `dbug --version` prints `doodlebug 0.1.0`.
   - `dbug model fetch` reports the model present or fetched.
3. [x] **Register.** `claude mcp add --scope user doodlebug -- dbug mcp`. `claude mcp list`
   shows `doodlebug` connected.
4. [x] **the-one clone.**
   - A plain clone of the-one on a new branch (for example `doodlebug-config`).
   - A `doodlebug.toml` written by a spawned Developer under the-one's `CLAUDE.md`, following
     DD8:
     - `tests/browser/test_*.py` is expensive;
     - `tests/test_*.py` is not;
     - `[results]` and the other keys stay at their defaults.
   - `dbug index` run in the clone.
   - `dbug status` shows: vectors `complete`, model usable, mode not `keyword`.
5. [x] **Agent session.** The owner opens Claude Code in the clone and asks the agent to choose
   browser tests for a real recent change. The agent calls `search_tests` (the premise that the
   server's working directory is the session's project is checked here; otherwise the agent
   passes `repo`). The owner judges whether the picks are usable.
6. [x] **Side by side.** For 2–3 recent the-one changes, compare doodlebug's top picks with
   the gate's query picks (`python -m scripts.test_map select --cap 100 --query=... --json` in
   the clone with `THE_ONE_TEST_HISTORY=0`, if its test map is available there; otherwise say
   so). Record N and the overlap informally: no benchmark claim.
7. [x] **the-one PR.** The config (and, if the owner wants, one line in the-one's
   `CLAUDE.md`) is committed in the clone and a PR is opened on the-one. Merging is the owner's.

## Edge Cases

- **The tag push or an install fails:** fix inline if it is a doc or packaging bug (Developer),
  then re-verify that step.
- **`dbug status` shows `partial`:** rerun `dbug index`. `partial` is not a server failure.
- **The test map is missing in the clone:** the gate's selector may need the-one's local map
  (`make test-map` takes about an hour). Do not build it without the owner's say. Compare
  against whatever the selector returns, or skip the comparison and record why.
- **The background child (carried from the flight review):** if the owner enables automatic
  indexing, observe one background build started from the server and record it.

## Post-Completion

The Flight Director records each step's outcome in the flight log. The leg is `completed` when
the owner is satisfied, and the sortie lands. Leg 3's notes and the debrief go on a new branch,
because PR #4 will already be merged.
