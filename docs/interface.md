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
# use = "auto"               # or "trained" or "stock" (see "Which model searches use")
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

`dbug record JUNIT... [--key pr:N|branch:NAME|commit:SHA] [--run-id ID] [--attempt N] [--url URL]
[--label TEXT] [--selection=ARG]... [--commit REV] [--tested-commit REV] [--target BRANCH]
[--state FILE] [--complete] [--out DIR]` reads JUnit XML
(untrusted: no DOCTYPE, capped sizes), maps each test case to a test id by unique path suffix at
the **tested state** (see below: the `--state` file's test set, else the working tree now, or
the `--commit` tree when that is not HEAD), and merges the run into its record file, one JSON file
per run: which tests ran, and the failures, with the state and the change the run tested. It
prints a summary (`written`, `attempt`, `counts`, `mapped`, `unmapped`, `ambiguous`, `notes`,
`state`, `change`, `seconds`). A run with no failures is recorded too; only input with no test
cases at all writes nothing. A re-run is another `--attempt` of the same run id; the same input
again is a no-op. It reads git offline, never opens the cache database and never loads the model.

A local run needs no `--key` or `--run-id`. The default key is `branch:<current branch>` when
`--commit` is HEAD and HEAD is on a branch, and `commit:<the commit>` otherwise (a detached
HEAD, or another `--commit`). The default run id is a UTC time and 8 random hex characters, so
each call writes its own file. CI passes both, as before.

`--label TEXT` says which run is which (`agent:developer`, `runner`, `ci`): it is `run.label`.
Without it the label is `$DOODLEBUG_RUN_LABEL`, else `ci` when `$CI` is `1`, `true`, `yes` or
`on`, else null. A label is 1 to 64 characters of `A-Z a-z 0-9 . _ : / -`, not starting with `/`; an invalid one is
dropped with a note, never an error. `--selection=ARG` (repeatable; write `=` so a value like `-k`
is not read as an option) stores the arguments that chose the tests as `run.selection`, at most 32
entries of 200 characters, each replaced by `<withheld>` when it looks like a credential; without
it `run.selection` is null. Both are set when the record is created (the first attempt).

With no `--state`, the tested state is captured when `record` runs, and a note says so ("the tested
state was captured after the run, not before"). With `--commit` naming a commit other than HEAD
(CI, where there is no working tree to read), the state is that commit's tree. A state file that
is missing, unreadable, over 8 MB, tampered (its diff does not hash to its hash, or does not parse,
or a file in it is withheld by the rules below), from another repository or worktree, more than 24
hours old, or for another commit than an explicit `--commit` or another target than an explicit
`--target`, is refused with a note and the state is captured now. A state whose commit is not
HEAD any more (a commit was made during the run) stands; the fingerprint decides
`changed_during_run`. A state whose `base` is not in the repository is refused like one whose commit
is not. `--complete` says each test file in the input ran whole (nothing deselected or left
uncollected); without it, `ran.complete` is null and the run's passes cannot confirm a flake (see
"verified flake" below). The summary's `state` and `change` are the blocks the record holds.
JUnit files named on the command line are run output: they are left out of the fingerprint and the
diff (pass the same paths to `begin --junit`).

### `dbug begin`

`dbug begin --out-state FILE [--target BRANCH] [--out DIR] [--junit PATH]...` captures the tested
state **before** the run, which can take half an hour while the tree changes, and writes **only**
the state file (`doodlebug.runstate/2`): the fingerprint, the commit and base, the discovered test
set (each test's `expensive` flag and member paths), and the change as a diff text and its
manifest, with the privacy rules below already applied. `dbug record --state FILE` then maps at the begin-time test
set (a test file deleted during the run still maps), compares the fingerprint again, and stores
the diff. It prints `{path, fingerprint, dirty, captured, against, tests, change: {bytes, files,
withheld, cut}, seconds, notes}`.

- The file is written atomically with mode 0600, outside the repository: a path inside the working
  tree or the results directory, a symlink, or a state over 8 MB is a usage error (exit 2). Use
  one state file per run. A bare repository has no working tree: usage error. Pass the same
  `--out` and `--junit` paths to `begin` and `record`: what one leaves out of the fingerprint,
  the other must too, or the tree looks changed during the run.
- Nothing is written into the project: not its `.git` (no index, ref or object), not its working
  tree. The temporary files live in the system temporary directory and are removed on error and
  on SIGTERM or SIGINT. The one deadline for the whole capture is 60 seconds (a huge untracked
  directory is the risk); past it `begin` fails.
- The state file is untrusted input when `record` reads it: size-capped, schema-checked with
  strict keys and bounded types, with no duplicate keys, NaN or Infinity, and its diff checked
  against its hash and checked **again** against the withholding rules. The repository identity
  (the sha256 of the real paths of the git directory and the working tree), the age (24 hours)
  and the date (not in the future) are guards against mix-ups, **not security**: a state file is
  as trusted as the person who ran `record`.

### The tested state and the stored change

The record's `state` is the working tree as the tests ran on it, and `change` is what that run
tested, stored next to the records. The `state` belongs to a record's **first** attempt: a later
attempt keeps it and adds a note when its own fingerprint differs ("this attempt ran on a different
state than the record's first"). A version 1 file takes neither.

**A diff is stored only for a run with a failure.** If the attempt being recorded has no failed or
errored result, the record gets no `change` block and nothing is written to `changes/` (its state
and fingerprint are still recorded; flake checks use fingerprints, not diffs). If an existing record
with no `change` later receives a failing attempt, that attempt's change is stored then; a record
that has a `change` keeps it (a change written by 0.2.0 is never upgraded). This keeps the
directory to the diffs that explain a failure.

**The `change` block's fields.** The six keys `hash`, `bytes`, `files`, `withheld`, `cut` and
`against` are as 0.2.0 wrote them, with `cut` now meaning files with no content kept and
`withheld` the total. From 0.3.0 the change also holds these optional, typed and strictly
validated fields (all absent in a change 0.2.0 wrote):

- `fingerprint`: the tree id of the state this diff was taken from. When a record's first
  attempt passes and a later one fails, the record's `state` describes the first attempt and the
  `change` (and its `fingerprint`) the failing one; when two attempts fail, the change stays the
  first one's.
- `truncated`: the files kept as a prefix; `withheld_by`: the withheld files by reason, exactly
  `name`, `size` and `secret`; `withheld_kinds`: by kind, exactly `source`, `test` and `other`.
  Each of the two sums to `withheld`. These four are present together or not at all.
- `fill`: `tiers-shares/1`, naming the fill rules, and `manifest`: the sha256 of the manifest
  file. Both are null exactly when `hash` is null (everything was withheld or cut), and a change
  with no `fill` was written by 0.2.0's path-order fill.
- `stored`: `"over_budget"`, only when the key's budget kept the change out (below), else absent.
- `excluded`: the number of changed files that `[results] exclude` left out, an integer, written
  only when above 0. A green run stores no change, so its record has no `excluded`, and its trace
  has none either.

**Excluded paths.** `[results] exclude = ["fixtures/**", ...]` is an optional list of globs, in
the syntax of `[[tests]] exclude` (git `glob` pathspecs from the repository root). A changed
file that matches is left out of the stored change before every withholding rule and the fill: it
is not in the diff, the manifest or a trace, is not scanned, takes no budget (the key's budget
counts stored bytes) and is only counted in `excluded`, never named. It changes nothing else:
not the fingerprint, test discovery or the query, and a path that matches a test is still a test.
A glob that matches nothing is not an error. `dbug begin` reports the count, and the state file
carries it (written only above 0), not the list. A config with `exclude` needs 0.4.0.

**The key budget.** What one key (a branch, PR or commit) stores in `changes/` is bounded by
`KEY_CHANGE_BUDGET`, 160 KB, a module default and not a config key (a new `[results]` key would
break 0.2.0). A key's stored bytes are its distinct diffs and manifests, each counted once by file
size, over the records whose `key` field is the key (so a branch `foo` never counts `foo-bar`). A
failing run's new change is stored when any of these holds: the same diff and manifest pair is
already stored (a repeat costs nothing); the key has no stored change yet (the first slot, even if
it alone exceeds the budget); the key's records could not all be read (the 5000-file and 256 MB
limits, with a note); or the key's bytes plus the change's stay within the budget. Otherwise the
record keeps a `change` with `stored: "over_budget"` and nothing is written to `changes/`: `hash`
(and `fill` and `manifest`) null, `bytes`, `files` and `truncated` 0, `cut` every non-withheld file,
`withheld`, `withheld_by`, `withheld_kinds`, `fingerprint` and `against` as usual, and a note names
the key and its usage. The budget is **soft**: nothing locks, so recorders racing on one key can
each overshoot by about a diff. It is counted per results directory, so `--out` is its own budget.
Whether a change is stored depends only on the order of runs and the bytes stored, never on which
tests failed. 0.2.0 reads this shape as a change with no hash, with `stored` an extra that its
`tag` keeps.

**The size limits.** One table of the limits that shape a stored change, read from the code.
"Depends on" names only what the code or Flight 02's spec (DD2, DD3, DD9, DD10, DD14) shows.

| Constant (module) | Value | What it bounds | What it depends on |
| --- | --- | --- | --- |
| `CAP` (`change`) | 64 KB | the fill's total diff text | `MAX_DIFF`: `runstate` takes the smaller (DD2) |
| `MAX_DIFF` (`runstate`) | 64 KB | a stored diff, and a record's `change.bytes` | `CAP`; `results` rejects a larger `bytes` |
| `PER_FILE` (`change`) | 8 KB | one file's equal share in a tier | `CAP` (DD2) |
| `TEST_RESERVE` (`change`) | 0.20 | the part of `CAP` kept for test files | `CAP` (DD2) |
| `WIDEN_TO` (`change`) | 32 KB | total after widening | DD14: a diff query reads about 30 KB; DD9 counts it |
| `WIDEN_LEVELS` (`change`) | 10, 25, 50, whole file | lines of context tried, in order | DD14: one git call per level |
| `KEY_CHANGE_BUDGET` (`results`) | 160 KB | a key's distinct diffs and manifests | DD9: about two full changes; DD14 widens diffs |
| `MAX_TRACE` (`results`) | 1 KB | a trace's paths (each plus one byte) | DD10: the first 15 or so of 94 paths |
| `MAX_MANIFEST` (`change`) | 128 KB | a manifest's bytes | `MAX_MANIFEST_ENTRIES` (5000) |
| `MAX_SCAN` (`runstate`) | 1 MB | a file's blob size, else withheld `size` | DD3 (withholding by size) |
| `SCAN_BUDGET` (`runstate`) | 16 MB | patch text read and scanned in all | `MAX_SCAN`; past it files are cut |
| `CHUNK_SCAN` (`runstate`) | 4 MB | blob bytes in one `diff-tree -p` call | `SCAN_BUDGET` |
| `MAX_DIFF_FILES` (`runstate`) | 20,000 | eligible files; above it no diff | none; it is a limit on the input |
| `MAX_ENTRIES` (`results`) | 500 | failing test entries in one record | none; unrelated to the diff |
| `MAX_EXCEPT` (`results`) | 100 | ids in one attempt's `tier_except` | `MAX_RAN` (5000), asserted in code |

The sizes are tied: `WIDEN_TO` (32 KB) sits under `CAP` (64 KB), and a key holds about 5 to 8 widened diffs of
about 18 KB (DD14) before `over_budget`.

**The trace, and what survives a squash.** A record that stores no change carries a `trace`, a
capped view of the manifest the state already holds, written after `change`:
`{"paths": [...], "total": n, "unlisted": n, "withheld": n}`.

- *Content.* `paths` are the changed files' paths in the fill order (kind, recency, then path:
  uncommitted source first), taken while their bytes (each path plus one) fit `MAX_TRACE`, 1 KB,
  stopping at the first that does not fit (so `paths` may be empty). `total` is the manifest's
  entries plus its own `unlisted`, `unlisted` is `total` less the listed paths, and `withheld` is
  the change's count of files kept out.
- *Privacy.* The manifest is parsed again with the path rules when the trace is written, so a path
  that is deny-listed or secret-shaped never enters a trace, even from an unchecked state. A green
  record therefore now **publishes the changed files' names** (not their content); `[results]
  diff = false` turns that off, and no trace is written then.
- *When.* A trace is written for a new record with a built manifest and no stored one: a green run,
  or a failing run over the key budget (the paths name files whose content was not stored). When a
  later attempt gives the record its `change`, the trace is rebuilt from that attempt's state, and
  dropped when that change is stored or the state has no manifest (everything withheld, or no
  diff). A record never holds a stored manifest and a trace. None is written when no diff was
  built: `diff = false`, more than 20,000 eligible files, a patch that did not match, a capture
  without a diff.
- *Unknown keys.* A key inside `trace` that this version does not know is kept and written back
  after the known ones, sorted, as everywhere else; it is never a reason to refuse a record.
- *Validation* is structural only (unique strings, at most 300 characters each, within the byte
  cap, `unlisted` equal to `total` less the paths, counts of 0 or more; version 1 takes none).
  Privacy is enforced when the trace is written: refusing a record on read because a path fails
  today's deny list would lose its tests, attempts and flakes and would not remove what is already
  committed.
- *A squash.* `commit` and `key.branch` are labels and may not resolve once the branch is squashed
  and deleted. What survives is `base` (on the target) plus the stored change, or, with less
  detail, the trace. A record is anchored only when it has a `base`. Not anchored: `base: null`,
  from `against: head`, a `--commit` run with no base, or a shallow clone; its trace lists the
  paths from HEAD and ties to nothing after a squash. A green record now gets `base` whenever a
  target resolves.
- *0.2.0* keeps a trace as an unknown key when it rewrites a record (`tag`), so after it adds an
  attempt that sets the `change` the trace may describe an older state.

0.2.0 reads such a record: it keeps the new keys as unknown keys and writes them back after
`against`, sorted, so a `dbug tag` by an older tool does not lose them.

**The fingerprint** is a git tree id of the working tree: tracked files as they are on disk,
staged-only changes, deleted files, and untracked files that are not ignored. Left out: ignored
files, the results directory (`[results] dir`, or `--out` when it is inside the repository; a
nested `.doodlebug/results` elsewhere is not left out) and run output (untracked `junit*.xml`,
`*.junit.xml`, `.coverage*`, `coverage.xml`, `*.log`, anything under `.pytest_cache/` or
`test-results/`, and the JUnit files given on the command line), so a test run writing them does
not count as a change. It is computed without writing into the project's `.git`: a temporary
copy of the index and a temporary object store with the real one as an alternate, every git
command carrying all of `GIT_INDEX_FILE`, `GIT_OBJECT_DIRECTORY` and
`GIT_ALTERNATE_OBJECT_DIRECTORIES`. Fingerprinting reads no attributes and hashes raw; the patch
call does read the working tree's attributes (a `-diff` or `binary` attribute decides what is a
binary file), but no configured command runs (no clean filter, textconv, external diff or
fsmonitor: textconv and external diff are off by flag). git may update the modification time of an existing
object while checking it; no file in `.git` is created, removed or changed.

- Equal fingerprints mean equal content; nothing else is promised. Files are hashed raw, without
  clean filters or line-ending conversion, so it is **not** comparable with discovery's blob ids
  and can differ between machines with different line-ending settings or between a clone that
  has run `git status` and one that has not. Two different states never look the same; two
  equal ones may look different (the flake check under-detects rather than falsely detects).
- A symlink is its link text (its target is never read, so a link to a file outside the
  repository leaks nothing). A FIFO, a socket, a device and a path with a newline are skipped,
  with a note. Edits to files marked assume-unchanged or skip-worktree are not seen. A file over
  8 MB is fingerprinted but never copied anywhere.
- `dirty` is whether the fingerprint differs from HEAD's tree. `changed_during_run` is whether
  the fingerprint, taken again when `record` runs, differs from the begin-time one; the record
  then keeps both (`record_fingerprint`), and the begin-time state and mapping stand.
- `captured` says when: `begin`, `record` (after the run), or `commit` (no working tree: the
  commit's tree, not dirty).

**The target** is where the change is measured from. One library function (`resolve_target`)
decides it, and `begin`, `record` and doodlebug's own test hook all call it. The first that applies
wins:

1. `--target BRANCH`;
2. `[results] target = "BRANCH"` in `doodlebug.toml` (checked like the record's `target`: a branch
   name of at most 200 characters, no control characters, `..`, `:`, `^` or `~`);
3. the branch `origin/HEAD` points to (`git symbolic-ref refs/remotes/origin/HEAD`, read-only; a
   clone has it, a repository made with `git init` has not);
4. none: the change is against HEAD, as before.

A note says which applied ("the target is main (from origin/HEAD)"), and the record's top-level
`target_source` (`flag`, `config` or `inferred`) keeps it. With a state file, the state decides: its
target and source stand, and only an explicit `--target` that differs refuses it; a config or
inferred target never does. A `begin` that resolved no target, followed by a `record --state` after
the config gained one, records `target: null` against HEAD, not a base the run never had. Without
a state, `record` resolves the target itself, so a `--commit X` record with no `--target` now gets a
config or inferred target and a base, where before it had none and an empty change.
doodlebug's own repository is an example of one with no `origin/HEAD` (nor a config target), so its
development records diff against HEAD until its config sets `target`. In CI a shallow or detached
checkout may lack `origin/HEAD`: set `[results] target` or keep passing `--target`.

**The base** is the merge base of the commit with `origin/<target>` and with local `<target>`,
where each exists, and the nearer of the two wins: of two different bases, the one that descends
from the other, else (they diverged) the remote's. On the target branch itself the base is HEAD,
so the change is the uncommitted work. A shallow history, a target that is not available locally
and one that shares no history each give no base, with a note.

**The change** is the diff of the state against the merge base with `--target` (`against:
"base"`), or against the state's commit's own tree when there is no target or no merge base
(`"head"`: the uncommitted work). It is stored as `<results dir>/changes/<sha256>.diff`, named by
the hash of its content, so the same change across runs is one file, and `change.hash` names it.
Beside it is `<results dir>/changes/<sha256>.json`, the **manifest**, named by the hash of its own
bytes (`change.manifest`). A change stores both files or neither, each written atomically and
only once. `[results] diff = false` turns the change off (`change` is null, nothing is written).
A file that no record names is never deleted; one that is missing is "absent", and one whose bytes
do not hash to its name, or that does not parse, is "corrupt".

The diff is text only (a binary file is git's one-line "Binary files differ"), at most 64 KB, and
depends only on the tested state, never on which tests failed. It is a valid patch: every file
kept whole or truncated applies (`git apply --check`).

- **Kind and recency.** Each file has a kind: `test` (a discovered test path), `source` (an
  extension on a built-in list of code, markup, style, template, SQL and shell files) or `other`
  (prose, data, config). It has a recency: `uncommitted` (it differs between HEAD and the tested
  state) or `committed` (it differs only between the base and HEAD). A run against HEAD has only
  uncommitted files; a `--commit` run only committed ones.
- **The tier order.** The 64 KB is filled tier by tier: uncommitted source, committed source,
  uncommitted tests, committed tests, then other (uncommitted, then committed). About 20% of the
  cap is reserved for the two test tiers, and what they leave unused goes back to source, then to
  other.
- **Equal shares and the per-file limit.** Within a tier every file is offered the same share of
  what is left, at most 8 KB; a file smaller than its share is kept whole, and the rest flows on.
- **Wider context (DD14).** After the fill, if room is left, files kept **whole** are widened
  towards the whole file, tier by tier: every source file goes through all the levels, level by
  level among themselves in fill order (tier, then path), before any test file is widened; `other`
  files (docs, config, data) are never widened. A candidate is a source or test modification
  (`M`) kept whole with hunks; an added, deleted, type-changed, binary, mode-only, truncated or
  cut file is never widened. The levels are 10, 25 and 50 lines of context, then the whole file,
  each one git call (`--unified=<n>`, so git's own hunk headers and function-context tails are
  stored exactly) over the files of that tier still eligible, so at most 8 `diff-tree -p` calls per `CHUNK_SCAN` chunk of files, in practice 8 (4 for
  source, 4 for tests). A file takes a level only when the total stays
  within `WIDEN_TO` (32 KB, or the cap when that is smaller); otherwise it keeps its last level and
  stops. A file also stops once its text no longer grows. No extra call is made when the fill
  already reaches `WIDEN_TO`, or when nothing is a candidate, so a change that fills the target
  is byte-identical to one stored without widening. Widened text is secret-scanned like any
  other, per file and per level: wider text contains every line of the narrower, so a file that
  trips a pattern stays at its last passing level, and nothing about it is recorded. A widened file
  is still `whole`, and the fill id stays `tiers-shares/1` (it names how files were chosen, and a
  wider `whole` patch is invisible to every reader), so 0.2.0 and 0.3.0 read these records. The
  cost falls on the key budget: a small change's diff grows (one red-first run, 5.6 KB, to about
  18 KB), so a key holds fewer distinct widened diffs before it is over budget.
- **Truncation.** A file over its share keeps a prefix of its section, cut only where the result
  is still a valid patch (after a context line, with the hunk header's counts rewritten; a new
  file after any line). A deleted file, or a section with no hunks, is kept whole or cut, never
  truncated. A type change is one unit.
- **`cut` and `files`.** `files` counts the paths with any content in the diff, `bytes` the size,
  and `cut` the files with **no** content kept (their minimum did not fit, or the scan budget ran
  out); they are named in the manifest. `truncated` counts the files kept as a prefix.
- **The manifest** (schema `doodlebug.manifest/1`, at most 128 KB and 5000 entries) holds `diff`
  (its diff's hash, checked on reading, so a record cannot pair a manifest with another diff),
  `fill` (`tiers-shares/1`), `entries` sorted by path and `unlisted`. Each entry is `path`,
  `status` (`A`, `M`, `D` or `T`), `kind`, `recency`, `added` and `removed` line counts (null for
  a binary file) and `kept` (`whole`, `truncated` or `cut`, with `kept_lines` for a truncated
  one). It lists every file that was not withheld, so `files + cut` is the number of non-withheld
  files; past its cap, `unlisted` counts the files left off, with no names.
- **The scan budget.** Patch text is read and scanned up to a budget (16 MB) in fill order; a file
  past it is cut, named in the manifest only after its path passes the rules below, and its
  content is never stored unscanned.

**Nothing private goes into a stored diff.** These rules apply to every changed file (tracked,
modified, renamed, deleted, untracked); a file that trips one is **withheld whole**, counted in
`change.withheld` (by reason in `withheld_by`: `name`, `size`, `secret`; by kind in
`withheld_kinds`: `source`, `test`, `other`), and its path appears nowhere in the diff, the
manifest, the `change` block or the state's change (test ids in `ran`, the entries and the state's test map still name test files, as every
record does):

- by name, case-insensitively, on the basename or as a directory: `.env*`, `*.pem`, `*.key`,
  `*.p12`, `*.pfx`, `*.jks`, `*.keystore`, `*.kdbx`, `id_rsa*`, `id_dsa*`, `id_ecdsa*`,
  `id_ed25519*`, `*credential*`, `*secret*`, `.npmrc`, `.netrc`, `.pgpass`, `.htpasswd`,
  `.git-credentials`, `*.tfvars`, `terraform.tfstate*`, `*.tfstate`, `.pypirc`, `.dockercfg`,
  `.vault-token`, `*.p8`, `*.gpg`, `*.asc`, `*.ovpn`, `kubeconfig`, anything under `.ssh/`, `.aws/` or
  `.gnupg/`;
- by size: the larger of the old and the new blob over 1 MB, or a blob missing from the scratch
  store (over 8 MB). A large file with a small change is therefore kept and truncated, not
  withheld;
- by path: a path that itself matches a secret pattern, since paths now appear in the manifest;
- by content: **any line** of the file's whole section (added, removed or context, before any
  truncation) that matches a
  secret pattern (`runstate.SECRET_PATTERNS`): private-key headers, `AKIA`/`ASIA` keys, GitHub
  tokens (`ghp_` and the like, `github_pat_`), `glpat-`, Google `AIza` keys, `sk_live_`/`rk_live_`,
  `sk-` keys, Slack `xox[abpr]-` tokens, JWTs, credentials in a URL, `Authorization: Bearer`,
  Azure `AccountKey` connection strings, and an assignment to a name ending in `password`, `passwd`, `secret`, `token`,
  `api_key` or `private_key` of a value of 16 or more characters that mixes letters and digits.
  It is a heuristic (the assignment rule in particular: a passphrase with no digit passes, and so
  does a short one): a secret in another shape is not caught, and a file that only talks about
  these patterns (this documentation, the scanner's own source) can trip them and is withheld
  too. The scan's false positives were measured on doodlebug's own history (see the flight log).

The patch is parsed per file and fails closed: when the patch does not match the list of changed
files (a count per path, two sections for a type change), or has more than 20,000 files, no diff
is stored and a note says so.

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

`doodlebug.record/2` is one JSON file per run, kept in `.doodlebug/results/` or `[results]
dir` and named from its key and run id. The key is a pull request, a branch or a commit. An
attempt is one run of the same run id (a re-run). Each attempt has a `ran` block: which test ids
ran. `ids` lists them sorted (at most 5000 per attempt and 50000 per record; the rest are
counted in `truncated`), `count` and `hash` (the sha256 of the sorted ids joined by newlines)
always describe the whole list, and `skipped` holds the ids whose every execution was skipped.
`complete` is true when each file that ran ran whole, null when that is not known; `partial` lists
the ids with a deselected case (they share the 50000 budget, and a cut `partial` makes `complete`
null). Both are optional on read and written always.
When the ids are exactly one whole tier (`all`, `expensive` or `cheap`, in that order of
precedence), `tier` names it and `ids` is empty.
When the ids are a subset of a tier that left out at most `MAX_EXCEPT` (100) of its tests, and
fewer than the ids that ran (so the near form is smaller than the list), the attempt stores the near form, `tier_except: {tier, ids}`, written after `partial`: the run was
that tier minus those sorted, unique ids. The tier with the fewest exceptions wins (ties in the
order `all`, `expensive`, `cheap`), an exact tier still wins over it, and a run of ids that no
tier holds (or one that left out more than 100, or as many as ran) keeps the list. In the near form `tier` is null,
`ids` is empty and `truncated` equals `count`, which is for 0.2.0: it reads "this many ran, the
names not kept" and derives no passes from it, so the near form is never a false flake there
(`count` and `hash` still describe every id that ran). 0.3.0 reads it exactly: the tier passed,
minus the exceptions, and `skipped` and `partial` as for a tier. The exception ids count toward
the 50000 budget when a record is written (and when flakes are derived), but a reader does not
refuse a record for them: `MAX_EXCEPT` bounds them per attempt, so a 0.2.0 session that adds
attempts to such a record cannot make it unreadable. A 0.2.0 rewrite of the record keeps
`tier_except` among its sorted extra keys, so its key order can differ from 0.3.0's canonical
order; nothing compares those bytes. Each version 2 attempt also holds the
`fingerprint` of the state it ran on and `changed` (the tree changed between begin and record);
flake derivation (`dbug status`, below) groups evidence by these. A version 1 file has none of them
and no `ran`. `state` and
`change` (above) are null when a version 2 file was written without them, and a version 1 file
has neither. Each entry is one test identity (`class`, `case`, `file`) that failed or errored in
any attempt, with its `outcomes` per attempt. `new` is true when the entry's test id (its owner
path) is absent from the reference tree of `change.against` (the base's tree, else the state's
commit's), so a red-first test and a renamed one are new, a new sibling file next to an existing
owner is not; it is null when the entry has no id, and is decided when the entry is created and
never changes. `id` is the mapped test (or null), `tag` is one of `unknown`,
`real`, `flaky`, `broken_base`, `infra`, and `verified` is derived: true or false for `flaky`,
null otherwise. `counts` are filled for every attempt (a hook-recorded `library` one counts its
executions as a JUnit one does; only a record written by an earlier build has nulls). `run.label`
and `run.selection` (above) are optional on read and always written (null when unknown); the
pytest hook of a development run stores as `selection` only an allowlist: the positional test
paths and `--deselect` nodes (repository-relative, taken from the directory pytest ran in;
`<outside>` unless the path exists inside the repository), the text of `-k` and `-m` as typed
(secret-scanned, capped), `--maxfail N` (digits only) and `--lf`, `--ff`, `--sw`, `-x`. Every other
option is dropped, with the value it may take; no environment value is read. A value that is
absolute (`/`, `~`, `\`, a drive letter) or holds `..` is stored as `<outside>`, whoever supplied
it (`--selection` applies the same rule). A label may not start with `/`.
Failure messages and output are never recorded.

```json
{
  "schema": "doodlebug.record/2",
  "created_by": "doodlebug 0.0.1",
  "key": {
    "pr": 42
  },
  "run": {
    "id": "9001",
    "url": "https://ci.example.org/runs/9001",
    "label": "agent:developer",
    "selection": [
      "-m",
      "not slow",
      "tests/test_tag.py"
    ]
  },
  "commit": "1f3a5c7e9b0d2f4a6c8e0b1d3f5a7c9e1b3d5f70",
  "tree": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "target": "main",
  "target_source": "inferred",
  "base": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
  "created": "2026-01-02T03:04:05Z",
  "attempts": [
    {
      "n": 1,
      "source": "library",
      "tested_commit": null,
      "files": [],
      "digest": null,
      "counts": {
        "cases": 2,
        "passed": 1,
        "failed": 1,
        "errors": 0,
        "skipped": 0,
        "flaky": 1,
        "unmapped": 0,
        "truncated": 0
      },
      "ran": {
        "tier": null,
        "count": 2,
        "hash": "656b4d596018b35b5d8ee7d2ce922844a8000f2aba62bf17a2aed55fb7efe639",
        "ids": [
          "tests/e2e/test_cart.py",
          "tests/e2e/test_login.py"
        ],
        "skipped": [],
        "truncated": 0,
        "complete": true,
        "partial": []
      },
      "fingerprint": "dddddddddddddddddddddddddddddddddddddddd",
      "changed": true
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
      "broken_by": null,
      "new": false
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
      "broken_by": null,
      "new": true
    }
  ],
  "state": {
    "fingerprint": "dddddddddddddddddddddddddddddddddddddddd",
    "dirty": true,
    "captured": "begin",
    "changed_during_run": true,
    "record_fingerprint": "eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee"
  },
  "change": {
    "hash": "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
    "bytes": 2048,
    "files": 3,
    "withheld": 1,
    "cut": 0,
    "against": "base",
    "fingerprint": "dddddddddddddddddddddddddddddddddddddddd",
    "fill": "tiers-shares/1",
    "manifest": "fedcba9876543210fedcba9876543210fedcba9876543210fedcba9876543210",
    "truncated": 1,
    "withheld_by": {
      "name": 1,
      "size": 0,
      "secret": 0
    },
    "withheld_kinds": {
      "source": 0,
      "test": 0,
      "other": 1
    }
  }
}
```

### Compatibility

The rule is the same for `doodlebug.record/1`, `doodlebug.record/2` and `doodlebug.query/1`.
Within a schema's major version:

- keys may be added, optional, at any level; readers ignore keys they do not know;
- an existing key never changes its meaning, type or rendering, and is never removed;
- an enumerated field never gains a value (`tag`, `outcomes`, `index.vectors`, the `background`
  states).

Anything else bumps the number. Record version 2 added `ran` and a third key kind (`commit`),
and an enumerated field gained a value, so the major moved; `state`, `change`, `new` and each attempt's `fingerprint` and `changed` are
optional keys added within version 2 (a version 1 file with any of them is invalid). doodlebug reads every record version
it has written (1 and 2) and writes a version 1 file back as version 1, without `ran`; `record`
and `tag` refuse a record of a higher major version, and keep the keys they do not know, at
every level, after the known ones in sorted order. `doodlebug.query/1`'s H2 rendering change
(Flight 2) was the last change made before this rule. An older doodlebug rejects a
`doodlebug.toml` with a `[results]` table, which is the config's own strictness.

### Where files live

`dbug init` creates `.doodlebug/results/` with a README (the directory is always that path; it
does not read `[results] dir`). `[results] dir` in `doodlebug.toml` names another directory,
relative to the repository root and inside it; `[results] diff = false` stores no diffs;
`[results] target = "main"` names the branch changes are measured from (see "The target"). Stored
diffs go in `changes/` below it, named by their hash. The records are committed in the pull request's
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

### `dbug status` reports the records

`dbug status` and the MCP `index_status` tool print the same JSON (schema `doodlebug.status/1`),
now with a `results` section, computed by one function. It is recomputed on every call from the
record files and `changes/` (nothing is cached, so nothing is stale), and it is read-only. The
directory is `[results] dir` of the working tree's config, even with `--rev`; a directory that
cannot be used (outside the repository, inside `.git`, a bare repository) is a note with
`exists: false`, never an error.

- `dir`, `exists`, `records`, `attempts`, `versions` (by major: `1`, `2`, `other`).
- `skipped_files`: `*.json` files that were unreadable, invalid, too large, not regular files
  (symlinks are never followed), newer than this doodlebug, or past a limit. `notes` says why, one
  line per kind.
- `failures`: failing entries (a `failed` or `error` result in some attempt), by tag.
- `usable`: failing entries not tagged `flaky`, `broken_base` or `infra` and whose test id is not a
  verified flake on that attempt's state, split into `new` and `existing` by `Entry.new` (`unknown`
  for null and for version 1 records); `total` is their sum, `distinct_tests` the ids among them.
- `verified_flakes`: distinct test ids that are **verified flakes**: a failure and a pass in one
  attempt's results (a retry), or a failure in one attempt and a pass in another with the **same
  stored fingerprint**, neither attempt `changed`. A pass is a `passed` result, or the id having run
  (listed in `ran.ids` and not skipped, or covered by `ran.tier` when its `expensive` flag is
  known; a `tier_except` covers its tier minus the exceptions) with no failing result for that id
  in that attempt. A **ran** pass counts only when the
  attempt's `ran.complete` is true (every file listed ran whole: the pytest hook sets it, `dbug
  record --complete` states it, otherwise it is null), the id is not in `ran.partial` (a file with
  a deselected or unselected case) and the attempt lost no ids to truncation; so a rerun with `-k`
  or a node id never turns a fixed failure into a flake. A fixed test (the second attempt on a
  different state) is not a flake; version 1 records and unmapped entries give no cross-attempt
  evidence. This needs no `flaky` tag.
- `changes`: `files` and `bytes` of the `*.diff` files, `missing` and `corrupt` (edited, or not a
  regular file) among the diffs the records name (each checked once), and `unreferenced` diff
  files (null when records were skipped). `manifests` holds the same five counts for the `*.json`
  files in `changes/` (`corrupt` also covers a manifest that names a different diff than its
  record's), and `withheld_by` and `withheld_kinds` total the withheld files over the **distinct**
  changes (two records of one state, by `fingerprint` and `against`, count once). `withheld_unknown`
  counts the withheld files of changes without those fields (written by 0.2.0), per record. The
  `files` and `bytes` of the whole directory include the manifests. `over_budget` has `records`
  (the records read whose change has `stored: "over_budget"`), `keys` (the distinct keys, as
  objects sorted by their canonical JSON, at most 20) and `more` (the keys beyond those).

**`training`** (additive to `doodlebug.status/1`): `use`; `model` (`repo`, `revision`, `kind`
`trained` or `stock`), the model searches use at this scope and revision; `reason` in words, the
90% fallback included; `pointer` (or null); and `latest` (or null), from `last-train.json`, with
`scope`, `comparison`, `gate`, `failure`, a `summary` such as `3 of 8 eval keys; the gate did not
pass`, and `gate_scored` (the comparison model, not the shipped one). The top-level `model` and
vector counts describe the model searches use; during a coverage fallback `background` is still
the trained model's build. Status loads no model, so it cannot see weights that would fail to
load.

Reading is bounded: at most 5000 record files and 256 MB, newest names first (run ids begin with a
timestamp); the rest is counted in `skipped_files` and the flake and usable counts are noted as
partial. There are no time-dependent fields, so two calls on one directory are identical.

### `dbug measure`

`dbug measure` scores the search on the repository's own results records: for each recorded
failure, would the search have ranked the failing tests near the top of the suite? It prints one
JSON report (schema `doodlebug.measure/1`) and, with `--html FILE`, also one page. Options:
`--all` (rank every test, not only the expensive ones), `--keyword-only` (skip the stock search),
`--model REV` (also rank with a trained model, below),
`--max-cases N` (default 1000, taken by whole keys, newest first), `--until TIME` (only records
created at or before TIME, UTC: `YYYY-MM-DD`, meaning the end of that day, or
`YYYY-MM-DDTHH:MM:SSZ`; anything else is exit 2), `--html FILE`. It needs a
`doodlebug.toml` (the working tree's, as everywhere), like `dbug query`.

**A case** is one failing tested state under one key. Its **labels** are the usable failing test
ids of that state (the check `dbug status` uses for `usable`: not tagged `flaky`, `broken_base` or
`infra`, not a verified flake), each in a group: `new`, `existing` or `unknown` (from the entry's
`new`; `unknown` for null and version 1 records). Its change is the stored diff, or the trace of
changed paths, that its record keeps; a state with no stored change has no query.

**The queries.** A case has up to two. The *diff* query is the stored diff text, sent as `dbug
query` sends pasted diff text. The *paths* query is the changed paths, one per line, from the
manifest, else the trace, else the stored diff's headers, with test files left out (a test id, a
manifest entry of kind `test`, a label, or a path shaped like a test), so a label is never
searched by its own name. The **primary** query is the diff when it is usable, else the paths
query (a "paths rescue"). A case with neither is counted under `no_query` with the reason.

**The tree and scope.** Each case is ranked against a **suite**: the tests at the tree of its own
commit (else its base), in the per-user cache, never the working tree, plus an overlay (below). The scope is the default (the tests the config marks
`expensive`, all tests when none is) or `--all`. A label that is not a test at that tree is
unrankable (`absent at tree`), and one outside the scope too (`outside scope`); both leave the
label out of the denominators and are counted (the per-label reason stays `absent at tree` even
when the case has an overlay that did not add it). Every search uses `refresh_budget` 0 and a result
size of `max(25, ceil(N x 25%))` (N is the tests in scope).

**The `merged` basis.** A test written red-first is often not in the tested commit (its file was
uncommitted when the run happened), so it cannot be ranked there. For each key with a failing test
absent at one of its cases' trees, measure finds `M`, the oldest first-parent commit on the target
branch (`refs/remotes/origin/<target>`, else `refs/heads/<target>`; the target is `[results] target`, else the branch `origin/HEAD`
points to) that adds any of the key's absent paths
(`git log --first-parent --diff-filter=A --no-renames`, a squash or a true merge commit). The
overlay is the in-scope tests discovered at `M` that `M` itself added (against its first parent;
a root commit against the empty tree). Every case of the key (one `M` per key, so one candidate set) is then ranked against its
tree's tests plus the overlay (a test already in the tree wins), and its row says so:
`overlay` is `{"basis": "merged", "commit": M, "tests": N}`, else null. A key with no absent label has
no `M` and no overlay. `counts.bases` gives the cases per basis (`merged`, `commit`,
`base`), and each `trees` row names its `suite` (the tree, or `<tree>+<M>`) and `overlay`; two
keys on one commit with different overlays are two suites.
**Leakage:** an overlay test is scored as merged, which may include edits made after the fix, and
the other tests `M` added sit in the suite too (the label is not handed to the ranker, but the
suite is not the exact state that was run). When there is no overlay the case keeps its tree and
`overlay_note` says why: `no target`, `target ref not found`, `history is shallow`, `no merge
commit found` (a branch never merged) or `overlay failed: <reason>` (a git error or timeout, or
a discovery error at `M`; the run goes on). `overlay incomplete: N failing test(s) still absent`
says `M` was found but some labels were added by another commit, or deleted and added again.
`notes` carries the target's source (`--target`, `[results] target` or `origin/HEAD`).

**The frozen evaluation set.** `case_ids` is the sorted list of every scored case, as
`<state> <key> <label ids, sorted, comma-joined>`, after `--until` and `--max-cases`, and
`cases_digest` is the SHA-256 (hex) of those lines joined by newlines, plus a final newline (an
empty set has the digest of one newline). The digest pins the cases and their labels, not the
query text or the ranks: a record added later with a new failure or a new failing test for an
existing case changes it, and `--until` before that record's `created` restores it. Two reports
compare only when their digests match.

**The side scored (`run.score_side`).** `"all"` (the default) counts every scored case. `"eval"`
counts only the cases whose key is on the split's eval side: every summary, group, bootstrap,
per-key row, paired difference and the coverage section are computed over those cases alone
(`counts.scored_eval`, and `eval_case_ids`, the sorted ids of those cases, which are given in
both modes). Train-side cases stay in `cases`, each row's `side` being `"train"`, `"eval"` or
null (a case on neither side), and are not counted. What stays run-wide in either mode: `counts`
(`scored`, `unrankable`, `excluded_from_*`, calls), `fused_share*`, `trees`, `run.searches`,
`case_ids`, `cases_digest` and the verdict (searches still run for train-side cases). An eval side
with no scored case gives empty summaries and the note "no eval-side case was scored". `dbug
train` scores its comparison on the eval side, and so does `--model` for a model trained on the
`compare` side. The page says which in its first sentence above the numbers.

**The metric.** For a budget of k results (1%, 5%, 10% and 25% of N, and 10 and 25 tests, each
at most N) a case's **recall** is the share of its rankable labels ranked within k, and its
**hit** is 1 when at least one is. The report gives the mean over scored cases (a case is scored
when the keyword search ranked it with at least one rankable label), and beside it the
**random expectation** for the same case: the recall and hit a random order of N tests gives
for that k. Intervals are a bootstrap over **keys** (all cases of a key are drawn together),
2000 resamples, seed 20261220, the 2.5th and 97.5th percentiles; with fewer than 8 keys no
interval is computed, and the per-key means are given instead. Budgets that are the same k for
every tree are shown as one column on the page.
Recall and hit coincide when every case has one label; they differ only for a case with
several rankable labels, some ranked within k and some not.

**The split and the verdict.** Keys are ordered by earliest creation; whole keys, newest first,
go to the eval side until it holds at least a third of the scored cases, and the rest is the
train side. The verdict is `supported` when the eval side holds at least 20 cases from at least 5
keys and the train side at least 20 labels, and `small` otherwise, naming each minimum that is
short. A `small` report is still printed in full; it is not a claim.

**Stock versus keyword.** Both searches run at each case's tree for each query. `stock` is the
default search (keyword and semantic, fused); `keyword` is the keyword search alone. A stock
result counts only when it really fused: a tree with no vectors, a keyword-mode answer, partial
vectors, or an error is excluded from the stock row and counted by reason in
`excluded_from_stock`, so the stock row never silently measures keywords. `fused_share` is the
share of stock searches that fused. The paired differences are the mean over cases scored in both
(stock minus keyword on the primary query; diff minus paths, on the stock ranker, or the keyword
ranker under `--keyword-only`), each with its own N and bootstrap.

**Trained versus stock (`--model REV`).** `REV` is a trained model's revision, or a unique prefix of
at least 8 characters, among this repository's models (an unknown, ambiguous or short one is exit
2 and names the models found; so is a shallow repository). With it the run has a third ranker,
`trained`: the same search with `local/<project>@<revision>` in place of the configured model, on
the same cases and suites. Each suite is indexed once more under that model (vectors are keyed
by model, so identical weights still embed the suite again; `trees[].trained` holds that index's
`vectors`, `with_vectors`, `without_vectors`, `blobs_embedded`, `index_seconds`, `notes` and
`error`). The same exclusions as the stock row apply, counted in `counts.excluded_from_trained`
and each case's `excluded_from_trained`: a trained search that fell back to keywords, has
partial vectors or failed is never scored as trained. `fused_share_trained` and
`counts.trained_calls` sit beside `fused_share` and `stock_calls`. `paired.trained_minus_stock`
is the mean per-case difference (trained minus stock, primary query) with its own N and
bootstrap by key, per label group. `run.model` is `{repo, revision, meta}` (null without
`--model`). `--model` with `--keyword-only` is exit 2. A report without `--model` has none of
these. A model whose metadata names `compare` among its sides (a model whose sides are both
`compare` and `shipped` is a compare model) is scored on the eval side only, so the comparison is
held out; when the current `cases_digest` differs from the model's, a note says "the records
changed since this model was trained; its train side may now be scored". A `shipped` model is
scored over every case (it was trained on all of them), and a model whose metadata names no side
is scored over every case with a note. The page then shows the trained row, the trained-minus-stock section, a "trained
excluded" column and a gloss of the ranker with the model's revision and example counts.

**Coverage** says what the queries could see: per label group, the mean `content_share` (the
share of changed files whose text the stored diff kept), whether a source file was in the change,
cases over the key's budget, unparsed and unlisted paths, the labels that are in the change
itself, and for the stock diff query the pieces and how many hit the cap (`at_cap`).

**The report's fields:** `schema`, `verdict` (`verdict`, `missing`), `metric` (every constant
above), `split` (`train` and `eval`: `keys` with date ranges, `cases`, `labels`, `first`,
`last`), `rankers` (`stock`, `keyword`, and `trained` with `--model`; each `primary`, `diff`, `paths`; each by label group
`all`, `new`, `existing`, `unknown`: `summary` with `cases`, `keys`, `labels`, `unrankable` and
`budgets` holding `recall`, `hit`, `random_recall` and `random_hit`, `bootstrap` for `recall`
and `hit`, and `per_key` when no interval was computed), `paired`, `coverage`, `counts`,
`trees` (each suite's `tree`, `suite`, `overlay`, `tests_in_scope`, vectors and index seconds),
`case_ids`, `eval_case_ids`, `cases_digest`, `cases` (one row for every
ranked case, scored or not: `side`, `scored`, and when it is false `not_scored`, the reason, for example
`every failing test unrankable: absent at tree`; key,
tree and where it came from, `overlay` and `overlay_note`, labels with their ranks per ranker and query, `no_query`,
`excluded_from_stock`, `pieces`, `at_cap`, `coverage`), `fused_share` (absent under
`--keyword-only`), `notes` and `run` (`seconds`, `searches`, `model_loads`, `scope`,
`target`, `target_source`, `until`, `score_side`, `effective_scope` (`all` or `expensive`: what was ranked, the engine's rule, `all` when the config
marks no test expensive), `keyword_only`, and `html` when a page was written). `counts.unrankable` counts the unrankable failing tests by reason over every ranked case, scored
or not; an unscored case adds no recall or hit to any mean. The report holds ids, paths, keys and
counts, never diff text or query text.

**`--html FILE`** writes one self-contained page from the report: inline CSS only, no script, no
font, no image and no fetch, with every value escaped. It shows the verdict, the numbers per
label group, the paired differences, the split, what the queries could see, one row per ranked case (an unscored case is muted and says why; its basis, `merged` with `M`
and the overlay's test count, or `commit` or `base` with any `overlay_note`, is in the tree cell),
the cases per basis and the notes. The path is checked before anything is ranked. It is resolved against the current
directory and refused (exit 2) when it is a symlink, a directory or not a regular file, lies in
git's directory, or lies inside the measured repository's working tree and no `.gitignore` rule
covers it (a path in a submodule or nested repository is refused too); a path outside the
repository is fine and is overwritten. The page is written atomically (a temporary file, then a
rename). The JSON is always printed to stdout, unchanged; if the page cannot be written the error
goes to stderr and the exit is 2.

**Cost and limits.** Each distinct suite the cases rank at is indexed into the per-user cache
(keyword entries for every test, vectors when the model is cached, which loads the model; `run`
counts the loads), so a first run on a long history can take minutes. It writes nothing into the
project, makes no network call, fetches no model and runs no tests; it opens no results record
for writing. Small samples are reported as small.

### Trained models

A trained model (made by `dbug train`) lives outside every repository, in the per-user cache:
`<cache root>/models/<project>/<revision>/` (the cache root as for the keyword cache).

- **`<project>`** is the repository's first root commit id (sorted), stable across full clones
  and naming nothing. A shallow clone is refused ("history is shallow").
- **The directory** holds `config.json`, the tokenizer files, `model.safetensors` and
  `doodlebug-train.json` (the given metadata, `sides`, `revision`, the weights' `size` and
  `mtime_ns`, and `saved`). It is written into a `.tmp-*` directory and renamed, so a crash never
  leaves one that looks complete.
- **Identity:** the repo name is `local/<project>` and the revision is the SHA-256 of
  `model.safetensors` (64 hex characters). Vector keys are unchanged: a trained model is a
  model like any other, under its own key. Pooling is CLS, in code (no sentence-transformers
  files are kept).
- **The check, on load:** a size different from the metadata is refused at once; otherwise the
  weights are hashed once per process (memoised by path, size and mtime) and must equal the
  revision, so a restore that changes only the mtime still loads. A refusal is the keyword-only
  fallback with a note. `available()` never hashes. `local/` is never fetched
  (`dbug model fetch` refuses it), and `[model] repo = "local/..."` is refused in a config: configs
  are committed, and a trained model exists on one machine (`[model] use` selects it).
- **Retention:** the newest 2 models of each side (`compare`, `shipped`) per project; older ones
  are renamed to a tombstone and deleted, with their vector rows (`Cache.drop_vectors`, one
  transaction; skipped with a note when the cache is degraded). Only training prunes, and it
  never removes the model the pointer names (below).

### Which model searches use

**`[model] use`** is `"auto"` (default), `"trained"` or `"stock"`; anything else is an error. It
works with or without `repo` and `revision`, which must still come together.

- `stock`: the configured model. This is the way back, and it applies to the next search.
- `trained`: the pointer's model, whatever its comparison said.
- `auto`: the pointer's model only when its gate passed. A failed gate means stock, even when an
  older model had passed: the newer comparison is the better evidence.

**The pointer** is `<models>/<project>/active.json`: the shipped `revision`, its `base` (`repo`,
`revision`), the `gate` and the `time`. It is written by temporary file and rename and read on
every call, with the config, so a switch or a change of `use` applies to the next search. Clones
and worktrees of a project share it, and so do separate projects that share a first root commit
(one template cloned with its history). A pointer whose base differs from the configured model is
ignored; so is one that cannot be read, and a shallow clone or a git error means stock. Status
gives the reason. `doodlebug.search`, `query`, `index`, `status` and the MCP tools all apply it;
`dbug measure` and `dbug train` rank with exactly the models they name.

**The gate** (`gate` in the train report): all of a valid comparison with a trained model; no
eval-side case left out of the trained or stock ranking of its primary query (an error, a keyword
fallback or partial vectors); at least 8 keys in the paired difference; and a mean recall
difference (trained minus stock) of 0 or more at both 5% and 10% of the suite. It reports
`passed`, `reasons`, `keys`, `min_keys`, `pairs`, `recall` and the bootstrap `interval` when
computed. **It is not a significance test**, and it scores the comparison model, not the shipped
one, which trained on every record.

**The switch**, at the end of `dbug train`: gate, index, pointer, prune. The new shipped model is
indexed only when `use` would select it (and `[query] mode` is not `"keyword"`): the working
tree's default scope, and `all` too when the model in use has vectors for at least 90% of it.
Each scope is indexed twice (the second pass picks up tests edited meanwhile) and must be complete
and saved. Until the pointer moves, searches use the old model; a failed or incomplete index
leaves it where it was, and the report says why. With no shipped model it stays. When no index is
needed (`stock`, a failed gate under `auto`) it moves without one; a later `use = "trained"` needs
one `dbug index` (or `[index] auto`). **A run with `--until`** saw only older records: whatever
`use` says, it indexes nothing for the switch and leaves the pointer, and `switch.reason` says so.
It still trains, saves, scores, judges the gate and prunes.

**The fallback**, per search; the pointer is untouched. The trained model is not used when:

- it is missing or incomplete (a note; status gives the reason);
- it has vectors for fewer than 90% as many in-scope tests as stock has, and stock can run (a
  note). With `[index] auto` on, the background build is asked for the trained model;
- it fails to load (a note, and a stock answer fused from stock's vectors).

`dbug index` always builds the selected model, so it is the repair. A query that ranks no vectors
(`--keyword-only`, keyword mode, no query, no tests) gets no fallback note and starts nothing. A
query's `config.model`, `model_source` (`local` for a trained model) and vector counts describe
the model that ranked.

**Older versions reject `[model] use`** as an unknown key, which breaks their `query`, `begin` and
`record`: upgrade every install before committing it.

### `dbug train`

`dbug train [--repo PATH] [--config PATH] [--all] [--until TIME] [--device auto|cuda|cpu]
[--html FILE]` builds training examples from the project's results records, trains a **comparison
model** on the older records, scores it against the stock and keyword searches on the newer
records, trains the **shipped model** on every record, prunes old models, and prints a
`doodlebug.train/1` report. Before pruning it judges the gate and, without `--until`, switches
searches (see "Which model searches use"). It needs a `doodlebug.toml`, the `semantic` extra and the base model
in the local Hugging Face cache (exit 2 otherwise, and for a shallow clone). Run as a command it
stays in the foreground (the background child runs the same training, see "Background training").
It writes models and vectors only into the per-user cache (never into the repository) and makes
no network call. Exit 0 when it ran, even with no examples.

**The sets.** A first keyword-only run of `dbug measure` (same `--all`, `--until` and target)
gives the split and `cases_digest`. The **train set** is the capped cases of the split's train
keys, the **eval set** those of its eval keys (counted, never trained on), and the **all set**
every capped case that has a tree. Each set is deduplicated on its own. Cases whose labels are
unrankable (a key with no rankable label is not in the split) are in the all set only.

**An example** is one failing test (a label) of one case, when the label is in the `new` or
`existing` group, is rankable in the case's suite (its tree plus the overlay, as for
`dbug measure`), and the case has a primary query. It is distinct by (SHA-256 of the primary query
text, label id, label blob). A red-first (`new`) label is found in the overlay at `M`. Reasons a
label gives no example are counted in `examples.skipped` (`group unknown`, `label not rankable`,
`no query`, `label test not found`, `missing blobs`, `test not in git`, `tree error`).

- **The anchor** is shaped as the search shapes it: `keyword.analyze` of the primary query (the
  stored diff, else the changed paths) against the suite's ids, `semantic.query_pieces` with shape
  `b` for a diff and `a` otherwise. With several pieces, the anchor is the (piece, chunk) pair the
  base model scores highest. Diff pieces are encoded at 512 tokens, as the search does; a
  non-diff anchor is cut at 1024 tokens for training (the search encodes it at 2048; the research
  used 1024 for memory).
- **The positive** is that chunk of the label test (every member's chunks,
  `semantic.document_chunks`, blobs read from git; an example whose blobs are missing is skipped).
- **The hard negative** is the best chunk (under the base model, against the anchor) of the first
  test a keyword-only search of the primary query ranks that is not a label of any case of the
  key (capped or not) and not an overlay test (the siblings `M` added are on-topic, so they would
  be false negatives). With no such test the example has none.

**The minimum.** The shipped model trains only with at least 20 examples in the all set; below
that the report says "N of 20 examples" and trains nothing to ship. The comparison model trains on
the train side however few examples it has (none: it is not trained, the comparison runs without a
trained row, and the report says why). The verdict rule of `dbug measure` still labels a small
comparison "small".

**The recipe** (`train.fit`; constants in `train.py` and pinned by a test): a full fine-tune of the
configured base model in fp32 with AdamW (learning rate 3e-5, weight decay 0.01, 4 epochs, batch
`min(16, examples)`, seed 20261221) and the loss of the research (in-batch negatives plus the hard
negative, scale 20). No epoch is selected. Departures from the research recipe
(`docs/research_notes/Embedding rung/stage4_train.py`): no warmup or schedule (the research used
linear with 10% warmup); fp32, not bf16; batch 16, not 32; activation (gradient) checkpointing
instead of a cached loss to bound memory; anchors shaped as the search shapes them. Batches are
built deterministically per epoch: no text repeats in any role within a batch, and a step of one
example with no hard negative is skipped and counted. A CUDA out-of-memory halves the batch and
restarts from the base weights, down to 2; the batch used is reported. Saved models go through
`models.save` as `compare` and `shipped`. With few examples a fit is a handful of steps at a small
learning rate, so the trained model is expected to rank close to stock; the report says what it
measured.

**The report** (`doodlebug.train/1`): `schema`, `project`; `examples` (`all`, `train` and `eval`,
each `{total, new, existing}`, `skipped` by reason, `minimum`); `compare` and `shipped` (the
`doodlebug-train.json` fields train built, with `revision`, `side`, the base repo and revision,
`examples`, `cases_digest`, `until`, `seed`, and the fit's `seconds`, `steps`, `skipped_steps`,
`batch_used`, `peak_memory_bytes`, `epoch_loss`; or `{trained: false, reason}`); `comparison` (a
`doodlebug.measure/1` report with the `trained` row, `run.score_side` `"eval"`: scored on the
eval side only, over the same cases and split), `comparison_valid`
(false, with a note, when the second run's `cases_digest` or split differs from the first's),
`gate`, `switch` (`use`, `moved`, `revision`, `previous`, `indexed` (per scope: `scope`, `tests`,
`with_vectors`, `without_vectors`, `saved`), `reason`, `failed`), `trained_minus_stock`,
`overlap` (the eval-side labels whose test file is also a train-side label:
`count` and `labels`; those evaluation failures are not independent of the training), `cost`
(seconds for the pre-run, examples, each fit, scoring and pruning; each fit's peak memory and its
kind; the load average before and after; the device), `prune`, `notes` and `training` (the page's
summary). It also writes `<models>/<project>/last-train.json`, which status reads: `started`,
`finished`, `scope`, `until`, `base`, `examples`, `comparison` (`valid`, `cases`, `keys`,
`pairs`, `verdict`, `recall`, `interval`), `gate`, `shipped`, `switch`, `failure` and `cost` (the
report's own `cost` section, so a background run's cost is kept; status does not print it). Peak
memory is `torch.cuda.max_memory_allocated` on CUDA, and on the CPU the process's
resident-set high-water mark since the fit began (`VmHWM`, after resetting it through
`/proc/self/clear_refs`), labelled with its kind.

**`--html FILE`** writes the comparison page of `dbug measure` with a Training section before the
verdict: the examples per set and group, the two models, the overlap and the cost, with "example",
"comparison model" and "shipped model" glossed. The shipped model is never scored on the page (it
saw the cases); the numbers count the eval side only; the trained row is the comparison model, "trained on the train side's records
only". The path is checked before anything runs, as for `dbug measure`.

**Training cost.** Measured on 2026-12-22 on one 20-core WSL2 host, `--device cpu`, fits
foreground, load average sampled by the run (the host was shared, so the load is part of the
number). Peak memory is the process's resident-set high-water mark since the fit began (`VmHWM`).

| Project | Device | Examples (all / train) | Compare fit (s, steps, peak) | Shipped fit (s, steps, peak) | Example build (s) | Scoring incl. re-indexing (s) | End to end (s) | Load average 1 min, before / after |
|---|---|---|---|---|---|---|---|---|
| the-one (`--all`) | CPU | 23 / 13 | 72.4, 12, 2.8 GB | 147.4, 16, 5.1 GB | 74.4 | 79.9 (vectors reused) | 391 | 2.47 / 19.91 |
| the-one (`--all`), Leg 3 run | CPU | 23 / 13 | 83, 12, 2.8 GB | 131, 16, 5.2 GB | not recorded | 1647 (first index under the new key) | about 1950 | about 21 |
| doodlebug | CPU | 25 / 8 | 46.1, 12, 2.1 GB | 129.5, 24, 4.0 GB | 88.2 | 169.0 | 453 | 7.82 / 10.32 |
| the-one (`--all`) | GPU (CUDA) | 23 / 13 | 15.0, 12, 1.3 GB (CUDA) | 12.2, 16, 1.7 GB (CUDA) | 79.9 | 1597.2 (first index under the new keys) | 1711.8 | 7.76 / 7.78 |

The record set behind each row (`--until` and `cases_digest`):

- **the-one**, all three rows: `--all` with no `--until`, digest `521862cc…`, at the clone's
  commit `657a2323`. The flight log records that digest for the Leg 3 run, not for the CPU and
  GPU rows measured after it.
- **doodlebug**: `--until 2026-12-22T07:52:33Z`, digest `41b6585d…`, with the target branch at
  `50eef1b`.

The digest depends on the target branch as well as on the records: a later merge can make more
failures rankable, so the same `--until` on a newer `main` gives another digest.

The GPU row ran on an NVIDIA GeForce RTX 4060 Laptop GPU (8 GB) with torch 2.11.0+cu130; its peak is
CUDA `max_memory_allocated`, not the resident set, so it is not comparable with the CPU peaks. The GPU
revisions are new (the device is part of the training key), so scoring re-indexed every suite on the
CPU: the GPU shortened only the fits (15.0 s against 72.4 s and 12.2 s against 147.4 s), and the run
took 1712 s, almost all of it re-indexing. That run needed `USE_HUB_KERNELS=0` set by hand:
transformers' hub-kernels hook tries to reach the network when a model is put in training mode on
CUDA, and the offline guard refused it. doodlebug now disables hub kernels itself
(`semantic.no_hub_kernels` sets `USE_HUB_KERNELS=NO` before it loads a model, unless the operator
set the variable), so no environment setting is needed.

What dominates depends on whether the vectors exist. The first run under a new model revision
re-indexes every suite under that revision's vector key (search encoding is CPU-only, so a GPU
does not shorten it), which was almost all of Leg 3's 32 minutes. The CPU fits were
deterministic on this one host with torch 2.11 (an observation, not a guarantee): the second
the-one run produced the same two revisions as the first, so every vector was reused and the
fits (about 1.2 and 2.5 minutes) and the example build were most of the time. A project whose
revisions are new pays the re-indexing again. The doodlebug row also trained a new pair of
models because its records, and so its digest, differ from the one measured before.

### Background training

Opt-in and Linux only. **The switch** is `[train] auto = true` (default false), overridden by
`DOODLEBUG_AUTO_TRAIN=1|0` (another value is an error: `query` and `mcp` exit 2 up front, `record`
writes its record and adds a note). Never when `CI` is set. Older versions reject `[train]` as an
unknown key, which breaks their `query`, `begin` and `record`: upgrade every install first.

**The starters** are `dbug record`, `dbug query` and the MCP `search_tests`, once, after their
answer is ready; `train`, `index`, `begin`, `status` and the library never start one. The starter
never changes a command's output or exit status. It spawns one detached
`dbug train --all --background STATE` per project and cache root, with both auto switches off.
None starts for 10 minutes after a child that ended without recording an attempt, however it
ended (a kill counts from when the next starter notices it).

**The child** sets nice 19 and `SCHED_IDLE` before torch is imported, has half the cores and
`OMP_WAIT_POLICY=PASSIVE`, and exits without an attempt when the repository or config is gone,
the switch that started it from the config is off again, or the base model is not available.

- **Due:** at least 5 distinct (key, test id) usable failures not in the last attempt's set, and
  24 hours since that attempt finished (since it started, for a killed one). Checked before the
  wait and again after it.
- **The idle signal** is the foreground CPU share from `/proc/stat` (user, system, irq and softirq
  over the total, leaving out `nice`, less the child's own system time).
- **Start:** 10 one-minute samples in a row under 20%, no run marker and 8 GB `MemAvailable`; then
  the machine's one training lock. It gives up after 12 hours.
- **While working:** a marker, or a 30-second sample at 40% or more, drops a fit (its memory is
  freed and it restarts from the base) and pauses encoding before the next text, with no cache
  transaction open, until 2 minutes of samples under 20% with no marker. 12 hours after it began it
  stops, a failed attempt. The pointer moves only at the end of a switch, so any stop or failure
  leaves searches as they were.
- **Under 20 examples** it stops after building them: no fit, and the pointer and the last
  comparison stay.
- **CUDA** only with at least 3 GB of it free.

**Every training** (foreground too) holds one lock per cache root (a second `dbug train` exits 2,
naming the pid), removes what killed trainings left (`.tmp-*`, `.tomb-*`, `.fit-*`), and waits at
least 30 seconds for any cache lock. **An attempt** is a background run, or a foreground run over
all tests with no `--until`: `last-train.json`'s `attempt` (`started`, `finished`, `outcome`
`trained`, `too_few_examples`, `failed` or `stopped`, `failure`, `seen`: hashes of the failures),
written as training begins (if it cannot be, nothing is trained) and again when it ends.

**Files** under `<cache root>/auto/`: `train-<project>.lock`, `.json` (`started`, `finished`,
`attempted`, `phase`, `pid`, `by`) and `.log` (appended to, trimmed when a child starts: a line
per sample while waiting, each drop, pause and resume, and how it ended);
`training.lock` and `training.json` (`project`, `pid`); `runs/<hash>`, the run markers.

**Run markers.** `dbug begin` writes one named by the state file's path and `dbug record --state`
removes it, even when recording fails; they are written whatever the switch says, and count while
their age is under 2 hours in either direction.

**Status:** `training.background` is `{state, log, until, pid}`, `state` being `off`, `idle`,
`waiting`, `training`, `paused` or `cooling_down` (`until` is its end, epoch seconds); a
foreground training of the project shows as `training`. `training.attempt` is the last attempt's
`started`, `finished`, `outcome` and `failure`.

**Limits:** a run that never calls `dbug begin`, a marked run over 2 hours and load on the Windows
side of WSL2 are not seen; the background index build runs at nice 10, so the idle signal does not
see it; with scheduler autogroups on, nice 19 does not yield to other sessions.

**Measured cost of one run** (2026-12-22, N = 1, so an observation and not a guarantee). A
throwaway clone of the-one at `c79bbc3c`: 830 tests, 27 examples at `all`, 15 eval cases from 4
keys (small). A scratch cache holding only a stock index of the default scope (267 tests; 8 min
2 s cold, foreground, before the run). One 20-core WSL2 host with 15 GB of memory, CPU torch, 10
threads. The host was shared, and other work ran during the second half.

| Phase | Wall | Of which paused | Peak resident |
|---|---|---|---|
| Waiting (held off by 8 busy processes for 3 samples, then 10 idle ones) | 13 min 0 s | | 0.03 GB |
| Examples | 1 min 49 s | | |
| Comparison fit (12 steps) | 1 min 17 s | | 2.9 GB |
| Scoring: stock and trained indexes of every case's suite | 60 min 45 s | 2 min 55 s (a run mark) | |
| Shipped fit (16 steps) | 6 min 5 s | 2 min 35 s (a run mark: the fit was dropped and restarted) | 5.8 GB |
| Switch: index 267, then 830 tests, move the pointer | 1 h 58 min 39 s | 1 h 26 min (other work, unmarked) | |
| **Training, start to end** | **3 h 8 min 33 s** | **1 h 32 min** | **5.8 GB** |

It used 5.9 CPU-hours, nice 19 and `SCHED_IDLE` throughout, and while paused under a second of CPU
in an hour. Most of the time is indexing under the two new models. The gate did not pass (4 of 8
eval keys; recall difference +0.000 at 5% and 10%); the pointer moved because the config said
`use = "trained"`.
The switch indexed all 830 tests as well as the default scope: scoring had just embedded every
test with the stock model, so the 90% rule for `all` was met. Expect that after any background
run, whatever scope the project searches.

Search time in the same run (`dbug query` in a new process each time, which loads the model and,
for a trained one, hashes its weights; default scope, fully indexed; 10 each, seconds):

| When | Median | Range | Against idle |
|---|---|---|---|
| Idle | 2.90 | 2.82 to 3.04 | |
| During the comparison fit | 5.42 | 4.11 to 5.60 | 1.87 |
| During scoring's indexing | 3.59 | 3.52 to 3.97 | 1.24 |
| During the switch's indexing | 3.84 | 3.62 to 6.42 | 1.32 |
| With the trained model, after the run | 3.19 | 3.04 to 4.53 | 1.10 |

The first search after the switch took 4.53 s.

## Agent access: `dbug mcp`

`dbug mcp [--repo PATH] [--config PATH]` serves two tools over MCP on stdio (the `mcp` extra):

- `search_tests` takes the arguments of `dbug query` (`query`, `budget`, `all`, `rev`, `shape`,
  `compact`, `keyword_only`, `refresh_budget`) and an optional `repo`. It returns the same JSON
  as `dbug query`.
- `index_status` is read-only and returns the same JSON as `dbug status`, `results` included.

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
