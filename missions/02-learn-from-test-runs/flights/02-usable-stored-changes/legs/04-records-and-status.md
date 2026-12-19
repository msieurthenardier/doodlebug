# Leg: records-and-status

**Status**: completed
**Flight**: [Usable stored changes](../flight.md)

## Objective
A failing run's record stores its manifest beside its diff, as `changes/<sha256>.json`.
- **The record's `change`** gains typed, optional fields: `manifest`, `truncated`,
  `withheld_by`, `withheld_kinds`, `fingerprint` (DD6) and `fill`. They are validated strictly,
  and doodlebug 0.2.0 can still read them.
- **`dbug status`** counts manifests and withheld files.
- **The docs** describe the new stored change.

The leg also carries one fix from `withhold-and-fill`: a clean tree that has a base is all
`committed`.

## Context
- **Flight design decisions implemented here:**
  - DD4's record and status parts;
  - DD6.

  Read DD4 and DD6 in `../flight.md`.
- **Depends on Legs 1–3** (landed, uncommitted). After them, `RunState` carries:
  - `manifest` (the text) and `manifest_hash`;
  - `truncated`;
  - `withheld_by` and `withheld_kinds`;
  - `fill`;
  - `target_source`.

  The state file is `runstate/2`. `runstate.store_change` still writes only the diff.
  `results.py` is untouched since `main`.
- **A fix carried from `withhold-and-fill`.** Its own leg spec had a fault, which the Flight
  Director wrote and Leg 3's replay found:
  - `_build_diff` (`runstate.py`, at `moved: set[str] | None = None`, near `:626`) skips the
    HEAD-to-state list when `tree == head_tree`, then labels every file with the default,
    `uncommitted`.
  - With a base and a clean tree, every changed file differs only between the base and HEAD.
    So every file is **`committed`**.
  - The fix: when `head_tree` is given, `ref != head_tree` and `tree == head_tree`, set
    `moved = set()`.
  - The skip itself stays.
- **The record code** (on `main` at `a423751`; `results.py` is unchanged by Legs 1–3):
  - the `Change` dataclass (`results.py:195`);
  - `_CHANGE_KEYS`, `change_to_json` and `_change_from_json` (`:636-658`). `_take` keeps
    unknown keys as extras (`:415`);
  - `_validate_change` (`:815`), which today rejects a change with no hash and non-zero bytes
    or files;
  - `record_run` (`:1573`), whose store condition and `runstate.store_change` call are at
    `:1768-1774`;
  - `_change_of` (`:1790`);
  - the summary: `_Facts.hashes` (`:1923`, `:1994`), `summarize` (`:2084`), and the
    `changes` counts (`:2107`, `:2135-2154`);
  - `empty_summary`'s `changes` (`:2077`).
- **Store and read** (in `runstate.py`): `store_change` and `read_change`. Search by name;
  their line numbers have moved.
- **How 0.2.0 reads a 0.3.0 record.**
  - 0.2.0's `_change_from_json` keeps unknown keys as extras, and its `_validate_change`
    ignores them.
  - A 0.3.0 change carries `hash`, `bytes`, `files`, `withheld`, `cut` and `against` exactly as
    0.2.0 expects. `cut` now means files with no content kept; `withheld` is the total.
- **Status stays `doodlebug.status/1`** (`versions.py:6`). New keys are additive, as earlier
  status changes were.

## Inputs
- `src/doodlebug/results.py`, `runstate.py` and `change.py`, and their tests, as Legs 1–3 left
  them.
- `docs/interface.md`, `README.md`, `src/doodlebug/scaffold.py` and `CLAUDE.md`.
- `tests/test_docs.py`: read it first. It may pin doc text that this leg changes.

## Outputs
- **`runstate.py`:**
  - the recency fix;
  - `store_change` writes `changes/<manifest_hash>.json` too;
  - a new `read_manifest`.
- **`results.py`:**
  - the `Change` fields, with their JSON and their validation;
  - `_change_of` fills them;
  - `record_run` stores both files;
  - the status counts.
- **Docs:** `docs/interface.md`, `README.md`, the scaffold README text in `scaffold.py`, and
  `CLAUDE.md`.
- **Tests:** `tests/test_results.py`, `tests/test_runstate.py`, and others where a pin
  changes.
- **The flight log:** this leg's entry.

## Acceptance Criteria

### The carried fix
- [ ] **AC1.** With a base and a clean tree, every manifest entry is `committed`.
  - **The test** uses `scripted(files, head_tree="t"*40)`. `FakeGit` (`test_runstate.py:1457`)
    ignores the ref and tree it is given, and `scripted` passes `ref="r"*40` and `tree="t"*40`,
    so this is the clean-tree case with no change to the helper.
  - **A dirty tree with a base** still splits recency as before.
    `test_recency_artifacts_and_the_order_a_reader_sees` already covers it, and must still
    pass.
  - With no base, everything stays `uncommitted`.
  - `for_commit` stays all `committed`.

### Storing and reading the manifest
- [ ] **AC2, `store_change`.** It writes `changes/<diff_hash>.diff`, then
  `changes/<manifest_hash>.json`.
  - **Each file** is written atomically, mode 0644, and only once: an identical existing file
    stays.
  - **It checks** both hashes against the bytes before writing.
  - **It returns** `(diff_hash, manifest_hash)`, or None when the state has no diff.
  - **Both or neither.** A state with a diff but no manifest is a `UsageError`, so it is never
    stored half.
  - **A valid manifest with a missing or corrupt diff:** the diff is rewritten, and the manifest
    stays.
  - **A failed manifest write** after the diff succeeded leaves a harmless orphan diff. The
    record is not written yet, because `store_change` runs before `write`.
  - **Callers and tests that change:**
    - `record_run`;
    - `test_store_and_read_change` (`test_runstate.py:913-929`), which treats the return as a
      bare hash;
    - `test_stored_diffs_are_deduplicated_and_named_by_hash` (`:1056`), which lists only the
      `.diff`;
    - `test_summary.py:388`, which lists `changes/` as one `.diff`;
    - `test_recording.py:41`, whose `git check-ignore` check gains
      `test-records/changes/x.json`.
- [ ] **AC3, `read_manifest(results_dir, h, diff_hash)`.** It returns `(Manifest, None)` or
  `(None, reason)`, with the same reasons as `read_change`: `absent`, `corrupt` or
  `unreadable`.
  - **`corrupt`** covers bytes over `change.MAX_MANIFEST`, a sha256 that is not `h`, a parse
    failure in `change.parse_manifest` (with `path_ok` refusing denied or secret-shaped paths),
    or a `diff` that is not `diff_hash`.
  - **It reads** with `O_NONBLOCK` and refuses a file that is not regular, like `read_change`.

### The record's `change`
- [ ] **AC4, the fields.** `Change` gains six typed fields, each defaulting to None:
  - `manifest`: a sha256 hex, or None;
  - `truncated`: an int;
  - `withheld_by` and `withheld_kinds`: mappings;
  - `fingerprint`: 40 or 64 lowercase hex;
  - `fill`: a string.

  **Written and read.**
  - `change_to_json` writes each field only when it is not None, so a 0.2.0-written change
    round-trips byte for byte.
  - Its key order is explicit: the six legacy keys, then `fingerprint`, `fill`, `manifest`,
    `truncated`, `withheld_by` and `withheld_kinds`. `test_docs.py` requires `dumps(read(x)) ==
    x` for the docs example.
  - `_change_from_json` reads the new fields as known optional keys (`_take(...,
    optional=...)`), not as extras.
  - **Constructions to update.** `Change(...)` is built positionally at `results.py:658` and
    `:1791`, and in `test_summary.py:288` and `:302`. The new fields go before `extra`, each
    defaulted.
- [ ] **AC5, strict validation** in `_validate_change`, for the new fields when present:
  - **All or none.** `truncated`, `withheld_by`, `withheld_kinds` and `fingerprint` are all
    present or all absent. A 0.2.0 change has none of them.
  - **Ranges:**
    - `truncated` is an int, at least 0 and at most `files`;
    - `withheld_by` has exactly the keys `name`, `size` and `secret`, and `withheld_kinds`
      exactly `source`, `test` and `other`, as non-negative ints that each sum to `withheld`;
    - `fingerprint` matches `_HEX_ID`.
  - **`fill` and `manifest`** are non-null exactly when the four above are present and `hash`
    is non-null. `fill` equals `change.FILL`, and `manifest` is 64 lowercase hex.
  - **The existing rule stays:** a change with no hash has no bytes or files.
  - **No upgrade.** A 0.2.0-written change, with none of the fields, stays as it is. A later
    0.3.0 attempt on that record never rewrites its change.
  - **Where the errors surface.** `from_json` and `validate` reject bad values with a
    `RecordError` naming the field.

  A test per rule.
- [ ] **AC6, DD6.** `_change_of(state)` sets all six fields from the state:
  - `fingerprint` is `state.fingerprint`;
  - `manifest` is `state.manifest_hash`;
  - `fill`, `truncated`, `withheld_by` and `withheld_kinds` come from the state.

  - **A unit test** shows `_change_of` copying the six fields from a `RunState`, including a
    state with no diff.
  - **The two-attempt cases** extend `test_a_diff_is_stored_only_for_a_run_with_a_failure`
    (`test_summary.py:375`), which already records green, fail, fail and green on the `repo`
    fixture, rather than adding git-building tests:
    - **pass, then fail:** the record's `change.fingerprint` is the failing attempt's;
    - **fail, then fail:** with a file written between the two runs so that the trees differ,
      the change and its fingerprint stay the first attempt's.
- [ ] **AC7, `record_run` stores both files** whenever it stores a change today. The record
  written names both hashes. The same extended test reads both back with `read_change` and
  `read_manifest`.
- [ ] **AC8, 0.2.0 compatibility.** The design review confirmed, from `main`, how 0.2.0 reads
  these records:
  - `_take` keeps the new keys as extras;
  - `_validate_change` never reads extras;
  - a 0.2.0 rewrite (`tag`, or a second attempt) keeps them, sorted after `against`.

  The tests check invariants instead of re-running old code:
  - **Legacy keys.** `change_to_json` of a full 0.3.0 change holds the six legacy keys with
    legacy-valid values: `bytes <= MAX_DIFF`, no hash means no bytes or files, and `against`
    is in `AGAINST`. No legacy key is renamed or repurposed.
  - **Rewrite order.** A record whose `change` keys come in 0.2.0's rewrite order (the legacy
    keys, then the new ones alphabetically) still parses and validates in 0.3.0, with the
    fields typed.

  **The real proof is the manual check** (Verification Steps), with the installed 0.2.0 tool.

### Status
- [ ] **AC9, the counts.** `summarize`'s `changes` object gains:
  - `manifests`: `{"files", "bytes", "missing", "corrupt", "unreferenced"}`, with the same
    semantics as the diff counts.
    - **`unreferenced`** is None when the scan was cut short, as for diffs.
    - **`corrupt`** uses `read_manifest` with the record's diff hash.
    - **The check is bounded** by `max_files`, like the diff check.
  - `withheld_by` and `withheld_kinds`: totals **per distinct change**, keyed by
    `(fingerprint, against)`, so that two records of one state count once. Changes without
    the fields are not counted.
  - `withheld_unknown`: the withheld files of changes without `withheld_by` (0.2.0 changes),
    counted per record.
  - **Bounds.**
    - `changes/` is listed once and partitioned by suffix (`.diff` and `.json`). A stray
      `x.json` counts as an unreferenced manifest, as a stray `.diff` counts today.
    - `_Facts` keeps `(manifest_hash, diff_hash)` pairs.
    - Manifest checks have their own `checked` counter, bounded by `max_files`.
      `manifests.unreferenced` is None when `scan.skipped`, or when fewer pairs were checked
      than exist.
    - `test_three_hundred_records_summarize_quickly`'s shape gains manifests, and must stay
      within its time.

  - **Totals.** `out["files"]` and `out["bytes"]` include the manifest files. `changes.files`
    and `changes.bytes` stay diffs only.
  - **The empty summary.** `empty_summary` gains the same keys with zero values.
  - **Where they show.** `dbug status` and the MCP `index_status` show them, through
    `report.status`, unchanged. `index_status` has no output schema pinning keys.
  - **Tests.** A test covers each count: a missing manifest, a corrupt one, one no record names,
    and a shared change counted once.
  - **The existing pin.** `test_summary.py::test_diff_health` asserts the whole `changes` dict.
    It is changed to assert the five diff keys by key, and the new keys are checked
    separately.

### Docs
- [ ] **AC10, `docs/interface.md`.**
  - **The change paragraph** (near `:384-395`, "code files before test files … cut at a file
    boundary") is rewritten for:
    - kinds and recency;
    - the tier order with the test reserve;
    - equal shares and the per-file limit;
    - truncation to a valid patch;
    - the manifest file and its fields;
    - withholding by name, size (over 1 MB, or missing) and secret, including a path, with
      counts by reason and kind;
    - the scan budget;
    - `cut` meaning files with no content kept.
  - **The state file** is `runstate/2` (near `:320`).
  - **The record format section** lists the new `change` fields and DD6's fingerprint, and says
    0.2.0 reads them as extras.
  - **The status section** lists the new counts.
- [ ] **AC11, the other docs.**
  - `README.md` (near `:154`), the scaffold README text in `scaffold.py` (near `:127`), and
    `CLAUDE.md` name the `.json` manifest beside each stored diff.
  - `CLAUDE.md` gains one sentence: the manifest is bound to its diff by hash, and a change
    stores both or neither.

  `tests/test_docs.py` passes, with any pinned text updated deliberately.

### Tests and budget
- [ ] **AC12.**
  - `uv run pytest -m "not slow"` passes, and `ruff check` and `ruff format --check` are
    clean.
  - New record and status tests are pure, building records in memory or in a `tmp_path`
    results directory.
  - **No new git-building test.** The two-attempt cases and the both-files check extend the
    existing `test_a_diff_is_stored_only_for_a_run_with_a_failure`.
  - Report `tests/test_results.py`'s and `tests/test_runstate.py`'s medians, three runs each
    with `DOODLEBUG_RECORD=0`, before and after the leg.

## Verification Steps
- AC1–AC12: the tests, mapped per AC in the flight-log entry, then the full fast suite and
  `ruff`.
- **AC8's manual check:**
  - In the session scratchpad (/tmp/claude-1000/s/473987944388/scratchpad/), make a scratch
    git repository with a minimal `doodlebug.toml`. Record one failing run into it with the
    development build (`uv run dbug begin` and `uv run dbug record --state`).
  - Run the **installed** 0.2.0 tool **by absolute path**: `/home/cprch/.local/bin/dbug status
    --repo <scratch>`.
    - The development build also prints `0.2.0` until the release, so `--version` cannot tell
      them apart. First confirm that `~/.local/share/uv/tools/doodlebug/uv-receipt.toml` names
      `rev=v0.2.0`.
    - Paste its `results` section. Expect `records: 1` and `skipped_files: 0`.
    - 0.2.0 lists only `.diff` files in `changes/`, so it ignores the manifest. It neither
      counts it nor calls it unreferenced.
  - **The rewrite survives.** Run the installed 0.2.0 `dbug tag` on the scratch record (`--as
    real --reason "compat check"`). Then run the development build's `dbug status` and `read`
    the record: the new fields must be intact and typed.
  - The installed tool reads and writes only in the scratch repository.
- **A round trip:** `dbug status` with the development build over the same scratch repository
  shows the `manifests` counts and `withheld_by`.

## Implementation Guidance
1. **Measure AC12's "before" medians** with `DOODLEBUG_RECORD=0`: three runs each of
   `tests/test_results.py` and `tests/test_runstate.py`.
2. **The recency fix and its test** (AC1).
3. **`store_change` and `read_manifest`** (AC2, AC3), in `runstate.py` next to `read_change`.
   Share its open-and-check helper, parameterised by suffix and size limit, instead of copying
   it. Fix the tests AC2 names in the same step.
4. **`Change`** (AC4, AC5), its JSON, and its validation. Keep the field order:
   - first the existing positional fields;
   - then the new defaulted ones, before `extra`, or keep `extra` last and give every new
     field a default;
   - and check every `Change(` construction in `src/` and `tests/`.
5. **`_change_of` and `record_run`** (AC6, AC7).
6. **Status** (AC9): extend `_Facts` with the manifest hashes, paired with their diff hashes,
   and the withheld totals.
7. **Docs** (AC10, AC11). Write plainly, to the existing style of `docs/interface.md`.
8. **The manual check** (AC8).

## Edge Cases
- **A change with no diff,** because everything was withheld or cut: `hash`, `manifest` and
  `fill` are null, while `truncated`, `withheld_by`, `withheld_kinds` and `fingerprint` are
  present. Nothing is written to `changes/`.
- **A record whose change was stored by 0.2.0** (no manifest): status counts its diff as now.
  It is never counted as a missing manifest.
- **Two records referring to one diff and one manifest:** each file is written once. Status
  counts each once.
- **The same diff with two different manifests,** where the recency differs: both manifests are
  stored. Each record names its own.
- **A manifest file present but referenced by no record:** it counts as `unreferenced`. It is
  never deleted.
- **`[results] diff = false`:** `change` is null and nothing is written, as now.

## Citation Audit
Checked 2026-12-19 against the working tree after Leg 3:
- `results.py` (unchanged since `a423751`):
  - `Change` `:195`;
  - `_take` `:415`;
  - `_CHANGE_KEYS` to `_change_from_json` `:636-658`;
  - `_validate_change` `:815`;
  - `record_run` `:1573`;
  - the `store_change` call `:1774`;
  - `_change_of` `:1790`;
  - `_Facts.hashes` `:1923` and `:1994`;
  - `empty_summary`'s changes `:2077`;
  - `summarize` `:2084`;
  - `_dir_files` for changes `:2107`.
- `runstate.py`:
  - the recency skip near `:626` (`moved: set[str] | None = None`);
  - `store_change` and `read_change`, by name.
- `docs/interface.md`: `:320` (`runstate/1`) and `:384-395` (the change paragraph).
- `README.md:154`.
- `scaffold.py:127`.
- `versions.py:6`, `STATUS_SCHEMA`.

All match.

## Files Affected
- `src/doodlebug/runstate.py`, `src/doodlebug/results.py`, `src/doodlebug/scaffold.py`
- `docs/interface.md`, `README.md`, `CLAUDE.md`
- `tests/test_results.py`, `tests/test_runstate.py`, `tests/test_summary.py`
  (`test_diff_health`, `:288`, `:302`, `:375`, `:388`), and `tests/test_recording.py` (`:41`)
- The flight log

---

## Post-Completion
Completion steps (status transitions, the flight-log update, checking the leg off in the parent
flight, and the commit) are Flight Control protocol, driven by the execution workflow. They are
not repeated here.
