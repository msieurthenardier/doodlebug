# Leg: key-budget

**Status**: completed
**Flight**: [Usable stored changes](../flight.md)

## Objective
Bound what one key (branch, PR or commit) stores in `changes/`.

- **The budget.** Each key gets a soft change budget. Past it, a failing run's change is
  recorded but not stored, in a shape 0.2.0 already accepts: `stored: "over_budget"`.
- **Status** counts the records whose change the budget kept out.

The trace, which such a record carries instead, belongs to the next leg (`trace`).

This leg and `trace` are the two halves of the flight's `lean-changes` leg. It was split at
design review for size, as Leg 2 was. See the flight log.

## Context
- **The flight design decision implemented here:** DD9, whole. Read it in `../flight.md`. It
  holds:
  - the first slot;
  - "a repeat costs nothing";
  - the over-budget shape and `stored`;
  - counting by `key`;
  - the soft budget;
  - why the budget is not a config key.
- **Legs 1–6 are landed, uncommitted:**
  - `Change` has `manifest`, `truncated`, `withheld_by`, `withheld_kinds`, `fingerprint` and
    `fill` (Leg 4).
  - `store_change` writes the diff and then the manifest.
  - `RunState` carries `manifest` (canonical bytes as ASCII text) and `manifest_hash`.
  - `Record.target_source` is the last dataclass field (Leg 5).
  - Leg 6's `git archive a423751` subprocess test is the pattern for proving 0.2.0
    compatibility.
- **Today's code** (`src/doodlebug/results.py`; line numbers checked at design review):
  - **`record_run`** (`:1748`):
    - it sets the change for a new failing record at `:1942`, or for an existing record's first
      failing attempt at `:1945`;
    - it stores at `:1950-1955`, only when the change is new
      (`existing is None or existing.change is None`) and has a hash.
  - **`_change_of`** (`:1971`).
  - **`file_name`** (`:410`), which gives `{safe(raw_key)}-{safe(run)}.json`.
  - **`_read_records`** (`:2039`), bounded by `MAX_FILES` and `MAX_READ` (`:1989-1990`).
  - **Validation:**
    - `_validate_change` (`:902`), with 0.2.0's "no hash, no bytes or files" rule at `:913`;
    - `_validate_change_fields` (`:920`).
  - **`summarize`** (`:2306`) and `empty_summary` (`:2277`).
- **What the design review confirmed against 0.2.0** (`a423751`) for the over-budget shape:
  - **`_validate_change` accepts it.** `stored` and the other 0.3.0 keys are extras.
  - **The 0.2.0 summary skips a null hash.** It is neither counted nor reported as missing.
  - **`tag` keeps the extras.**
  - **0.3.0's Leg 4 rules accept it.** No code relates `cut` to `hash`.
- **Cost.** `test-records/` holds 18 files (244 KB). The key scan runs only on a failing run's
  change that has a hash, after a name prefilter.

## Inputs
- `src/doodlebug/results.py`, as Legs 1–6 left it.
- `docs/interface.md`, `README.md`, the scaffold README in `scaffold.py`, and `CLAUDE.md`.

## Outputs
- **`results.py`:**
  - `KEY_CHANGE_BUDGET`;
  - `Change.stored`;
  - a name-prefix parameter on the shared record reader;
  - `_key_change_bytes`;
  - a pure `_decide_storage`;
  - the decision in `record_run`;
  - status `changes.over_budget`.
- **Docs,** tests, and the flight log.

## Acceptance Criteria

### The budget
- [ ] **AC1, `KEY_CHANGE_BUDGET = 160 * 1024`**, a module constant beside `MAX_FILES`. Its
  comment points to DD9. The `trace` leg's replay may propose another value; the Flight
  Director decides. It is not a config key.
- [ ] **AC2, a key's stored bytes.** `_key_change_bytes(directory, key) -> (used, has_stored,
  partial)`.
  - **Which records.** Those directly in `directory` whose **`key` field** equals `key`:
    - names are prefiltered by `file_name`'s key part plus `-`;
    - each candidate's `key` is then compared, because the prefix of `foo` matches `foo-bar`;
    - `_read_records` gains a name-prefix parameter, rather than copying its loop;
    - `MAX_FILES` and `MAX_READ` apply **after** the prefilter, so only that key's records
      count;
    - unreadable or invalid records are skipped.
  - **The sum.** Each distinct `change.hash` and each distinct `change.manifest` named by those
    records counts once, as the `lstat` size of `changes/<hash>.diff` or
    `changes/<manifest>.json`.
    - A missing file, or one that is not a regular file, counts 0.
    - A 0.2.0 change counts its diff, and has no manifest.
  - **`has_stored`:** some matching record names a non-null `change.hash`.
  - **`partial`:** the reader stopped at a limit.

  **Tests:**
  - a prefix collision (`foo` and `foo-bar`);
  - an odd branch name whose file name is hashed;
  - shared diffs counted once;
  - a missing file;
  - a 0.2.0 change;
  - an invalid record skipped;
  - a partial scan.
- [ ] **AC3, the decision.** It is a pure function, `_decide_storage(*, repeat, has_stored, used,
  size, partial) -> bool`, with one test per rule:
  1. **A repeat is stored.** `repeat` means both `changes/<hash>.diff` and
     `changes/<manifest>.json` already exist as regular files. It costs nothing.
  2. **The first slot:** `not has_stored` means stored.
  3. **A partial scan** (`partial`) means stored. `record_run` adds a note that the key's usage
     could not be fully counted.
  4. **Within the budget:** `used + size <= KEY_CHANGE_BUDGET` means stored. `size` is
     `state.bytes` plus `len(state.manifest.encode("ascii"))`.
  5. **Otherwise,** not stored.

  **In `record_run`,** the decision runs exactly where `store_change` runs today: a new change
  with a hash, before `write`.
  - **Stored:** as now.
  - **Not stored:** the record's `change` becomes the over-budget shape (AC4). Nothing is
    written to `changes/`. A note says, for example, "the change was not stored: key branch=x
    already stores 158 KB of its 160 KB budget".

  A change with no hash stores nothing, is unaffected, and never uses the first slot.
- [ ] **AC4, the over-budget shape.** `Change.stored` is typed and optional, the last dataclass
  field. It is written after `withheld_kinds` only when it is not None, and listed in the
  change's optional keys.
  - **The fields:**
    - `hash`, `manifest` and `fill` are null;
    - `bytes`, `files` and `truncated` are 0;
    - `cut` is the state's `files + cut`;
    - `withheld`, `withheld_by` and `withheld_kinds` are unchanged;
    - `fingerprint` and `against` are set;
    - `stored` is `"over_budget"`.
  - **Validation:**
    - `stored` is None or `"over_budget"`. A tamper row covers an unknown value;
    - when it is set, the shape above is required, with the Leg 4 group present, and
      `cut >= 1`.
  - **0.2.0 compatibility:** the shape passes 0.2.0's validation and summary, and 0.2.0 `tag`
    keeps `stored`. Prove it with Leg 6's `git archive a423751` subprocess helper, shared, not
    copied.
- [ ] **AC5, a test through `record_run`** on an existing repository fixture. Run failing runs
  for one key, with the budget lowered by monkeypatching `KEY_CHANGE_BUDGET`. Expected:
  - the first is stored;
  - a repeat of the same state is stored, with no new files;
  - a different state past the budget is not stored, with the over-budget shape and the note.

### Status and docs
- [ ] **AC6, status.** `changes` gains `over_budget: {"records": n, "keys": [...], "more": m}`.
  - **The fields:**
    - `records`: the records read whose `change.stored == "over_budget"`;
    - `keys`: the distinct keys concerned, as key objects, sorted by canonical JSON, at most
      20;
    - `more`: the keys beyond those 20.
  - **Bounds.** It is computed from the records `summarize` already reads, with no second pass.
    `empty_summary` has it with zeros.
  - **A test** covers counting, the cap of 20, `more`, and the order.
- [ ] **AC7, docs.**
  - **`docs/interface.md`:**
    - the key budget, its value, and that it is soft. With no lock, racing recorders can
      overshoot by about a diff each;
    - that it is counted per results directory, so `--out` is its own budget;
    - the over-budget shape and `stored`;
    - that 0.2.0 reads `stored` as an extra;
    - status `over_budget`.
  - **`README.md`** and the scaffold README's `changes/` text: one sentence each.
  - **`CLAUDE.md`:** one sentence, that a stored change is bounded per key.
  - `tests/test_docs.py` passes.

### Tests and budget
- [ ] **AC8.**
  - `uv run pytest -m "not slow"` passes. `ruff check` and `ruff format --check` are clean.
  - No new git-building test: AC5 uses an existing fixture.
  - Report `tests/test_results.py`'s and `tests/test_summary.py`'s medians of three, with
    `DOODLEBUG_RECORD=0`, before and after, in the same session.

## Verification Steps
- AC1–AC8: the tests, mapped per AC in the flight log, then the full fast suite and `ruff`.
- **A manual check** in a scratch repository under `/tmp/claude-1000/s/473987944388/scratchpad/`,
  with the development build:
  - a failing run, then failing runs with different, large diffs on one key, until one goes
    over the budget;
  - show `dbug status`'s `over_budget`;
  - the installed 0.2.0 `/home/cprch/.local/bin/dbug status` on the same directory reports
    `skipped_files: 0`.

## Implementation Guidance
1. **AC8's "before" medians.**
2. **`Change.stored`:** its JSON and validation, with tamper rows.
3. **The reader's prefix parameter,** then `_key_change_bytes`.
4. **`_decide_storage`,** then `record_run`.
5. **Status.**
6. **The 0.2.0 subprocess test.**
7. **Docs,** then the manual check.

## Edge Cases
- **The same key from two places** (for example, a branch name reused): the budget is shared.
  Accepted, because the key is DD9's unit.
- **Stored files deleted by hand** count 0, so more is stored. That is correct, because the bytes
  are gone.
- **A repeat of a stored pair past the budget** is stored, by rule 1.
- **`--out`:** the budget is counted in that directory.
- **Two recorders racing** can overshoot. The budget is soft, and the docs say so. No lock is
  added.

## Citation Audit
Line numbers were corrected at design review:
- `results.py` `:410`, `:902`, `:913`, `:920`, `:1748`, `:1942`, `:1945`, `:1950-1955`, `:1971`,
  `:1989-1990`, `:2039`, `:2277` and `:2306`.

All match the working tree after Leg 6.

## Files Affected
- `src/doodlebug/results.py`
- `tests/test_results.py`, `tests/test_summary.py`
- `docs/interface.md`, `README.md`, `src/doodlebug/scaffold.py`, `CLAUDE.md`
- The flight log

---

## Post-Completion
Completion steps (status transitions, the flight-log update, checking the leg off in the parent
flight, and the commit) are Flight Control protocol, driven by the execution workflow. They are
not repeated here.
