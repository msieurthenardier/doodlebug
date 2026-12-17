# Leg: keyword-search

**Status**: completed
**Flight**: [Index and query](../flight.md)

## Objective

A keyword-only `dbug query` works end to end, from the CLI as JSON and as a library call, over
the tests a `doodlebug.toml` names, in working-tree and `--rev` mode, backed by a per-user SQLite
keyword cache, with the research's keyword ranking, plus keyword-only `dbug index`,
`dbug status` and `dbug init`.

## Context

- Design decisions that apply (all in `../flight.md`): DD2 (config), DD5 (cache, keyword part),
  DD6 (keywords always completed in the query; fallback precedence), DD7 (query text and
  features), DD8 (JSON), DD9 (commands and library), DD11 (research formulas, not the sketch's
  code), DD12 (working tree and `--rev`; missing blobs), DD13 (guard in the CLI only).
- This leg is keyword-only. Semantic search (the `semantic` extra, the model, vectors) is
  Leg 2. Every output field Leg 2 will fill exists now, with the keyword-only values the
  fallback rules give (vector state `none`, first note "semantic ranking is not installed").
- Reference only, never imported or copied: `docs/research_notes/Alignment sketch/`
  (`rank.py`, `rules.py`, `sketch.py`, `guard.py`). The research formulas are restated below;
  the sketch shows one way to implement them. Its per-repository rules (`rules.py`
  `is_expensive_base`, `KEYS`, `tree_tests`) and its fixed tie seed are not ported.
- Clones under `workspaces/` are other projects' code: read-only, untrusted. Only plain reads
  through the git helper. Never check out, fetch or write there.
- Flight log: no prior legs.

## Inputs

- The scaffold: `src/doodlebug/__init__.py`, `__main__.py`, `cli.py`; `tests/test_cli.py`;
  `pyproject.toml` (no runtime dependencies; dev: pytest, ruff); `uv.lock`.
- Research clones: `workspaces/replay/{rust,the-one,calcom,grafana,discourse,nextjs}` (bare;
  rust is blobless and shallow, with only the research's tier-scope blobs present for the trees
  the sketch indexed). Tree shas the sketch indexed are in the file names under
  `data/sketch/<repo>/index-v1-tier-<tree>.pkl`.
- The sketch's own environment at `docs/research_notes/Alignment sketch/.venv`, for the one-off
  scope check below.

## Outputs

- New modules under `src/doodlebug/` (names may vary; boundaries per the flight's Technical
  Approach): `guard.py`, `git.py`, `config.py`, `discover.py`, `cache.py`, `keyword.py`,
  `search.py`, `versions.py` (or one constants block), and a rewritten `cli.py`. A public
  `doodlebug.search` in `__init__.py`.
- Tests under `tests/` for each, with small git repositories built in `tmp_path` as fixtures.
- `eval/configs/{rust,calcom,grafana,discourse,nextjs}.toml` committed; the-one's config at
  `data/configs/the-one.toml` (gitignored, not committed).
- `pyproject.toml`: new description. No runtime dependency is added in this leg.
- README and `CLAUDE.md` updated for the commands, the config, and the cache location.
- Flight log: Leg 1 entry with the measurements and the scope check.

## Acceptance Criteria

### Config and `init`
- [x] `doodlebug.toml` at the repo root is found automatically; `--config PATH` and
  `DOODLEBUG_CONFIG` override it (flag wins over environment). It is read with `tomllib`.
- [x] The config accepts `version = 1`, zero or more `[[tests]]` entries (zero gives an empty
  answer with a note), and an optional
  `[model]` (`repo`, `revision`) and `[query]` (`refresh_budget`, `budget`). Each `[[tests]]`
  entry has `paths` (list of globs, required), optional `exclude` (list of globs), `expensive`
  (bool, default false) and optional `siblings` (list of extensions such as `[".stderr",
  ".stdout"]`; DD2's `group = "stem"` expressed per entry, see Implementation Guidance 4).
- [x] Unknown keys, a missing or unsupported `version`, a `[[tests]]` entry without `paths`, a
  `revision` that is not 40 or 64 hex characters, and invalid TOML are errors: JSON `error` on
  stdout, one line on stderr, exit 2. A glob that matches nothing is a note, not an error.
- [x] A `[cache]` section in the project config is an error that says the cache location comes
  from `DOODLEBUG_CACHE` (DD5).
- [x] `dbug init` writes `doodlebug.toml` at the repo root from general conventions, including
  the `[model]` pin from DD2, and refuses (exit 2) if the file exists; `dbug init --print`
  writes it to stdout instead and writes nothing. The written file parses and validates. When
  no starter glob matches anything, it writes a valid config whose `[[tests]]` example is
  commented out, and says so.
- [x] The starter conventions name no consumer: only general ecosystem patterns, restricted to
  code-file extensions so images and support files are not counted as tests.
- [x] The config is never read from a `--rev` tree: it comes from `--config`, `DOODLEBUG_CONFIG`,
  or the working tree's root. A bare repository needs `--config` or `DOODLEBUG_CONFIG`; without
  either it is an error naming them. (An untrusted revision must not drive doodlebug.)

### Discovery
- [x] Working-tree mode (default): the test set is tracked files plus untracked, non-ignored
  files matching an entry's `paths` and not its `exclude`, using git's `:(glob)` pathspec
  matching (`:(top,glob)`, so the current directory does not matter). Modified and untracked
  files are hashed from disk with `git hash-object --no-filters` (no filter driver runs);
  files git reports as deleted drop out; symlinks and submodule entries (gitlinks) are skipped;
  skip-worktree entries use the index's blob; unmerged entries (stages 1–3) are deduplicated
  and hashed from disk.
- [x] `--rev TREE-ISH` (a commit, tag or tree sha) reads the tree from git objects, with git
  evaluating the same pathspecs (`git diff-tree -r --no-renames -z --raw <empty tree> <rev> --
  <pathspecs>`; the empty tree's id from `git hash-object -t tree /dev/null`, so SHA-256
  repositories work). It works on a bare clone. Uncommitted edits play no part. A test checks
  that `--rev HEAD` and working-tree discovery agree on a clean fixture.
- [x] **Presence, without ever probing an absent blob one by one** (each such probe costs about
  15 s on the blobless rust clone, and `cat-file --batch-check` aborts there rather than
  printing `missing`). Presence reflects **this repository's object store**, not the cache. In a
  promisor or partial clone (detected through the git helper: `git config --get-regexp
  '^remote\..*\.promisor$'` true, or `extensions.partialclone` set), the present set is one
  `git cat-file --batch-check --batch-all-objects --unordered` call (0.64 s on rust; object
  names from stdout only), intersected with every wanted blob, owners and siblings, cached or
  not. Otherwise a plain `--batch-check` over the blobs not in the cache, using its `missing`
  lines (cached blobs in a normal repository are assumed present). Passage reads use only
  blobs in the present set; a returned test whose blob is absent gets `passage: null`. Tested on a fixture with a
  deleted loose blob (normal path) and a fixture with `remote.origin.promisor=true` (promisor
  path).
- [x] An owner blob that is not present skips that test, never the query; a sibling blob that is
  not present is left out of its group (as the research did for an absent sibling). The JSON
  counts both and a note names the counts. Skipped tests are removed before N, df, average
  length and P2's N are computed, and from `total_tests`. Nothing is fetched.
- [x] Glob behaviour is tested on: a leading `**/`, a trailing `/**`, `**` matching zero
  directories, `*` not crossing `/`, dotfiles, and case sensitivity.
- [x] Siblings: files whose path equals a test's path minus its final extension plus a listed
  sibling extension join that test; the test id is the owner's path. Sibling paths are found by
  exact lookup in a full listing, since they do not match the owner's globs: in `--rev` mode
  `ls-tree -r` of the tree (0.14 s on rust); in working-tree mode `ls-files -s` plus
  `ls-files -o --exclude-standard`. Siblings go through the same modified, deleted and
  hash-from-disk handling as owners (a re-blessed `.stderr` is a modified sibling). Tests cover a
  modified, a deleted and an untracked sibling. A sibling file is never a test on its own
  unless an entry's `paths` matches it directly.
- [x] A file matched by several entries is expensive if any matching entry says so.

### Keyword ranking (research formulas, Implementation Guidance 6)
- [x] BM25 (S1), path words (P2) and their RRF fusion (SP) follow the formulas below, in float64.
  Unit tests on hand-built corpora check scores against values computed by hand (or by a direct
  formula in the test), including: a group's document is the sum of its members, counted as a
  multiset (two members with the same blob count twice); df, N and average length count
  distinct documents; identical contents share a score; terms are summed in sorted order.
  (The research computed partly in float32; DD11's comparison uses a relative tolerance of
  1e-5.)
- [x] Ties are broken by test id: the same query on the same tree always gives the same order.
- [x] Diff-shaped text (a line starting `diff --git `, or a `--- ` line directly followed by a
  `+++ ` line) uses only the changed lines (`+`/`-`) of files that count as code, and P2 words
  from those files' paths. Parsing is hunk-aware (it follows `@@` line counts), so a removed
  line beginning `-- ` is content, not a header. Both `---` and `+++` paths are registered
  (a rename gives two files); a one-letter prefix (`a/`, `b/`, `i/`, `w/`, `c/`, `o/`) is
  stripped, and unprefixed paths (`--no-prefix`) are kept as they are. A file counts as code if
  it passes the code rules and is not in the discovered test set of any entry (regardless of
  `expensive`). A diff with no code files returns an empty list with a `no_query` reason; a
  diff-shaped text from which no file can be parsed gets a distinct `no_query` reason. Both
  exit 0.
- [x] Other text: P2 words are all words of the text; identifiers and literals come from the
  whole text. Text with no usable words returns an empty list with a `no_query` reason.

### Cache
- [x] The cache is one SQLite file under `DOODLEBUG_CACHE`, else `$XDG_CACHE_HOME/doodlebug`, else
  `~/.cache/doodlebug`; its file name carries the cache format version. Nothing is written
  into the repository or its `.git`: a test snapshots the `.git` directory's file list and
  mtimes first, runs `index` and `query`, then compares, and checks `git status --porcelain`
  with `GIT_OPTIONAL_LOCKS=0` so the check itself writes nothing.
- [x] Keyword entries are keyed by (blob sha as full hex, tokenizer version). BM25 statistics are
  computed per query over the current set; there is no stored corpus snapshot.
- [x] Only blobs missing from the cache are read and tokenized. A second query on the same tree
  tokenizes no blob (a test counts tokenizer reads). Passage reads are separate: only returned
  tests, at most 50 per answer (later tests get `passage: null` and one note), read in one batch
  (`cat-file --batch` for committed blobs, disk for working-tree files).
- [x] Changing the cache format version or the tokenizer version changes the file name or the key
  (a test checks both), so old entries are never read.
- [x] Two concurrent processes indexing the same repository both succeed (`INSERT OR IGNORE`,
  short transactions, a short `busy_timeout`). If the write lock is not had in time, or the
  cache directory is read-only, the query still answers, without writing, with a note.
- [x] A corrupt cache file is renamed aside and rebuilt; the query answers.

### Output, budgets, CLI and library
- [x] `dbug query TEXT` and `dbug query -` (stdin) print exactly one JSON object on stdout with
  the fields in Implementation Guidance 8, and nothing on stderr on success.
- [x] `--budget 20` (count) and `--budget 5%` (ceil of the fraction of `total_tests`, after skipped
  tests are removed, at least 1);
  default 20, or `[query] budget` (a TOML integer or a string such as `"5%"`). A count below 1,
  a fraction of 0% or over 100%, and anything non-numeric are errors (exit 2). A budget larger
  than the scope returns the whole scope. `--all` ranks every test; the default ranks expensive tests,
  or everything with a note when no entry is expensive.
- [x] `--compact` gives only `id`, `rank`, `score` per test (other top-level fields unchanged).
- [x] `matched_terms`, `passage` (best keyword lines) and a template `reason` are present for each
  test; the reason names the matched path words and the top terms with their contributions.
- [x] `doodlebug.search(text, repo=..., config=..., rev=..., budget=..., scope=...)` returns an
  object whose `to_dict()` equals the CLI's JSON for the same inputs (a test compares them).
- [x] `dbug index` (keyword entries for the default scope, or `--all`) and `dbug status` (tests in
  scope, with keyword entries, skipped for missing blobs, vector state `none`) print JSON.
  `status` is read-only: it never creates or writes the cache (it opens an existing file
  read-only) and uses the same presence rules.
- [x] Errors (no git repository, bad config, bad `--rev`) are a JSON `error`, one stderr line,
  exit 2. A keyword-only answer and an empty result exit 0.
- [x] `dbug` with no arguments prints help and exits 0; `--version` still works.
- [x] `main()` installs the guard and restores it in `finally`, so in-process tests (the existing
  `tests/test_cli.py` style) leave `socket` unpatched; a test checks `socket` is restored after
  `main()` returns.

### Offline and consumer-free
- [x] The CLI installs the offline guard (sockets and DNS blocked in its own process) before
  anything else runs. The library never patches `socket` or sets process-wide environment
  variables. The guard is a context manager in tests and restores the socket module.
- [x] A test runs `dbug query` on a fixture repository in a subprocess under `unshare -rn` when
  available (otherwise with the guard, and the test records which), and a library call the same
  way; both answer.
- [x] git always runs through one helper with lazy fetch disabled (`GIT_NO_LAZY_FETCH=1`), no
  prompts (`GIT_TERMINAL_PROMPT=0`), no optional locks (`GIT_OPTIONAL_LOCKS=0`),
  `-c core.fsmonitor=false -c core.hooksPath=/dev/null`, inherited `GIT_*` variables removed,
  `-C <root>`, stderr captured (git's "lazy fetching disabled" warning must not reach the
  user), and return codes checked. git older than 2.43 (where `GIT_NO_LAZY_FETCH` is
  honoured, as verified here) is an error.
- [x] A test fails if any `.py`, `.toml` or `.txt` file under `src/` contains (case-insensitive) `the-one`, `the_one`,
  `calcom`, `cal.com`, `grafana`, `discourse`, `nextjs`, `next.js` or `rust-lang`.
- [x] Stale text replaced: `pyproject.toml` description, the `src/doodlebug/__init__.py`
  docstring, and the CLI description now describe a search tool over a project's tests.

### Research configs and measurements (one-off, results in the flight log)
- [x] `eval/configs/{rust,calcom,grafana,discourse,nextjs}.toml` and `data/configs/the-one.toml`
  express the research's tier scopes (Implementation Guidance 10). **Scope check:** for each of
  the six repositories, at one tree the sketch indexed, the set of test ids `dbug` finds (with
  `--rev` and the config) equals the set of tier test paths the sketch's `rules.tree_tests` finds
  for that tree, and `dbug` reports zero skipped tests there (so equality cannot come from
  silently dropped tests). Run as a one-off script in the sketch's environment (it may import
  the sketch; it is not committed under `src/` or `tests/`). Counts and equality are logged.
- [x] On rust, at one tree the sketch indexed, with an empty `DOODLEBUG_CACHE` and under
  `unshare -rn`: the time of a cold `dbug index --rev`, then the p50 and max over 10 fresh
  `dbug query --rev` runs (5 diff-shaped from replay changes, 5 free-text), all logged with N.
  **Rule fixed before the run:** keywords are the floor, so a query always completes the keyword
  pass (DD6). If the keyword refresh in a query (`index.refresh_seconds`, wall time) exceeds a
  module constant of 10 s (overridable in tests), the answer also carries the note
  "keyword index was cold; run `dbug index` ahead of queries", and the flight log flags it to
  the owner as a divert check (flight Adaptation Criteria). The measured numbers and which case
  applied are recorded.

### Quality
- [x] `uv run pytest` passes; `uv run ruff check . && uv run ruff format --check .` are clean.
- [x] README: install, `doodlebug.toml` (with an example), the commands, the cache location, and
  that `passage` text is the repository's own content, untrusted. `CLAUDE.md`: the commands, and
  the data-locality rule names the per-user cache.

## Verification Steps

- `uv run pytest -q` (all new tests), `uv run ruff check . && uv run ruff format --check .`.
- On a scratch repository in `/tmp` or the scratchpad: `dbug init --print`, `dbug init`,
  `dbug index`, `dbug status`, `dbug query "some words"`, `git diff | dbug query -`,
  `dbug query --compact --budget 5% ...`, `git status --porcelain` empty before and after.
- `DOODLEBUG_CACHE=$(mktemp -d) unshare -rn uv run dbug query --repo workspaces/replay/rust
  --rev <tree> --config eval/configs/rust.toml "borrow checker lifetime"` answers with JSON.
  (`uv run` must resolve before `unshare`; if it needs the network, call the venv's `dbug`
  directly.)
- The scope-check script's output (six equalities) and the rust timings appear in the flight log.
- `grep -ril -e calcom -e grafana -e discourse -e nextjs src/` finds nothing.

## Implementation Guidance

1. **Write tests first** for each module, from this spec and the flight's DDs. Build fixture
   repositories with `git init` in `tmp_path` (set `user.name`/`user.email` and
   `commit.gpgsign=false` per repo via `-c`, never globally).

2. **`git.py` — the one git helper.** One function runs git with the hardened environment and
   options in the acceptance criteria, `cwd` or `-C` the repository, captures output, checks the
   return code and maps failures to a `DoodlebugError` subclass with a one-line message. Missing
   objects map to `NotAvailableOffline`.
   - Working tree: `git ls-files -s -z -- <pathspecs>` (mode 120000 = symlink, 160000 =
     gitlink: skip); `git ls-files -o --exclude-standard -z -- <pathspecs>`; `git diff-files
     --name-status -z` for modified (M) and deleted (D) files; `git ls-files -v` or
     `--format` for skip-worktree; `git hash-object --no-filters --stdin-paths` for modified,
     untracked and unmerged files (no clean filter driver runs on the working tree).
   - `--rev`: `git diff-tree -r --no-renames -z --raw <empty-tree> <rev> -- <pathspecs>`
     (`ls-tree` does not support `:(glob)` magic: verified). Skip modes 120000 and 160000.
   - Pathspecs: each `paths` glob as `:(top,glob)<glob>`, each `exclude` as
     `:(top,glob,exclude)<glob>`. Run per entry so each file's entry (and expensive flag) is
     known. Siblings by exact lookup in one full listing.
   - Presence: as in the acceptance criteria (promisor: `--batch-all-objects`; otherwise
     `--batch-check` with `missing` lines). Never one probe per absent blob.
   - Reading blobs: `git cat-file --batch` for present blobs; working-tree files read from disk
     for modified and untracked ones.

3. **Text normalisation.** Decode UTF-8 with `errors="replace"`, convert `\r\n` to `\n` before
   tokenizing (so disk and blob reads give the same features). A file containing a NUL byte in
   its first 8 KB is binary: zero terms, length 1.

4. **Config (`config.py`).** `[[tests]]` entries: `paths`, `exclude`, `expensive`, `siblings`.
   This replaces DD2's `group = "stem"` with an explicit `siblings` list (allowed by the
   flight's acceptable variations; record it in the flight log), because it says which files
   own a group (rust's `.rs`) and which join it. Defaults: `budget = 20`, `refresh_budget = 3.0`
   (used in Leg 2), model = the built-in default pin `ibm-granite/granite-embedding-small-
   english-r2` @ `2ab6fa8ea2d674564defd37171ae19079b864b33`. The JSON records whether the model
   came from the config or the built-in default. Starter conventions for `init` (generic):
   expensive (each directory pattern combined with code extensions, e.g. `**/e2e/**/*.ts`) —
   `**/e2e/**`, `**/cypress/**`, `**/playwright/**`, `**/*.e2e.*`,
   `**/*.spec.ts` under an `e2e`/`playwright` directory, `**/spec/system/**`,
   `**/spec/features/**`, `**/features/**/*.feature`, `**/tests/browser/**`, `**/tests/ui/**`,
   `**/tests/integration/**`, `**/tests/system/**`; not expensive — `**/test_*.py`,
   `**/*_test.py`, `**/*_test.go`, `**/*.test.{js,ts,...}` as separate globs, `**/*_spec.rb`,
   `**/__tests__/**`; with common excludes (`**/node_modules/**`, `**/vendor/**`,
   `**/fixtures/**`, `**/__snapshots__/**`). Only globs that match something in the repository
   are written, so the starter is short; a comment header tells the operator to review it.

5. **Cache (`cache.py`).** One file `doodlebug-cache-v<N>.sqlite`. Tables (names may vary):
   `blob_terms(tokver INT, term TEXT, blob TEXT, tf INT, PRIMARY KEY(tokver, term, blob))
   WITHOUT ROWID` (serves the per-term lookups); `blob_len(blob TEXT, tokver INT, len INT,
   PRIMARY KEY(blob, tokver))` storing the raw sum of term counts (`max(1, …)` is applied per
   document, not per blob). A blob with zero terms still gets a `blob_len` row, which is how
   "already tokenized" is known. Leg 2 adds vector tables in the same file. WAL, `busy_timeout` about
   200 ms, write per batch of blobs in short transactions, `INSERT OR IGNORE`. Read-only
   directory: open `file:...?mode=ro` (or `immutable=1` if WAL files cannot be created); no
   file at all and an unwritable directory: use an in-memory database for this query, with a
   note. Corrupt (`sqlite3.DatabaseError` on open or integrity probe): `os.replace` it to
   `...corrupt-<timestamp>` and start fresh; if the rename loses a race, just reopen.

6. **Keyword ranking (`keyword.py`) — the research formulas.**
   - Tokenizer (research `extract_tokens` / `doc_terms`): skip lines longer than 2000
     characters. Literals: `LIT_RE = '([^'\n\\]{4,200})'|"([^"\n\\]{4,200})"|`([^`\n\\]{4,200})``;
     a literal whose stripped length is at least 4 becomes the term `"L:" + literal`.
     Identifiers: `IDENT_RE = [A-Za-z_][A-Za-z0-9_]{4,}`, dropped if their lowercase form is in
     `KEYWORDS` (the research list in `rules.py`, copied as data). Term counts per blob.
   - BM25 (S1), k1 = 1.2, b = 0.75: documents are the distinct member-blob tuples of the tests
     in scope (a test's document = sum of its members' term counts; length = max(1, sum of
     counts)). N = number of distinct documents, avg = mean length over them, df = number of
     distinct documents containing the term. idf = ln(1 + (N − df + 0.5)/(df + 0.5)); a term's
     contribution = idf · tf · (k1 + 1) / (tf + k1 · (1 − b + b · len/avg)). Query terms are
     the set of identifiers plus `"L:"`-prefixed literals of the query, summed in sorted order.
     Each test gets its document's score.
   - Computed in SQL per query: load the current (document id, member position → blob)
     mapping into a temporary table (a multiset: never keyed by (document, blob)), then sum
     postings for the query's terms only, grouped by document and term; document lengths from
     `blob_len` summed per document, then `max(1, …)`.
   - P2 (path words): `split_words` (camelCase split, lowercased, non-alphanumerics split) and
     `path_tokens` (each segment, final extension removed from the last). Over the test ids in
     scope: df(w) = number of test paths containing word w; drop words in more than 20% of test
     paths; query words kept if not in `STOP_PATH`, not dropped, at least 3 characters and not
     all digits; a test's P2 = Σ ln(N / df(w)) over the kept words in its path (sorted order).
     `STOP_PATH` is the research list minus consumer names: remove `discourse` and `rustc`
     (record the change; DD11's comparison accounts for it).
   - Fusion: fractional (average) ranks of P2 and S1 (descending score, ties share the mean
     rank), SP = 1/(60 + rank_P2) + 1/(60 + rank_S1); final rank by SP descending, ties by test
     id ascending.
   - Diff-shaped queries: per-file changed lines, parsed hunk by hunk (acceptance criteria
     above); `/dev/null` ignored. Files that count as code: the research's `is_code` rule without the tier
     part — extension in `CODE_EXT`, no directory segment in `NONCODE_SEG`, name not matching
     `NONCODE_NAME` — and not in the discovered test set of any entry. Remove `missions`, `evals`,
     `sorties`, `squawks` and `maintenance` from `NONCODE_SEG` (one consumer's layout; record
     it). Identifiers and literals from the code files' changed lines (the leading `+`/`-`
     removed); P2 words from those files' `path_tokens`.
   - Free text: P2 words = `split_words(text)`; identifiers and literals from the text's lines.
     (This is the research's text mode. It replaces DD7's "path-like tokens" rule, since
     `split_words` already yields a path's words; record it.)
   - `ranks.keyword` is the SP rank (the keyword fusion); Leg 2 adds `ranks.semantic`.
   - Rank arithmetic in plain Python (lists and dicts) is fine at rust's size; `numpy` is not
     added in this leg (Leg 2 brings it with the vectors).
   - `matched_terms`: the test's top BM25 terms by contribution (at most 5) and its P2 words
     with weights. `passage` without vectors: the line of the test's owner file (or a member)
     with the most distinct matched query terms, with up to 2 lines of context, text at most 300
     characters, with path and 1-based line range; null if nothing matched.

7. **`search.py`.** `search(text, *, repo=".", config=None, rev=None, budget=None, scope=None,
   shape=None, compact=False)` → a result object. Steps: resolve the repo root (`git rev-parse`;
   with `--rev`, bare repositories are allowed); load the config; discover; refresh keyword
   entries for missing blobs (always completed; DD6); rank; cut to budget; build the dict.
   Notes in a fixed order: DD6's fallbacks first (semantic not installed, model not in the
   local cache, vector state `none`, cache not writable, tests or members skipped for missing
   blobs), then: no `[[tests]]` entries, a glob matched nothing, no expensive entry, keyword
   index was cold, passages capped. A test pins the order.

8. **JSON (`doodlebug.query/1`)**, top level: `schema`, `query` (`kind`: `diff` | `text`,
   `chars`, `mode`: `keyword` in this leg, `shape`: null in this leg, `files` for a diff),
   `repo` (`root`, `rev` or null), `config` (`path` or null, `model_source`: `config` |
   `default`), `scope` (`expensive` | `all`), `budget` (`kind`: `count` | `fraction`, `value`,
   `n`), `total_tests`, `returned`, `index` (`keyword_complete`: bool, always true in this leg, `vectors`: `none` |
   `partial` | `complete`, `with_vectors`, `without_vectors`, `skipped_missing_blobs`,
   `refresh_seconds`), `notes` (list of strings), `no_query` (null or `{reason}`), `tests`.
   Per test: `id` (`path`, `case`: null), `rank`, `score`, `ranks` (`keyword`, `semantic`:
   null), `matched_terms` (`terms`: [{`term`, `contribution`}], `path_words`: [{`word`,
   `weight`}]), `passage` (`path`, `start_line`, `end_line`, `text`, or null), `reason`.
   Floats rounded to 6 significant digits; keys in a fixed order.

9. **CLI (`cli.py`).** Subcommands `query`, `index`, `status`, `init`; global `--repo`,
   `--config`, `--rev` where it applies. The entry point installs the guard first (before
   importing anything that could open a socket), then dispatches. Errors: catch
   `DoodlebugError` → JSON `error` on stdout, one line on stderr, exit 2. Unexpected exceptions
   propagate (a traceback is a bug).

10. **Research configs.** Express each tier rule from `rules.py:is_expensive_base` as globs with
    `expensive = true`:
    - rust: `paths = ["tests/ui/**/*.rs"]`, `exclude = ["tests/ui/**/auxiliary/**"]`,
      `siblings = [".stderr", ".stdout"]`.
    - calcom: `**/*.e2e.ts`. grafana: `e2e-playwright/**/*.spec.ts`.
    - discourse: `spec/system/**/*_spec.rb`, `plugins/*/spec/system/**/*_spec.rb`.
    - nextjs: `test/{e2e,production,development}/**/*.test.{ts,js,tsx,jsx}` as 12 separate
      globs (git globs have no braces).
    - the-one: `tests/browser/**/test_*.py` (in `data/configs/`, gitignored).
    Each file states in a comment that it reproduces the research's tier scope. The scope check
    proves them; fix a config until its set equals the sketch's, and record any rule that
    cannot be expressed.

11. **Measurements on rust** (acceptance criteria above): build the query texts from the replay
    clone's history with read-only git (`git diff <parent> <commit>` of replay changes whose
    parent tree the sketch indexed — the sketch's `data/sketch/rust/` file names give the
    trees), kept in gitignored `eval/runs/`. Run the installed `.venv/bin/dbug` directly under
    `unshare -rn`. Log N, p50, max, and the machine (20 threads, CPU only).

12. **Docs.** README and `CLAUDE.md` as in the acceptance criteria. Do not edit
    `docs/interface.md` decisions; Leg 4 or landing closes its open questions.

## Edge Cases

- **Not a git repository / `--rev` unknown:** error, exit 2.
- **Bare repository without `--rev`:** error naming `--rev`.
- **Empty scope** (globs match nothing): empty `tests`, note, exit 0.
- **No expensive entries:** default scope ranks everything, with a note.
- **Query text empty or only stop words:** `no_query` reason, exit 0.
- **Huge stdin** (a pasted diff of megabytes): no crash; lines over 2000 characters are skipped
  by the tokenizer as in the research.
- **Test file deleted in the working tree:** dropped, not hashed.
- **Untracked test file:** included, hashed from disk.
- **A sibling present without its owner:** not a test (unless `paths` matches it).
- **Two ids with identical content:** same S1; order by P2, then id.
- **Read-only or locked cache:** answers without writing, with a note.
- **Non-UTF-8 paths from git:** `-z` output decoded with `surrogateescape` internally (it
  round-trips to git); in JSON, ids are written with `backslashreplace`.
- **Owner present, sibling blob absent:** member left out, counted, noted.
- **CLI run from a subdirectory:** `:(top,...)` pathspecs and `-C <root>` make the result the
  same as from the root.
- **Unparseable diff** (diff-shaped, no file parsed): distinct `no_query` reason, exit 0.
- **A working-tree file vanishes or is unreadable between listing and hashing** (a race): treated
  as deleted, dropped, with a note.
- **A path containing a newline** (`hash-object --stdin-paths` is newline-delimited): skipped,
  with a note.
- **Cached blob absent from this clone:** counted as missing (presence is per object store),
  `passage: null` if returned.

## Files Affected

- `src/doodlebug/__init__.py` — docstring; export `search`.
- `src/doodlebug/cli.py` — rewritten.
- `src/doodlebug/{guard,git,config,discover,cache,keyword,search,versions}.py` — new.
- `tests/test_cli.py` — kept tests still pass; new test files per module.
- `pyproject.toml` — description.
- `eval/configs/*.toml` — new (five files). `data/configs/the-one.toml` — new, gitignored.
- `README.md`, `CLAUDE.md` — commands, config, cache.
- `missions/01-test-search/flights/02-index-and-query/flight-log.md` — Leg 1 entry.

## Citation Audit

Design review 1 (Developer, 2026-12-13) verified on git 2.43.0: `ls-tree` rejects `:(glob)`;
`diff-tree` against the empty tree with `:(glob)`/`:(glob,exclude)` returns rust's 20,552 tier
owners in 0.11 s; `cat-file --batch-check` aborts on an absent blob in the blobless rust clone
(each absent probe about 15 s); `--batch-all-objects` lists 674,567 present objects in 0.64 s;
`GIT_NO_LAZY_FETCH` is honoured.

Checked 2026-12-13 against the working tree: `src/doodlebug/cli.py:build_parser` (description
"Pick the expensive tests…"), `src/doodlebug/cli.py:main` (no args prints help, returns 0),
`tests/test_cli.py:test_version_prints_and_exits_zero` and `test_no_arguments_prints_help`,
`pyproject.toml` `description` and `dependencies = []`; sketch `rank.py:doc_terms`,
`build_bm25`, `bm25_score`, `p2_scores`, `sp_rank`, `avg_ranks`, `rrf` (`RRF_K = 60`,
`BM25_K1, BM25_B = 1.2, 0.75`); `rules.py:split_words`, `path_tokens`, `STOP_PATH`, `KEYWORDS`,
`IDENT_RE`, `LIT_RE`, `extract_tokens`, `is_code`, `CODE_EXT`, `NONCODE_SEG`, `NONCODE_NAME`,
`is_expensive_base`, `is_rust_group`, `tree_tests`; `sketch.py:parse_diff`, `build_index`
(group content = members joined by newline, so summed counts equal the research's). All
present as cited.

---

## Post-Completion
Completion steps — status transitions, flight-log update, checking off in the parent flight, and commit — are Flight Control protocol, driven by the execution workflow. Not repeated here.
