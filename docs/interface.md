# doodlebug interface: current thinking

This began as the thinking from the Flight 1 alignment session (2026-12-13) and was updated at
Flight 2's landing (2026-12-14) with what that flight built and settled. It can still change.
Nothing here is a rule; where something is undecided it says so, and the open questions are
collected at the end. The README describes the tool as built. The reasoning behind each point is in
`missions/01-test-search/flights/01-alignment/flight-log.md` (the Leg 3 entries), and the
earlier thinking is in `docs/working-notes.md`.

Workflow diagram (private page): https://claude.ai/artifact/UhxN9H3WZf8AjRLT7X2pve
(a private artifact; it is visible only to its owner unless shared).

## doodlebug is a search tool: a query in, ranked tests out

**Decision.** One operation: the agent sends a query, doodlebug returns ranked tests. The agent
writes the queries (words, identifiers, file paths, or pasted diff text if it chooses). doodlebug
is never handed "the change" and does not interpret a diff. It never runs tests, never advises a
full run, and has no smoke set. Those are the agent's and the operator's business.

**Reason.** The owner's restatement: "we're just a search tool: give me the tests for (search
query)". Keeping the contract to one operation keeps the product small and testable, and leaves
judgment (what changed, how much to run) with the agent that can see the change.

**What we saw.** Three headless agent runs (anecdote, N=3, no score claimed) chose to send the
range plus a text query; one agent judged its text query better than the range ranking. For a
no-code change (a dependency bump) the agent probably would not call at all; if it does,
doodlebug has no basis to rank and says so and why, nothing more.

The Flight 1 sketch had `--commit` and `--range` modes. The sketch was deleted at Flight 2's
landing (it is in git history, last present at `dab89c1`); they were never the product interface.
Future agent runs should use the query-only interface (the N=3 runs were pointed at
`--range`).

## The output is JSON for the agent

**Decision.** JSON: an ordered list of tests cut to a budget. Per test:

- test id, rank, score;
- the rank each ranker gave it (keyword, semantic);
- matched terms;
- the best-matching passage;
- a short reason it was returned.

Plus query metadata, and notes such as "N of M tests have no vectors yet and were ranked on
keywords only; run `dbug index` to build them" (see Refresh). The schema is `doodlebug.query/1`;
`--compact` keeps only id, rank and score per test. Errors are a JSON `error` with exit code 2.

**Query terms that matched no test.** The query terms are the identifiers of 5 or more characters
and the string literals the keyword ranker uses (case-sensitive; shorter words and keywords are not
terms). A term is matched when some test in scope contains it (document frequency over the scope
above 0). An identifier no test contains still counts as matched when one of its words (camelCase
and snake_case parts) is a path word that scored for some test; literals are matched by presence
only. In the JSON (`query.unmatched_terms`, each test's `matched_terms` and its `reason`) a literal
is shown as its quoted text in full (`"Locked"`, the JSON string `"\"Locked\""`); the internal `L:` key
never appears. `query.term_count`, `query.unmatched_count` (the true count) and `query.unmatched_terms`
(sorted, at most 50) are always present, 0, 0 and `[]` for an empty scope or a query with nothing
to search. Free-text queries also get a note, "N of M query terms matched no test: a, b, c" (the
first 10, then an ellipsis; literals quoted, cut at 40 characters); diff queries get the JSON only.
When no term matched and no path word scored, the note says so instead ("nothing in the query
matched any test; ranked on meaning alone", or "...; the order is arbitrary" without vectors). Printing a
human-readable list is the operator's business, not doodlebug's.

**Reason.** The consumer is an agent. It can read detail and decide; a person reads a log the
operator chooses to print.

**What we saw.** The three agents asked for: a one-line explanation per result, compact output
(path and score), no progress-bar noise on stderr, test files the change itself edits ranked at
the top, a filter to browser and end-to-end tests, and a dependency or coverage signal (for
example Go backend changes mapped to the e2e tests that exercise them). The first four fit the
output above; the last two are covered under "Which tests" and are open.

## Ranking: keyword plus semantic by default

**Decision.** The default is keyword + semantic, improved over time. The operator can opt into
keyword-only (`--keyword-only`, or `[query] mode = "keyword"`); that also happens by itself, with
a note saying why, when the optional `semantic` extra or the model is missing or no vectors exist
yet. The semantic part is an optional install (`pip install ".[semantic]"`); the core imports and
answers keyword-only without it. The default result budget is 20 tests (`--budget N|P%`, or
`[query] budget`). The query shape (B, per-file pieces of a change, versus A) is
provisional until the measurement track's benchmark settles it on the full case set. This applies to
change-shaped queries; a free-text query is one query either way.

**Reason.** Semantic search catches tests with no shared vocabulary; keyword search is fast and
predictable. Neither wins everywhere.

**What we saw** (real-CI failures, 8 changes per repository, anecdote):

- semantic helped on discourse;
- semantic was mixed or worse than keyword-only on grafana;
- nothing ranked next.js well;
- shape A was as good or better on grafana and worse on discourse and next.js.

Cost, on a CPU-only workstation (10 threads, one warm run each, tier scope): a keyword-only
query took 0.15 s, mostly process start-up and git. A default query took 2.5 to 4.6 s on the
first repository. Across six repositories the p50 was 3.2–5.3 s with per-file query pieces
(shape B) and 3.3–4.1 s with one short query (shape A); the slowest single run was 5.58 s,
of which about 2.2 s is imports and model load; encoding adds more as a change touches more
files. Device note: vectors built on a GPU (bf16) and on a CPU (fp32) agree closely (minimum
cosine 0.99992 over 4,256 passages), but the top-10 order is not stable under the swap: it
changed for 1 to 4 of 5 queries per repository in a stress check, because the differences
are near-ties. Treat a device change as a rebuild, not as interchangeable.

## Which tests: the project's configuration decides

**Decision.**

- The project's configuration says where the tests live and which kinds are expensive.
  doodlebug does not guess. It is a TOML file, `doodlebug.toml`, at the working tree's root (or
  `--config PATH`, or `DOODLEBUG_CONFIG`); it is never read from a `--rev` tree and cannot set the
  cache location. Each `[[tests]]` entry has `paths` (git pathspec globs), `exclude`, `expensive`
  and `siblings`; optional `[model]`, `[query]` and `[index]` tables hold the rest (see the README
  and `dbug init --print`).
- Expensive tests are ranked by default. Everything can be ranked on request.
- `dbug init` does not guess from the repository: `--print` shows an annotated example
  configuration, and `dbug init` writes it with its example `[[tests]]` entries commented out for
  the project to replace. A config with no `[[tests]]` fails with a clear error.
- A test id is a file (or file group) plus an optional case name. Ranking is per file for now.

**Reason.** The owner's view: unit tests are fast and rarely need selecting (5,000 unit tests
run asynchronously in 5 to 10 minutes). Browser and end-to-end tests are the bottleneck when
fewer humans test, and that is where selection pays.

**What we saw.** In the broad scope, unit tests (`insecure_exchanger.go` to
`insecure_exchanger_test.go`) took the top ranks and pushed the expensive tests out of small
budgets. A convention rule also counted a `*_test.py` file inside the source tree, the kind of
miss a project's configuration removes.

Only test files are indexed, which keeps the corpus small (tier scope: 100 to about 20,000
tests per repository, 0.33M to 6.1M tokens for the first tree).

## Where things live

**Decision.**

- **The project owns** its configuration and its results files, in its own repository. The
  operator decides what is committed.
- **The model lives in its own repository**, named in the project's configuration (`[model]
  repo` and `revision`) and pinned by an exact revision (a commit, 40 or 64 hex characters, in the
  model's repository). Without a `[model]` table the built-in pin is used:
  `ibm-granite/granite-embedding-small-english-r2` at
  `2ab6fa8ea2d674564defd37171ae19079b864b33`. Bumping the pin is an ordinary, reviewable edit by a
  person or a bot, never by doodlebug. The project's commit then pins code, tests and model
  together. `dbug model fetch` downloads exactly that revision (safetensors weights, config and
  tokenizer files) into the Hugging Face cache; it is the only command that uses the network, and
  every other command loads the model from the local cache only.
- **doodlebug owns only a rebuildable, content-addressed cache**: one SQLite file per user
  (`doodlebug-cache-v2.sqlite`) under `$DOODLEBUG_CACHE`, else `$XDG_CACHE_HOME/doodlebug`, else
  `~/.cache/doodlebug`. Keyword entries are keyed by git blob id; vectors by blob, model,
  revision, chunking, device and dtype. The key is internal to the cache and is not in the
  config. The cache is safe to delete at any time.

**Reason.** The model can grow large and operators will not want it in their repository.
Keeping doodlebug stateless apart from a cache means it never holds the only copy of anything.
A future direction, out of scope for mission 01: a model trained across projects so that likely
failures can be found in upstream and downstream projects.

The configuration as built (Flight 2); the results location is not designed yet (Flight 3):

```toml
version = 1

[[tests]]
paths = ["tests/browser/**/*.py", "e2e/**/*.spec.ts"]
expensive = true

[[tests]]
paths = ["tests/unit/**/test_*.py"]

[model]                      # optional; defaults to the built-in pin
repo = "ibm-granite/granite-embedding-small-english-r2"
revision = "2ab6fa8ea2d674564defd37171ae19079b864b33"   # exact commit, bumped by a reviewed edit
```

## Cache and deployment

**Decision.**

- **Mission 1 is local-first:** a developer's workstation, and containers or CI with a cache
  that can be mounted, restored or synced.
- The cache is per user, shared by all worktrees and clones of a project, and is relocated with
  `DOODLEBUG_CACHE` (never by the project's configuration, so a cloned repository cannot direct
  doodlebug's writes). If it cannot be written, queries still answer and say so.
- **Enterprise, later:** probably a service the team runs, over the same cache with a shared
  tier.

**Consequence to resolve then.** The rule "offline at selection time" in `CLAUDE.md` is written
for a local tool. An agent calling a hosted service makes a network call by definition. A local
warm process keeps the rule intact; the wording will need revisiting if a hosted service is
built.

**What we saw.** Per-tree vectors are modest: 15 to 146 MB per repository for the broad scope
across ten trees, 71 to 325 MB per repository in total, in the Flight 1 sketch's per-revision layout (the sketch is deleted; the product's cache is
content-addressed by blob and shares unchanged tests across trees).

## Refresh: incremental inside every query, never block

**Decision.**

- Every query refreshes the index incrementally, within a time budget. Only test files are
  indexed, so only new or changed tests need work. Uncommitted edits are included. The budget is
  3 seconds by default (`--refresh-budget SECONDS`, or `[query] refresh_budget`; 0 means none)
  and bounds the time a query spends embedding tests that lack vectors, best keyword matches
  first. Keyword entries for new tests are always made.
- If the refresh cannot finish, the query answers anyway. Tests without vectors rank on keywords
  only; the JSON reports how many and hints `dbug index`. With no index at all, the whole answer
  is keyword-only and says so.
- A query never blocks on a cold build. `dbug index` does cold builds and prewarming.
- **Automatic background indexing is opt-in** (off by default). With `[index] auto = true` in
  `doodlebug.toml`, or `DOODLEBUG_AUTO_INDEX=1` (the variable wins; `0` turns it off, any other
  value is an error, exit 2, even with `--keyword-only`), a `dbug query` that finds the tests
  without vectors (`none` or `partial`, after its own refresh) starts one detached `dbug index`
  for the same repository, tree, scope and config, and answers at once. `--keyword-only` and
  `[query] mode = "keyword"` never start one, nor does `dbug index` or the library's `search()`
  (only the CLI passes the hook that spawns). Nothing is started unless the `semantic` extra is
  installed, the pinned model is already in the local cache (nothing is fetched) and the doodlebug
  cache is writable. The build runs at lowered priority with half the cores, offline, in its own
  session; its output goes to a log under the cache's `auto/` directory (with a lock and a state
  file there; the lock is held by the child for its life and is the only thing that means
  "running"). One build runs per key at a time, and a build that failed, was killed, never
  finished, or finished cleanly without adding any vectors is not retried for 10 minutes (a
  clean build that did add vectors clears the wait). POSIX only; elsewhere the switch is a no-op that
  says so in `notes`. Some agent sandboxes kill child processes when a call ends: the state file
  then shows a failed run, and `dbug index` remains the reliable path.
  The answer says what happened. `index.background` (additive to `doodlebug.query/1`, no schema
  bump) is `"started"`, `"running"`, `"cooling_down"` or `null`. While a build is started or
  running, the "run `dbug index`" notes become "vectors are being built in the background; ranked
  on keywords only" (`none`; "...built with another model or settings; being rebuilt in the
  background" when the old vectors belong to another key) or "...; the rest are being built in the
  background" (`partial`); `cooling_down` keeps the "run `dbug index`" note and adds "the last
  background build failed or made no progress; see <log>". `dbug status` (still read-only: it probes the lock without
  creating anything) reports `background: {"state": "running" | "cooling_down" | "idle",
  "log": <path or null>}`.

**Reason.** A stale or partial answer that says so is more useful to an agent than a wait, and
the incremental cost is small because the corpus is only the tests.

**What we saw.** Cold builds are the cost to avoid. Measured on a GPU (bf16), a tier-scope build
of ten trees took 10 to 158 s per repository. On a CPU, the one measured build (the-one, tier,
4.6 MB, 3,430 passages, 1.66M tokens) took 543 s. Estimates from sampled throughput, not
builds, put CPU first builds in the tier scope at about 2 to 35 minutes, and in the broad scope
at 15 to 91 minutes (grafana, 17M tokens, the worst). Throughput on a CPU was about 3,000 to
3,900 tokens per second at 10 threads.

## Results and training: two flows

**Decision.**

- **Selection** is getting the tests to run: queries, on any branch, at any time.
- **Training** submits results to the model, from one branch only (main), after code and new
  tests merge. The lag is acceptable.
- The agent runs all of its own new and changed tests itself. doodlebug ranks the merged corpus
  for the rest of the budget.
- **The training unit is the merged change** (the squash commit), not individual branch
  commits. Operators will not keep one run per commit, and squash merges are common.
- Labels, two kinds:
  - free, from main's history: tests added or edited with the code in the merged change. With
    TDD these are tests written to fail first, likely exceptional training data;
  - recorded: existing tests that failed at any point during the PR, keyed by PR or branch, not
    commit. Branch failures are the critical training data.
- **`record`** writes one results file per CI run, keyed by PR or branch. It reads the runner's
  output (JUnit XML first) and lists failed tests with retries and duration. An agent or person
  tags each failure with `dbug tag` from {`real`, `flaky`, `broken_base`, `infra`}, default
  `unknown`, with a one-line reason; tags can be added or changed after triage. A `flaky` tag is
  verified when its recorded attempts hold both a failure and a pass, claimed otherwise; the trainer trusts verified
  tags more.
- Tag use: `real` becomes a selection label; `flaky` is excluded from selection training and
  feeds a flake model; `broken_base` and `infra` are dropped.
- doodlebug writes files only. The operator's CI stores and commits them (the recipe, with a
  GitHub Actions example, is [ci-recipe.md](ci-recipe.md)); doodlebug needs no git write access.
- `record` and `tag` are built in mission 1 (Flight 3). Training, linking records to squash
  commits through the PR number, flake analysis and cross-project models are a later mission, and
  important to the product.

### `dbug record`

`dbug record JUNIT... --key pr:N|branch:NAME --run-id ID [--attempt N] [--url URL] [--commit REV]
[--tested-commit REV] [--target BRANCH] [--out DIR]` reads JUnit XML (untrusted: no DOCTYPE,
capped sizes), maps each test case to a test id by unique path suffix at the `--commit` tree, and
merges the run's failures into its record file, one JSON file per run. It prints a summary
(`written`, `attempt`, `counts`, `mapped`, `unmapped`, `ambiguous`, `notes`). A green first run
writes nothing. A re-run is another `--attempt` of the same run id; the same input again is a
no-op. It reads git offline, never opens the cache and never loads the model.

### `dbug tag`

`dbug tag RECORD TEST --as real|flaky|broken_base|infra|unknown [--reason TEXT] [--case NAME]
[--class NAME] [--file PATH] [--broken-by COMMIT]` sets the tag of the entries whose `id` is
`TEST` in the record file `RECORD`. It needs no config, repository or cache.

- `TEST` is matched exactly. `-` means the entries with no id (unmapped); then one of `--case`,
  `--class` and `--file` is required and exactly one entry must match.
- `--case`, `--class` and `--file` narrow on the raw identity; `--case=` (empty) means "is null".
  A value that starts with `-` must use the `=` form (`--case=-x`).
- Without narrowing, every entry with that id is tagged: a file-level id often covers several
  cases.
- `--broken-by` (40 or 64 hex, with `--as real` only) names the commit that broke the test; it
  is kept when a `real` entry is tagged `real` again, and cleared when the tag changes.
- `--reason` is one line, at most 200 characters. When the tag changes and `--reason` is omitted,
  the reason is cleared. `--as unknown` clears the reason and the commit.
- A `flaky` tag is **verified** when the entry's results hold both a pass and a failure (within one
  attempt or across attempts); the output says how many flaky tags are claimed only.
- No match, or several unmapped matches, is an error (exit 2) with `candidates` (up to 20
  identities) and `total` next to `error`.

The file is written atomically and deterministically; keys `tag` does not know are kept.

### The record format

`doodlebug.record/1` is one JSON file per CI run, kept in `.doodlebug/results/` or `[results]
dir` and named from its key and run id. An attempt is one CI run of the same run id (a re-run).
Each entry is one test identity (`class`, `case`, `file`) that failed or errored in any attempt,
with its `outcomes` per attempt. `id` is the mapped test (or null), `tag` is one of `unknown`,
`real`, `flaky`, `broken_base`, `infra`, and `verified` is derived: true or false for `flaky`,
null otherwise. Failure messages and output are never recorded.

```json
{
  "schema": "doodlebug.record/1",
  "created_by": "doodlebug 0.0.1",
  "key": {
    "pr": 42
  },
  "run": {
    "id": "9001",
    "url": "https://ci.example.org/runs/9001"
  },
  "commit": "1f3a5c7e9b0d2f4a6c8e0b1d3f5a7c9e1b3d5f70",
  "tree": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "target": "main",
  "base": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
  "created": "2026-01-02T03:04:05Z",
  "attempts": [
    {
      "n": 1,
      "source": "junit",
      "tested_commit": "cccccccccccccccccccccccccccccccccccccccc",
      "files": [
        "junit-1.xml"
      ],
      "digest": "ab12",
      "counts": {
        "cases": 2,
        "passed": 1,
        "failed": 1,
        "errors": 0,
        "skipped": 0,
        "flaky": 1,
        "unmapped": 0,
        "truncated": 0
      }
    }
  ],
  "tests": [
    {
      "id": "tests/e2e/test_cart.py",
      "class": null,
      "case": "test_checkout_total",
      "file": "tests/e2e/test_cart.py",
      "expensive": true,
      "outcomes": [
        {
          "attempt": 1,
          "results": [
            "failed",
            "passed"
          ]
        }
      ],
      "duration": 4.5,
      "tag": "flaky",
      "reason": "passed on retry",
      "verified": true,
      "broken_by": null
    },
    {
      "id": "tests/e2e/test_login.py",
      "class": null,
      "case": "test_login",
      "file": "tests/e2e/test_login.py",
      "expensive": true,
      "outcomes": [
        {
          "attempt": 1,
          "results": [
            "failed"
          ]
        }
      ],
      "duration": 1.0,
      "tag": "unknown",
      "reason": null,
      "verified": null,
      "broken_by": null
    }
  ]
}
```

### Compatibility

The rule is the same for `doodlebug.record/1` and `doodlebug.query/1`. Within a schema's major
version:

- keys may be added, optional, at any level; readers ignore keys they do not know;
- an existing key never changes its meaning, type or rendering, and is never removed;
- an enumerated field never gains a value (`tag`, `outcomes`, `index.vectors`, the `background`
  states).

Anything else bumps the number. doodlebug reads every record version it has written; `record`
and `tag` refuse a record of a higher major version, and keep the keys they do not know, at
every level, after the known ones in sorted order. `doodlebug.query/1`'s H2 rendering change
(Flight 2) was the last change made before this rule. An older doodlebug rejects a
`doodlebug.toml` with a `[results]` table, which is the config's own strictness.

### Where files live

`dbug init` creates `.doodlebug/results/` with a README (the directory is always that path; it
does not read `[results] dir`). `[results] dir` in `doodlebug.toml` names another directory,
relative to the repository root and inside it. The records are committed in the pull request's
branch and land with its merge. In doodlebug's own repository `.doodlebug/` is gitignored; a
project that commits records must not ignore its results directory. The CI recipe, with the
runner settings, the GitHub Actions workflow, re-runs, failures on `main` and its limits, is
[ci-recipe.md](ci-recipe.md).

**Training runs on main, one merged commit at a time.** Under squash merges a main commit is a
merged PR, so each commit on main is one training example: its diff, the tests added or edited
with it, and the failures recorded during its PR.

**Failures on main are not our concern, and they feed back on their own.** Whether and how often
main runs the full suite is the operator's choice. When a test fails on main, the fix goes
through a new branch, where the agent triages the failure and tags it like any other (`real`,
`flaky`, and so on). Because main's history is stable, the record can also name the main commit
that broke the test. That gives the trainer two examples: the breaking commit paired with the
test it broke, which is a test selection missed and the strongest label there is, and the fix
commit paired with the same test. How the breaking commit is identified is the agent's or
operator's business; doodlebug only records it.

Considered and superseded in the session: results attached per commit, git notes, unique run
refs, and a merge-time `collect` step.

The benchmark (the asynchronous measurement track) should express the real-CI cases as `record`
files.

## Agent access: `dbug mcp`

`dbug mcp [--repo PATH] [--config PATH]` serves two tools over MCP on stdio (the `mcp` extra):

- `search_tests` takes the arguments of `dbug query` (`query`, `budget`, `all`, `rev`, `shape`,
  `compact`, `keyword_only`, `refresh_budget`) and an optional `repo`. It returns the same JSON
  as `dbug query`.
- `index_status` is read-only and returns the same JSON as `dbug status`.

The server's working directory decides the default repository; `--repo` fixes it. The server is
offline like every query. An error (a bad argument, a missing config, a missing repository) comes
back as a tool result with `is_error` set and a JSON body, not as a crash. The server never
writes into the repository.

## Open questions

Settled in Flight 2 and moved into the sections above: the configuration file format and its
keys (`doodlebug.toml`, see "Which tests"), the default result budget (20) and the refresh budget
(3 s, bounding embedding in a query, see "Refresh"), the model pin and how it is fetched, the
cache's location and format, the keyword-only fallback and optional semantic install, automatic
background indexing, and `dbug init`. Settled in Flight 3: the results file schema (retries,
attempts, tags, compatibility, how a fix names the breaking commit) and where results are stored
(see "Results and training").

- The default query shape (A or B), pending the measurement track's benchmark on the full case set.
- How test classes or cost are declared beyond the `expensive` flag on a `[[tests]]` entry (a
  tier or a measured duration), if the flag proves too coarse.
- How the hosted-service case squares with "offline at selection time".
- Test ids below the file level: how a case name is addressed, and when ranking per case pays.
- Whether doodlebug offers a dependency or coverage signal (backend change to the e2e tests that
  exercise it); the agents asked for one.
- The benchmark that measures all of this (the asynchronous measurement track) and the agent
  runs on the query-only interface (future work; Mission 01 closed without them).
