# Leg: record-format

**Status**: completed
**Flight**: [Results and record](../flight.md)

## Objective

Define `doodlebug.record/1` and build `doodlebug.results`: the record types, a validating
reader, a deterministic atomic writer, merging a list of test executions into a record as an
attempt, `verified`, the entry cap, commit resolution, the results directory and its file names,
and `[results] dir` in the config. There is no JUnit and no CLI command yet (Leg 3).

## Context

- Flight DD3 (the format), DD4 (compatibility), DD6 (location and file names), DD7 (the library),
  DD8 (`verified` only; `dbug tag` is Leg 4), DD10 (bounds).
- **The interface to Leg 3** is a list of executions, one per JUnit testcase element or retry
  child, in document order: `Execution(classname, name, file, outcome, duration)`. Leg 3 parses
  JUnit into executions and supplies the mapper from an execution to a test id. This leg takes
  the mapper as a parameter.
- **Flight 4 builds records with this library** from the research's real-CI cases, which come
  from parsed CI logs: PR, target, head, merge base, failing test paths, run ids and URLs
  (`eval/cases/real-ci/*.cases.json`: `pr`, `base`, `sha`, `mb`, `tests[].t`, `tests[].runs`,
  `run_url`). No counts, no durations.
- **Leg 1** (the `engine.py` split) may still be in progress in the same working tree.
  - This leg touches neither `engine.py` nor `pipeline/`.
  - Its files are `results.py`, `git.py`, `config.py`, `versions.py`, `errors.py` and a new test
    file.
  - It is implemented after Leg 1 lands, since the agents share one working tree.

## Inputs

- `src/doodlebug/config.py`:
  - `parse` allows the keys `version`, `tests`, `model`, `query` and `index` today;
  - `Config` is a frozen dataclass whose last field is `auto_index`;
  - `locate` and `load`.
- `src/doodlebug/git.py`: `run`, `open_repo` and `resolve_tree`; no `merge_base` and no commit
  resolution.
- `src/doodlebug/versions.py`: the schema ids.
- `src/doodlebug/errors.py`: `DoodlebugError` and its subclasses.

## Outputs

- `src/doodlebug/results.py` (new). The public names, which may be spelled differently if the
  flight log records it:
  - **Types:**
    - `Execution(classname: str | None, name: str, file: str | None, outcome: str, duration:
      float | None)`;
    - `Entry` (one test in a record);
    - `Attempt`;
    - `Record`.

    Each type keeps the keys it does not know in an `extra` mapping, so a round trip preserves
    them at every level (DD4).
  - **Reading and writing:**
    - `read(path) -> Record` validates and refuses a higher major version;
    - `dumps(record) -> str` serializes deterministically;
    - `write(record, path)` writes atomically.
  - **Building:**
    - `parse_key("pr:123" | "branch:NAME") -> dict`;
    - `file_name(key, run_id) -> str`;
    - `new_record(...)`;
    - `add_attempt(record, executions, *, n, source, files, digest, mapper) -> AttemptResult`.
      The mapper turns an `Execution` into `(id | None, expensive | None)`.
    - `verified(entry) -> bool | None`.
  - `select(record, ...)`, to find entries (for Leg 4).
  - **Where files go:**
    - `results_dir(repo, config, out) -> Path`;
    - `record_run(...)`, the one high-level call. It resolves commits, opens or creates the
      file, merges an attempt, writes or skips, and returns the JSON summary. Leg 3's
      `dbug record` calls it.
- `src/doodlebug/git.py`: `resolve_commit`, `merge_base` and `is_shallow` (and `tree_of`, which
  is `resolve_tree`).
- `src/doodlebug/config.py`: a `[results]` table with one key, `dir`, and a `Config` field
  `results_dir: str | None = None` added last.
- `src/doodlebug/versions.py`: `RECORD_SCHEMA = "doodlebug.record/1"`.
- `src/doodlebug/errors.py`: `RecordError(DoodlebugError)` for an invalid or unreadable record
  file (CLI exit 2, as for every `DoodlebugError`).
- `tests/test_results.py` (new).
- The flight log's Leg 2 entry, including the grafana read-back.

## Acceptance Criteria

The design review (cycle 1) settled ten questions; the decisions are marked **[R]**. Three of
them revise flight DD3 (annotated there): outcomes grouped by attempt, `tested_commit` per
attempt, and `origin/<target>` tried first.

### The format (DD3)

- [ ] **Top-level keys,** serialized in this order:
  1. `schema`, `created_by`, `key`, `run`;
  2. `commit`, `tree`, `target`, `base`;
  3. `created`, `attempts`, `tests`;
  4. then unknown keys, sorted.

  The key is `{"pr": <int ≥ 1>}` or `{"branch": "<non-empty name>"}`, exactly one. `run` is
  `{"id": "<non-empty string>", "url": <str|null>}`, then unknown keys; an int run id given to the
  library is turned into a string.
- [ ] **Validation.**
  - `commit` is 40 or 64 lowercase hex; `tree` and `base` the same, or null.
  - `created` is UTC ISO-8601 with a `Z` suffix, to the second. It is set when the file is first
    written and never rewritten. A library caller may pass it explicitly, for a mined
    historical run **[R10]**.
  - `run.url` is null or an `http`/`https` URL without userinfo. A bad value given to the call
    is a `UsageError`; a bad stored value is a `RecordError` on read.
  - Int fields reject `bool` (`type(x) is int`) **[R6]**. NaN and infinity are rejected on read
    (`parse_constant`) and never written (`allow_nan=False`).
  - A file with a BOM, or one that is not UTF-8, is a `RecordError`.
- [ ] **An attempt's keys,** in order:
  - `n`: an int ≥ 1;
  - `source`: `"junit"` or `"library"`;
  - `tested_commit`: 40/64 hex or null. It sits on the attempt because GitHub's merge commit
    changes between re-runs once the base moves **[R9]**;
  - `files`: a list of base names;
  - `digest`: a hex string or null;
  - `counts`: always an object. Its keys are `cases`, `passed`, `failed`, `errors`, `skipped`,
    `flaky`, `unmapped` and `truncated`, each an int ≥ 0, or null for a library attempt that does
    not know it **[R5]**;
  - then unknown keys.
- [ ] **An entry's keys,** in order:
  - `id`, `class`, `case`, `file`, `expensive`;
  - `outcomes`: a non-empty list of `{"attempt": n, "results": [...]}` objects, in attempt order.
    Each `results` list is non-empty and drawn from `failed`, `error`, `passed` and `skipped`
    **[R3]**. A reader can tell a flake within one attempt (in-run retries) from one across
    attempts;
  - `duration`: a float rounded to 3 places, or null;
  - `tag`: one of `unknown`, `real`, `flaky`, `broken_base` and `infra`;
  - `reason`, `verified`, `broken_by`;
  - then unknown keys.
- [ ] **Identity** **[R1]**.
  - An entry's identity is (`class`, `case`, `file`): the raw JUnit classname, name and file.
    Each is a non-empty string or null; an empty string is turned into null on input and
    rejected on read. At least one of `case` and `file` is non-null.
  - A library entry built from a test file path alone (Flight 4) has `class: null`,
    `case: null` and `file: <path>`, with `id: <path>`.
  - Entries are sorted by a total key: for `id`, `class`, `case` and `file` in turn, the pair
    (value is not None, value or ""). Null ids sort first.
- [ ] **Strings from input** (`class`, `case`, `file`) are made printable at input as
  `engine._json_text` does: `encode("utf-8", "backslashreplace")`, then decode. They are capped at
  300 characters, cut with `…`. The cleaned value is the stored identity, so merges and round
  trips stay stable **[R7]**.
- [ ] **Serialization.**
  - One `to_json` and one `from_json` per level (record, run, attempt, counts, entry) hold the
    key order in one place. Unknown keys go after the known ones at each level, sorted at that
    level. Nested unknown values are kept exactly as parsed (insertion order, no recursive
    sorting).
  - Output: `json.dumps(..., indent=2, ensure_ascii=False, allow_nan=False)`, then a final
    newline, written with `newline="\n"`.
  - `duration` is accepted as an int or a float (not a bool) and written as a float.
  - `verified` is recomputed for every entry on every `dumps`, so a hand-edited value never
    survives.
  - Writing what was read is byte-identical for a file doodlebug wrote. A hand-edited, valid
    file converges after one write (idempotent).
- [ ] **Merging an attempt** (`add_attempt`).
  - Executions are taken in the order the caller gives; `add_attempt` never reorders them.
    Leg 3 is responsible for the in-run order.
  - Executions with the same identity form that identity's `results` for this attempt.
  - An identity already in the record gains `{"attempt": n, "results": [...]}`, passes
    included. It keeps its first `id` and `expensive`; the mapper is not called for it.
  - A new identity becomes an entry only if one of its results in this attempt is `failed` or
    `error`. The mapper is called once for each new distinct identity.
  - `duration` adds up the known durations; it is null if none was known. A negative, NaN or
    infinite input duration counts as unknown.
  - An `Execution.outcome` outside the four values is a `ValueError`; that is a programming
    error on the caller's side.
- [ ] **Bounds on growth.**
  - A record holds at most 100 attempts; past that, a `RecordError`.
  - One identity in one attempt keeps at most 50 results. Results past that are dropped and
    counted in a per-attempt `results_dropped`, an additive counts key that appears only when
    non-zero.
- [ ] **Attempt numbers** **[R2, R4]**.
  - `n` omitted, with a digest equal to a stored attempt's: a no-op ("already recorded as attempt
    K"). This covers a CI retry of the record job.
  - `n` omitted otherwise: the largest stored `n` plus one, or 1.
  - `n` given and already present: a no-op if both digests are non-null and equal, otherwise a
    `RecordError`. A no-op changes nothing in the file, `created` included.
  - `n` given and below the largest stored `n`: a `RecordError` ("attempts must be recorded in
    order"). Gaps are allowed.
  - The digest is sha256 over the sorted list of (base name, sha256 of content) of the input
    files, so order does not matter. Leg 3 computes it. A library attempt has a null digest and
    is never a no-op.
- [ ] **A green first run writes nothing** **[R3 of the review's issues]**.
  - With no file and no execution `failed` or `error`, nothing is written.
  - Skipped-only input counts as green.
  - Empty input gets the note "no test cases in the input"; green input gets "every test passed
    on its first run; nothing to record".
  - The summary has `"written": false`, `entries: 0`, and the path the file would have.
  - A later failing call without `--attempt` then becomes `n: 1`, as documented.
  - When the file exists, an all-green or empty attempt is still appended (`cases: 0` for empty
    input), since its passes verify flakes.
- [ ] **The same run.**
  - The stored `key` and `run.id` must equal the requested ones, which catches a renamed file.
  - The stored `commit` must equal the resolved one.
  - Either mismatch is a `RecordError` naming both values.
  - `target` and `base` are kept from the first write. A different `tested_commit` is stored on
    its attempt.
- [ ] **Entry cap: 500 per record.** New failing identities past the cap are not added; they are
  counted in the attempt's `truncated` (failing new identities only), and the summary notes it.
  Identities already in the record are always updated.
- [ ] **Counts per attempt,** over the distinct identities in the attempt:
  - `cases`;
  - by final result in this attempt: `passed` (flakes included), `failed`, `errors`,
    `skipped`;
  - `flaky`: identities with a `failed` or `error` and a final `passed` in this attempt;
  - `unmapped`: identities with a null id, taken from the stored entry for existing identities
    and from the mapper for new ones;
  - `truncated`.
- [ ] **`verified`** (DD8) is true when `tag == "flaky"` and the entry's results, across all
  attempts, hold a `passed` and a `failed` or `error`. It is false for `flaky` without that, and
  null otherwise. This leg writes only `unknown` tags; the function's tests cover all three
  values.
- [ ] **Types.** `Record`, `Attempt`, `Entry` and `Execution` are frozen dataclasses, each with an
  `extra` mapping, changed through `dataclasses.replace`. Leg 4 replaces `tag`, `reason` and
  `broken_by` this way. A helper `select(record, id=..., class_=..., case=..., file=...)`
  returns the matching entries.

### Compatibility (DD4)

- [ ] `read` accepts `doodlebug.record/1` and refuses `doodlebug.record/2` or higher with a
  `RecordError` ("written by a newer doodlebug"). It rejects an unknown `tag` or `results` value
  in a `/1` file, and keeps unknown keys.
- [ ] A test builds a `/1` record in code, writes it, reads it and compares. A table of
  unknown keys covers every level (top, `run`, attempt, `counts`, entry, `outcomes` items),
  nested unknown objects, non-ASCII text, a surrogate-escaped name, and durations of `1.0`,
  `0.001` and an int `1`.

### Location and names (DD6)

- [ ] **`[results] dir`.**
  - A non-empty relative path: no `..` segment, no absolute form, no backslash, no NUL, and not
    `.` or anything that resolves to the root itself.
  - Its resolved form (with `strict=False`) must lie inside `repo.root.resolve()`, outside
    `<root>/.git` and outside the repository's git directory (`git rev-parse
    --absolute-git-dir`), compared case-insensitively for `.git`.
  - Bad values are `ConfigError`s naming the key.
  - A bare repository with no `--out` is a `ConfigError`.
  - `config.py`'s allowed keys gain `results`; `Config` gains `results_dir: str | None = None`,
    last.
  - `results_dir(repo, config, out)` returns `out` when given, which may be anywhere; else the
    config's `dir`; else `<root>/.doodlebug/results`.
  - `out` that is an existing file is a `UsageError`.
  - The containment check runs again after `mkdir(parents=True)` and before the temp file is
    created.
- [ ] **File name `{key}-{run}.json`.**
  - `pr-<n>` or `branch-<name>`, and the run id, are each made safe:
    1. lowercase;
    2. characters outside `[a-z0-9._-]` become `-`;
    3. a leading `.` becomes `-`;
    4. capped at 80 characters.
  - When the safe form differs from the raw value, `-<first 8 hex of
    sha256(raw.encode("utf-8", "surrogatepass"))>` is appended after the cap.
  - So `feature/a` and `feature-a` differ, `Feature` and `feature` differ on case-insensitive
    file systems, and the longest name is about 190 characters.
- [ ] **Atomic write.**
  - A temp file `<name>.<random>.tmp` in the same directory, not dot-led; it is `fsync`ed, then
    `os.replace`d.
  - The temp file is removed on any error.
  - One writer per file: concurrent writers are documented as last-writer-wins (the recipe runs
    one `record` per run), not locked.

### Commits (DD3)

- [ ] **`git.resolve_commit(repo, rev)`.**
  - It runs `rev-parse --verify --quiet --end-of-options "<rev>^{commit}"`. It refuses a
    `-`-prefixed revision and one containing a newline or NUL (`UsageError`).
  - It checks that the output is 40 or 64 hex.
  - An unknown revision is a `GitError`. When a second `rev-parse --verify` without `^{commit}`
    succeeds, the error says "not a commit".
  - Tags are peeled.
- [ ] **`git.tree_of`** is the existing `resolve_tree`, reused rather than duplicated.
- [ ] **`git.merge_base(repo, a, b)`** takes ids already resolved by `resolve_commit`. It returns
  None on exit code 1.
- [ ] **Shallow repositories** **[R8]**: `git.is_shallow(repo)` (`rev-parse
  --is-shallow-repository`). On a shallow repository `base` is null, with the note "history is
  shallow; base not recorded (fetch with fetch-depth: 0)". A merge base found there could be the
  shallow boundary, not the real one.
- [ ] **`record_run` resolves:**
  - `commit` through `resolve_commit`. Both `GitError` and `NotAvailableOffline` become a
    `RecordError` hinting `git fetch` / `fetch-depth: 0`.
  - `tree` through `tree_of`.
  - `base` from the first of `origin/<target>` and `<target>` that resolves to a commit. The
    remote branch comes first because a local branch is often stale **[R8]**. When neither
    resolves, `base` is null with the note "the target branch is not available locally; base not
    recorded".
  - `target` is stored as given.
- [ ] **No cache, no model, no heavy imports.**
  - `results.py` imports none of `engine`, `pipeline`, `semantic` and `cache`; an `ast` test
    over its source checks this.
  - A subprocess test (`python -I -c "import doodlebug.results; ..."`) asserts that `torch`,
    `numpy` and `transformers` are not in `sys.modules`. `doodlebug/__init__.py` imports
    `engine`, so `engine` and `cache` will be there; that is fine because they import nothing
    heavy at module level. This is the only subprocess test the leg adds.
  - `record_run` never opens the cache or loads the model, and reads the config through
    `config.load(config.locate(...))`.

### The library path (DD7)

- [ ] **Library-built attempts.** A test builds a record with `source="library"`, `counts` null,
  `digest` null, `tested_commit` null, `duration` null, a supplied `created`, and an entry `{id:
  path, class: null, case: null, file: path}` with results `["failed"]`. It writes the record,
  reads it back and finds it equal.
- [ ] **The grafana read-back** is a verification step, not a test, because the data is local
  and gitignored.
  - A scratch script builds one record from the first case in
    `eval/cases/real-ci/grafana.cases.json`, opening the file read-only:
    - `key` = `pr`, `commit` = `sha`, `base` = `mb`, `target` = `base`;
    - `run.id` = `str(tests[0].runs[0])` (or the case's `run_url` id when `runs` is empty), and
      `run.url` = `run_url`;
    - `tree` null, and `created` = `mb_date` in UTC;
    - one entry per `tests[].t`, as above. `n_exec` and `confirm` are not recorded; Flight 4
      decides whether to carry them as extra keys.
  - The script writes the record to the scratchpad and reads it back equal.
  - The flight log records the result and the record's size.

### Throughout

- [ ] **Bounds (DD10).** `add_attempt` is O(entries + executions) through dictionaries keyed by
  identity, and sorts once at the end. A test merges 20,000 executions into a record of 500
  entries, covering the truncation path (many new failing identities) and the retry path (many
  repeats of one identity, capped at 50). It times only `add_attempt` with `time.perf_counter`,
  and asserts that 20,000 executions take less than 20 times as long as 2,000 and under 2 s.
- [ ] **No change elsewhere.** Every existing test passes; `config.parse` still rejects other
  unknown tables; ruff is clean; `tests/test_results.py` runs in under 3 s, using one
  module-scoped temporary repository where it can.

### Clarifications (design review, cycle 2)

- [ ] **`add_attempt`'s signature** adds `tested_commit` and `counts` (an optional override).
  With `source="library"` and no override, `counts` is all null and has no `results_dropped`.
  Mined data holds failures only, so computed counts would be false.
- [ ] **The mapper** runs once for every new distinct identity in the attempt, passing-only and
  truncated ones included, with that identity's first execution. That is what lets `unmapped`
  count every identity.
- [ ] **Every input string is cleaned and capped.**
  - All of these are cleaned with a local `_printable` (the same `backslashreplace` round trip as
    `engine._json_text`, copied, not imported): `class`, `case`, `file`, `id`, `run.id`,
    `run.url`, the branch key, `target`, `files` base names and `reason`.
  - Caps: `id`, `class`, `case` and `file` 300 characters; `run.id` and the branch key 200;
    `reason` 200, one line (no `\n` or `\r`); `run.url` 2,000.
  - Accepted: two long names that agree in their first 300 characters merge into one identity.
- [ ] **`dumps` validates** with the same validator as `read`, so a file that cannot be read back
  is never written. A bad value set through `replace` is a `RecordError` at write time. The
  types: `reason` is a one-line string or null; `broken_by` is 40/64 hex or null; `verified` is
  derived.
- [ ] **Attempt-number precedence.**
  1. `n` given and present: a no-op if both digests are non-null and equal, otherwise a
     `RecordError`. This check comes first, so a `--attempt 1` retry with the same input is a
     no-op even when attempt 2 exists.
  2. `n` given and below the largest stored `n`: refused.
  3. `n` given and larger: accepted, gaps allowed.

  An omitted `n` looks for its digest among all stored attempts.
- [ ] **Read-side invariants,** each a `RecordError` when broken:
  - no duplicate identities;
  - each entry's `outcomes[].attempt` strictly increasing, and each naming a stored attempt `n`;
  - attempts in strictly increasing `n`;
  - the caps hold: at most 500 entries, at most 100 attempts, and at most 50 results per
    identity per attempt.
- [ ] **`target`** is validated: non-empty, no leading `-`, no newline or NUL, no `..`, no `:`,
  no `^` or `~`. A bad value is a `UsageError`.
  - `base` is resolved from `refs/remotes/origin/<target>`, then `refs/heads/<target>`, through
    `resolve_commit`.
  - `tested_commit` is resolved through `resolve_commit` with the same error mapping as
    `commit`.
  - A `commit` that does not resolve is a hard error, and its hint mentions a depth-1 PR
    checkout. A `base` that does not resolve is a soft note.
- [ ] **Where `[results] dir` is checked.** `config.parse` does the syntactic checks: a table,
  `_check_keys(results, {"dir"}, "[results]")`, relative, no `..`, no backslash or NUL, not `.`.
  It passes `results_dir=` as a keyword. `results.results_dir()` does the resolved checks
  (containment, `.git`, the git directory) and raises a `ConfigError` naming `[results] dir`.
- [ ] **A file-level library entry** is passed as `Execution(None, "", path, "failed", None)`; the
  empty name becomes null.
- [ ] **`select`** uses a sentinel default, so `case=None` means "is null" and an omitted argument
  means "any". `Record.tests` is a tuple. Leg 4 puts changed entries back with
  `replace(record, tests=...)`, and `dumps` re-sorts.
- [ ] **The 100-attempt cap** on an attempt that would only append passes (all green) gives
  `written: false` with a note, not an error. An attempt that holds failures still raises
  `RecordError`.
- [ ] **Counts key order:** `cases`, `passed`, `failed`, `errors`, `skipped`, `flaky`,
  `unmapped`, `truncated`, then `results_dropped` when present, then unknown keys.

### Amendments from Leg 3's design review

- [ ] **`Execution` gains `suite: str | None = None`,** as its last field. It holds the nearest
  JUnit testsuite name. It is not part of identity and not stored. It is cleaned and capped at
  300 characters like `class`, and passed to the mapper (first execution per new identity).
- [ ] **`record_run` gains `notes: Sequence[str] = ()`:** input notes that come first, in order,
  in the summary's `notes`.
- [ ] **On a no-op,** the summary's `counts` are those of the stored attempt it matched.
- [ ] **The digest's exact bytes** are defined by Leg 3: `sha256(json.dumps(sorted([[base_name,
  file_sha256_hex], ...]), ensure_ascii=True, separators=(",", ":")).encode("ascii"))`. Leg 2
  stores and compares it as an opaque hex string.

## Verification Steps

- `timeout 600 uv run pytest tests/test_results.py -q --durations=5`
- `timeout 600 uv run pytest -m "not slow" -q`, then `uv run ruff check . && uv run ruff format
  --check .`
- The grafana scratch script, from the scratchpad, recorded in the flight log.
- Read `results.py` for no imports of `engine`, `pipeline`, `semantic` or `cache`.

## Implementation Guidance

1. **`versions.py` and `errors.py`:** the schema id and `RecordError`.
2. **`git.py`:** `resolve_commit`, `tree_of` and `merge_base`, using `run` with `ok=(0, 1)` and
   `--end-of-options`, as `resolve_tree` does. Test them on a temporary repository with two
   branches and a tag.
3. **`config.py`:** the `[results]` table and the `Config.results_dir` field. Extend the
   config tests.
4. **`results.py`:**
   1. Types and `extra`.
   2. `dumps` and `read`, with the round trip test first.
   3. `parse_key` and `file_name`.
   4. `add_attempt`, `verified` and the cap.
   5. `results_dir`.
   6. `record_run`.

   `record_run`'s parameters: `executions`, `repo`, `config`, `key`, `run_id`, `url`,
   `attempt`, `commit`, `tested_commit`, `target`, `out`, `source`, `files`, `digest`, `mapper`
   and `now`, an injectable clock for `created`. It returns a summary dict:
   - `schema` (`"doodlebug.record/1"`), `path`, `written`;
   - `attempt` (`n`);
   - `counts`, `notes`;
   - `entries` (the number in the file).

   Leg 3 prints it.
5. **Tests in `tests/test_results.py`,** in process, on temporary repositories built with
   `git`, as the other tests do. No fixture files are needed in this leg.

## Edge Cases

- **An existing file that is not valid JSON, or not a record:** a `RecordError` naming the file;
  it is never overwritten.
- **A record file for this key and run id under a different name:** this cannot happen, since
  the name is a function of key and run id. A renamed file is simply not found, and a new one is
  created.
- **Two executions with the same identity in one attempt** (parametrised duplicates, or
  per-testcase retries): both outcomes go into the entry, in order. This is DD3's documented
  limit.
- **A `skipped`-then-`failed` sequence:** the entry exists, because some outcome is `failed`.
  Its outcomes keep both values.
- **The cap reached, then a later attempt adds outcomes to existing entries:** allowed.
  `truncated` is per attempt.
- **A key PR number given as `pr:0`, `pr:-1` or `pr:abc`:** a `UsageError`. An empty branch
  name: the same.
- **Run ids with `/` or spaces:** made safe in the file name; the raw value is kept in
  `run.id`.
- **`out` pointing at a path that is an existing file:** a `UsageError`.
- **Clock and timezone:** `created` always comes from `now()` in UTC; tests inject it.

## Files Affected

- `src/doodlebug/results.py`: new.
- `src/doodlebug/git.py`: `resolve_commit`, `merge_base`, `is_shallow`.
- `src/doodlebug/config.py`: `[results]` and `Config.results_dir`.
- `src/doodlebug/versions.py`: `RECORD_SCHEMA`.
- `src/doodlebug/errors.py`: `RecordError`.
- `tests/test_results.py`: new; `tests/test_config.py`: `[results]` cases.
- `missions/01-test-search/flights/03-results-and-record/flight-log.md`: the Leg 2 entry.

## Citation Audit

Checked 2026-12-15 against `4b9740e`:
- `config.py:parse` — `_check_keys(data, {"version", "tests", "model", "query", "index"}, "the
  config")`;
- `config.py:Config`, whose last field is `auto_index: bool = False`;
- `config.py:parse`'s return, `Config(tuple(entries), repo, revision, source, refresh, budget,
  path, mode, auto)`, positional, so the new field goes last and gets a default;
- `git.py:resolve_tree`, with `--verify --quiet --end-of-options` and `ok=(0, 1)`;
- `versions.py:SCHEMA` and friends;
- `errors.py:DoodlebugError`.

The research case keys were read from `eval/cases/real-ci/grafana.cases.json` (read only).

Design review, cycle 1 (Developer, Sonnet): approve with changes. Its points are folded in
above, marked [R]; also see the flight log.
Design review, cycle 2 (Developer, Sonnet): approve with changes; its clarifications are under
"Clarifications (design review, cycle 2)".
