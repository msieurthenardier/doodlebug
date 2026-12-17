# Flight Debrief: doodlebug on a real project (Sortie 01)

**Date**: 2026-12-17
**Flight**: [doodlebug on a real project](flight.md) (a sortie: the charter stands in for a
mission)
**Status**: landed
**Duration**: 2026-12-16 (charter) to 2026-12-17 (landed)
**Legs Completed**: 3 of 3 (`mcp-server`, `packaging-and-docs`, `hat-the-one`)
**Plugin version**: mission-control 1.2.6

**About the history.** After landing, the repository went public under the MIT license, as one
squashed commit (`31d0543`, tagged `v0.1.1`). The sortie's own commits and PR #4 live only in the
private archive of the old repository. The flight log is therefore the only per-leg record. Leg
commit ids quoted below (`d8c888d`, `5b243a9`, `66562a8`) refer to that archive.

## Outcome Assessment

### Objectives Achieved

doodlebug now works on a real project.
- **One command installs it.** `uv tool install --torch-backend cpu "doodlebug[semantic,mcp] @
  git+https://github.com/msieurthenardier/doodlebug@v0.1.1"` gives CPU torch, the `dbug`
  command and the `dbug mcp` server.
- **Agents reach it as two MCP tools.** `search_tests` and `index_status` return the same JSON
  as `dbug query` and `dbug status`, and they run under the command line's offline guard.
- **It is in use on the-one.** In a Claude Code session there, an agent called `search_tests`
  without being told to. It ranked the change's own test first, and chose browser tests the
  owner said they "would have instructed it to use".
- **the-one adopted it** through its own PR (msieurthenardier/the-one#441, merged), beside its
  `make gate`, not instead of it.

### Charter Criteria

| Criterion | Status | Evidence |
|---|---|---|
| One command installs a tagged version, with semantic ranking; `dbug model fetch` gets the model | **met**, but the model step was warm | `git+ssh` at `v0.1.0` and later `git+https` at `v0.1.1` each installed 57 packages with `torch==2.11.0+cpu`. `dbug model fetch` returned `"fetched": false` because the model was already cached, so a cold download was never exercised on this machine. |
| doodlebug runs as an MCP server; a Claude Code session sees its tools; a query equals `dbug query`, offline | **met** | `claude mcp list`: `doodlebug ✔ Connected`. Tests compare results with the CLI's JSON, except the wall-clock `refresh_seconds`. The text uses the shared `render_json`. A real stdio round trip runs under the guard and shows `NetworkBlocked` raised inside a tool. |
| In a the-one session, the owner watches the agent ask doodlebug and choose browser tests | **met** (N = 1 session, 1 commit, 1 model) | The agent called `index_status`, then `search_tests` with a paragraph describing the change. The feature's test ranked #1. Six of the agent's eight "run these" picks were in doodlebug's top 6. |
| The README says how to install, set up MCP and add doodlebug to a project | **met** | README sections: Install, "Use from a coding agent (MCP)" and "Add doodlebug to a project". `docs/interface.md` gained an agent-access section. |

**Was a sortie the right vehicle?** Yes. There was one cluster of decisions: install,
agent access and the first project, which depend on each other. There were two autonomous
legs and a HAT, and no second cluster appeared. At first the Flight Director said an MCP
server would make this a mission, then withdrew that after reading the code: the server is
a thin layer over `engine.search` and `engine.status`. Going public came after landing and
was handled outside the sortie.

## What Went Well

- **Premise checks before code.**
  - **The flight design review.** The Architect checked the MCP SDK in a scratch environment
    under the offline guard and found that:
    - a raised exception reaches the agent only as generic text;
    - the SDK's stdio transport moves fd 1 away from the protocol;
    - sync tools run in worker threads.
  - **The Leg 1 review** found that closing stdin drops an in-flight tool response.

  Each finding became a design decision or a test before any code existed, and no divert
  condition was ever triggered.
- **A thin, structural layer.** `mcp_server.py` is about 130 lines, with no pipeline changes.
  CLI and MCP text come from one `render_json`, so they agree by construction rather than by
  test alone. `_guarded` (one lock, explicit `CallToolResult`, errors as data) is a reusable
  pattern.
- **The HAT found the defect that mattered.** An agent read `rev` as "the change to search
  for". The automated legs could not have found that.
- **The fast suite stayed fast.** It grew by 11 tests and finished in the same time.
- **Consumer work stayed outside the core and outside the owner's tree.** It ran in a plain
  clone with an owner-approved PR, and the clone was deleted afterwards. The owner's working
  tree was never touched.
- **The owner reported no notable friction** ("Nothing notable"), for a "ship it tomorrow"
  goal that was met within a day.

## What Could Be Improved

### Process

- **Agent-facing wording was never probed before the HAT.** DD4 said "the tool descriptions are
  the agent's instructions", but no step checked how a fresh agent reads them. The `rev`
  misreading cost a fix, a version bump (0.1.1) and a reinstall. A cold-agent probe (a fresh
  agent, only the tool list, a realistic task) belongs in Leg 1's verification for any
  agent-facing schema (Architect, Developer).
- **First-run paths were never exercised cold.** The model was already cached, and the
  background build under the server was never started: in Leg 1 there was no model in the
  scratch cache, and in the HAT automatic indexing was off. Both are on the path of a new
  user.
- **Timings were recorded without load in one place.** Leg 2's latencies give N and host load.
  The HAT's 491 s index build gives neither.

### Technical

- **Debt introduced** (Developer, Architect):
  - **`render_json` lives in `cli.py`**, and `mcp_server.py` imports it, which reverses the
    usual direction. There is no cycle, because the server is imported lazily, but it would
    sit better in a small neutral module.
  - **The `mcp>=2.3,<2.4` pin.** 2.x is new: the high-level class was renamed, and
    `mcp_types` is a separate package. Every SDK bump is a deliberate change.
  - **No server logging.** The catch-all `except Exception` turns programming errors into
    `is_error` text, with nothing logged to stderr.
  - **One lock per process.** A slow first fused call, about 2 s, also blocks `index_status`.
    This is acceptable for one agent per server, but it is undocumented.
  - **The `repo` argument** lets an agent point the server at any local path. It reaches only
    what doodlebug already reads (a config, git trees, the cache), but the README does not
    state that boundary.
  - **Untested edge cases:**
    - concurrent calls, which the lock covers by design but no test exercises;
    - a background build started from the server;
    - `repo` pointing at another repository;
    - a client disconnecting mid-call;
    - `rev` with a real tag over MCP.
- **The interface still invites the `rev` mistake.** The 0.1.1 wording fixes the prose, but a
  `query` that is just a commit id still returns noise without saying why.
- **Latency, explained.**
  - The model is built per call (`pipeline/refresh._load_model` → `semantic.load` →
    `Model.__init__`). The first fused call through the server takes about 2.1 s, and later
    ones about 0.2–0.3 s.
  - So most of the first call is importing torch and transformers, which a long-lived process
    keeps loaded, plus a cold page cache. Building the model itself is cheap once those are in
    memory.
  - Holding the model would save little more, about 0.1–0.2 s a call, and would cost memory
    in every session's server.
  - The CLI pays the imports on every call (about 2.9 s fused), which is the real argument for
    the server.

### Documentation

- The README lacks:
  - the expected first-index time ("minutes for hundreds of test files on CPU");
  - the `repo` trust boundary;
  - the one-lock serialisation;
  - the upgrade flow (tag, then `uv tool install --reinstall`).

  It does give the `--index` fallback for the experimental `--torch-backend` flag.
- The project's development guide does not say that the public history begins at `v0.1.1`, or
  that earlier artifacts cite commit ids found only in the private archive.

## Deviations and Lessons Learned

| Deviation | Reason | Standardize? |
|---|---|---|
| Leg 1 was split into `mcp-server` (offline) and `packaging-and-docs` (network) at the design review | Leg 1 was too large for one autonomous leg, and the network work needed its own boundary | yes: split legs at network and offline boundaries |
| Leg 2 proved the install from a `git+file://` scratch repository, not a pushed branch | So that unreviewed code was not pushed; the build path is the same as `git+ssh` | yes, for install checks ahead of the flight review |
| The flight's PR was merged before its last leg (the HAT) | The HAT needed a release tag on `main`, so its notes and its fix landed on a follow-up branch | yes, when a HAT tests a release (see Methodology Observations) |
| A HAT fix shipped as a new version (0.1.1) | The owner's installed tool needed the corrected tool description | yes: a HAT fix to a released artifact is a version bump |
| After landing, the repository was made public as one squashed commit, the old repository archived privately, and private project details moved to a gitignored `CLAUDE.local.md` | The owner chose to publish. GitHub keeps closed PRs' commits (`refs/pull/N/head`), so a force-push could not hide the old history, and a new repository was the only clean way | not as a habit: decide on public versus private before the first commit |

## Key Learnings

- **An agent-facing argument name is part of the interface.** `rev` shares its name with
  `dbug query --rev`, but an agent reading only the schema took it to mean the change. A
  schema is read cold, so test it cold.
- **Large agreement with an existing selector is not evidence of value there.** Comparison
  with the-one's gate, on the same one-sentence descriptions:

  | Change | doodlebug top 10 also picked by the gate | Gate query slots in doodlebug's top 20 |
  |---|---|---|
  | a5a4108e | 8 of 10 | 9 of 12 |
  | 802e6970 | 8 of 10 | 7 of 8 |
  | cf27f581 | 7 of 10 | 7 of 10 |

  - The Flight Director wrote the queries after reading the commits.
  - The index included the tests those commits added.
  - The gate's per-test records were mostly stale.
  - the-one also has an offline meaning-based test search of its own.

  On the-one, doodlebug is therefore a third opinion, which is how the-one's `CLAUDE.md` now
  frames it. The honest test of its value is a project with no selector at all, starting from
  a cold cache (Architect).
- **The first index is the adoption cost.** 259 browser test files took 491 s on CPU, in 3487
  chunks, about 0.14 s a chunk. Later queries only embed changed tests. First-time users need
  to be told what to expect, and to be told about `[index] auto` when the tool answers
  `vectors: none`.
- **Decide public versus private early.** Making the repository public late meant:
  - an audit of the tree and the history;
  - a scrub of private project details;
  - a history rewrite;
  - a new repository;
  - lost PR links.

  None of it was hard, but all of it was avoidable.

## Test Metrics

- **Full suite** (debrief run, Developer): `uv run pytest` gave 349 passed, 0 failed, 0
  skipped, in 34.2 s, and 31.2 s on a repeat. The slow tests ran against the cached real
  model. Load average was 0.56 before and 1.5–1.8 after. No flakes in either run.
- **Fast suite:** 347 passed, 2 deselected, in 30.0 s. `tests/test_mcp_server.py` alone has 10
  tests and takes 4.1 s.
- **Against Flight 3's baseline** (336 fast and 338 full tests, fast median 32.7 s):
  - **Fast:** +11 tests (10 MCP tests, 1 metadata-version test), and wall time flat to
    slightly lower. The flight's own runs were 33.7 s, 31.9 s, 30.6 s and 31.6 s.
  - **Slowest tests, unchanged:**
    - `test_semantic.py::test_cli_index_status_query_offline_with_empty_stderr`: 5.0 s, against
      5.54 s at Flight 3;
    - `test_background.py::test_real_detached_build_completes`: 3.0 s, against 2.95 s.
  - **The new MCP stdio round trip** takes 0.57 s. The other MCP tests run in memory on the
    tiny model.
- **No tests were made redundant.** The three import-isolation tuples were extended to cover
  `mcp`, `anyio` and `pydantic`.

## Methodology Observations

Recorded, not judged. One sortie cannot tell a defect from a bad afternoon.

1. **No planning step probes an agent-facing interface with a cold agent.**
   - **Where:** `/mission-control:flight`, Phase 4–5 (design and verification), and
     `/mission-control:agentic-workflow`, Phase 2a (leg design).
   - **What happened:** the design recorded that tool descriptions are the agent's
     instructions, but the leg's acceptance criteria tested the wording only against the
     designer's intent. Its test checked phrases, not an agent's reading. The flight skill's
     behavior-test guidance names "AI agent behavior" as a case, but nothing prompted it for a
     schema an agent will read.
   - **Expected:** for any flight that exposes tools or prompts to an agent, the flight skill
     would suggest a cold-agent probe, or a behavior test with an agent as the Executor,
     before the HAT.
   - **Cost:** the defect surfaced only in the HAT, after release. It took a fix, a new version
     (0.1.1), a re-tag and the owner's reinstall.
   - **Plugin:** 1.2.6. **Recurrence:** first seen in this sortie.
2. **The PR lifecycle assumes the flight's PR stays open until landing; a HAT that tests a
   release breaks that.**
   - **Where:** `/mission-control:agentic-workflow`, the "PR lifecycle" table and Phase 3.
   - **What happened:** the PR opens as a draft when all legs are complete and is marked ready
     at landing. Here the last leg, the HAT, needed the code merged and tagged so the owner
     could install the release from GitHub.
   - **What was done:** the PR was marked ready and merged after the autonomous legs. The HAT's
     notes and its fix landed on a follow-up branch, and the debrief on another.
   - **Expected:** guidance for a HAT leg that verifies a merged release, covering where its
     artifacts and fixes land.
   - **Cost:** an improvised branch plan and a second PR's worth of commits. Nothing was lost,
     because the flight log stayed complete.
   - **Plugin:** 1.2.6. **Recurrence:** first seen in this sortie.
3. **The flight debrief's "merged → new branch" rule does not anticipate a rewritten history.**
   - **Where:** `/mission-control:flight-debrief`, Phase 1, step 3.
   - **Note:** this is a local lesson, not a methodology cost. The repository was squashed
     after landing, so the debrief's evidence for code changes came from the flight log and the
     current tree, not from per-leg diffs. It cost nothing observable.

Local lessons, not methodology observations:
- At qualification, the Flight Director first said an MCP server would make this a mission,
  then reversed after reading the code. It cost one correction to the owner and no rework.
  Read the code before sizing.
- The owner pasted the agent's answer, not its tool calls. Reading the consumer session's
  local log is what showed the agent was unprompted, the `repo.root` premise, and the `rev`
  misuse. For HATs that involve agents, plan to read the session log.

## Recommendations

1. **Make a commit-id-shaped query explain itself.** When `query` is just a commit id or a
   ref, return a note ("this looks like a commit id: send the change's text, for example
   `git show`") instead of quiet noise. It uses the existing note table in
   `pipeline/notes.py`, with no interface change. Separately, decide through design whether
   `search_tests` should accept a commit or range and build the diff itself (local git,
   milliseconds), and whether the MCP argument `rev` should be renamed.
2. **Try a second project with no selector of its own, from a cold cache.** This proves the
   value, not just the install. It is also where the model download, the first index and
   automatic indexing are first exercised.
3. **Add a cold-agent probe to the verification of any agent-facing change.** Give a fresh
   agent only the tool list and a realistic task, and read its calls.
4. **Bring "make it right" in by evidence, not by guess.** Holding the model would save about
   0.1–0.2 s a call, so it is low priority. A note on how long the first index takes, and on
   `[index] auto`, matters more.
5. **Resume the asynchronous measurement track before any tuning.** The owner's next direction
   is "fine tuning". Tuning without measured recall on the development cases would be
   unmeasured, and the held-out rules in `CLAUDE.md` apply.

## Action Items

- [ ] The owner's next direction is **"fine tuning"** (owner, 2026-12-17). Clarify the scope at
  the next planning: tuning the embedding model on the project's own data, tuning the ranking
  weights, or polishing in general.
- [ ] A note for a commit-id-shaped `query` (a sortie: it adds user-visible behavior).
- [ ] A design decision on a commit or range input for `search_tests` and the `rev` name (a
  sortie).
- [ ] A test that starts the background build from the server, using the tiny model
  (servicing): squawk 0004.
- [ ] README additions: the first-index time, the `repo` trust boundary, the one-lock
  serialisation, the upgrade flow (servicing): squawk 0005.
- [ ] Move `render_json` from `cli.py` to a small neutral module (servicing): squawk 0006.
- [ ] Choose the second, selector-less project for the next HAT.
