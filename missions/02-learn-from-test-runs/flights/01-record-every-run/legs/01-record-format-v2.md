# Leg: record-format-v2

**Status**: completed
**Flight**: [Record every run](../flight.md)

## Objective
`dbug record` writes `doodlebug.record/2`. Each attempt says which tests ran. A run with no
failures is recorded, and a local run needs no key or run id. Version-1 files can still be read
and tagged without being upgraded.

## Context
- Flight DD1 (format version 2) and DD2 (one file per run, local defaults) are implemented here.
  DD3, DD4 and DD5 (the tested state, the stored change, `dbug begin`, mapping at the working
  tree) are **Leg 2** and are out of scope here. DD6 and DD7 (flakes, status) are **Leg 3**.
- This leg defines fields that Leg 2 fills in. It adds the `ran` block. It does **not** add the
  fingerprint or change fields, which Leg 2 adds with their producer.
- No version-1 record exists anywhere (the CI recipe never ran), so nothing needs migrating.
  Reading version 1 stays supported for safety.
- The reader keeps unknown keys in `extra` at every level (`results._take` returns them, and
  `to_json` writes them back). It does **not** reject them. New fields must be real dataclass
  fields, never smuggled through `extra`.
- `results.py` keeps its rules (`CLAUDE.md`): no cache, no model, no engine or pipeline import.
  It reads git only through `git.py`.

## Inputs
- `src/doodlebug/results.py`. The relevant pieces:
  - the types (`Attempt`, `Record`, `AttemptResult`);
  - `parse_key`, `_key_problem`, `file_name`;
  - `to_json`, `from_json` (`_SCHEMA`, and the "newer doodlebug" check on major > 1);
  - `validate`, `add_attempt`;
  - `record_run`, with its guard `if write_it and existing is None and not result.failing:` and
    its note "every test passed on its first run; nothing to record".
- `src/doodlebug/versions.py`: `RECORD_SCHEMA = "doodlebug.record/1"`.
- `src/doodlebug/mapping.py:lazy_mapper`, which builds discovery at `commit` on first call.
  `discover.discover` returns `Discovery.tests: {path: FoundTest(path, expensive, members)}`.
- `src/doodlebug/cli.py`:
  - the `record` parser: `--key` and `--run-id` are `required=True`;
  - `_record`;
  - the tag summary's `"schema": RECORD_SCHEMA` (line 258);
  - the `RECORD_SCHEMA` import.
- `src/doodlebug/git.py`, which has no current-branch helper.
- Pins to change on purpose:
  - `tests/test_results.py`: `test_green_first_run_writes_nothing` (line 682),
    `test_record_run_full_attempt_cap_with_green_input` (line 696), line 646 `record/1`, and
    line 303 "newer doodlebug" with `record/10`;
  - `tests/test_tag.py:57`;
  - `tests/test_docs.py:35` and `:52`;
  - `tests/test_query.py:288`;
  - `src/doodlebug/scaffold.py:116`;
  - `docs/interface.md` (lines 309, 318 and 401) and `docs/ci-recipe.md:10`;
  - `CLAUDE.md:48`.

## Outputs
- `versions.py`:
  - `RECORD_SCHEMA = "doodlebug.record/2"`;
  - a new `RECORD_MAJORS = (1, 2)`, the versions the reader accepts.
- `results.py`:
  - **Versioning.** `Record` gains `version: int = 2`. `from_json` accepts majors 1 and 2,
    refuses others with the existing messages (above 2: "newer doodlebug"), and sets
    `version`. `to_json` writes `doodlebug.record/{version}`.
  - **The `ran` block.** `Attempt` gains `ran: Ran | None = None`. A new frozen dataclass
    `Ran` has:
    - `tier`: `"all"`, `"expensive"`, `"cheap"` or None;
    - `count`;
    - `hash`: the sha256 hex of the sorted ids joined by `"\n"`;
    - `ids`: a tuple, empty when `tier` is set;
    - `skipped`: a tuple;
    - `truncated`: int.
  - **Rules for `ran`:**
    - It is written only on version-2 records.
    - Validation rejects it on a version-1 record and checks its types, caps, sortedness and
      count.
    - `ids` is required to be empty when `tier` is set, and to equal `count` in length when
      `tier` is None (unless `truncated`).
  - **Key kinds.** `{"commit": <40|64 hex>}` is a third key kind (version 2 only):
    - `parse_key` accepts `commit:SHA`;
    - `_key_problem` validates it;
    - `file_name` gives `commit-<sha>-<run>.json`.
  - **Green runs are recorded.** `record_run` writes a record whose first attempt has no
    failures. Empty input (no executions) is still not written, with the note "no test cases
    in the input".
  - **Local defaults.** `record_run` takes `key=None` and `run_id=None` as defaults:
    - the key is `branch:<current branch>`, or `commit:<HEAD id>` when HEAD is detached;
    - the run id is `<UTC %Y%m%dT%H%M%SZ>-<8 random hex>`, from `secrets.token_hex(4)`.
  - **Computing `ran`.** `add_attempt` computes `ran` from the mapped executions:
    - an id ran if any execution mapped to it;
    - it is skipped if every one of its executions in that attempt was `skipped`;
    - unmapped executions are not in `ids`. They are counted, as now.
  - **The tier shorthand.** It applies when a new optional `universe` argument, a mapping from
    tier to the frozenset of ids, is given and the ran set equals one tier exactly.
    - Precedence: `all`, then `expensive`, then `cheap`.
    - `count` and `hash` are always filled.
    - `ids` holds at most `MAX_RAN = 20000` entries, and the overflow is counted in
      `truncated`.
- `git.py`: `current_branch(repo) -> str | None` (`git symbolic-ref --quiet --short HEAD`, None
  when detached). It is read-only and runs through `git.run`.
- `mapping.py`: `lazy_mapper` also returns a `universe()` callable, giving `{"all", "expensive",
  "cheap"}` to frozensets of ids from the same discovery the mapper uses (None if discovery never
  ran). `cli._record` passes it to `record_run`, and `record_run` passes it to `add_attempt`.
- **`cli.py`:**
  - `--key` and `--run-id` become optional, and their help names the local defaults;
  - `--key` accepts `commit:SHA`;
  - the summary's `schema` is the written record's schema;
  - the tag summary reports the tagged record's own schema (a version-1 file stays version 1);
  - the `RECORD_SCHEMA` import stays or goes as needed.
- **`tag`:** a tag keeps every version-2 field, including `ran`, and a version-1 file is written
  back as version 1.
- **Docs:**
  - `docs/interface.md`: the `dbug record` synopsis, the default key and run id, "The record
    format" rewritten for version 2 with an example including `ran`, and the compatibility
    paragraph (line 401) covering majors 1 and 2;
  - `docs/ci-recipe.md`: green CI runs now write a record, and its wording on "lists the tests
    that failed";
  - the scaffold README (`scaffold.py`);
  - `CLAUDE.md:48`'s schema name.
- Tests, listed under Verification.

## Acceptance Criteria
- [ ] `versions.RECORD_SCHEMA == "doodlebug.record/2"`. A new record file's `schema` is
  `doodlebug.record/2`.
- [ ] A version-1 file reads (`results.read`) into a `Record` with `version == 1`. Writing it back
  (`dumps`) gives `doodlebug.record/1`, with no `ran` key anywhere. `record/3` and above are
  refused as "newer doodlebug", and `record/0` as unsupported.
- [ ] `dbug tag` on a version-2 file keeps `ran` and every other field byte-identical except
  the tag, reason and broken-by. `dbug tag` on a version-1 file leaves it version 1, and its
  summary says `doodlebug.record/1`.
- [ ] A first run whose executions all passed writes a record (`written: true`). Its attempt's
  `ran` lists the mapped ids, its `tests` is empty and its counts are right. An input with no
  executions writes nothing, and the note says "no test cases in the input".
- [ ] `ran` is computed correctly for each case:
  - mixed outcomes: passed, failed, error and skipped;
  - an id whose every execution was skipped goes in `skipped`;
  - an id with one skipped and one passed execution is not in `skipped`;
  - unmapped executions are excluded from `ids` and counted in `counts.unmapped`.
- [ ] When `universe` is given and the ran set equals one tier exactly, `ran.tier` is that tier,
  `ids` is empty, and `count` and `hash` equal those of the full sorted list. When it is
  anything else, `tier` is None and `ids` is the sorted list.
- [ ] `ran.hash` is the sha256 of `"\n".join(sorted(ids))` (UTF-8). It is the same whether the
  shorthand was used or not.
- [ ] Above `MAX_RAN` ids, `ids` is cut, `truncated` counts the overflow, and validation accepts
  it.
- [ ] `dbug record junit.xml` with no `--key` or `--run-id`, on a branch, writes
  `branch-<name>-<UTC>-<hex>.json` with key `{"branch": name}`. On a detached HEAD it writes
  `commit-<sha>-…` with key `{"commit": sha}`. Two calls in a row write two different files.
- [ ] `--key pr:N --run-id ID` keeps the CI behavior: the same run id again adds an attempt to
  the same file, and the same input again is a no-op. A green re-run attempt on an existing
  record is added as before.
- [ ] Validation rejects:
  - `ran` on a version-1 record;
  - a `ran` with a non-empty `ids` while `tier` is set;
  - unsorted or duplicate `ids` or `skipped`;
  - `count` not matching the `ids` length when the list is not truncated;
  - a `hash` that is not 64 hex;
  - a `commit` key that is not a 40- or 64-hex id, and a `commit` key on a version-1 record.
- [ ] `results.py` still imports no engine, pipeline, cache or model code, and the
  import-isolation test passes.
- [ ] The pins listed under Inputs are updated **by renaming the inverted tests** (for example
  `test_green_first_run_writes_nothing` becomes `test_green_first_run_writes_a_record`), not
  deleted and re-added. The docs tests pass against the rewritten `docs/interface.md`.
- [ ] `uv run pytest -m "not slow"` passes, and `uv run ruff check . && uv run ruff format
  --check .` is clean.

## Verification Steps
- `uv run pytest -m "not slow" tests/test_results.py tests/test_tag.py tests/test_junit.py
  tests/test_cli.py tests/test_docs.py tests/test_query.py -q`, then the whole fast suite, with
  its count and time recorded in the flight log (baseline: 347 tests in about 30 s).
- New or renamed tests in `tests/test_results.py`:
  - version-1 read and round trip;
  - green first run;
  - empty input;
  - `ran` per outcome mix;
  - tier shorthand on and off;
  - hash equality;
  - the `MAX_RAN` cut;
  - the commit key;
  - local defaults, with a fixed clock and a monkeypatched `secrets.token_hex`;
  - validation rejections.
- `tests/test_tag.py`: version-2 round trip and version 1 staying version 1.
- One CLI test (`tests/test_cli.py` or `test_results.py`) runs `dbug record` without
  `--key`/`--run-id` on a branch and on a detached HEAD in a temporary repository.
- `uv run ruff check . && uv run ruff format --check .`

## Implementation Guidance

1. **Versions and the reader.**
   - Add `RECORD_MAJORS` and set `RECORD_SCHEMA` to version 2.
   - In `from_json`, replace the `> 1` check with a membership test against `RECORD_MAJORS`,
     keeping the "newer doodlebug" message for majors above the highest. Thread `version` into
     `Record`.
   - `to_json` writes `f"doodlebug.record/{rec.version}"`.
   - `validate` gains version-aware checks.
   - `dumps` and `write` are unchanged otherwise.
2. **`Ran`.**
   - The dataclass and its JSON form: `ids` and `skipped` as sorted lists, `extra` preserved
     like every other type.
   - `_attempt_to_json` writes `ran` only when it is not None.
   - `_attempt_from_json` reads it when present.
3. **`add_attempt`.**
   - Build the per-id view from the mapped groups it already forms.
   - Add the `universe` keyword (default None) and compute `Ran`.
   - On a version-1 record, set no `ran`: an attempt added to a version-1 file stays version 1.
4. **`record_run`.**
   - Drop the green-first-run guard. Keep "no test cases in the input" for empty input, and
     keep the `capped` status rule in `add_attempt`.
   - Add `key=None` and `run_id=None` defaults, resolved through `git.current_branch` and
     `git.resolve_commit(repo, "HEAD")`. Add an injectable `token` callable for tests, as `now`
     is.
   - Add `universe=None` and pass it through.
5. **Keys.** Extend `parse_key`, `_key_problem` and `file_name` for `commit`. The usage message
   becomes "use pr:NUMBER, branch:NAME or commit:SHA".
6. **`mapping.lazy_mapper`.**
   - Return a third callable, `universe`.
   - Tiers come from `Discovery.tests`: `all` is every test id, `expensive` those with
     `FoundTest.expensive`, and `cheap` the rest. A test id is a path (file-level ids, as
     `classify` returns).
   - Update its single caller (`cli._record`).
7. **CLI.** Make `--key` and `--run-id` optional, and pass None through. `summary["schema"]`
   comes from the written record's version: `record_run` returns it.
8. **Docs and pins**, as listed in Outputs.
   - `docs/interface.md` keeps the house style: short sentences, an example JSON block (which
     `test_docs` parses).
   - Do not document `dbug begin`, the fingerprint or the stored change here. Leg 2 does.

## Edge Cases
- **A detached HEAD in CI** with `--key` given: the explicit key wins, and no default is computed.
- **A branch name that sanitizes like another:** `file_name` already appends a hash. Keep it.
- **`universe` is None** (no config or no tests): `tier` is None, and `ids` is whatever mapped,
  usually empty.
- **Every execution is unmapped:** `ran.count == 0` and `ids == []`. The record is still written,
  because executions existed.
- **A version-1 record with a new attempt** (a CI re-run of a 0.1.1 record): it stays version 1,
  and the attempt has no `ran`.
- **The 100-attempt cap with green input** (`test_record_run_full_attempt_cap_with_green_input`):
  re-read what it pins and keep the `capped` behavior for existing records.
- **Run id collisions:** a timestamp plus 32 random bits. Collisions are ignored, but
  `record_run` never overwrites an existing file with a different key.

## Files Affected
- `src/doodlebug/versions.py`: `RECORD_SCHEMA`, `RECORD_MAJORS`
- `src/doodlebug/results.py`: `Record.version`, `Ran`, keys, `add_attempt`, `record_run`,
  `validate`, JSON
- `src/doodlebug/git.py`: `current_branch`
- `src/doodlebug/mapping.py`: `lazy_mapper` returns `universe`
- `src/doodlebug/cli.py`: the `record` arguments, summaries
- `src/doodlebug/scaffold.py`: README text
- `docs/interface.md`, `docs/ci-recipe.md`, `CLAUDE.md`
- `tests/test_results.py`, `tests/test_tag.py`, `tests/test_cli.py`, `tests/test_docs.py`,
  `tests/test_query.py`, `tests/test_junit.py` (if it pins green behavior)

## Design Review Amendments (cycle 1, binding)

These override the text above where they differ.

1. **`ran` is per test id, over every identity.**
   - In `add_attempt`, an existing identity takes `old.id`, because the mapper is not called for
     it. A new identity takes `mapped_id`, including new passing identities that make no entry.
   - Executions are grouped by **test id** across identities (many cases map to one file-level
     id).
   - An id is `skipped` only when every execution of every identity mapping to it was skipped.
   - Unmapped (None) ids are excluded.
   - Test: two cases in one file, one skipped and one passed, give a non-skipped id. Both
     skipped give a skipped id.
2. **Missed pins:**
   - `tests/test_results.py:302` uses `record/2` as "newer", so change it to `record/3`. Keep
     `record/10`, and add a `record/0` "unsupported" case.
   - `docs/interface.md:280` and `docs/ci-recipe.md:166` and `:306` say "A green first run writes
     nothing", so rewrite them.
   - The `record` parser's help and description, with the `--key` metavar adding `commit:SHA`.
   - The `results.py` module docstring.
   - The `cli._record` comment at line 222.
3. **`test_green_first_run_writes_nothing` is rewritten and split**, not only renamed:
   - `test_green_first_run_writes_a_record`: a later failing call becomes attempt 2;
   - `test_empty_input_writes_nothing`.

   `test_record_run_full_attempt_cap_with_green_input` must pass unchanged. Add a `capped` case
   on a version-1 file.
4. **Universe:**
   - `universe` is the set of `FoundTest.id` values, owners only, which `classify` returns.
   - `universe()` may run discovery itself (once, shared with the mapper) when the config names
     tests, so `tier` is filled even when every identity was already stored.
   - Edge cases:
     - an empty ran set never uses the shorthand (`tier` None, `count` 0);
     - when `expensive` is empty and `all == cheap`, `all` wins;
     - a subset of a tier gets `tier` None plus the list;
     - a mapped id outside the universe (a test absent at the `--commit` tree) gets `tier` None.
5. **Default key and commit.**
   - When `--key` is omitted, the key is `branch:<current branch>` only if the resolved
     `--commit` equals HEAD and HEAD is on a branch.
   - Otherwise it is `commit:<resolved commit id>`.
   - `--key` without `--run-id`, and `--run-id` without `--key`, are both allowed.
   - On an unborn branch (no commits), the existing commit resolution fails and becomes a
     `RecordError`.
6. **`commit` key validation.**
   - `_key_problem` and `new_record` take the record version: a `commit` key on a version-1
     record is rejected.
   - The key does not have to equal `rec.commit`. The existing key-equality check guards
     re-runs.
7. **Field order.** Append `Record.version: int = 2` after `extra`, and `Attempt.ran: Ran | None =
   None` after `extra`, or pass them by keyword. `Ran` has its own `extra`. In JSON, `ran` is an
   **optional known** key of the attempt (`_take(..., optional=("ran",))`), so it never lands in
   `extra`. `to_json` never writes `version` or `ran` through `extra`.
8. **`Ran` validation and caps:**
   - `count` is the total number of ids, and `truncated == count - len(ids)` when `tier` is None.
   - `hash` is 64 hex.
   - Each id is at most `CAP_TEXT`.
   - `ids` and `skipped` are sorted and unique. `skipped` is a subset of `ids` when `ids` is
     explicit.
   - With `tier` set, `skipped` is still stored.
   - **Caps:** `MAX_RAN = 5000` ids per attempt, and `MAX_RAN_TOTAL = 50000` ids stored across a
     record's attempts. Past either cap, `ids` is cut and `truncated` counts the overflow, so a
     record stays far under `MAX_BYTES`.
9. **Schema naming.**
   - A helper, `schema_of(rec)`, is used by `to_json`, the `record_run` summary and `cli._tag`'s
     summary.
   - The "newer doodlebug" message names the highest of `RECORD_MAJORS`.
   - `test_tag.py:57` becomes a version-2 assertion, plus a version-1 variant built by hand.
10. **The run id is lowercase:** `%Y%m%dt%H%M%Sz-<8 hex>`, so `file_name` adds no hash suffix.
    The same injectable `now` drives `created` and the run id. A `token` callable wraps
    `secrets.token_hex(4)`.
11. **The docs example** in `docs/interface.md` stays the first JSON block. It is generated from
    code: `test_docs` requires `dumps(read(block)) == block` byte for byte, so `ran` needs real
    sorted ids, a real sha256 and a real count.
    - The Compatibility section names both `doodlebug.record/1` and `/2` (the `test_docs.py:52`
      pin).
    - It says why the major version moved: `ran`, and a new key kind, an enumerated field gaining
      a value.
12. **MCP:** `mcp_server.py` reads no records, so nothing changes there.
13. **Version-1 file with a new attempt:** it stays version 1, and the attempt has no `ran`. The
    summary gets the note "this record is doodlebug.record/1: what ran is not recorded".

## Citation Audit
Checked 2026-12-17 against `flight/01-record-every-run` (`2f43b8a`):
- `results.record_run`'s guard and note: lines 1180–1187.
- `from_json` major check: lines 487–503.
- `_take` keeps unknown keys (line 317).
- `parse_key` and `file_name`: lines 251–298.
- `mapping.lazy_mapper`: line 167.
- `cli` `record` parser: lines 95–121; `_record`: line 183; the tag summary schema: line 258.
- `versions.py`: line 7.
- The test and doc pins were found by grep at the lines listed under Inputs.

All are present.

---

## Post-Completion
Completion steps — status transitions, flight-log update, checking off in the parent flight, and commit — are Flight Control protocol, driven by the execution workflow. Not repeated here.
