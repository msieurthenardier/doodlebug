# Flight Debrief: Alignment

**Date**: 2026-12-13
**Flight**: [Alignment](flight.md)
**Status**: landed
**Duration**: 2026-12-13 - 2026-12-13
**Legs Completed**: 3 of 3
**Plugin version**: mission-control 1.2.6

## Outcome Assessment

### Objectives Achieved

The flight set out to settle the interface with the owner on evidence from real repositories,
and to take the first CPU speed and index-build readings. It did both.

- **Leg 1, `build-sketch` (crew).** A throwaway query sketch was built in
  `docs/research_notes/Alignment sketch/`, outside `src/`.
  - It has an offline guard and both ranking modes, plus 61 tests.
  - It matched the research ranking exactly: 253 of 253 ranks on four commits.
- **Leg 2, `prepare-session` (crew).**
  - It chose 60 real changes across six repositories and checked that each is available offline.
  - It built 120 indexes, using a GPU for the vectors, and checked GPU against CPU vectors: they
    agree closely, but the top-10 order can shuffle.
  - It took the first fresh-command CPU timings: p50 3.2–5.3 s by default and 0.15–0.46 s
    keyword-only.
- **Leg 3, `alignment-session` (the owner).** The session went through the sketch's results and
  then moved into an open design conversation, which produced `docs/interface.md`:
  - **What doodlebug is:** a search tool. A query the agent writes goes in, and ranked JSON
    comes out. doodlebug never runs tests and is never handed "the change".
  - **Ranking:** keyword plus semantic by default.
  - **What the project owns:** a configuration saying where tests live and which are expensive.
  - **The model:** in its own repository, pinned by revision.
  - **The cache:** per user and content-addressed, refreshed inside each query. When the index
    is incomplete, a query answers anyway, using keywords only for un-embedded tests.
  - **Results:** `dbug record` writes a file per CI run, with failures tagged by the agent.
  - **Training:** on main, one merged commit at a time. Failures on main feed back through fix
    branches that name the breaking commit.

### Mission Criteria Advanced

- **Find tests from the project's configuration.** Reworded from "Find tests without setup", with
  scope, granularity and test ids decided.
- **Answer an agent's queries.** Reworded from "Query with a change or with text": the agent
  writes the queries.
- **Answer fast and offline.** The first CPU timings sit inside the 10 s line. There is no p95
  yet: 7 runs per cell, warm cache.
- **Combine meaning and keywords by default.** Kept as the default. The evidence so far is
  anecdotal: it helped discourse, was mixed on grafana, and did nothing for next.js.
- **Scope.** `record` and the results format were added to the mission's scope, and the
  mission's constraints, outcome and flight list were brought in line during this debrief.

## What Went Well

- **The alignment flight was the right place for the brainstorming.** The owner's view: "there
  was a lot of brainstorming required and now was the time to do it." The product framing moved
  a long way, from coverage-backed selection with an agent brief to a stateless search tool plus
  a results contract. That happened before any product code existed to defend.
- **Real results anchored the first half of the session.** Three moments shaped the decisions:
  - grafana's failing test ranked #8 with semantic matching and #35 keyword-only;
  - unit tests crowded the top in broad scope;
  - three blind agent runs asked for pinned edited tests, an e2e filter and a "why".
- **The safety design held.**
  - Snapshots of the clones were identical before and after all builds and queries.
  - The only network code, `fill.py`, sits behind a fence, and a test asserts the query path
    never imports it.
  - The agent runs were fenced by permissions, not by after-the-fact audit. The first smoke test
    caught a global `Read` allowlist that let the agent read outside its workspace, and it was
    fixed before any real run.
- **A diagram helped the owner think.** The workflow page (a private artifact) turned an abstract
  cache and refresh question into concrete phases, and drew out the results and training design.
- **Design reviews caught real issues before code.** Examples: blobless clones, rust's CPU build
  cost, the parity oracle's reachability, and promisor-fill locking.

## What Could Be Improved

### Process

- **The landing docs check missed contradictions in `mission.md`.** At landing the Flight
  Director updated `CLAUDE.md`, the README, the framing and a few mission items. The debrief
  Architect then found more, all fixed in this debrief:
  - the outcome said "for its change";
  - constraints said "never writes results", against `record`, and "writes nothing into the
    project except the gitignored cache";
  - "Build an index" still said "tests and code";
  - the refresh criterion said "gives the same ranking";
  - the context said start-up cost was unmeasured;
  - the flight list did not mention config, the cache, the model pin or `record`.

  A decision-changing flight should end with a line-by-line read of the mission against the new
  design, not a search for known phrases.
- **Bookkeeping was left stale at landing.** The flight's Checkpoints, its Completion Checklist
  and the log's Summary were not updated until the debrief.
- **Much of the infrastructure outlasted its use.** The session's biggest outcomes were
  conceptual. About 120 index builds, 60 changes and the timing matrix fed only part of the
  discussion, and query shape A vs B was left open. The owner judged the session worth it.
  Future alignment flights can prepare less up front and add evidence on demand.

### Technical

- **The sketch is reference only.**
  - It is an 848-line `sketch.py`.
  - Its scopes are tied to six named research repositories, which the consumer-free rule
    forbids in `src/`.
  - Rust groups embed only the `.rs` blob but run BM25 on the whole group, for parity with the
    research.
  - The parity oracle imports research modules and needs local clones.

  Carry the ideas, adapted: the guard, `NotAvailableOffline`, the cache contracts, the
  deterministic BM25 summation and the ranking logic. Do not copy the code.
- **GPU vs CPU vectors reorder near-ties** (minimum cosine 0.99992). Cache keys must include
  device and dtype, and the benchmark needs a determinism rule.
- **Stale source text.** `pyproject.toml` and the help text in `src/doodlebug/cli.py` still say
  "pick the expensive tests that matter for a change". They are carried to Flight 2, which
  rewrites the CLI.

### Documentation

- `docs/interface.md` links a private artifact. The doc stands without it, but anyone without
  access sees a dead link.
- The two test suites, the root one and the sketch's, run with separate commands. That is
  acceptable while the sketch exists.

## Deviations and Lessons Learned

| Deviation | Reason | Standardize? |
|-----------|--------|--------------|
| DD6 (inputs: commit, diff or text; human output by default) overturned: the agent writes queries, and the output is JSON | The owner: "we're just a search tool"; "we don't actually know what the code changes are" | Yes, it is now the interface |
| DD5 (tier vs broad scope by convention) replaced by "the project's configuration decides" | Statelessness: the project owns where its tests live | Yes |
| DD7 (blinding by audit) became permission fencing (`claude -p`, `--setting-sources local`, a narrow allowlist) | The first smoke test showed a global `Read` allow leaked outside the workspace | Yes, for Flight 4's agent study |
| Agent workspaces fetched fresh instead of cloned from the filled replay clones | Simpler, and keeps the replay clones untouched | No, specific to this setup |
| Scope added mid-session: model repo and pinning, `record`, training on main, cache and deployment | It surfaced in the design conversation, and the owner decided each point | Yes: alignment flights should expect scope to move and update the mission before landing |
| A results design iterated and superseded within the session (per-commit, git notes, unique refs, `collect`) | Squash merges and operator discipline made per-commit attribution impractical | The superseded ideas are recorded in one line in `interface.md` |

## Key Learnings

- **The agent decides, and doodlebug answers.** Every simplification in the session came from
  taking work away from doodlebug and giving it to the agent or the operator:
  - knowing the change;
  - running the agent's own new tests;
  - tagging failures;
  - storing results;
  - finding the culprit commit.
- **The merged change is the training unit.** Squash merges are common, and operators will not
  keep one run per commit. Tests added with code (TDD) are free labels, and failures during the
  PR are the critical recorded ones.
- **The weakest evidence is in the default.** Semantic-on-by-default rests on anecdote for now.
  Flight 3 must measure it on agent-style queries, which the ranker was never tuned for.

## Methodology Observations

- **The landing docs check is framed around new commands and APIs, not design pivots.**
  - *Skill and phase:* `agentic-workflow` Phase 3, step 3 ("Verify documentation — check that
    CLAUDE.md, README, and other project docs reflect any new commands, endpoints,
    configuration, or APIs").
  - *What happened:* in an alignment flight that changed the product's framing, the Flight
    Director searched for known stale phrases and fixed CLAUDE.md, the README, the framing and
    some mission items. Contradictions in the mission's outcome, constraints, criteria and flight
    list survived the landing commit, and the debrief Architect found them.
  - *What was expected:* the step would also ask whether the mission artifact's own outcome,
    constraints and criteria still agree with what the flight decided.
  - *Cost:* a second round of mission edits during the debrief. Nothing was merged in the
    meantime.
- **Landing does not mention the flight's own checklists.**
  - *Skill and phase:* `agentic-workflow` Phase 3 (verify legs, verify log, update status, check
    off the flight in the mission).
  - *What happened:* the flight artifact's Checkpoints and Completion Checklist, and the log's
    Summary, stayed unticked and stale while the status said `landed`.
  - *Cost:* minor. The debrief found and fixed them.
- **Interactive-leg decisions live in the flight log, not the leg.**
  - *Skill and phase:* `agentic-workflow` 2b, interactive legs.
  - *What happened:* the Leg 3 spec was 50 lines of steps. Its real output was about 20 dated
    decision entries in the flight log, plus `docs/interface.md`.
  - *Cost:* none observed; this worked. Recorded so a later sweep can see whether interactive
    legs consistently produce their record in the log rather than the leg.

## Recommendations

1. **Re-plan Flight 2 against `docs/interface.md`, and expect a split.** Its scope grew:
   - config and a starter config;
   - the per-user cache with in-query refresh and a keyword-only fallback;
   - the model pin and fetch;
   - JSON output;
   - the results format and `record`.

   Index-and-query and `record`/results may each warrant their own flight.
2. **Validate the untested decisions early in Flight 2:**
   - in-query refresh within a time budget (how much of a typical change's new tests can be
     embedded in time);
   - a true p95 for fresh commands;
   - free-text, agent-style queries against a ranker tuned on diff text;
   - config-driven scope.
3. **Settle the results file schema before Flight 3.** Flight 3 expresses the 215 real-CI cases
   as `record` files.
4. **Write consumer-free code in `src/` from the interface doc, with tests first,** treating the
   sketch as reference only. Delete the sketch when Flight 2 lands.
5. **Keep the alignment pattern for future missions, but prepare less up front.** Bring a
   working prototype on one or two repositories, and add more evidence when the discussion asks
   for it.

## Action Items

- [x] Mission outcome, context, constraints, criteria and flight list brought in line with
  `docs/interface.md` (done in this debrief).
- [x] Flight checkpoints, completion checklist and log summary updated (done in this debrief).
- [x] README marks `dbug record` as planned (done in this debrief).
- [ ] Flight 2: fix the `pyproject.toml` description and the CLI help text, and update
  `tests/test_cli.py` with them.
- [ ] Flight 2 planning: decide whether to split index/query from `record`/results.
- [ ] Flight 5: delete the sketch folder once the product supersedes it, or earlier, once
  Flight 2 lands.

## Test Metrics (baseline, first debrief)

- Root suite (`uv run pytest`): 2 passed, 0 failed, 0 skipped, 0.15 s. These cover only the
  placeholder CLI.
- Sketch suite (its own environment): 61 passed, 0 failed, 0 skipped, about 20 s wall.
  - The parity and model-load tests ran because the local clones and model cache are present.
    They skip elsewhere.
  - No flakes on one run.
- There are no prior debriefs to compare with. These numbers seed future comparisons.
