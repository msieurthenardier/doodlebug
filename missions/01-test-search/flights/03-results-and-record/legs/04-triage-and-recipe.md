# Leg: triage-and-recipe

**Status**: completed
**Flight**: [Results and record](../flight.md)

## Objective

Let an agent triage a record with a validating `dbug tag`, and make `dbug init` create the
results directory. Write the GitHub Actions recipe, in which the agent commits the record by
default, and bring the interface doc, README and `CLAUDE.md` up to date with what the flight
built.

## Context

- Flight DD8 (`dbug tag`, the tag states, `verified`, failures on `main`), DD6 (`init` creates
  the directory; the README; linking and label leakage), DD9 (the recipe: (a) the agent commits,
  the default; (b) CI commits), DD10 (docs), DD4 (the compatibility rule written into the
  interface doc).
- Leg 2 settled these, and this leg must not change them:
  - `doodlebug.results`: `read`, `dumps`, the atomic `write`, `select` with its sentinel
    default, frozen types changed through `dataclasses.replace`, `verified` recomputed on every
    write, and `dumps` validating;
  - an entry's identity is (`class`, `case`, `file`), each a string or null, and `id` is the
    mapped test or null.

  Leg 3: `dbug record`, the mapping, and its known limits (flat pytest, some nextest binaries,
  jest without `addFileAttribute`, Go).
- Real runner facts the recipe must state, from the samples Leg 3 used:
  - Playwright hides retries unless the JUnit reporter has `includeRetries: true`;
    `addFileAttribute: true` adds `file`;
  - pytest needs `-o junit_family=xunit1` for a `file` attribute, otherwise it is mapped through
    dotted names;
  - jest-junit needs `addFileAttribute: "true"`.

## Inputs

- Legs 1 to 3 landed (uncommitted, in this working tree).
- `src/doodlebug/cli.py`: `build_parser`, `_run`'s `init` branch (`scaffold.config_path`, `open(path,
  "x")`, the `ConfigError` "already exists"), `_common(p, rev=False)`.
- `src/doodlebug/scaffold.py`: `example`, `config_path` (refuses a bare repository).
- `tests/test_query.py::test_init_prints_an_example_and_writes_it_commented_out`: it expects exit
  2 and "already exists" on a second `init`.
- `docs/interface.md`: "Results and training: two flows" and "Open questions"; `README.md`:
  "Install and use"; `CLAUDE.md`.

## Outputs

- `dbug tag` in `cli.py`, with its logic in `results.py` (`tag(record, selection, ...) ->
  (record, entries)`) so the library has it too.
- The `init` change in `cli.py` and `scaffold.py`, with a results README template in
  `scaffold.py`.
- `docs/ci-recipe.md` (new).
- `docs/interface.md`, `README.md` and `CLAUDE.md` updated.
- Tests: `tests/test_results.py` (the tag logic) and `tests/test_query.py` (the `init` matrix),
  plus one CLI test file or section for `tag`.

## Acceptance Criteria

### `dbug tag` (DD8)

- [ ] **The command:** `dbug tag RECORD TEST --as real|flaky|broken_base|infra|unknown [--reason
  TEXT] [--case NAME] [--class NAME] [--file PATH] [--broken-by COMMIT]`.
  - `RECORD` is a file path. `tag` needs no config, repository or cache, and its argument list
    has no `--repo`, `--config` or `--rev`.
  - It runs under the CLI's offline guard, like every command but `model fetch`.
- [ ] **Selection,** through `results.select`:
  - `TEST` matches an entry's `id`.
  - `TEST` given as `-` matches entries whose `id` is null; then at least one of `--case`,
    `--class` and `--file` is required.
  - `--case`, `--class` and `--file` narrow on the raw identity. Each takes a value, or the
    literal `--case=` with an empty value to mean "is null". The leg's tests settle this
    spelling.
  - Without narrowing, every entry with that `id` is tagged. A file-level id, as in DD8, usually
    covers several cases.
  - No match fails (exit 2) and lists up to 20 candidate identities, as JSON in the error
    object. More than one match among null-id entries also fails and lists them, since an
    unmapped selection must be exact.
- [ ] **States** (DD8):
  - `--broken-by` only with `--as real`; elsewhere it is a `UsageError`. Its form is 40 or 64
    hex, lowercased; the commit need not be local.
  - Re-tagging away from `real` clears `broken_by`.
  - `--as unknown` clears `reason` and `broken_by`, and rejects `--reason` and `--broken-by`.
  - `--reason` is one line: a newline or carriage return is a `UsageError`. It is cleaned and
    capped at 200 characters, as Leg 2 specifies. Without `--reason`, the existing reason is
    kept, except when tagging `unknown`.
- [ ] **Output.**
  - The file is read with `results.read`, changed through `replace`, and written with
    `results.write` (atomic, deterministic, validated, `verified` recomputed, unknown keys
    kept).
  - It prints `{"schema": "doodlebug.record/1", "path": ..., "tagged": [<entry JSON>...],
    "notes": [...]}`, with each entry in its record form, `verified` included.
  - A `flaky` tag whose `verified` comes out false gets the counted note "N flaky tags are claimed,
    not verified: no attempt recorded both a failure and a pass".
  - Tagging an entry with the same tag and reason it already has still rewrites the file. The
    bytes are unchanged, because the format is deterministic, and the test asserts this.
- [ ] **Errors** are JSON with exit 2, with stderr empty except the one line every error writes
  today. They cover:
  - a missing record;
  - a record from a newer major version (`RecordError`);
  - an unreadable or invalid record;
  - a bad `--as`;
  - a bad `--broken-by`.

### `dbug init` (DD6)

- [ ] **What `init` creates.**
  - It writes `doodlebug.toml` if missing, and creates `.doodlebug/results/` with a `README.md`
    if that is missing.
  - The directory is always `<root>/.doodlebug/results`. `init` does not read `[results] dir`,
    since a new config has none, and an existing config's `dir` is the operator's own; the
    README in `docs` says so.
  - `--print` is unchanged: it prints the example config and writes nothing.
- [ ] **When `init` fails.** It fails (exit 2, `ConfigError`, "already initialized: doodlebug.toml
  and .doodlebug/results/README.md exist") only when both the config and the results README
  exist.
  - A results directory that exists without a README gets the README.
  - A path that exists but is not a directory is a `ConfigError`.
  - A bare repository is refused as today.
- [ ] **JSON:** `{"path", "written", "results": {"path", "created"}, "notes"}`. `written` is about
  the config and `created` about the README. The notes say what to do next: edit `[[tests]]`;
  commit the results directory's README so CI and agents find it.
- [ ] **The results README** (from `scaffold.py`) is short and says:
  - what the files are (one per CI run; `doodlebug.record/1`);
  - that they are safe to commit and travel in the PR branch;
  - that tags are changed with `dbug tag`, not by hand (a hand edit that breaks validation makes
    `record` and `tag` refuse the file);
  - that `docs/ci-recipe.md` in doodlebug's repository is the reference.

  It names no consumer.
- [ ] **The init test is updated, keeping its name history.**
  `test_init_prints_an_example_and_writes_it_commented_out` keeps its first part. Its
  second-`init` assertion now expects "already initialized", with a comment saying why (DD6).
  - A new parametrized test covers the matrix: neither exists; config only; directory without a
    README; both.
  - For each case it checks the exit code, `written`, `results.created`, and that an existing
    config is not overwritten (its bytes are unchanged).

### Docs (DD9, DD10, DD6, DD4)

- [ ] **`docs/ci-recipe.md`** covers, in order:
  1. **What it does:** doodlebug writes files only, the operator's CI stores them, and they
     travel in the PR branch.
  2. **Runner settings** for a mappable `file` and visible retries:
     - pytest `-o junit_family=xunit1`, or the dotted mapping and its flat-layout limit;
     - Playwright's JUnit reporter with `includeRetries: true` and `addFileAttribute: true`;
     - jest-junit with `addFileAttribute: "true"`;
     - Surefire and nextest as they are;
     - Go unmapped.
  3. **The shared part,** as a GitHub Actions YAML example:
     - the expensive job uploads JUnit with `if: always()`;
     - a final job with `needs:` and `if: always()` downloads the files with `merge-multiple`,
       checks out with `fetch-depth: 0`, installs doodlebug, and runs `dbug record` once with
       every file:
       ```
       --key pr:${{ github.event.pull_request.number }}
       --run-id ${{ github.run_id }}
       --attempt ${{ github.run_attempt }}
       --commit ${{ github.event.pull_request.head.sha }}
       --tested-commit ${{ github.sha }}
       --target ${{ github.base_ref }}
       ```
     - sharded jobs pass all their files;
     - never `pull_request_target`.
  4. **(a) The agent commits (default).**
     - The final job uploads the record directory, or the JUnit, as an artifact.
     - The agent downloads it (`gh run download`), runs `dbug record` if needed, triages with
       `dbug tag`, and commits `*.json` under the results directory with its next push.
     - No write token is needed, and forks work.
  5. **(b) CI commits.**
     - `permissions: contents: write`; `git add` only `*.json` under the results directory;
       fetch, rebase and retry up to 3 times on a moved head.
     - Its costs: a pushed head with no checks under branch protection, no fork PRs, and no
       workflow run started by the token's push.
  6. **Re-runs:** `--attempt` with `github.run_attempt`, and how attempts merge. A repeated
     record job is a no-op.
  7. **Failures on `main`:** the fix branch records `main`'s JUnit under its own `--key pr:N`,
     then `dbug tag ... --as real --broken-by <commit>`.
  8. **Linking a record to its squash commit** (`git log --diff-filter=A -- <file>`, the `(#N)`
     subject), and that `refs/pull/N/head` keeps a PR head reachable.
  9. **Label leakage:** exclude `.doodlebug/results/` from any diff used for training or
     benchmarks.
  10. **Known limits:**
      - no failure messages;
      - 500 entries per record;
      - a green first run writes nothing;
      - the same test in two Playwright projects is one identity;
      - another CI run of the same PR cannot verify a flake, only an attempt within the run can.

  All YAML examples use `${{ }}` expressions only in `with:` and `env:` and never in `run:`
  lines (the GitHub script-injection guidance); `run:` lines read `$ENV_VARS`.
- [ ] **`docs/interface.md`.**
  - The "Results and training" section is rewritten as built: `record`, `tag`, the record format
    with a short example, DD4's compatibility rule (also for `doodlebug.query/1`), where files
    live, and a pointer to the recipe.
  - The "Open questions" bullets on the results schema and on where results are stored are
    removed. They are listed as settled in Flight 3, the way Flight 2's are.
  - The design text that stays (training flows, tag use) is kept.
- [ ] **`README.md`** "Install and use" gains `dbug record` and `dbug tag` with one example each,
  `[results] dir`, and the `init` change. The commands list in its first lines matches `cli.py`.
- [ ] **`CLAUDE.md`.**
  - The commands block gains `record`/`tag` usage.
  - The text says that `record` and `tag` never open the cache or load the model.
  - It says that `doodlebug.results` is the record library (Leg 2 may have added this already;
    no duplicate).
  - It notes that `.doodlebug/` in doodlebug's own repository stays gitignored. The project's
    own data rule is unchanged.
- [ ] **No consumer named:** a grep over the changed docs and `src/` for consumer names (the-one,
  a private consumer, grafana, discourse, nextjs) finds nothing new under `src/` or in
  `docs/ci-recipe.md`.

### Throughout

- [ ] **Bounds (DD10):** `tag` is O(entries) (one select pass and one write); `init` is constant.
- [ ] **No change elsewhere:**
  - every existing test passes;
  - ruff is clean;
  - the fast suite median stays within 10% of the 28.16 s from Leg 1's landing, run three times;
  - the new tests use `cli.main([...])` in process, except one subprocess `dbug tag` call
    through the `tests/conftest.py:dbug` fixture, for the end-to-end exit code and stderr.

### Revisions (design review, cycle 1): these take precedence over the bullets above

**`dbug tag` errors and arguments**
- [ ] **Structured error detail.** `errors.DoodlebugError` gains an optional `detail` mapping, an
  additive change. `cli.py:main` merges it into the stdout JSON next to `"error"`, and stderr
  stays the usual one line.
- [ ] **Candidates.** On no match or an ambiguous unmapped match, `detail` is `{"candidates":
  [{"id", "class", "case", "file"}...], "total": N}`.
  - The candidates are the entries that share `TEST`'s id. When there are none, they are the
    first 20 entries in record order; `total` counts all candidates.
  - Among null-id entries, more than one match fails even after narrowing.
- [ ] **`--as`** is a plain string, checked in code. A bad value is a `UsageError`: JSON on
  stdout, one stderr line. A missing `RECORD` or `TEST` stays argparse's own error, as for every
  command today.
- [ ] **Arguments.**
  - `--case=` and `--case ""` both give `""`, which the CLI turns into None, meaning "is null".
    The same applies to `--class` and `--file`.
  - A bare `-` works as the `TEST` positional.
  - A value starting with `-` must use the `=` form (`--case=-x`); the docs say so.
  - `tag` does not call `_common`, and the docstring at the top of `cli.py` lists `record` and
    `tag`.
- [ ] **Output.** The `tagged` entries come from Leg 2's per-level `to_json` for entries, not a
  second serializer. When there are unverified `flaky` tags, the run carries one note that
  counts them.
- [ ] **CLI tests** for `tag` go in `tests/test_tag.py`, run in process. One subprocess call
  through the `dbug` fixture checks the exit code and the stderr line count for a bad `--as`.

**Tag states (DD8, amended)**
- [ ] **`reason`.**
  - When the tag changes and `--reason` is omitted, `reason` is cleared to null, so an old
    justification never outlives its tag. When the tag is unchanged and `--reason` is omitted,
    it is kept.
  - `--reason ""` is a `UsageError` ("omit --reason, or use --as unknown to clear it").
  - A reason over 200 characters is capped, with a note.
- [ ] **`broken_by`.** Re-tagging `real` as `real` without `--broken-by` keeps `broken_by`.
- [ ] **`--file`** is added to DD8's signature; the flight's DD8 is annotated. Identity is
  (`class`, `case`, `file`).

**`dbug init`**
- [ ] **Order.** The config is written first, then the README, each with `open(..., "x")`. A
  failed config write leaves no README.
- [ ] **When it fails.** The error names the files it found.
  - A non-directory at `.doodlebug` or at `.doodlebug/results` is a `ConfigError`.
  - A symlinked directory is accepted only if it resolves inside the root; otherwise it is a
    `ConfigError`.
  - `written: false` with exit 0 (config already there, README created) is new; it is tested.
- [ ] **An existing config's `[results] dir`.** When a config already exists, `init` parses it
  (`config.parse`). If it sets a different `[results] dir`, `init` adds a note naming both paths.
  If it cannot be parsed, the note says "the existing doodlebug.toml could not be read; its
  [results] dir was not checked". `init` still creates `.doodlebug/results`.
- [ ] **Ignored path.** `init` runs `git check-ignore -q` on the results directory, through a new
  `git.is_ignored(repo, path)`. If the directory is ignored, a note says records there cannot be
  committed until the ignore rule changes. The results README and the recipe say the same.
- [ ] **`scaffold.results_path(repo)`** carries a comment: it is the fixed `init` location,
  separate from `results.results_dir()`, because `init` runs before any config exists.

**`docs/ci-recipe.md`: correct GitHub Actions facts**

The recipe is not run on real GitHub in this flight (DD1), and its header says so: "checked
against GitHub's documentation, not exercised".
- [ ] **Upload.**
  - `actions/upload-artifact` uses a unique name per shard and attempt (`junit-<shard>-<attempt>`),
    `if-no-files-found: warn` and a short `retention-days` (for example 7).
  - Uploading `.doodlebug/results/`, a hidden path, needs `include-hidden-files: true`.
  - JUnit file names must be unique across shards: `merge-multiple` overwrites files with the
    same name, and `record`'s digest keys on base names.
- [ ] **Download:** `actions/download-artifact` with `pattern: junit-*-<attempt>`,
  `merge-multiple: true` and a `path:`.
- [ ] **Conditions:** the upload step and the record job use `if: ${{ !cancelled() }}`, not
  `always()`, so a run cancelled by a newer push does not record.
- [ ] **No expressions in `run:`.** Every value reaches `run:` through `env:`: `PR_NUMBER`,
  `RUN_ID`, `RUN_ATTEMPT`, `HEAD_SHA`, `MERGE_SHA`, `BASE_REF`, `HEAD_REF`. `run:` uses them
  quoted (`--key "pr:$PR_NUMBER"`). `base_ref` and `head_ref` are user-controlled text.
- [ ] **Scope of the example.** It is for `pull_request` events. The flow for failures on `main`
  has its own text: `--commit` and `--tested-commit` are both the `main` commit, run from the
  fix branch with `--key pr:<fix PR>`.
- [ ] **Install.** The recipe installs doodlebug's core at a pinned version, without the
  `semantic` extra; `record` needs no model. It names no package index the project does not
  publish to; the operator chooses the source, for example a git URL at a tag.
- [ ] **Permissions.**
  - Job-level `permissions:`: `contents: read` everywhere, with `actions: read` where artifacts
    are downloaded.
  - Option (b)'s commit job alone has `contents: write`.
  - The recipe says to pin actions to full commit SHAs; the examples show version tags with that
    note.
- [ ] **Option (b)'s checkout.**
  - `record` runs in the default merge checkout with `fetch-depth: 0`, so both `HEAD_SHA` (the
    merge's second parent) and `MERGE_SHA` resolve.
  - The commit is made from a second checkout of the PR head ref (`ref: ${{
    github.head_ref }}` in `with:`, same repository only), into which the record file is
    copied.
  - The job has `concurrency: { group: record-pr-<number>, cancel-in-progress: false }`, and
    fetch, rebase and push are retried up to 3 times.
  - Fork PRs cannot be pushed to, because their token is read-only whatever `permissions:`
    says.
- [ ] **Option (a)'s agent steps.**
  - Find the run with `gh run list --branch <branch>` or `--commit <sha>`, then `gh run
    download`; artifacts expire after the retention days.
  - Then `dbug record` if only JUnit was uploaded, `dbug tag`, and `git add --
    '.doodlebug/results/*.json'` (with `-f` only if the operator has chosen to ignore the
    path).
  - A squash merge brings the record into `main`.

**Docs criteria, made checkable**
- [ ] **`docs/interface.md`,** as a checklist:
  - the section has headings for `record`, `tag`, the format and compatibility;
  - DD4's rule text names both `doodlebug.record/1` and `doodlebug.query/1`;
  - the two Open-questions bullets are gone, and Flight 3 appears in the "Settled" sentence;
  - a fenced `json` record example is present.
- [ ] **Doc tests** (assertions, not snapshots), in `tests/test_tag.py` or a small
  `tests/test_docs.py`:
  - the `json` example in `docs/interface.md` passes `results.read` (from a temporary file) and
    round-trips through `dumps`;
  - every subcommand of `build_parser` appears in the README.
- [ ] **The YAML check** is mechanical: from the scratchpad, `uv run --with pyyaml python
  script.py docs/ci-recipe.md` extracts each `yaml` block, parses it, and asserts that no step's
  `run:` string contains `${{`, multi-line blocks included. The output goes in the flight log.
- [ ] **The consumer-name check** covers added lines only (`git diff -U0`) of `docs/ci-recipe.md`,
  `docs/interface.md`, `README.md` and `src/`. The names are the-one, a private consumer, grafana,
  discourse and nextjs, plus any other consumer the mission files name. `CLAUDE.md`'s existing
  Consumers section is out of scope.
- [ ] **`CLAUDE.md`** is re-read before editing (Leg 2 may have changed it) and gets no duplicated
  text.
- [ ] **Timing:** the fast-suite median check is informational. A rise over 10% is investigated
  and reported, not silently accepted.

### Clarifications (design review, cycle 2): these take precedence over everything above

- [ ] **The ignore check.** `git.is_ignored(repo, path)` calls `git.run(..., ok=(0, 1))`, without
  `--no-index`.
  - `init` checks the README path (`.doodlebug/results/README.md`), not the directory: a
    directory-only pattern such as `/.doodlebug/results/` does not match a directory that does
    not exist yet.
  - Tests use one temporary repository with `.gitignore` = `.doodlebug/`, and another with
    `/.doodlebug/results/`.
- [ ] **`init` checks before it writes.**
  1. It checks every `ConfigError` condition first: both files existing, a non-directory at
     `.doodlebug` or `.doodlebug/results`, a symlink resolving outside the root. The symlink
     check resolves the final path `.doodlebug/results`, which covers a link at either level.
  2. Only then does it write the config.
  3. Then the README. A README `open("x")` that loses a race counts as `created: false`.
  - Tests: a file at `.doodlebug` leaves no `doodlebug.toml` behind; a link pointing outside is
    refused.
- [ ] **The existing config's `dir`.** `init` catches `DoodlebugError` from `config.parse`. It
  compares the normalized `dir` (no `./`, no trailing slash) with `.doodlebug/results`.
- [ ] **`detail` is flat.**
  - `DoodlebugError.__init__(self, message="", *, detail=None)` stores `self.detail = dict(detail
    or {})` and calls `super().__init__(message)`.
  - `main` prints `{**exc.detail, "error": str(exc)}`, so `error` can never be overridden.
  - A test checks that an error without detail still prints exactly `{"error": ...}`.
- [ ] **Omitted is not null.** `--case`, `--class` and `--file` default to `results.select`'s
  sentinel. `""` becomes None only when the option is given. Tests cover `--case=` and an
  omitted `--case`.
- [ ] **`TEST` = `-`** needs exactly one match among null-id entries. The candidates are then the
  null-id entries (up to 20), or the first 20 entries in record order if there are none.
- [ ] **`--reason`** that is empty or whitespace-only after cleaning is a `UsageError`.
- [ ] **The flaky note's exact text:** "N flaky tags are claimed, not verified: no attempt recorded
  both a failure and a pass" (N ≥ 1, one note per run). This replaces the per-entry wording in
  Output.
- [ ] **Recipe corrections.**
  - `include-hidden-files: true` needs `actions/upload-artifact` v4.4 or later; the recipe says
    so.
  - `actions: read` is not needed to download artifacts within the same run; the recipe makes no
    such claim. It is needed only for `gh run download` by another workflow, and the agent's own
    token handles that.
  - The record job checks that the download produced at least one file before `dbug record`,
    and otherwise ends with a message.
  - Option (b):
    - the merge checkout uses `persist-credentials: false`;
    - the head checkout uses `path: pr-branch`, `ref:` set from `github.head_ref` in `with:`,
      and a job-level `if: github.event.pull_request.head.repo.full_name ==
      github.repository`;
    - the recipe advises recording and committing in separate jobs, so the write token is never
      in the job that parses JUnit. The record job uploads the record and the commit job
      downloads it.
  - Option (a): `gh run download <run-id> --pattern '<name pattern>'`.
- [ ] **The YAML check** fails on any block that does not parse, and prints how many blocks it
  checked.

## Verification Steps

- `timeout 600 uv run pytest tests/test_results.py tests/test_query.py tests/test_tag.py -q`
  (plus `tests/test_docs.py` if it is created)
- `timeout 900 uv run pytest -m "not slow" -q` three times (median); `uv run ruff check . && uv
  run ruff format --check .`
- In the scratchpad, an end-to-end run:
  1. `git init` a temporary project and run `dbug init`;
  2. add `[[tests]]` naming `tests/e2e/test_flaky.py`, with the file;
  3. run `dbug record` on the captured pytest-rerunfailures sample
     (`/tmp/claude-1000/s/311121325945/scratchpad/junit-samples/pytest-rerunfailures.xml`) with
     `--key pr:1 --run-id 1`;
  4. `dbug tag <record> tests/e2e/test_flaky.py --case test_flaky --as flaky --reason "retry
     passed"`.

  Then check that `verified` is true; that tagging `test_always` `flaky` is not verified and
  carries the note; and that `--as real --broken-by <40 hex>` works. Paste the outputs, trimmed,
  into the flight log.
- Render each YAML block from `docs/ci-recipe.md` through `python -c "import yaml"`, if PyYAML
  is available in the environment; otherwise check by eye. Grep `run:` lines for `${{`; there
  should be none.

## Implementation Guidance

1. `results.tag(...)`, then `dbug tag` in `cli.py`, with tests: selection, states, errors, and
   the byte-identical retag.
2. `init`: the scaffold README template, the `cli.py` branch, then the updated test and the
   matrix.
3. `docs/ci-recipe.md`, then `interface.md`, `README.md` and `CLAUDE.md`.
4. The scratchpad end-to-end run, the flight log entry, then `landed`.

## Edge Cases

- **A record written by Leg 3 with an entry from an earlier attempt** that is now tagged: tagging
  never changes `outcomes` or `attempts`.
- **`TEST` that is a path with a different case or `./` prefix:** matched exactly, with no
  normalization. The candidate list shows the exact ids.
- **Tagging in a record whose file name does not match its key:** `tag` does not check the file
  name. Only `record` does (Leg 2); `tag` takes any path.
- **A concurrent `record` and `tag` on one file:** last writer wins, as documented (Leg 2);
  the recipe runs them in sequence.
- **`init` in a subdirectory of a working tree:** files go at the repository root
  (`config_path` already uses `repo.root`).

## Files Affected

- `src/doodlebug/cli.py`: `tag`; the `init` change; `main` merges an error's `detail`; the
  docstring.
- `src/doodlebug/errors.py`: an optional `detail` on `DoodlebugError`.
- `src/doodlebug/git.py`: `is_ignored`.
- `src/doodlebug/results.py`: `tag`.
- `src/doodlebug/scaffold.py`: the results README template; a `results_path(repo)` helper.
- `docs/ci-recipe.md`: new. Also `docs/interface.md`, `README.md` and `CLAUDE.md`.
- `tests/test_results.py`, `tests/test_query.py`, `tests/test_tag.py` (new), and possibly
  `tests/test_docs.py` (new).
- `missions/01-test-search/flights/03-results-and-record/flight-log.md`: the Leg 4 entry.

## Citation Audit

Checked 2026-12-15:
- `cli.py:_run`, the `init` branch (`open(path, "x")`, "already exists");
- `scaffold.py:config_path` (refuses a bare repository);
- `tests/test_query.py::test_init_prints_an_example_and_writes_it_commented_out` (`again.returncode
  == 2 and "already exists" in again.stderr`);
- `docs/interface.md`, the "Results and training: two flows" and "Open questions" headings.

The names in Legs 2 and 3 (`select`, `write`, `read`, `record`) are as specified. Check them
against the landed code before implementing.

Design review, cycle 1 (Developer, Sonnet): approve with changes; folded in under "Revisions".
Design review, cycle 2 (Developer, Sonnet): approve with changes; see "Clarifications".
