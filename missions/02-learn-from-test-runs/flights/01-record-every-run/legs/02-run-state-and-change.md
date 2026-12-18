# Leg: run-state-and-change

**Status**: completed
**Flight**: [Record every run](../flight.md)

## Objective
A record keeps the exact working-tree state its tests ran on and the change being tested. `dbug
begin` captures both before the run, without writing to the project's `.git`, and `dbug record
--state` uses them. Cases are mapped at that state, so a red-first run of a new, uncommitted test
is recorded as such, with its diff stored next to the records.

## Context
- Flight DD3 (the tested state, captured before the run), DD4 (the stored change), DD5 (mapping
  at the tested state) and the red-first flag of DD7 are implemented here.
- **Depends on Leg 1.** It needs format version 2:
  - `Record.version`;
  - `Attempt.ran` and the `universe` argument;
  - `record_run`'s local defaults;
  - `schema_of`;
  - optional known keys through `_take`.

  Read `results.py` as Leg 1 left it.
- **The design review verified DD3** on a scratch repository:
  - With `GIT_INDEX_FILE`, `GIT_OBJECT_DIRECTORY` and `GIT_ALTERNATE_OBJECT_DIRECTORIES` set on
    **every** command, `read-tree HEAD`, `add -A`, `write-tree` and `diff --cached` left `.git`
    byte-identical.
  - Setting only the index file on `add` wrote blobs into the real store.
- **`git.run` strips every `GIT_*` variable** (`git._env`), and has no env parameter or timeout.
  `_env` also sets `GIT_OPTIONAL_LOCKS=0`, so status-like commands do not rewrite the index.
- **`discover.discover(repo, config, rev=None)`** discovers at the working tree (`_WorkTree`):
  tracked entries, dirty and untracked files hashed from disk with `--no-filters`. It imports
  only `git` and `config`. `mapping.build_index(discovery)` and `classify` map cases to owner
  ids.
- **Module rules:**
  - `mapping.py` imports `results`, so the new module must not import `results` or `mapping`.
  - `results.py` may import the new module, which imports only `git`, `config` and `discover`.
    There is no cycle.
  - `results.py` keeps its rules: no cache, no model, no engine or pipeline import.
- **CLAUDE.md process rule:** the package starts processes only for git (`git.py`) and in
  `background.py`. All git calls here go through `git.run`.

## Inputs
- Leg 1's code (landed, uncommitted, on this branch).
- `src/doodlebug/git.py`: `_env`, `run`, `merge_base`, `resolve_commit`, `resolve_tree`,
  `tree_of`, `ls_tree`, `empty_tree`.
- `src/doodlebug/discover.py`: `discover`, `Discovery`, `FoundTest`, `Member`.
- `src/doodlebug/mapping.py`: `build_index`, `classify`, `lazy_mapper` (as Leg 1 left it, with
  `universe`).
- `src/doodlebug/results.py`: `record_run`, `results_dir`, `_contained`, `_base_of`, and the
  version-2 types.
- `src/doodlebug/config.py`: the `[results]` table (`results_dir`).
- `src/doodlebug/cli.py`: the `record` parser and `_record`.

## Outputs
- **`git.py`:**
  - `run(..., env: Mapping[str, str] | None = None, timeout: float | None = None)`.
    - `env` may set only `GIT_INDEX_FILE`, `GIT_OBJECT_DIRECTORY` and
      `GIT_ALTERNATE_OBJECT_DIRECTORIES`. Any other key raises `ValueError`. It is applied after
      `_env()`.
    - On `timeout`, the process is killed and a `GitError("git <cmd> timed out")` is raised.
  - `current_branch` comes from Leg 1. Add `git_path(repo, "objects")`, an absolute path through
    `git rev-parse --git-path objects` resolved against the root.
- **New module `src/doodlebug/runstate.py`** (imports only `git`, `config` and `discover`, plus
  the standard library):
  - **`RunState`**, a frozen dataclass:
    - `commit` (HEAD id, or the `--commit` id) and `base` (or None);
    - `fingerprint` (a tree id) and `dirty`;
    - `captured`: `"begin"`, `"record"` or `"commit"`;
    - `tests`: `{id: {"expensive": bool, "members": [paths]}}`, from discovery at the tested
      state;
    - the change: `diff` text or None, `diff_hash` (sha256 hex or None), `bytes`, `files`,
      `withheld`, `cut` and `against` (`"base"` or `"head"`);
    - `created` (UTC) and `repo_id`: the sha256 of the absolute git common directory, used to
      detect a state file from another repository;
    - `seconds`.
  - **`capture(repo, config, *, results_rel, target=None, diff=True, now=None, timeout=60)
    -> RunState`**:
    - It runs in a `tempfile.TemporaryDirectory`, with an index file and an object directory
      inside it, and the real object store, plus any alternates it already has, as an
      alternate.
    - The sequence is `read-tree HEAD` (on an unborn HEAD, `read-tree --empty`), then
      `add -A -- . ':(exclude)<results_rel>'`, then `write-tree` for the fingerprint. Then
      `diff --cached --no-color --no-ext-diff -z?`. The diff is text, against `base`, or HEAD
      when there is no base.
    - Every git call carries the three variables and the timeout.
    - `dirty` is `fingerprint != tree of HEAD`.
    - `tests` come from `discover(repo, config, rev=None)`: owner ids, expensive, and member
      paths.
  - **`for_commit(repo, config, commit, *, target=None, diff=True)`** is the CI path with no
    working tree:
    - the fingerprint is the commit's tree, not dirty, `captured="commit"`;
    - the diff is `git diff <base> <commit>` with the same rules;
    - `tests` come from discovery at the commit.
  - **Change rules** (DD4), applied per file in the diff:
    - **The deny list** works on the basename, for every changed file (tracked, modified,
      renamed, untracked). The patterns: `.env*`, `*.pem`, `*.key`, `id_*`, `*credential*`,
      `*secret*`, `*.p12`, `*.keystore`.
    - **Size:** a file whose new blob is over 64 KB is withheld.
    - **The content scan** checks added lines for:
      - `-----BEGIN [A-Z ]*PRIVATE KEY-----`;
      - `AKIA[0-9A-Z]{16}`;
      - `gh[pousr]_[A-Za-z0-9]{36,}`;
      - `github_pat_[A-Za-z0-9_]{20,}`;
      - `sk-[A-Za-z0-9_-]{20,}`;
      - `xox[abpr]-[A-Za-z0-9-]{10,}`;
      - an assignment of a quoted literal of 8 or more characters to a name containing
        `password`, `passwd`, `secret`, `token` or `api_key` (case-insensitive).

      A hit withholds the file.
    - **Withheld files** are dropped from the diff and counted. Their names are recorded
      nowhere.
    - **Order:** code files first, then test files. A test file is any member path in `tests`.
      Within each group, files are sorted by path.
    - **The cap** is 64 KB of UTF-8, at file boundaries. Files past the cap are dropped, and
      `cut` counts them.
    - Binary files appear as git's one-line "Binary files … differ" header.
    - An empty diff gives `diff=None` and `diff_hash=None`.
  - **`to_json`, `from_json`, `write_state(path)` and `read_state(path)`** use schema
    `doodlebug.runstate/1`.
    - `read_state` treats the file as untrusted: at most 8 MB, strict keys, and validated types
      and caps.
    - The diff is checked against `diff_hash`.
    - It returns `(state, None)` or `(None, reason)`, never raising for a bad file.
  - **`refingerprint(repo, results_rel, timeout)`**: only the fingerprint, by the same
    temporary-index method, used at record time.
  - **`store_change(results_dir, state) -> str | None`** writes
    `<results_dir>/changes/<diff_hash>.diff` atomically, skipping it if it already exists.
  - **`read_change(results_dir, h) -> (text | None, reason | None)`** returns `"absent"` or
    `"corrupt"` (a hash mismatch) as the reason.
- **`config.py`:** `[results] diff = true|false` (default true), strict type.
- **`results.py`** (version 2 only):
  - `Record` gains a `state` field, a frozen `State` dataclass with:
    - `fingerprint` and `dirty`;
    - `captured`;
    - `changed_during_run`;
    - `record_fingerprint` (hex or None);
    - `extra`.
  - It also gains a `change` field, a frozen `Change` dataclass with:
    - `hash` (or None) and `bytes`;
    - `files` (the number of files included);
    - `withheld` and `cut`;
    - `against` and `extra`.
  - Both are optional known keys, rejected on version 1, and validated.
  - `Entry` gains `new: bool | None` (version 2 only): the test id's owner path is absent from
    the `base` tree. It is None when there is no base. The value is decided when the entry is
    created, and never changes afterwards.
  - **`record_run(..., state: RunState | None = None)`:**
    - When given, the record's `commit` and `base` come from the state. A `changed_during_run`
      check calls `refingerprint`. The mapping and the universe come from `state.tests`, through
      `mapping`'s index built by the caller and passed as `mapper`/`universe`. The change is
      stored through `store_change` unless `[results] diff = false`.
    - When `state` is None, it calls `capture` at record time, or `for_commit` when `--commit`
      is not HEAD. A note says so: "the tested state was captured after the run, not before".
- **`mapping.py`:** `mapper_for(tests_map)` / `universe_for(tests_map)` build the mapper and the
  universe from a `RunState.tests` map. A `Discovery` is rebuilt from the paths, with blob ids
  not needed for mapping. The CLI uses this when a state is present.
- **`cli.py`:**
  - **New subcommand `dbug begin --out-state FILE [--target BRANCH]`.**
    - It refuses a FILE inside the repository's working tree (usage error, exit 2).
    - It writes the state file and prints a summary: `{"path", "fingerprint", "dirty", "tests",
      "change": {"bytes", "files", "withheld", "cut"}, "seconds", "notes"}`.
    - It runs inside the CLI's offline guard, like every command.
    - It installs a SIGTERM/SIGINT handler that raises `SystemExit`, so the temporary
      directories are removed.
  - **`dbug record … --state FILE`:**
    - It reads the state. If the file is bad, missing or more than 24 hours old, or its
      `repo_id` differs, it falls back to capture at record time, and a note gives the reason.
      If the state's commit differs from HEAD, the state stands and the fingerprint comparison
      decides `changed_during_run`.
    - The summary adds `state` and `change`.
- **Docs:**
  - `docs/interface.md`:
    - `dbug begin`, and `--state` on `dbug record`;
    - the state and change fields and `new`;
    - the fingerprint caveats (equality only, after clean filters and line-ending conversion,
      may differ across machines; DD6 under-detects rather than falsely detects);
    - the rules for privacy in diffs;
    - `[results] diff`.
  - `docs/ci-recipe.md`: the CI path (`--commit`).
  - `CLAUDE.md`:
    - `runstate.py`'s import rule, and that it never writes to the project's index, refs or
      object store;
    - `git.run`'s `env` exception, which is limited to the three variables.

## Acceptance Criteria
- [ ] **`.git` is untouched.** In a temporary repository with:
  - a modified tracked file;
  - a new untracked test file;
  - an untracked deny-listed file;
  - an ignored file;
  - an existing results directory;

  `dbug begin` followed by `dbug record --state` leaves every file under `.git` byte-identical
  (sha256 of every path under `.git`, compared before and after). The test runs the **whole**
  sequence.
- [ ] **The fingerprint is stable and tracks content.**
  - It equals HEAD's tree on a clean tree, with `dirty: false`.
  - It differs after any content change to a tracked or untracked, not-ignored file, with
    `dirty: true`.
  - It is unchanged by changes to ignored files or inside the results directory.
  - Two captures of the same state give the same fingerprint.
- [ ] **A red-first run.** A new uncommitted test file `tests/test_new.py` (matched by the config)
  fails in the JUnit. With `--state`:
  - it maps to id `tests/test_new.py`;
  - the failure entry has `new: true`;
  - `ran` lists it;
  - the stored diff contains it.

  An existing test failing has `new: false`.
- [ ] **Stored diffs.**
  - The diff is stored at `<results dir>/changes/<sha256>.diff`, and the record's `change.hash`
    names it.
  - The same change recorded twice writes one file.
  - Its bytes hash to its name.
  - With `[results] diff = false`, `change` is null and no file is written.
- [ ] **Withheld files are kept out.** A deny-listed file, a file over 64 KB, and a tracked file
  whose added line holds `AKIA` plus 16 characters, or `password = "hunter2hunter2"`, are absent
  from the stored diff. `change.withheld` counts them, and their paths appear nowhere in the
  record, the state file or the diff.
- [ ] **The cap.** Code changes come before test changes. A change over 64 KB is cut at a file
  boundary, `change.cut` counts the dropped files, and the stored diff is at most 64 KB.
- [ ] **A change during the run.** A file changed between `begin` and `record` gives
  `state.changed_during_run: true`, with both fingerprints kept. The mapping still uses the
  begin-time test set: a test file deleted after `begin` still maps.
- [ ] **Fallbacks:**
  - No `--state` gives `captured: "record"` and a note.
  - A state file that is tampered (its diff hash mismatches), over-large, from another
    repository or more than 24 hours old is refused with a note, and the run is captured at
    record time.
  - `--commit <other rev>` without a state gives `captured: "commit"`, the commit's tree as the
    fingerprint, and the diff `base..commit`.
- [ ] **`dbug begin` refuses** an `--out-state` path inside the working tree (exit 2).
- [ ] **`git.run`'s `env`** rejects any key outside the three allowed (`ValueError`). A git call
  past its `timeout` raises `GitError`.
- [ ] **Version-1 records** never gain `state`, `change` or `new` (validation rejects them).
- [ ] **Import rules.** `results.py` and `runstate.py` import no engine, pipeline, cache or model
  code, and `runstate.py` imports neither `results` nor `mapping`. The import-isolation tests
  are extended to cover them.
- [ ] **Timing.** `dbug begin` and `dbug record --state` on doodlebug's own repository each report
  `seconds`. Both are recorded in the flight log, with host load, N = 3.
- [ ] **The suite passes.** `uv run pytest -m "not slow"` passes, and `ruff check` and
  `ruff format --check` are clean.

## Verification Steps
- New `tests/test_runstate.py`:
  - capture on clean and dirty trees;
  - the `.git` byte-equality test, over the full sequence;
  - fingerprint stability;
  - the deny list, the size limit and every scan pattern, both hits and near-misses;
  - ordering and the cap;
  - an empty diff;
  - state file round trip, tampering, over-size and another repository;
  - the CI path through `for_commit`;
  - `refingerprint`.
- `tests/test_results.py`, `tests/test_cli.py`:
  - `record --state` end to end, with a red-first run, `new`, the store and its dedup;
  - `changed_during_run`;
  - fallbacks;
  - `diff = false`;
  - `begin` refusing a path inside the repository;
  - `git.run`'s env whitelist and timeout.
- The import-isolation tuples are extended (`tests/test_semantic.py`, `tests/test_junit.py`,
  `tests/test_results.py`, wherever they list modules).
- `timeout 900 uv run pytest -m "not slow" -q`, then
  `uv run ruff check . && uv run ruff format --check .`

## Implementation Guidance
1. **`git.run`:** the `env` whitelist and the timeout. Add `git_path`.
2. **`runstate.py`:** the temporary-index sequence first, with the `.git` byte-equality test
   written before the rest. Then the diff split per file on `diff --git ` headers (use `-z`
   name-status to learn each file's status and path). Then the rules, the order and the cap.
   Then the state file.
3. **`results.py`:**
   - `State`, `Change`, `Entry.new`, with validation and JSON;
   - `record_run(state=…)`;
   - `new` is set where entries are created in `add_attempt`. It takes a `base_paths` set
     computed once from `git.ls_tree(base)`, owner ids only.
4. **`mapping.py`:** the mapper and universe from a tests map.
5. **`cli.py`:** `begin`, and `record --state`.
6. **Docs and `CLAUDE.md`.**

## Edge Cases
- **An unborn HEAD** (no commits): `read-tree --empty`, `base` None, diff against the empty tree,
  and the "against" field says `head`.
- **A linked worktree:** the alternates path comes from `git rev-parse --git-path objects`.
- **Existing alternates:** they are chained in the temporary alternates list.
- **A path with a newline:** skipped as discovery skips it, and counted in notes.
- **Submodules and symlinks:** `add -A` records gitlinks and symlinks in the tree, which is
  correct. The diff shows them as git does, and the content scan applies to text only.
- **The results directory is outside the repository** (`--out`): nothing to exclude, and
  `store_change` writes under `--out`.
- **A deny-listed name that is also a test file:** it is withheld. Privacy wins over training
  data.
- **The timeout** hits on a huge untracked directory: `begin` fails with a clear error (exit 1),
  and `record` falls back with a note.

## Files Affected
- `src/doodlebug/git.py`: `run(env=, timeout=)`, `git_path`
- `src/doodlebug/runstate.py`: new
- `src/doodlebug/results.py`: `State`, `Change`, `Entry.new`, `record_run(state=)`
- `src/doodlebug/mapping.py`: the mapper and universe from a tests map
- `src/doodlebug/config.py`: `[results] diff`
- `src/doodlebug/cli.py`: `begin`, `record --state`
- `docs/interface.md`, `docs/ci-recipe.md`, `CLAUDE.md`
- `tests/test_runstate.py` (new), `tests/test_results.py`, `tests/test_cli.py`, the
  import-isolation tests

## Design Review Amendments (cycle 1, binding)

These override the text above where they differ. The owner decided two points on 2026-12-17:
- untracked files are included in the diff, except run artifacts, after the deny list and the
  scan;
- a file that trips the scan is withheld whole, not redacted.

**A. Capture without running anything from the repository's config** (replaces the
`read-tree`/`add -A` sequence, review M2, M5).
1. **The temporary index.** Start from a **copy of the real index file** (read-only, so
   `.git` is untouched). Fall back to `read-tree HEAD`, or `read-tree --empty` on an unborn
   HEAD, when there is no index.
2. **Find the changed paths** using the same calls discovery uses: `git.diff_files` (changed
   and deleted tracked paths) and `git.ls_files_others` (untracked, not ignored). Leave out the
   results directory (see A5) and the run artifacts (B5).
3. **Hash changed and untracked files raw:** `hash-object -w --no-filters --stdin-paths`, with
   the three variables set, so blobs go to the temporary object directory. Update the temporary
   index with `update-index --index-info`: mode, sha and path for changed and untracked files,
   and mode `0` (removal) for deleted ones. Then `write-tree`.
   - **No clean filter, textconv or external diff ever runs.** The fingerprint names the raw
     bytes on disk, matching discovery's `--no-filters`.
   - Line-ending conversion is not applied. The fingerprint is an equality key only, and the
     docs say so.
4. **The clean-tree fast path.** With no changed and no untracked paths, the fingerprint is
   HEAD's tree, `dirty: false`, and the git write sequence is skipped.
5. **Exclusions** use `:(exclude,top,literal)<results_rel>`, applied as a path-prefix filter on
   both lists. Nested `.doodlebug/results` directories elsewhere are **not** excluded, and the
   docs say so.
6. **Timeout.** It is one **deadline** for the whole sequence, not per call. `git.run` gains
   `timeout` and starts git in its own session (`start_new_session=True`), killing the process
   group when the deadline passes.
7. **Alternates.** The value is the real object directory only: git follows that directory's
   own `info/alternates`. A path containing `:` is quoted as git expects, or the capture falls
   back with a note.
8. **"Untouched" means content.** `.git` file contents and the list of files and directories are
   unchanged. Git may freshen the mtime of existing loose objects, and the docs and the test
   allow for that.

**B. The stored diff** (H2, M1, M3, M4, M8).
1. **Raw metadata first, then the patch.**
   - First run `diff --cached --raw -z --no-renames --no-abbrev <ref>`, where `<ref>` is the
     base tree, or HEAD's tree (or the empty tree on an unborn HEAD) when there is no base. This
     gives each file's status, modes and old and new blob ids.
   - The deny list and the size limit are decided from that list. Blob sizes come from
     `cat-file --batch-check` with the three variables set.
   - Then run `diff --cached -p --no-renames --no-color --no-ext-diff --no-textconv
     --src-prefix=a/ --dst-prefix=b/ <ref> -- <:(literal)path…>` for the eligible paths only.
   - The output is split into one section per file. **If the section count differs from the
     eligible count, no diff is stored** (fail closed, with a note).
2. **The scan covers every line of a section**: added, removed and context, not only added
   lines.
3. **Size** is the larger of the old and the new blob, at most 64 KB. A single section over the
   cap is withheld.
4. **The deny list** matches the basename case-insensitively, and any path component as a
   directory. Withheld files:
   - `.env*`, `*.pem`, `*.key`, `*.p12`, `*.pfx`, `*.jks`, `*.keystore`, `*.kdbx`;
   - `id_rsa*`, `id_dsa*`, `id_ecdsa*`, `id_ed25519*`;
   - `*credential*`, `*secret*`;
   - `.npmrc`, `.netrc`, `.pgpass`, `.htpasswd`, `.git-credentials`;
   - `*.tfvars`, `terraform.tfstate*`;
   - anything under a `.ssh/`, `.aws/` or `.gnupg/` directory.
5. **Run artifacts are never in the diff.** That covers the JUnit input paths given to `record`,
   and any untracked file named `junit*.xml`, `*.junit.xml`, `.coverage*`, `coverage.xml`,
   `*.log`, `.pytest_cache/` or `test-results/`. Everything else untracked and not ignored is
   included (the owner's decision).
6. **The secret patterns**, defined once in `runstate.SECRET_PATTERNS` and documented:
   - private-key headers;
   - `(?:AKIA|ASIA)[0-9A-Z]{16}`;
   - `gh[pousr]_[A-Za-z0-9]{36,}`, `github_pat_[A-Za-z0-9_]{20,}`;
   - `glpat-[A-Za-z0-9_-]{20,}`;
   - `AIza[0-9A-Za-z_-]{35}`;
   - `(?:sk|rk)_live_[A-Za-z0-9]{16,}`;
   - `(?<![A-Za-z0-9_-])sk-[A-Za-z0-9_-]{20,}`;
   - `xox[abpr]-[A-Za-z0-9-]{10,}`;
   - JWTs: `eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.`;
   - credentials in a URL: `://[^/\s:@]+:[^/\s@]+@`;
   - `Authorization:\s*Bearer\s+\S{16,}`;
   - `AccountKey=`.

   **The assignment rule** catches a name whose last word segment is `password`, `passwd`,
   `secret`, `token`, `api_key`/`apikey` or `private_key`, followed by `=` or `:` (not `==`),
   then a value, quoted or not, of 16 or more non-space characters that mixes letters and
   digits.
   - It must not hit `tokenizer = "bert-base-uncased"`, `token_count = 'abcdefghij'`,
     `SECRET_NAME = "my-secret-name-here"` or `password == 'x'`.
   - Tests build every secret-shaped literal by concatenation, so no committed file contains
     one.
   - **Acceptance:** the false-positive count over doodlebug's own last 200 commits' diffs is
     measured and logged. The review measured 0 with the looser patterns.
7. **Privacy claim, narrowed.** A withheld file's path appears in neither the stored diff nor the
   `change` block, which keeps only counts. Test ids in `ran`, entries and the state's test map
   still name test files, as every record does.

**C. Re-checking the state file at record time** (H3, M6, L1).
1. **`record --state` re-applies B2–B6 to the diff text.** Withholding by name uses the `diff
   --git` headers, and withholding by content applies the scan to each section. It re-checks:
   - the cap;
   - that `bytes`, `files`, `withheld` and `cut` are consistent;
   - that `commit` resolves in this repository.

   A failure means falling back to capture at record time, with a note. A file withheld only
   at record time adds the note "a file kept at begin was withheld at record".
2. **Reading the state file:**
   - `os.open(O_RDONLY | O_NONBLOCK)`, then `fstat` with `S_ISREG` required, then reading at
     most 8 MB + 1;
   - the JSON parse rejects duplicate keys, NaN and Infinity (small helpers copied, since
     `runstate` cannot import `results`);
   - `RecursionError`, `UnicodeError`, `ValueError` and `OSError` all become a reason, never a
     raise;
   - there are caps on map entries and string lengths, and paths are normalized with `..` or
     absolute paths rejected.
3. **Writing the state file:**
   - It is written atomically (a temporary file in the same directory, then `os.replace`) with
     mode 0600.
   - The parent is resolved with `realpath`, and the write is refused if it lies inside the
     working tree or the results directory, or if the target is a symlink.
   - A bare repository is a usage error.
   - **The 8 MB cap is enforced on write:** `begin` fails loudly rather than writing a state
     `record` would reject.
4. **`repo_id`** is the sha256 of the **realpath** of the git common directory.
   - A `created` in the future is refused, as is one more than 24 hours old.
   - Both are mix-up guards, **not security**, and the docs say so.
   - The docs recommend a unique state path per run.
5. **Exit codes:** every failure is exit 2, as `cli.main` maps every `DoodlebugError`.

**D. `new` and existing records** (H1, H4, L6).
1. **How `new` is decided.** `new` compares against the same reference as the diff: the base
   tree, else HEAD's tree. `change.against` (`"base"` or `"head"`) says which.
   - It is computed only for new failing entries, with `cat-file --batch-check '<tree>:<id>'`.
   - `add_attempt` takes an `is_new(id)` callable.
   - A renamed test is `new: true`.
   - A new sibling file next to an existing owner gives `new: false`. Only owner ids matter.
   - The acceptance test runs both with and without `--target`.
   - `entry_to_json`, validation, the docs example and `tag()` all carry `new`.
2. **An existing record keeps its first `state` and `change`.**
   - A later attempt with a different fingerprint adds the note "this attempt ran on a
     different state".
   - A version-1 existing record takes no state, with a note.
   - `store_change` runs only when the record is written, so a no-op or capped attempt leaves
     no orphan diff.
   - Each rule is pinned by a test.
3. **`--commit` against the state's commit.** An explicit `--commit` that differs from the
   state's commit refuses the state, with a note, and uses the commit path.
   - An explicit `--target` on `record` wins. Otherwise the state's base stands.
   - The default key (from Leg 1) compares `state.commit` with HEAD.

**E. Other.**
- `git.run`'s `env` whitelist is unchanged.
- `begin`'s summary adds `against`, `captured` and `notes`.
- `read_change` reasons: `absent`, `corrupt` and `unreadable` (a file that cannot be read or is
  not a regular file).
- `CLAUDE.md`'s line that `dbug record` maps at the `--commit` tree is updated: it maps at the
  tested state, or at the commit when `--commit` is not HEAD.
- A config with no tests skips discovery during capture.
- Import isolation: `runstate` is added to the AST and subprocess checks
  (`tests/test_results.py`, around line 814; `tests/test_junit.py`, around 566;
  `tests/test_semantic.py`, around 235).
- **The `.git` test:**
  - Its fixture sets `gc.auto=0` and `maintenance.auto=false`.
  - The baseline is taken after setup, with no raw git calls between the baseline and the
    check.
  - It compares content and the file list.
  - It includes a linked-worktree case and an alternates case.
- **The flight log records:**
  - capture cost, N = 3 with load average, for a clean tree, a dirty tree and the copied
    index;
  - the false-positive measurement.

## Design Review Amendments (cycle 2, binding)

These override cycle 1 and the body where they differ. **Superseded body text:** the Outputs
capture sequence (`read-tree`/`add -A`/`diff -z?`) and Implementation Guidance step 2's "-z
name-status" are replaced by amendments A and B. Follow the amendments, not those lines.

**F1. No clean-tree fast path** (replaces A4). `write-tree` always runs on the temporary index.
It is cheap. Staged-only changes are therefore captured. **Acceptance:** after
`git add tests/test_new.py`, with no unstaged edits, the run gives `dirty: true`, the file is in
the diff, and a failing test in it has `new: true`.

**F2. How each changed or untracked path is hashed** (replaces part of A3). Each candidate path
is `lstat`ed:
- **A symlink:** its blob is the link text (`os.readlink` bytes) through `hash-object -w
  --stdin`, mode `120000`. A link's target content is never read.
- **A regular file:** hashed with `hash-object -w --no-filters`.
- **Anything else** (FIFO, socket, device, a directory where a file was): skipped, with a
  note.
- **A file that vanished** between listing and hashing: it falls back per file, as
  `git.hash_files` does, and is treated as deleted.
- **Modes:**
  - A tracked path keeps its index entry's mode, except that a symlink and file swap takes the
    `lstat` type.
  - An untracked file gets `100755` only if `core.fileMode` is true and it is executable, and
    `100644` otherwise.
- **Unmerged paths:** `deleted` wins over `changed` (`git.diff_files` can put an unmerged
  deleted path in both).
- **Tests:**
  - a symlink retargeted;
  - an untracked symlink to a file outside the repository (the diff shows only the link text,
    never the target's content);
  - a dangling symlink;
  - a FIFO, which does not block;
  - a conflicted merge.

**F3. Write nothing into `.git`, whatever the index format.**
- Every temporary-index command passes `-c core.splitIndex=false` (through `git.run`'s `_BASE`
  config list or the call's args).
- The index and object paths come from `git rev-parse --git-path index` and `--git-path
  objects`, joined to the root, so linked worktrees work.
- The alternates value is double-quoted when it contains `:`.
- `git.run`'s new `env` path keeps `_BASE`, which already sets `core.fsmonitor=false` and
  `core.hooksPath=/dev/null`.

**F4. Run artifacts are excluded from the fingerprint as well as from the diff.** The B5 list,
plus the JUnit paths given to `record`, is excluded in `capture`, `refingerprint` and
`for_commit`'s diff. So a test run writing `junit.xml`, `.coverage` or `test-results/` does not
set `changed_during_run`. **Acceptance:** a run that only writes those files between `begin` and
`record` gives `changed_during_run: false`.

**F5. Batches and argument limits.**
- `update-index -z --index-info` (with `-z` first) and `hash-object --stdin-paths` get
  NUL-safe input. A path starting with `"` goes through its own `hash-object -- <path>` call.
  Newline paths are skipped, with a note.
- `diff --cached -p` is run in chunks of at most 500 paths or 64 KB of arguments.
- `git.run` turns `OSError` (for example E2BIG) into `GitError`.
- Above 20,000 eligible files, no diff is stored, with a note.

**F6. Section counting.** B1's fail-closed check expects **two** sections for a raw type change
(`T`) and one otherwise, keyed by path. **Test:** a file-to-symlink swap stores a diff.

**F7. Header parsing at record time** (C1). With `--no-renames`, both paths in a `diff --git`
header are equal. The path is recovered by unquoting a quoted header, or by splitting `a/X b/X`
at its midpoint. A header that does not parse fails closed: no diff is stored, with a note.
**Test:** a deny-listed file with a space in its name, inside a tampered state file, is withheld
at record time.

**F8. The `.git` test, reworded and widened.** It compares the content of every file and the file
and directory list. Mtimes are not compared, as A8 says. The acceptance item reads that way. It
runs these cases:
- a plain repository;
- a **split index with more than 20% of paths changed**;
- an index with extensions (fsmonitor, the untracked cache, assume-unchanged and skip-worktree
  entries);
- a linked worktree;
- a shared clone with alternates.

**F9. No configured command runs.** A test configures `core.fsmonitor`, `diff.external`,
`diff.<x>.textconv` and `filter.<x>.clean`, with `.gitattributes`, as marker scripts. It runs
`begin` and `record --state`, and asserts no marker file appears.

**F10. Large untracked files.** A candidate larger than 8 MB is hashed **without** `-w` for the
fingerprint. The tree is written with `write-tree --missing-ok`, and the file is withheld from
the diff, since it is over the size limit anyway. **Test:** a 9 MB untracked file is
fingerprinted, and nothing of that size lands in the temporary store.

**F11. Smaller points:**
- `repo_id` also hashes the worktree's realpath, so a state file from another worktree is
  refused.
- `against: "head"` means **the state's commit's tree**.
- The docs add to the fingerprint caveats: edits to assume-unchanged or skip-worktree files are
  not seen.
- The deadline uses `Popen` with `start_new_session=True` and `os.killpg`.

## Citation Audit
Checked 2026-12-17 against Leg 1's landed, uncommitted code:
- In `results.py`: `Record.version`, `Ran`, `schema_of`, `MAX_RAN` and `MAX_RAN_TOTAL`, and
  `record_run(universe=…)`.
- `git.current_branch`.
- `mapping.lazy_mapper`, which returns `universe`.
- `git._env`, `git.run`, `discover.discover` and `_WorkTree`, as cited above.

All are present.

---

## Post-Completion
Completion steps — status transitions, flight-log update, checking off in the parent flight, and commit — are Flight Control protocol, driven by the execution workflow. Not repeated here.
