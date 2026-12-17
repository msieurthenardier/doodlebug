# Mission: Test search for coding agents

**Status**: completed

## Outcome

A coding agent working in any repository can ask doodlebug, in queries it writes itself, which
tests matter for the change it is making, and get back a ranked list, with a reason for each
test. The answer comes in seconds, from an index kept on the agent's own machine. We can measure how good that list is, and whether an agent that
queries doodlebug repeatedly does better than a single query from the diff.

## Context

doodlebug started as "pick the expensive tests that matter for a change, within a budget". The
problem is the CI bottleneck in agent-driven development: pull requests arrive fast, and a full
expensive suite (browser and end-to-end tests, hours long) is too slow to gate every change.
Research since then reframed it as a **search engine over a repository's tests**:

- The caller is an agent. The agent does the thinking; doodlebug is a fast, local search it can
  query as often as it likes. doodlebug returns tests; it does not run them.
- The index is a file, gitignored and local to the calling machine. It is built once and
  refreshed as the code changes. *(Since Flight 1: a per-user, content-addressed cache outside
  the project, refreshed inside each query; see `docs/interface.md`.)* doodlebug is a library (with a CLI) that creates and uses that
  index. A service running beside it is acceptable but not required.

The evidence, all in `docs/research_notes/` and `docs/reports/`:

- **Keyword search is the core.** Path-word matching fused with BM25 found 44.7% of real CI
  failures with 5% of the suite selected (215 failing changes from next.js, grafana and
  discourse; random selection found 10.0%). On the time-split replay of six repositories it found
  26–58% at 5%.
- **A small embedding model fused with keyword search helps at tight budgets.** It added 7–9
  points at 5% on real failures (granite-small fused: 53.5%). The gain is within noise at 10%.
  On its own, an off-the-shelf vector database with its default model did much worse (27.9%).
- **History and fine-tuning add little for now.** Co-change history added nothing measurable on
  top of keyword search. Fine-tuning the embedder added 0–4 points. Flake prediction from history
  was modest (AUC about 0.67), and flake-aware re-ranking did not improve recall.
- **No one selects end-to-end tests by relevance today.** In a survey of 16 popular open-source
  projects, unit tests link to code through imports and names. Expensive tests link through
  strings (routes, selectors, test ids, error codes).

The research ranked only each repository's *expensive* tests (browser, end-to-end, system and UI
tests; rust's UI tests), chosen per repository by hand-written rules. Its numbers apply to that
tier, not to a whole suite.

Measured cost so far:

- **Speed.** Granite-small took 1.2–2.8 s per query on CPU (2.3 s on rust), with the model already
  loaded and a short query. The per-file query shape behind the 53.5% figure, and the start-up
  cost of a fresh command, were not measured on CPU. *(Measured in Flight 1: a fresh command
  answered in 3.2–5.3 s p50 across six repositories, of which about 2.2 s is imports and model
  load.)*
- **Index build.** A first index of rust (about 20.6k tests) is likely to take ten minutes or
  more on CPU.

The codebase is a scaffold: a CLI that prints its version, one test, and no dependencies. The
research scripts under `docs/research_notes/` are one-off prototypes, not doodlebug code.
`docs/framing.md` predates this research and is partly stale; `docs/working-notes.md` holds the
current thinking, explicitly unsettled.

## Success Criteria

- [x] **Build an index.** From a repository checkout, one command builds an index of the tests
  the project's configuration names. Building it changes no tracked file. *(2026-12-13: "tests
  and code" narrowed to tests; only test files are indexed.)*
- [x] **Find tests from the project's configuration.** A project's configuration says where its
  tests live and which are expensive, and doodlebug finds them from it. A one-time starter
  configuration can be generated from common conventions for the operator to review. *(Flight
  2, Leg 4, owner's decision 2026-12-14: no guessed starter; `dbug init` gives an annotated
  example and the operator writes the globs.)* Changing
  the configuration changes what doodlebug finds, with no change to doodlebug. Queries rank the
  expensive tests by default, and can rank everything on request. A test is identified by a file
  (or file group) plus an optional case name; ranking is per file for now. *(Reworded
  2026-12-13 in the Flight 1 alignment session; it replaced "Find tests without setup".)*
- [x] **Refresh the index cheaply.** After the code changes, refreshing the index takes less time
  than a full rebuild and, once complete, gives the same ranking. A query that arrives before the
  refresh completes answers anyway, and says which tests it ranked on keywords only.
- [x] **Answer an agent's queries.** Given a query from an agent (words, identifiers, paths, or
  diff text the agent chooses to paste), doodlebug returns tests ranked by relevance. It is never
  handed "the change" to interpret. *(Reworded 2026-12-13, Flight 1 alignment session; it
  replaced "Query with a change or with text".)* Each test comes with a reason
  that shows what matched: words, paths or the passage. Results can be cut to a budget (a count
  or a fraction of the suite). The same query is available from the command line, as
  machine-readable output, and as a library call.
- [ ] **Answer fast and offline.** A query from a fresh command answers within 10 seconds at p95
  on the largest benchmark repository, on a laptop CPU, with network access blocked. A test
  enforces the no-network part. (10 s is provisional wiggle room until real data; it may be
  tightened once Flight 2 measures CPU speed.) *(Flight 2, Leg 3, measured on rust, 20 threads,
  CPU, network blocked, N = 50 per cell: fused p95 4.55–5.82 s fully indexed and 7.62–9.03 s
  with 39 tests to re-embed; left at 10 s for the mission debrief to decide.)* *(Mission debrief,
  2026-12-16: partly met. Met on a 20-thread workstation CPU; a laptop CPU was never measured.
  Left at 10 s.)*
- [x] **Combine meaning and keywords by default.** By default the ranking combines keyword matching
  with semantic matching from a small local model. The model is obtained ahead of time, never
  during a query, and is never committed to a repository. Without the model, a query answers
  keyword-only and says so. *(Flight 2 planning, DD4: semantic matching is an optional install,
  `doodlebug[semantic]`; "by default" holds for an install with it, and a plain install answers
  keyword-only and says so. Confirmed by the owner, 2026-12-13.)*
- [ ] **Measure it.** A built-in benchmark scores doodlebug on recorded changes from at least
  three repositories, with real CI failures as targets where available and the replay elsewhere.
  It reports recall at several budgets beside a random baseline and keyword-only, with the number
  of cases. There is no numeric bar to beat in this mission. The numbers are reported as they
  come out. *(Mission debrief, 2026-12-16: not met. The owner closed the mission after Flight 3;
  Flight 4 was not flown. Flight 3 built the record format and library the benchmark would use;
  doodlebug as built has never been scored on the research's 215 real-CI cases.)*
- [ ] **Seal a held-out set.** A held-out set of cases that the research never used is built and
  sealed before any ranking change in this mission. Only its hash is committed. It is scored once,
  against the mission's frozen version, and labelled small if it has fewer than 100 cases.
  *(Mission debrief, 2026-12-16: not met; not built. Only post-2026-12-10 cases qualify, about 20
  existed on 2026-12-16 at about 4 a day.)*
- [ ] **Compare an agent in the loop with a single query.** On development cases, a blind coding
  agent that queries doodlebug as it works is compared with a single query built from the diff.
  The protocol is written before any run (agent, queries allowed, budget, N, repeats). Both arms
  are scored by the same benchmark. The result is reported with N, whichever way it comes out.
  *(Mission debrief, 2026-12-16: not met; Flight 5 was not flown.)*
- [ ] **Describe the tool as built.** The project's design docs describe the tool as built. Stale
  parts of the original framing are marked superseded. *(Mission debrief, 2026-12-16: mostly met.
  `docs/framing.md` is marked superseded; the README, `CLAUDE.md` and `docs/interface.md` describe
  what Flights 1 to 3 built. `docs/interface.md` still points five times at Flights 4 and 5, which
  were not flown; see the mission debrief's Action Items.)*

## Stakeholders

- **The project owner**: wants a tool that addresses the CI bottleneck for fast-moving, agent-driven
  development, and honest numbers on whether it works.
- **Coding agents (the callers)**: need a fast, local, offline query that returns tests with
  reasons they can act on.
- **Teams and software factories (later)**: will need the learned knowledge to be committable and
  safe under parallel work. Those needs shape the design but are out of scope here (see
  Constraints).

## Constraints

- **Returns tests; never runs them.** doodlebug selects and ranks. Running tests is the caller's
  business.
- **Offline at query time.** Nothing on the query path makes a network call, for models or
  anything else. Building an index or downloading a model ahead of time is allowed.
- **Local data.** Caches, models, clones, benchmark cases and runs live outside the project or
  in gitignored locations.
  Model weights are never committed. Snapshot and golden files are never committed.
- **Self-describing index.** The index records its format version and the identity of the model
  that made its vectors. A mismatch causes a rebuild, never a silent mix.
- **CPU-only install.** No GPU-only dependency, and models load without running remote code.
- **Stateless apart from caches.** *(Added 2026-12-13, Flight 1 alignment session.)*
  - Test configuration and results belong to the project, in files whose format doodlebug
    defines. The operator chooses whether to commit results.
  - The model lives apart from the project, in its own repository or location named in
    configuration and pinned to a revision.
  - doodlebug's own data is a cache it can rebuild, kept outside the project by default.
  - doodlebug never runs tests. Its `record` command writes a results file where the operator
    says, from outcomes the operator's runner produced. doodlebug never commits anything.
- **Consumer-free core.** No consumer's paths, commands or conventions are named in the core.
  Ecosystem conventions (how a Ruby or Rust project lays out tests) are general knowledge, not
  consumer specifics.
- **Read-only on other repositories.** doodlebug works on its own clones and never writes into
  another project's working tree or `.git`. Cloned code and CI logs are untrusted data: nothing
  from them is executed. CI history is mined read-only.
- **Evaluation integrity.**
  - The held-out set is sealed (hash only), and no agent tuning the ranking reads it.
  - Selecting agents in the agent study are blind: they work in a clone at the change's commit,
    with no access to case data, failure history or later logs.
  - Results are reported as measured, with N, and small sets are labelled as small.
- **The evidence may overturn defaults.** If the benchmark shows that semantic matching does not
  help, or it cannot meet the speed criterion, the default may switch to keyword-only without
  reopening the mission. The change and its numbers are recorded.
- **Out of scope**:
  - training the model, learning from results, and sharing a model across projects. These are
    an important part of the product, deferred to a later mission. This mission defines the
    results format and builds the `record` command (added 2026-12-13, Flight 1 alignment). It
    also supports a separately hosted model;
  - a committable learning store (events, branch mirroring);
  - flake-aware ranking;
  - fine-tuning;
  - an MCP server or a long-running service;
  - batching and culprit finding;
  - running tests.

## Environment Requirements

- Local toolchain: Python 3.12+, `uv`, and SQLite with full-text search (3.50.4 available here).
- CPU only. The query path must not need a GPU. A GPU is optional and may be used to speed up
  benchmark runs or model preparation.
- Network ahead of time only. It is needed for cloning benchmark repositories, mining CI
  history (read-only, via the GitHub CLI or API), and fetching the embedding model.
- Disk: about 2 GB for benchmark clones (the research clones under `workspaces/` total about
  2 GB), plus the model cache.
- The agent study needs a coding agent that can run headless against a clone, with model access
  for the agent itself (not for doodlebug).

## Open Questions

- [x] **Test scope.** Resolved in the alignment session: expensive tests (as the project's
  configuration defines them) are ranked by default, and everything on request. See
  `docs/interface.md`.
- [x] **Test granularity.** Resolved: a test id is a file (or file group) plus an optional case
  name, and ranking is per file for now.
- [x] **Where the index lives.** Resolved: a content-addressed per-user cache, shared by all
  worktrees and relocatable by config. Refresh is incremental inside each query, and a query
  answers anyway when the index is incomplete.
- [ ] **Query shape versus speed.** Measured in Flight 1: fresh-command p50 of 3.2–5.3 s (B) and
  3.3–4.1 s (A) on CPU. B is the provisional default; Flight 4's benchmark settles it.
  Both are inside the 10-second line. *(Open at close, 2026-12-16: B stays the default, unsettled;
  Flight 4 was not flown.)*
- [ ] **Held-out source.** All 215 real-failure cases and the six replay repositories are
  development data. Options:
  - real-failure cases from after the research cutoff;
  - a repository the research never used.

  The minimum N comes from Flight 4's data work. It may turn out too small to be informative, and
  if so, that will be reported. *(Open at close, 2026-12-16: Flight 4 planning found only
  post-cutoff cases from the same three repositories ready to use, about 20, accruing about 4 a
  day; no set was built.)*
- [ ] **Agent study design.**
  - Which agent runs headless.
  - What iterating adds when the agent already has the diff.
  - How many cases and repeats are needed for a readable result.
  - How to handle the chance that the agent's model has seen these public changes in training.

  Post-cutoff cases help with that last point. Since the alignment session, the agent writes its
  own queries, so the study compares an agent's queries with a single query built from the diff.
  *(Open at close, 2026-12-16: Flight 5 was not flown.)*

## Known Issues

*(none yet)*

## Flights

> **Note:** These are tentative suggestions, not commitments. Flights are planned and created one
> at a time as work progresses. This list will evolve based on discoveries during implementation.

- [x] Flight 1: **Alignment.** A hands-on session to shape the interface with the owner:
  - what an agent asks and what comes back;
  - how reasons read;
  - which tests count (scope and granularity);
  - where the index lives.

  We'll use the research prototypes on real repositories.
- [x] Flight 2: **Index and query.** Build the library and CLI:
  - test discovery;
  - index build and refresh;
  - ranked queries with reasons and budgets;
  - keyword and semantic matching fused by default, fast and offline.

  Since Flight 1 (`docs/interface.md`), it also covers:
  - the project configuration and a starter config *(built as an annotated example; Leg 4)*;
  - the per-user cache, with incremental refresh inside each query and a keyword-only fallback;
  - the pinned model;
  - JSON output.

  Measure CPU speed on the largest repository early. *(Planned 2026-12-13: the results format
  and `dbug record` split off into Flight 3; see `flights/02-index-and-query/flight.md`, DD1.)*
  *(Landed 2026-12-14. The hands-on session added reporting of query terms that matched no
  test and automatic background indexing, off by default; see the flight's "Added in flight".)*
- [x] Flight 3: **Results and record.** Define the results file format (fields, retries, the
  failure tags, how a fix for a failure on main names the breaking commit) and build
  `dbug record` from JUnit XML, with the CI storage recipe. It lands before the benchmark,
  which expresses the real-CI cases as `record` files.
  *(Planned 2026-12-15: four legs, the first splitting `engine.py` as the Flight 2 debrief
  recommended; records live in `.doodlebug/results/` and travel in the PR's branch; see
  `flights/03-results-and-record/flight.md`.)*
- [ ] Flight 4: **Benchmark and held-out set.** *(Not flown. Planning started 2026-12-16 and
  stopped the same day: the owner chose to close the mission after Flight 3. See the mission
  debrief.)*
  - Build the held-out set (new data) and seal it before any ranking change.
  - Port the case building and flake filters from the research into a built-in benchmark.
  - Score doodlebug on the development cases against random and keyword-only.
  - Express the real-CI cases as `record` files.
  - Settle the default query shape (A or B).
  - Score queries written the way an agent writes them, not only diff text.
- [ ] Flight 5: **Agent in the loop.** *(Not flown; mission closed 2026-12-16.)* Write the protocol first. Then, on development cases,
  compare a blind coding agent querying doodlebug as it works with a single query from the diff.
  The agent gets the query interface only, and its permissions are enforced, as in Flight 1's
  trial runs.
- [ ] Flight 6: **Freeze and report.** *(Not flown; mission closed 2026-12-16.)* Freeze the version, score the held-out set once, and
  update the design docs to describe the tool as built.
