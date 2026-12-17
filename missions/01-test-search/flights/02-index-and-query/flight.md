# Flight: Index and query

**Status**: completed
**Mission**: [Test search for coding agents](../../mission.md)

## Contributing to Criteria

- [x] **Build an index.** `dbug index` builds the cache for the tests the configuration names,
  and changes no tracked file.
- [x] **Find tests from the project's configuration.** `doodlebug.toml`, a starter config from
  `dbug init` *(Leg 4, H4: an annotated example the operator edits, not a guess)*, expensive tests ranked by default, everything on request, ids per file.
- [x] **Refresh the index cheaply.** Incremental refresh inside each query within a time
  budget; a complete refresh gives the same ranking as a cold build; an early query answers
  anyway and says which tests ranked on keywords only.
- [x] **Answer an agent's queries.** Text in (words, identifiers, paths or pasted diff text),
  ranked tests out with reasons, cut to a budget, from the CLI as JSON and as a library call.
- [x] **Answer fast and offline.** A fresh command answers within 10 s at p95 on rust (the
  largest benchmark repository), on this CPU, with the network blocked; a test enforces the
  no-network part.
- [x] **Combine meaning and keywords by default.** Keyword plus semantic by default; the model
  is fetched ahead of time at a pinned revision, never committed; without it a query answers
  keyword-only and says so.
- [x] **Describe the tool as built** (partly): the README and `CLAUDE.md` document the new
  commands, the config and the optional install.

---

## Pre-Flight

### Objective

Build doodlebug's product code in `src/doodlebug/`, from `docs/interface.md`: a project
configuration that says where the tests are, a per-user cache, and a query that takes the
agent's text and returns ranked tests as JSON within a budget. Ranking is keyword plus semantic
by default, offline, and refreshed inside each query without ever blocking on a cold build. The
flight ends with the speed criterion measured on rust with the network blocked, and the
alignment sketch deleted. The results format and `dbug record` are a separate flight (DD1).

### Open Questions

- [x] One flight or two? → DD1 (split; `record` becomes Flight 3)
- [x] Config format and location? → DD2
- [x] How is the model named, fetched and installed? → DD3, DD4
- [x] Where is the cache and what is it keyed by? → DD5
- [x] How does refresh fit inside a query? → DD6
- [x] What does the query accept, and how are shapes A and B chosen? → DD7
- [x] What does the JSON look like, and what are the default budgets? → DD8
- [x] Commands and library call? → DD9
- [x] How is the speed criterion measured? → DD10
- [x] How is the ranking checked against the research without the parity oracle? → DD11
- [x] How are bare, blobless research clones read? → DD12 (`--rev`)
- [x] Where is the offline guard installed? → DD13 (the CLI only)
- [x] Hands-on session? → yes, an optional fourth leg (the owner accepted the
  recommendations, 2026-12-13)

### Design Decisions

The owner accepted the planning recommendations on 2026-12-13 ("ill take your
recommendations"). DD1–DD5 and the leg plan are those recommendations; DD6–DD11 are the Flight
Director's resolutions of the remaining details, within `docs/interface.md`.

**DD1. Split: Flight 2 is index and query; results and `record` become Flight 3.**
- Flight 3 is "Results and record"; the benchmark moves to Flight 4, the agent study to
  Flight 5, freeze and report to Flight 6. The mission's flight list and the flight numbers in
  `mission.md` and `docs/interface.md` are updated with this spec.
- Rationale: the results schema, JUnit parsing and failure tags are an independent cluster of
  decisions with their own risk. The Flight 1 debrief expected the split. Flight 3 still lands
  before the benchmark, which expresses the real-CI cases as `record` files.
- Trade-off: one more planning conversation and review gate.

**DD2. Configuration: `doodlebug.toml` at the project root, overridable.**
- *(Refined in Leg 1's design, 2026-12-13: `group = "stem"` became a per-entry `siblings`
  list, the group's id is the owner's path, and entries take `exclude` globs. The leg is
  authoritative where they differ.)*
- Located at `<repo root>/doodlebug.toml`; `--config PATH` (or `DOODLEBUG_CONFIG`) points
  anywhere, including outside the project. That is how doodlebug's own benchmark configs for
  the research clones live in this repository, never inside a clone.
- Read with the standard library's `tomllib`; no extra dependency.
- Draft shape (the leg finalizes names; the file carries `version = 1`):

  ```toml
  version = 1

  [[tests]]                    # one entry per kind of test; order does not matter
  paths = ["e2e/**/*.spec.ts", "tests/browser/**"]   # globs, relative to the repo root
  expensive = true
  group = "stem"               # optional: files sharing a path stem form one test

  [[tests]]
  paths = ["tests/unit/**/test_*.py"]
  expensive = false

  [model]                      # optional; absent means doodlebug's built-in default pin
  repo = "ibm-granite/granite-embedding-small-english-r2"
  revision = "2ab6fa8ea2d674564defd37171ae19079b864b33"   # exact 40-hex commit, never a branch

  ```
- **Glob dialect:** git's glob pathspec (`:(glob)`), evaluated by git itself in both working-tree
  and `--rev` mode (DD12): relative to the repo root, `*` does not cross `/`, `**` matches zero
  or more directories, case-sensitive, dotfiles included. Tested on a leading `**/`, a trailing
  `/**`, dotfiles and case.
- **Groups:** `group = "stem"` makes files that share a path minus its final extension one test
  (for example `foo.rs`, `foo.stderr`, `foo.stdout`). The id is the stem path. Every member
  feeds the keyword document (term counts summed) and every member is embedded; caching stays
  per blob, so editing any member changes that test's features. (The research embedded only
  the `.rs` file of a rust group; DD11 records the expected difference.)
- A file matched by several entries is expensive if any matching entry says so. A test id is
  the file path relative to the repo root (or the group's stem path) plus `case`, which is
  always null in this flight; ranking is per file.
- Unknown keys, a missing `version`, a non-hex revision, or a glob that matches nothing are
  reported clearly; a glob that matches nothing is a note, not an error.
- If no entry is expensive, the default scope ranks everything and says so.
- **Model default:** with no `[model]` section, doodlebug uses its built-in default pin (granite
  small r2 at `2ab6fa8e…`), so a hand-written config still gets semantic ranking. The JSON names
  the model and says when the built-in default was used. A project that wants the pin in its own
  history writes `[model]` (as `dbug init` does); then a doodlebug upgrade never changes its
  model.
- The project config does not set the cache location (DD5): a cloned repository must not be
  able to direct doodlebug's writes.
- `dbug init` writes a starter config from general ecosystem conventions (browser, e2e, system,
  ui, integration directories and suffixes as expensive; common unit-test patterns as not),
  including the model pin. It refuses to overwrite an existing file and has `--print` to write
  to stdout instead. Conventions are general knowledge, never a consumer's paths.
  *(Changed in Leg 4, HAT change H4, owner's decision 2026-12-14: `dbug init` no longer
  guesses. `--print` prints an annotated example of every setting with example `[[tests]]`
  entries to replace; `dbug init` writes it with those entries commented out, and a config
  with no `[[tests]]` is an error that says what to edit.)*
- Rationale: TOML needs no dependency and is the Python ecosystem's config format; the override
  keeps doodlebug's development read-only on clones.
- Trade-off: the interface doc's YAML sketch was illustrative only; nothing depends on it.
  *(At landing, `docs/interface.md` shows a real TOML example instead.)*

**DD3. Model: a Hugging Face repo id and an exact revision; fetched ahead of time.**
- `dbug model fetch` is the only command allowed to use the network. It downloads the pinned
  revision's needed files into the Hugging Face cache (respecting `HF_HOME`/`HF_HUB_CACHE`).
- Every other command loads the model from the local cache only, with the offline switches set
  and `trust_remote_code=False`. A missing model is `NotAvailableOffline`: the query answers
  keyword-only and names the fix (`dbug model fetch`).
- The model is never written into the project. A bump is an edit to `doodlebug.toml`.
- Because the project config (possibly an untrusted clone's) names what is fetched: fetch only
  `*.safetensors`, `config.json` and tokenizer files; refuse a repository that has only pickle
  weights; load with `use_safetensors=True`. `dbug model fetch` prints the repo and revision it
  fetched in its JSON. No prompt: running the command is the operator's consent. No new
  cryptography; the 40-hex pin plus the hub's content hashes are the integrity anchor.
- Rationale: the Hugging Face hub is a git repository with exact commits, which is what
  "pinned to a revision in its own repository" asks; the research model lives there.
- Trade-off: other model hosts (a plain git URL, a team mirror) wait for a later need.
  `HF_ENDPOINT` already allows a mirror.

**DD4. Semantic search is an optional install: `doodlebug[semantic]`.**
- Core dependencies stay light (numpy and the standard library). The `semantic` extra adds
  torch (CPU), transformers and huggingface_hub, at versions compatible with the sketch's
  measured ones (torch 2.11.0, transformers 5.27.0), locked exactly in `uv.lock`.
- The dev environment takes torch from the PyTorch CPU index (as the sketch's `pyproject.toml`
  does), so `uv sync` never pulls CUDA wheels. The README documents a CPU-only install for
  pip users.
- Without the extra, every query is keyword-only and says why. "Keyword plus semantic by
  default" therefore holds for an install with the extra; a plain install is keyword-only and
  says so. The mission's criterion is annotated with this reading, for the owner's
  confirmation at planning.
- **Dev and tests:** the dev group includes the extra, so `uv sync` gives a full environment.
  The uv source for torch is scoped to the extra and the explicit CPU index, with a platform
  marker so other platforms resolve normally. The tiny test model's tokenizer is built locally
  too; semantic tests skip cleanly, with a reason, when the extra is absent.
- **Quiet stderr:** the CLI silences the model libraries' warnings and progress output for its
  own process (not in the library), and a test checks stderr is empty on success. Tests use a tiny
  randomly initialised model of the same architecture, built in a temp directory, for chunking,
  refresh-equality and fallback tests, so tests need neither the real model nor the network.
  The real-model tests are marked `slow` and skip with a loud reason when the model is absent.
- **Known deviation:** for pip users on Linux, PyPI's default torch is a CUDA build. It runs on
  CPU but is large; the README gives the CPU-only install. The `requires-python` bound is
  checked against the locked torch in Leg 2.
- CPU, fp32 only in this flight. Device and dtype are part of the vector key, so a GPU build
  can be added later without mixing (the Flight 1 device note).
- Rationale: matches what was measured; keeps the keyword-only floor installable anywhere.
- Trade-off: two install shapes to document and test.

**DD5. Cache: per-user, content-addressed SQLite, outside the project.**
- Location: `DOODLEBUG_CACHE`, else `$XDG_CACHE_HOME/doodlebug`, else `~/.cache/doodlebug`.
  The location is per user (environment), never from the project's config. One SQLite
  database whose file name carries the cache format version.
- **Concurrency and failure never block a query:** WAL mode, a short `busy_timeout`, short
  transactions, `INSERT OR IGNORE` so two queries embedding the same blob both succeed. If the
  write lock cannot be had in time, the query proceeds without writing and says so. A read-only
  directory (a mounted CI cache) is opened read-only (`mode=ro`, or `immutable=1` where WAL
  files cannot be created) and the query proceeds without writing. A corrupt database is renamed aside atomically; a
  process that loses that race just uses the new file.
- **Source of truth:** the test files' content (git blob sha of the committed or working-tree
  content) and the model files at the pinned revision. Nothing else.
- **Keyword entries** are postings rows (blob sha, term, tf) plus each blob's length, keyed by
  (blob sha, tokenizer version). BM25's corpus statistics (N, average length, df) are computed
  **per query** in SQL over the current test set's blobs, loading only the postings of the
  query's terms; there is no derived corpus snapshot to go stale. The current set's (test id →
  member blobs) mapping is loaded into a temporary table; a test's document is the sum of its
  members' postings, its length the sum of their lengths, and df counts distinct documents
  (distinct contents, as the research did). Blob shas are stored as full hex strings (40 or 64,
  for SHA-256 repositories). If this cannot meet the
  speed criterion on rust, a postings snapshot keyed by a hash of the sorted (id, blob) set is
  the fallback (Adaptation Criteria). **Vector entries** are keyed
  by (blob sha, path, model repo and revision, chunking parameters, device, dtype, cache format
  version); the path is in the key because each chunk's text starts with the file path.
- **Rebuild trigger:** per query. Each query resolves the current test set and its blob shas
  (committed and uncommitted, including untracked, non-ignored test files) and computes only
  missing entries. An edit changes the sha, so a stale entry is never read; old entries are
  simply unused.
- **Maximum staleness:** none for keywords (always completed in the query, DD6); for vectors,
  until the refresh budget allows, and the answer reports how many tests lack vectors.
- **Invalidation:** a format, tokenizer, chunking or model change changes the key or the file
  name; a mismatch is a rebuild, never a silent mix. A corrupt or unreadable database is set
  aside and rebuilt.
- **Loading vectors:** the in-scope tests' vectors are read with one batched query into one
  matrix; Leg 3 measures this on rust's expensive scope. A matrix snapshot keyed like the
  postings snapshot is the fallback.
- No eviction in this flight; the cache can be deleted at any time. Measured sizes in Flight 1
  were 71 to 325 MB per repository.
- Rationale: content addressing makes the cache shared by all worktrees and correct under
  uncommitted edits with no invalidation logic.
- Trade-off: dead entries accumulate until a later eviction command.

**DD6. Refresh inside every query, within a time budget; never block.**
- Keyword features for new blobs are always computed in the query: keyword search is the
  floor and must cover every test. Leg 1 measures a cold keyword pass on rust; if it is too slow
  for a query, `dbug index` prewarms it and the answer says the keyword pass was cold.
- **Vector state**, per model key (repo, revision, chunking, device, dtype), reported in the
  JSON as an enum: `none` (no in-scope test has vectors under this key), `partial`, or
  `complete`.
  - `none`: the model is not loaded and nothing is embedded; the answer is keyword-only with
    the hint `dbug index`. A model pin bump lands here, with the note "model changed".
  - `partial` or `complete`: the model is loaded (the query needs it to encode itself), and new
    or changed in-scope blobs are embedded until the refresh budget is spent. A `partial`
    repository is therefore embedded progressively by successive queries; that is intended.
- **Fallback precedence**, so `notes` are deterministic and tested: extra not installed, then
  model not in the local cache, then vector state `none`, then cache not writable, then tests
  skipped for missing blobs (DD12).
- The refresh budget (default 3 s, `--refresh-budget` and `[query] refresh_budget`) counts
  embedding new blobs only. Model load (about 2.2 s measured) and encoding the query are not in
  it. Worst case, a query takes start-up plus model load plus the budget plus query encoding
  plus the keyword pass; DD10's p95 covers that refresh-active case as well as the warm one.
- Tests without vectors are neither favored nor penalized for it: they are fused on keyword
  ranks only, with the rule chosen and unit-tested in Leg 2. The JSON lists the count and
  the hint.
- **Same ranking after a complete refresh:** a chunk's vector must not depend on which other
  chunks were in its batch (padding and batch shape change float results). Leg 2 chooses and
  records an explicit rule (for example padding to fixed length buckets), with one stored dtype
  used by both cold and incremental builds. Its tests compare the stored vectors themselves,
  not only rankings, across several batch compositions and two thread counts, and then the
  rankings of a cold build and an incremental refresh.
  - *Note (2026-12-14, flight review):* byte-identity of stored vectors holds per machine and per
    torch thread default: thread counts change the fp16 bytes (measured in Leg 2's design
    review), and torch threads are deliberately not pinned. The cold-versus-incremental equality
    test runs at one thread count, not two.
- Rationale: the interface decision ("answer anyway"; a query never blocks on a cold build).
- Trade-off: an agent's first queries after a large change may be partly keyword-only.

**DD7. The query is text; shape B for diff-shaped text, one query otherwise.**
- Input is any text: words, identifiers, paths, or a pasted unified diff. doodlebug never runs
  git to find "the change".
- Keyword features follow the research: BM25 over identifiers and words (S1) and path words
  (P2), fused as the research did. Paths come from diff headers when the text is a diff, and
  otherwise from path-like tokens: a token containing `/`, or ending in a file extension, after
  stripping quotes, backticks and trailing punctuation. The rule is unit-tested.
- Semantic: when the text parses as a unified diff, shape B (per-file pieces of at most 480
  tokens, at most 16) is the default; otherwise one query of at most 2048 tokens (shape A).
  `--shape a|b` overrides. Flight 4's benchmark settles the default.
- Ties are broken by test id, so the same query on the same tree gives the same order. (The
  research broke ties with a seeded random order; DD11 accounts for it.)
- Agents' request to rank the change's own edited test files first is not built: under the
  interface the agent runs its own new and changed tests itself.
- Rationale: the research measured these features on diff text; the free-text path keeps the
  same features so Flight 4 can compare.
- Trade-off: the free-text path is untuned; Flight 4 scores it.

**DD8. JSON on stdout, versioned; default budget 20 tests.**
- stdout carries exactly one JSON object: `schema` (`"doodlebug.query/1"`), the query summary
  (mode, shape, pieces), scope (`expensive` or `all`), the budget, total tests in scope, the
  index state (tests with and without vectors, refresh time), `notes`, and `tests`.
- Per test: `id` (`path`, `case`), `rank`, `score`, `ranks` (`keyword`, `semantic`, null when
  absent), `matched_terms`, `passage` (path, line range, text; the best-matching chunk, or the
  best keyword lines when there is no vector), and a one-line `reason`.
- `--compact` returns only id, rank and score per test. Nothing is written to stderr on
  success (no progress bars). Errors: a JSON object with `error` on stdout, a one-line message on
  stderr, exit code 2 (argparse usage errors also exit 2). A keyword-only fallback and an empty
  result are successes: exit 0, with notes.
- The `reason` is built from the matched terms, paths and ranks by a template, not free text.
- The `passage` is the repository's own text returned to an agent: untrusted content and a
  prompt-injection surface. The README says so; doodlebug never executes it.
- Budget: `--budget 20` (count) or `--budget 5%` (fraction of the tests in scope). Default 20.
  `--all` ranks every test instead of the expensive ones.
- Rationale: the agents asked for one-line reasons, compact output and no stderr noise.
- Trade-off: no human-readable view; printing is the operator's business.

**DD9. Commands and library.**
- `dbug query [TEXT | -]` (stdin with `-`), `dbug index`, `dbug init`, `dbug model fetch`;
  global `--repo PATH` (default: the current directory's git root) and `--config PATH`.
- Library: `doodlebug.search(text, repo=..., config=..., budget=..., scope=...)` returns a
  result object whose `to_dict()` is exactly the CLI's JSON. The CLI is a thin wrapper.
- `dbug index` builds keyword entries and vectors for the default scope (expensive tests), or
  everything with `--all`, offline, and reports counts, the vector state and time as JSON.
- `dbug status` reports the vector state and coverage per scope, with no new decision behind it.
- Leg 1 delivers keyword-only `dbug index` (prewarming keyword entries) and `dbug status`;
  Leg 2 adds vectors to both.
- `--rev COMMIT` on `query`, `index` and `status`: see DD12.
- Rationale: one code path for CLI and library keeps them identical by construction.

**DD10. Speed is measured on rust, fresh commands, network blocked.**
- Configs for the research repositories, expressing the research's expensive tiers as
  `doodlebug.toml` files, are committed under `eval/configs/` (outside `src/`, so the
  consumer-free rule holds) for the five public repositories. The-one is a private consumer:
  its config lives in gitignored `data/configs/`.
- On rust the config's globs must equal the research's tier scope, because only those blobs are
  in the clone. Leg 3 first checks, for each chosen commit, that every in-scope blob (and, for
  the refresh-active case, every changed blob) is present.
- Protocol, written into Leg 3 before the run: the rust replay clone in `--rev` mode (DD12) at
  commits whose test blobs are present, `--config eval/configs/rust.toml`, the default
  (expensive) scope. Two cases: **warm** (vectors complete) and **refresh-active** (a commit
  whose changed tests need embedding). A fixed set of diff-shaped queries from replay changes
  and free-text queries; each run as a fresh `dbug query` process under `unshare -rn`
  (verified working on this host). At least 50 runs per case and query kind; p50, p95 and the
  maximum reported with N, labelled as one machine. Also measured: the cold keyword pass, the
  warm per-query keyword cost and vector loading. The query set is derived from replay data and
  stays in gitignored `eval/runs/`.
- The rust vector build for the expensive scope is a long CPU step (estimated in Flight 1 at
  roughly 2–35 minutes for tier scopes). It runs as a planned background step in Leg 3. Vectors
  built on a GPU in Flight 1 cannot be reused: device and dtype are in the key.
- **No-network test:** in a CLI integration test, `dbug query` runs under `unshare -rn` when
  available, and with the in-process guard otherwise (the test records which). The guard is a
  check, not a security boundary.
- Rationale: the mission's speed criterion names the largest benchmark repository on a laptop
  CPU; this workstation stands in, as in Flight 1.
- Trade-off: one machine; the numbers are labelled with it.

**DD11. Ranking is ported from the research's formulas, checked by tests and one comparison.**
- The product reimplements the research's BM25 (S1), path words (P2), their fusion, RRF
  (k = 60) and the granite chunking constants, as the sketch's `rank.py` and `emb.py` document
  them, with deterministic term order. It does not import or copy the sketch.
- Unit tests on small built fixtures pin the formulas.
- One comparison, not a committed test: on a handful of replay changes, the product's ranking
  (diff text in, shape B) is compared with the sketch's `--commit` ranking for the same tree.
  Scores are compared, and ranks only where untied (the tie rules differ, DD7); rust groups
  differ by design (DD2). Differences are explained in the flight log. Then the sketch is
  deleted.
- Not ported: the sketch's per-repository rules (`rules.py` scopes) and its fixed tie seed.
- Rationale: the research numbers carry over only if the formulas do; the parity oracle needs
  research modules and local clones, which the debrief ruled out.

**DD12. Two ways to read a repository: the working tree (default) or a commit (`--rev`).**
- *(Refined in Leg 1's design, 2026-12-13; the leg is authoritative where they differ:* `--rev`
  uses `git diff-tree` against the empty tree, because `ls-tree` rejects `:(glob)`; modified
  files are hashed with `hash-object --no-filters`; presence comes from one batch listing of the
  object store on promisor clones, never a probe per blob.*)*
- **Working tree:** the test set is `git ls-files -s` (tracked) plus `git ls-files -o
  --exclude-standard` (untracked, not ignored), filtered by the globs. Files git reports as
  deleted drop out and are not hashed; symlinks and submodules are not tests and are skipped;
  skip-worktree entries use the index's blob. Modified files are found
  with git's own status check (stat-based, cheap on a 65k-file tree) and hashed with
  `git hash-object --path`, so line-ending and clean filters match what git would store; the
  text read for ranking is the same bytes that were hashed.
- **`--rev COMMIT`:** the tree and blobs are read from git objects (`ls-tree`, `cat-file
  --batch`), with lazy fetch disabled. It works on bare and blobless clones, as the sketch did.
  A missing blob is `NotAvailableOffline`; doodlebug never fetches. Uncommitted edits play no
  part.
- **A missing blob skips that test, never the query.** Presence is probed per blob in a way
  that survives a miss (git aborts a `cat-file --batch` at the first missing object when lazy
  fetch is off). Skipped tests are counted and noted in the JSON. A fixture test removes a blob
  deliberately. On rust, only the research's tier blobs are present, so `--all` there skips
  most files, with a count.
- **git on untrusted clones** runs with `-c core.fsmonitor=false -c core.hooksPath=/dev/null`,
  no prompts and a scrubbed environment, so a clone's config cannot run a command.
- Both modes key the cache by blob sha, so they share entries.
- Rationale: the research clones are bare, blobless and shallow (verified 2026-12-13), and
  Flight 4's replay queries the tree at a change's parent. A commit is also a reproducible
  benchmark input.
- Trade-off: one more input mode to test.

**DD13. The offline guard belongs to the CLI, not the library.**
- The CLI entry point installs the socket and DNS block for its own process, for every command
  except `dbug model fetch`.
- The library never patches sockets or sets process-wide environment variables: it is embedded
  in an agent's process. It loads the model with `local_files_only=True` and runs git with lazy
  fetch disabled per call.
- Tests use the guard as a context manager that restores the socket module afterwards.
- The no-network test covers both paths: the CLI, and a library call run in a subprocess, each
  under `unshare -rn` when available, with the model present and absent.
- Rationale: monkey-patching `socket` or setting `HF_HUB_OFFLINE` globally would break the
  caller's own networking.

### Added in flight (Leg 4, owner's decisions, 2026-12-14)

Changes from the hands-on session; specs, design reviews and results are in the flight log's
Leg 4 section.

- **H1. Query terms that matched no test.** `query.term_count`, `query.unmatched_count` and
  `query.unmatched_terms` in the JSON (additive to `doodlebug.query/1`); text queries get a note
  listing them; any query gets a note when nothing in it matched any test.
- **H2. String literals as quoted text in the JSON.** The internal `L:` key never reaches the
  output; a deliberate fix to DD8's contract before any outside reader existed.
- **H3. Automatic background indexing, off by default.** `[index] auto` in `doodlebug.toml`,
  overridden by `DOODLEBUG_AUTO_INDEX`; `dbug query` starts one detached, low-priority
  `dbug index` (hidden `--background` flag) behind a lock it hands to the child; a failed build
  cools down for 10 minutes; `index.background` in the JSON; `dbug status` reports it. POSIX
  only; the library never starts a process.
- **H4. `dbug init` prints an annotated example instead of guessing** (see DD2).

### Prerequisites

- [x] `docs/interface.md` reflects the Flight 1 decisions (merged as `ae404db`).
- [x] The model is in the local Hugging Face cache at the pinned revision
  (`models--ibm-granite--granite-embedding-small-english-r2`).
- [x] The six research clones exist under `workspaces/replay/` and `workspaces/hist/`, including
  rust. They are bare, blobless and shallow (replay) or have no checked-out files (hist), so
  they are read with `--rev` (DD12). The blobs present are those the sketch filled; Leg 3
  picks rust commits whose test blobs are present.
- [x] The sketch exists at `docs/research_notes/Alignment sketch/` with its own environment, for
  DD11's comparison. *(Deleted at landing; last in commit `dab89c1`.)*
- [x] CPU-only workstation (20 threads, 15 GB), SQLite with FTS available.
- [x] `unshare -rn` works on this WSL host (`unshare -rn true` succeeded, 2026-12-13).

### Pre-Flight Checklist

- [x] All open questions resolved
- [x] Design decisions documented
- [x] Prerequisites verified
- [x] Validation approach defined
- [x] Legs defined

---

## In-Flight

### Technical Approach

New modules in `src/doodlebug/`, written test-first from `docs/interface.md`, with the sketch as
reference only:

- `guard.py`: the CLI's offline guard (DD13), usable as a context manager in tests.
- `git.py`: the one git helper (lazy fetch off, no prompts, return codes checked, missing objects
  as `NotAvailableOffline`), working-tree and `--rev` reads (DD12).
- `config.py`: load, validate and default `doodlebug.toml`; the starter config for `init`.
- `discover.py`: the test set from the config: ids, groups, member blob shas, the expensive flag.
- `versions.py` (or one constants block): the JSON schema id, cache format, tokenizer and
  chunking versions, with a test that changing any of them changes the cache file name or key.
- `cache.py`: the SQLite cache (DD5).
- `keyword.py`: tokenization, per-blob term counts, BM25 and path words over the current test
  set.
- `semantic.py` (needs the extra): model loading from the local cache, chunking, encoding,
  query shapes.
- `search.py`: query parsing, refresh within budget, fusion, budgets, reasons, the result
  object; the library entry point `doodlebug.search`.
- `cli.py`: `query`, `index`, `status`, `init`, `model fetch`.
- A test greps `src/` for the six research repositories' names, enforcing the consumer-free rule.
- `tests/test_cli.py::test_no_arguments_prints_help` and the version test are updated with the
  new CLI; the stale description in `pyproject.toml`, `src/doodlebug/__init__.py` and the CLI
  help is replaced.

`eval/configs/` holds the six research repositories' configs. Speed and comparison scripts that
name research repositories live outside `src/` (under `eval/`).

### Checkpoints

- [x] Keyword-only query works end to end from the CLI and the library on a fixture repository
  (working tree and `--rev`) and on the rust research clone with `--rev`, from a config outside
  the clone.
- [x] Cold and warm keyword passes on rust measured; decision recorded on whether `dbug index`
  must prewarm keywords.
- [x] Model fetch, vectors, `dbug index`, `dbug status` and in-query refresh work with the tiny
  test model; stored vectors are batch-independent and incremental and cold rankings are
  identical on the fixture.
- [x] Rust expensive-scope vectors built; speed measured warm and refresh-active, network
  blocked; p50, p95 and max recorded with N.
- [x] Comparison with the sketch recorded; the sketch deleted.
- [x] README and `CLAUDE.md` describe the commands, config and install.

### Adaptation Criteria

**Divert if**:
- The fused default cannot meet 10 s p95 on rust after reasonable work. Per the mission, the
  default may switch to keyword-only without reopening the mission; the owner decides, and the
  numbers are recorded.
- A cold keyword pass on rust is so slow that even `dbug index` prewarming does not make a
  query keyword-complete within seconds; the keyword cache design is revisited.
- Vectors cannot be made batch-independent on CPU, so "same ranking after a complete refresh"
  cannot hold; the owner decides whether near-tie reordering is acceptable.

**Acceptable variations**:
- Config key names, JSON field names and module boundaries may change during the legs, recorded
  in the flight log, as long as the decisions above hold.
- The refresh budget default may change after Leg 3's measurement.
- The keyword index may use SQLite FTS5 instead of hand-built postings, if it gives the same
  BM25 scores on the fixture tests.
- A postings or matrix snapshot keyed by a hash of the sorted (id, blob) set may replace the
  per-query computation if the per-query cost misses the speed criterion (DD5).

### Legs

> **Note:** These are tentative suggestions, not commitments. Legs are planned and created one at
> a time as the flight progresses. This list will evolve based on discoveries during
> implementation.

- [x] `keyword-search` - Config and `dbug init`; discovery in working-tree and `--rev` mode,
  with missing blobs skipped; the CLI guard and git helper; the keyword cache and ranking; query
  parsing; JSON, budgets and scope; the library call; keyword-only `dbug index` and
  `dbug status`; the stale text; `eval/configs/`; cold and warm keyword passes on rust
  measured. High-risk (new cache, new interface). A large but single slice: every part is needed
  for the first working query.
- [x] `semantic-default` - The `semantic` extra and dev setup; `dbug model fetch` with the
  safetensors-only rule; chunking and batch-independent vectors; `dbug index` and `dbug status`;
  the vector state and refresh within budget; fusion as the default with the keyword-only
  fallback and notes; tests on a tiny model. High-risk (cache, determinism).
- [x] `speed-and-comparison` - Build rust's expensive-scope vectors (a long background step);
  run DD10's protocol warm and refresh-active under `unshare -rn`; the sketch comparison (DD11).
  A divert point: if the fused default misses 10 s p95, the owner decides before the flight
  goes on.
- [x] `hat-and-alignment` *(optional)* - The owner uses `dbug query` on research clones (configs
  outside the clones) and on fresh agent-style queries; fixes inline per the fix-vs-feature
  gate. Then the sketch is deleted (at landing if this leg is skipped), and the docs and the
  mission are read line by line against what was built.

---

## Post-Flight

### Completion Checklist
- [x] All legs completed
- [ ] Code merged
- [x] Tests passing
- [x] Documentation updated (README, `CLAUDE.md` including the cache's location in its
  data-locality rule, `docs/interface.md` open questions that this flight settled, mission read
  line by line)
- [x] The sketch deleted

### Verification

- `uv run pytest` passes, including the no-network test, the config, discovery, cache, keyword,
  fusion and refresh-equality tests; `uv run ruff check . && uv run ruff format --check .` clean.
- On a fixture repository: `dbug init --print`, `dbug index`, `dbug query "..."` return JSON
  matching DD8, and building the index changes no tracked file (`git status` clean before and
  after).
- On the rust replay clone with `--rev` and `--config eval/configs/rust.toml`: the speed numbers from DD10,
  p50 and p95 with N, recorded in the flight log.
- With the model absent (an empty `HF_HUB_CACHE`) or the extra not installed, a query answers
  keyword-only and the JSON says so.
