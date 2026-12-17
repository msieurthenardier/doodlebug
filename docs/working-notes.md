# Working notes

Where the thinking stands, as it moves. Nothing here is settled; it is a record of the
conversation, not a set of rules. Newer entries come first.

## 2026-12-13: stateless app; project owns tests and results; the model lives apart

Settled for now in `interface.md` (Flight 1 alignment session).

From the Flight 1 alignment session (details in
`missions/01-test-search/flights/01-alignment/flight-log.md`):

- **The output is input to an agent:** JSON, an ordered list of tests cut to a budget, with
  scores and detail per test. A human-readable list is the operator's business.
- **The default is keyword + semantic, improved over time.** The operator can choose otherwise.
- **The value is in the expensive tests.** Unit tests are fast and rarely need selecting.
  Browser and end-to-end tests are the bottleneck when fewer humans test. doodlebug can rank
  everything, but aims at the expensive tests by default.
- **The project's configuration says where tests live and which are expensive.** doodlebug
  doesn't guess. A starter configuration can be generated from conventions. (Flight 2: dropped; `dbug init --print`
  prints an annotated example instead, and `dbug init` writes it with the example entries commented out.)
- **doodlebug is as stateless as possible:**
  - test results live in the project's repository, in a format doodlebug defines; the operator
    chooses whether to commit them;
  - doodlebug finds the right tests and never runs them.
- **The model lives apart from the project,** in its own repository or location named in
  configuration. It can grow large, and operators will not want it in their repository.
  - A future direction: a model trained across projects, in a distributed system, so that likely
    failures can be found in upstream and downstream projects.
  - **Training the model is an important part of the product.** It is out of scope for mission
    01 only.
- **This changes the 2026-12-11 entries below:**
  - Results files are events, owned by the project, uniquely named, so parallel branches merge
    without conflict.
  - The learned model is built from them and kept separately, so there is no committed learned
    state to merge.

## 2026-12-11: learning from every commit, and where the learned file lives

- Idea: every commit is a training example (code changed, tests changed or failed with it). Git
  history is a training set from day one; recorded test outcomes are the one thing git does not
  already hold. A ladder: co-change counts, then a small pretrained code embedding model with a
  per-repo adapter, then (only if needed) a small generative model. Candidates in
  `research_notes/Small code models/models.md`; the replay experiment is planned in
  `research_notes/Time split co-change/plan.md`.
- For teams and software factories the learned knowledge has to live in git, within GitHub-style
  limits (50 MB warning, 100 MB per file, history keeps every version), and must not cause merge
  conflicts under fast agent PRs.
- Shape under discussion: commit only what cannot be rebuilt from the code (learned weights,
  outcomes, a small adapter), as text where possible; rebuild the search index locally. One
  writer (a bot after merge), append-only, keyed by commit; PR branches read the snapshot for
  their merge base. Where it lives: a separate repo, an orphan branch, or git notes in the same
  repo.

## 2026-12-11: parked: Jev as a reranker or teacher

TypeSafe's Jev (hosted, closed, typed decisions with probabilities, launched 2026-09-15) fits a
reranking slot ("is this test relevant to this diff?" over the top ~100 from ranked search);
`jevr` already does BM25, then Jev verification and ranking, for coding agents. Against it: a
paid network call that sends code to a third party, and only self-reported numbers. A way round:
use it at index-build time as a teacher whose judgments are committed or distilled into the local
model. Parked; revisit later.

## 2026-12-11: parallel streams of work: store events, not state

In a software factory many streams run at once and new tests are written all the time. If the
learned knowledge lives in its own repo (or orphan branch), it needs a branching and merging
story behind the scenes. The idea that makes that cheap:

- **Store events, not state.** Each piece of learning is a small immutable record in its own
  uniquely named file, for example `events/<commit-sha>/<run-id>.jsonl`: commit `abc` changed these
  files and tests; PR #412's CI run had these tests fail; test `t` was added in commit `def`.
- **State is computed.** Co-change weights, outcome statistics and any adapter are rebuilt from
  the events, deterministically; they are a cache, never merged and never the source of truth.
- **Merges are unions.** Two streams never write the same file, so merging knowledge branches
  never conflicts. The store can mirror code branches (a learnings branch per code branch, merged
  into the store's main when the code PR merges), or parallel writers can push to one branch and
  rebase without conflicts.
- **New tests need no store.** Each stream's local index is rebuilt from its own checkout, so a
  test written an hour ago is searchable at once by name, imports and strings; it only lacks
  history (the cold-start case).
- **PR-time failures are the richest events.** "This change broke these tests", recorded while a
  stream is in flight, is the most direct signal; record PR CI outcomes, not only `main`.
- **Identity survives rewriting.** Squash merges and rebases change SHAs, so events also carry a
  stable identity (PR number, or a patch id).
- **Abandoned branches**: keep their events or clean them up later; a policy choice.
- **Compaction** is the one single-writer step: a scheduled bot folds old events into a snapshot
  to stay within size limits.

## 2026-12-11: doodlebug as a search engine over a repository's tests

- `the-one` was the spark, not a typical consumer. `goldfinch` shows the variance: its expensive
  tests are markdown behavior specs run by agents, with no runner and no coverage. A survey of
  popular open-source projects is under way (`research_notes/Test suites in popular open source/`).
- The idea: doodlebug is a **search engine**. What it can count on knowing is the codebase; the
  question is how to find the right tests for a change, whatever kind of tests they are.
- An **agent calls it**. Results need not be deterministic; the calling agent does the reasoning
  and can query as often as it likes. doodlebug returns tests; it does not run them.
- **The index is a file**: gitignored, in the repo, built once and refreshed as code changes,
  local to whatever system is calling it. A service running beside it is fine.
- **doodlebug is a library** that can create and use that index (a thin CLI on top).
- Coverage and failure history, where a consumer has them, look like optional extras rather than
  the basis.

Open: how tests are linked to code from the codebase alone (names, imports, shared strings such
as routes, selectors, error codes and messages, fixtures, CI path rules); how an agent queries
the index; how any of this is measured across more than one consumer.
