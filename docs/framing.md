# Framing, measure and first plan

> **Superseded in large part (2026-12-13).** This is the original framing from 2026-12-10, kept for
> history. The current design is in [interface.md](interface.md), and the reasoning is in
> [working-notes.md](working-notes.md). In particular, these no longer hold:
> - selection built on recorded per-test coverage and consumer adapters;
> - the agent "briefing" doodlebug about its change;
> - an SQLite vector store and injected-fault evaluation as the main measure.
>
> doodlebug is now a search tool: the agent sends queries, and the project's configuration says
> where its tests live. Where this file and `interface.md` disagree, `interface.md` wins.

Agreed with the operator on 2026-12-10, before any selection code was written. Later changes to
anything here are recorded as decisions, not edited in silently.

## The problem

A consumer repository has a large suite of **expensive tests** (browser tests, end-to-end tests,
anything that costs seconds a test), and a quick gate that can afford only a **budget** of them
before an AI coding agent signals that a change is done. A full run before merge stays the safety
net; the quick gate is an early warning. The question is which tests fill the budget.

Selection is ranking under a hard budget. Three kinds of evidence are available, and they are
good at different things:

| Evidence | Recall | Precision on a broad change | Grain |
|---|---|---|---|
| Recorded per-test coverage | high: the failing tests are usually in the pool | poor: a broad change makes thousands of candidates | test function |
| The agent's knowledge of the change | good at file level | good | file, more than function |
| Failure history | sparse in practice | - | - |

So **coverage supplies the candidates and the agent's evidence orders them**, rather than the
agent being given a separate share of slots. Off-coverage tests enter only on the agent's word.

### The spark (not a basis)

The idea came from `the-one`, whose gate turns one plain sentence from the agent into 30 query
slots and catches 2 of 10 known failures on a broad change. A quick sanity check there showed
the agent's keyword queries and named files moving the right tests a long way (right file for 6
of 10; the 5 target files held only 33 tests). doodlebug reuses none of `the-one`'s code, stores
or design; `the-one` is a test bed and the first consumer, and the hope is that doodlebug
replaces its gate selection.

## The measure

- **Primary: bugs caught against test time spent, shown as a curve, with no target set.** For
  each case (one injected fault), a selection catches the bug when it includes at least one test
  that fails because of it. Each run reports bugs caught at several budgets (25, 50, 100, 200
  tests and the full suite) against the browser or test seconds those selections cost.
- **Also reported:** the share of failing tests selected; selection wall time (must be seconds);
  the agent's own time and turns.
- A "right" ratio is not decided. If one emerges from the curves, the operator draws the line
  then.

## The evaluation

The real failure history of the first test bed holds one catch event, so a held-out set cannot
come from history. It comes from **injected faults in real changes**:

1. Pick real first-parent changes of the broad kind (10 or more source files), each in a clone
   at that commit.
2. Inject one fault in a function the change touched. An agent that never selects tests writes
   realistic faults (a stale call site, a wrong test id or selector, a dropped listener, a missing
   `await`, a flipped condition, state not reset); classic mutation operators are the fallback.
3. Find the true failures by running the covered tests with the fault and without it, confirming
   each failure twice to rule out flakes. Faults no test catches are dropped.
4. Choosing which tests to run from coverage favors the coverage evidence, so a sample of faults
   gets a full run to measure how often the failing tests fall outside coverage.
5. **Blind selecting agents**: a clone at the faulty commit, no access to doodlebug's case data,
   the consumer's history or later logs; a fixed model and prompt; several runs per case to see
   variance.
6. **Split**: a development set for tuning and a sealed held-out set. The held-out cases live
   outside any agent's reach and only their hash is committed. The held-out set is scored once
   per frozen version, paired against the baselines.
7. **Baselines** measured before any tuning: coverage only, search only, random, an oracle that
   picks the target files, and the consumer's current gate where one exists.
8. **Real cases collected forward**: when a full run fails a test that the quick gate left out,
   that is a real miss, and it joins the held-out set.

Cost: about a few minutes of test time per injected fault (8 to 15 overnight hours for 50 to 100
faults at the consumer's lane limit), plus Claude usage for the fault-writing agent and the blind
selecting agents.

## The design (first cut)

- **Interface: a CLI with JSON in and out, plus a Python library.** Agents call CLIs through a
  shell reliably, no server has to be running, and the plan file stays on record. An MCP wrapper
  can follow.
  - `doodlebug brief`: the floor, the budget and the coverage pool rolled up by file (candidate
    tests, the changed functions they ran, their group or lane).
  - `doodlebug pick --plan plan.json`: the agent's plan (files with reasons, tests with reasons,
    several keyword queries, optional risk areas). Unresolvable names get nearest-match
    suggestions, never a silent drop. Writes the consumer's selection file and shows the next
    candidates below the cut so the agent can swap. One pass must work well on its own.
- **Combining:** the floor, then the change's own edited tests, then **one fused ranking** (rank
  fusion over coverage weighted toward narrow functions, named tests, named files and each
  query's ranking). No per-query slots. A per-file limit on each pass keeps picks spread; a small
  named file may be taken whole. Weights are tuned on the development set only.
- **Retrieval:** a rich description per test (name, docstrings, routes, test ids, helpers called,
  locators, and the app-side function names it is specific to, from coverage), searched with
  word matching and a small offline embedding model together. *(Refined by D2.)*
- **Storage: one SQLite file** (FTS5 for word search, `sqlite-vec` for vectors) holding tests,
  descriptions, coverage, runs and the search index, in doodlebug's own data directory.
  *(Vectors: superseded by D2.)*
- **Generality:** the unit is "an expensive test with recorded coverage". A consumer adapter
  lists tests, runs a selection, records per-test coverage (Python per-test contexts, browser JS
  coverage, server subprocess coverage) and names its app code and floor.

## Test beds

| Project | Expensive tests | Role |
|---|---|---|
| `the-one` | ~2,500 Playwright tests (pytest), about an hour | main test bed, first consumer |
| a private Python project | ~13,800 Python test functions; its end-to-end tests are the slow ones | generality: non-browser expensive tests, little coverage history |
| three small private projects | a few TypeScript Playwright specs each | adapter smoke checks for a Node runner only |

## First plan

1. **Scaffold** (this commit): the package, the CLI entry point, `.gitignore` covering data,
   clones, eval data and snapshots from day one.
2. **The `the-one` adapter**: the test list and test text from source with doodlebug's own
   extractor; per-test coverage recorded through `the-one`'s runner into doodlebug's database.
3. **Evaluation harness**: injected faults and their true-failure runs, the split, the
   baselines, the bugs-caught against test-time curve.
4. **Selector**: `brief` and `pick`, the fused ranking, the combined search.
5. **Blind-agent rounds**: development set, then one scored held-out run.
6. **adapter for a second, non-browser consumer** as the generality check, before any work to make `the-one`'s gate
   call doodlebug.

## Decisions

Changes to the framing above, recorded with their date and grounds. The evidence behind D1 to D6
is the literature review in [`reports/Test selection for fast CI.md`](reports/Test%20selection%20for%20fast%20CI.md)
(notes in `research_notes/`). Where that report draws a design implication it is an inference,
not a measured result; each decision below is a hypothesis the development set confirms or
rejects.

### D1 (2026-12-10): one ranking, used at three stages

The target is "the right tests at the right time" for a fast stream of agent PRs, not only a
quick gate before the agent says it is done. No organisation in the record runs a multi-hour
suite per change before merge; the documented pattern is a small ranked check per change, the
full suite once per batch or time window, and flake-aware culprit finding. doodlebug's ranking
is designed to serve all three: (1) the per-change quick gate, (2) the order of the batched full
run so failures surface early, (3) priors for which change in a failed batch broke it. The quick
gate's job is fast feedback to the agent and a higher pass rate into the batched run; the full
run stays the safety net. Building the batching and culprit-finding machinery itself is not yet
scheduled; when it enters is a mission decision.

### D2 (2026-12-10): retrieval is fused lexical and embedding search, measured, no LLM at selection

- **Lexical:** FTS5 BM25 with identifiers split into words (`camelCase`, `snake_case`, test ids,
  selectors) and whole-file or symbol context in queries, so short queries do not tie at zero.
- **Embeddings:** a small code embedding model (about 137M parameters, run on CPU, downloaded
  ahead of time), fused with the lexical ranking by reciprocal-rank fusion. It must earn its
  place on the development set; which model is chosen there.
- **Vectors** are stored as blobs in the same SQLite file and scored by brute force: at a few
  thousand to tens of thousands of tests that takes milliseconds. `sqlite-vec` is dropped.
- **No LLM on the selection path.** The coding agent's own plan (intent, named files and tests,
  queries) is the query; the LLM's work happens before selection, at no selection-time cost.

### D3 (2026-12-10): the graph is a recorded test-to-code map, not a model of the codebase

- **Required:** a map from each test to the code it ran, recorded across processes (server
  per-test coverage, browser JS coverage, and where possible file access for templates, CSS and
  configuration). Recorded during full or batched runs and refreshed by every run, never on the
  selection path. Code that every test runs (startup, layout) is down-weighted so it does not
  flood the candidate pool.
- **Useful, as ranking features only:** a shallow static graph (route to handler, template to
  view, imports), one hop with decaying weights. It ranks; it never excludes a test.
- **Deferred:** a test-to-test graph (co-failure, co-change) until history exists.

### D4 (2026-12-10): non-code changes have their own channels

CSS, template, selector and test-id strings in a diff are matched textually against test
sources and against recorded CSS or template coverage. Configuration, fixture and dependency
changes widen the budget or raise a flag; they are never passed silently.

### D5 (2026-12-10): always-run slots, and history as it accrues

New, changed and recently failed tests are always selected (alongside the floor). De-flaked
failure history and co-change signals are blended in as they accumulate.

### D6 (2026-12-10): evaluation additions

- Baselines add **lexical only** and, once history exists, a **simple history heuristic**, next
  to coverage only, random, the target-file oracle and the consumer's current gate.
- Results are reported as both change-level recall (bug caught) and test-level recall (share of
  failing tests selected); the two are not comparable and are labelled.
- A flaky failure never counts as a catch: every true failure is confirmed twice with the fault
  and passing without it.
- Injected faults prefer realistic agent-written faults, with equivalent faults filtered out.
  Rankings of techniques can differ between injected and real faults, so real misses caught by
  the full run join the held-out set as they appear.

## Name

A doodlebug is American slang for a dowsing rod (also the gadgets early oil prospectors used),
and an antlion larva that digs a pit and waits for bugs to fall in. Checked 2026-12-10: the PyPI
name is free; npm `doodlebug` is an unrelated 2016 joke package; no testing tool uses the name.
The command is installed under two names, `doodlebug` and the short `dbug` (the same program).
