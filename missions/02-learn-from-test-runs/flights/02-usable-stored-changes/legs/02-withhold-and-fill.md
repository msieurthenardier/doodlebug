# Leg: withhold-and-fill

**Status**: completed
**Flight**: [Usable stored changes](../flight.md)

## Objective
`capture` and `for_commit` build the stored change with Leg 1's `change.py`:
- files are withheld by DD3's rules, with counts by reason and by kind;
- a scan budget bounds what is read;
- every eligible file gets a kind and a recency;
- the fill replaces `_finish`;
- `RunState` carries the manifest.

The state file is unchanged in this leg: the `state-file-v2` leg writes and validates the new
fields.

## Context
- **Split from `state-v2`** after its design review (see the flight log). This leg is that
  leg's AC1–AC9, plus the tests and docs they need. The `state-file-v2` leg takes the state file,
  the reader, the recheck, `begin`'s summary and the replay.
- **Flight design decisions implemented here:**
  - DD2, the recency, the kinds in use, and the run-artifact filter;
  - DD3, whole.

  Read DD2 and DD3 in `../flight.md`.
- **Leg 1 (landed, uncommitted, on this branch)** built `src/doodlebug/change.py`:
  - `kind_of` and `tier_of`;
  - `Unit`, `Entry`, `Filled` and `fill(units, *, cap, per_file, test_reserve)`;
  - `manifest_bytes(entries, diff_hash, *, max_bytes, max_entries)`;
  - `parse_manifest`;
  - `check_against_diff`.

  Read it as it is now. A hunk's minimum ends at the first context line after its first change
  run (Leg 1's logged deviation).
- **Today's code** (on `main` at `a423751`, unchanged by Leg 1):
  - `runstate._build_diff` (`runstate.py:540`):
    - one `diff-tree -r --raw -z --no-renames` list from `ref` (the base's tree, else HEAD's)
      to the state's tree, with the results directory excluded;
    - the run-artifact filter in commit mode only (`:570-573`);
    - a `cat-file --batch-check` size probe (`:586-594`);
    - withholding by name, by size (`s is None or s > MAX_DIFF`, `:609`) and by secret
      (`:645-651`);
    - patches generated in chunks (`_chunks`, `:655`);
    - `_finish` (`:515`).
  - `capture` (`:729`) runs it through the scratch environment, `sc.git(..., attrs=True)`.
    `for_commit` (`:808`) uses `git.run` directly.
  - `recheck_diff` (`:669`) still rechecks section size until the `state-file-v2` leg. In this
    leg, make it stop rejecting a section over `MAX_DIFF`, since sections can no longer exceed
    the total. That is the only change to it here.
- **`results.py` stays unchanged** and keeps working. It reads only `.diff_hash`, `.bytes`,
  `.files`, `.withheld`, `.cut` and `.against`. `withheld` stays the total. `cut` now means
  files with no content kept, which no existing test asserts.

## Inputs
- `src/doodlebug/change.py` and `tests/test_change.py` from Leg 1.
- `src/doodlebug/runstate.py`, `tests/test_runstate.py` and `tests/conftest.py`.

## Outputs
- **`runstate.py`:**
  - DD3's withholding with `MAX_SCAN`, `SCAN_BUDGET` and `CHUNK_SCAN`;
  - the recency;
  - the fill;
  - the new `RunState` fields;
  - `_finish` deleted.

  `runstate.py` now imports `change`.
- **Tests:** in `tests/test_runstate.py`, new tests and the inverted ones (AC10); in
  `tests/test_change.py`, the import test inverted.
- **`CLAUDE.md`:**
  - the withholding sentence ("A stored diff withholds, whole, any file with a deny-listed
    name, over 64 KB, or tripping a secret pattern …") is rewritten for DD3;
  - the import sentence ("`runstate.py` … imports only `git`, `config`, `discover` and
    `errors`") gains `change`.
- **The flight log:** this leg's entry.

## Acceptance Criteria

### Withholding (DD3)
- [ ] **AC1, by name.** A path is withheld with reason `name` when any of these holds:
  - it is not valid UTF-8;
  - `denied(path)`;
  - `has_secret(path)` on the path itself (new).

  The last case is tested with a secret-shaped file name, built by concatenation.
- [ ] **AC2, by size.** The size probe stays. A file is withheld with reason `size` when
  either:
  - either blob is over `MAX_SCAN`. This is a new module constant, `1024 * 1024`.
    `_build_diff` and `capture` accept it as a parameter;
  - either blob is reported `missing` by the probe.

  The two conditions are tested separately: a committed blob over `MAX_SCAN`, which the probe
  sizes, and an untracked file over `BIG_FILE`, which is never written to the temporary store.
  A blob of 70 KB or 200 KB is **no longer withheld**.
- [ ] **AC3, by secret.** `has_secret` runs over every line of a unit's whole patch text
  before any truncation. A hit withholds the whole unit, both sections of a `T`, with reason
  `secret`.
- [ ] **AC4, the scan budget.** `SCAN_BUDGET` is a new module constant, `16 * 1024 * 1024`
  (the low end of DD3's range, because `change.fill` parses every scanned unit into per-line
  objects), and a parameter. Eligible files are scanned in fill order: `change.tier_of(kind, recency)`, then
  path.
  - **Chunks follow that order,** and `_chunks` also caps a chunk at `CHUNK_SCAN` (`4 * 1024 *
    1024`), the sum of **both** probed blob sizes of each entry, so that one call never reads a
    large patch. Missing and over-`MAX_SCAN` files are withheld before chunking.
  - **Overshoot.** The budget check can only run after a chunk is read, so the text read can
    pass `SCAN_BUDGET` by up to one chunk. "Not read" means whole later chunks; within the
    chunk that crosses the budget, units past it are discarded unscanned.
  - **Past the budget.** Once the patch text read so far plus the next unit would pass
    `SCAN_BUDGET`, that unit and every later one are not read, or are discarded unread.
  - **What happens to them.** They become manifest entries with `kept: "cut"`, and count in
    `cut`. Their `added` and `removed` come from one `diff-tree -r --numstat -z --no-renames`
    call over just those paths, so null keeps meaning "binary" only. `-` in numstat means
    binary, so null.
  - **A note.** `begin` adds a note saying how many files the scan budget cut.
  - **The cost is documented.** Scan order is tier order, so a huge source tier can scan-cut
    every test file, and then the test reserve goes unused. A test shows it.
  - **Never stored unscanned.** Their content is never stored. A test with a tiny budget pins
    both facts.
- [ ] **AC5, the counts.** The state's change holds `withheld_by` (`{"name", "size",
  "secret"}`) and `withheld_kinds` (`{"source", "test", "other"}`), as dicts of ints.
  - Their sums each equal `withheld`. The kind of a withheld file comes from `change.kind_of`.
  - A withheld path appears nowhere: not in the diff, the manifest, the state file or the
    notes. The existing never-named test is extended to the manifest.
  - `MAX_DIFF` no longer applies per section, in `_build_diff`, `recheck_diff` or `from_json`.
    The total diff stays at most `MAX_DIFF`.

### Recency, kinds and the fill (DD2)
- [ ] **AC6, recency.** One extra call computes it. That supersedes DD2's "two calls" wording
  (see the flight log). The main list is base to state, so a file in it but not in HEAD to
  state must differ between the base and HEAD.
  - **Uncommitted.** A file in the filtered main list is `uncommitted` when its path is also in
    a second `diff-tree -r --raw -z --no-renames` list, from HEAD's tree to the state's tree.
    That list is used only for membership, so it needs no artifact filter. It runs in the same
    scratch environment.
  - **Committed.** Otherwise the file is `committed`.
  - **When the call is skipped,** every file is `uncommitted`: `base` is None, or `ref ==
    head_tree` (the base is HEAD itself), or `tree == head_tree` (a clean tree).
  - **`for_commit`** makes no second call and every file is `committed`.

  A test builds a branch with committed work, plus uncommitted edits to one committed file and
  one new file. It checks each file's recency in the manifest, and that a file in both is
  `uncommitted`.
- [ ] **AC7, the run-artifact filter** (added run artifacts, `is_artifact` or the given
  `artifacts`) applies to the main list whenever `ref` is a base's tree, in `capture` too, and
  in commit mode as now. A test commits a JUnit file on the branch and shows it absent from the
  diff and the manifest.
- [ ] **AC8, the fill.** The eligible, scanned units go to `change.fill(units, cap=MAX_DIFF,
  per_file=per_file, test_reserve=test_reserve)`. `per_file` and `test_reserve` are parameters
  of `_build_diff`, `capture` and `for_commit`, with `change`'s defaults.
  - **The state's diff** is `Filled.text` and its hash, `bytes`, `files` and `truncated`.
  - **`cut`** is `Filled.cut` plus the scan-budget cuts.
  - **The manifest** is `change.manifest_bytes(entries, hash)`, where the entries are
    `Filled.entries` plus the scan-budget cut entries. It exists exactly when the diff does.
    An assertion checks that no kept entry is ever unlisted: 64 KB of kept sections always fits
    under the 128 KB manifest cap first.
  - **`RunState` gains, as fields with defaults after the existing ones:**
    - `manifest: str | None`;
    - `manifest_hash: str | None`;
    - `truncated: int`;
    - `withheld_by` and `withheld_kinds`;
    - `fill: str | None`, which is `change.FILL` when a diff exists.

    `RunState` is constructed only in `runstate.py` (`:786`, `:849`, `:1081`). In this leg the
    state file stays `runstate/1` and does not carry the new fields: `from_json` leaves them at
    their defaults. The `state-file-v2` leg writes them.
  - `_finish` is deleted.
- [ ] **AC9, the order a reader sees.** A test with uncommitted source, committed source, a test
  file and a `.md` file shows:
  - that order in the stored diff;
  - all four in the manifest, sorted by path;
  - the `.md` file cut, and not the source, when the cap is small. Pass a small `cap` through a
    test seam, or use big files.

### Tests and budget
- [ ] **AC10, tests changed by this leg,** renamed rather than deleted and re-added, so that
  `git blame` shows the intent changed:
  - **`test_code_files_come_before_tests_and_the_cap_cuts_tests_first`** becomes a test that
    source fills first and the test reserve keeps a test file.
  - **`test_tests_follow_code_when_all_fit`** becomes a test of the tier order when everything
    fits.
  - **`test_withheld_files_are_kept_out_and_never_named`:** its 70 KB `blob_big_one.txt` is no
    longer withheld. Either make it a file over `MAX_SCAN`, built in the test, or keep it and
    assert that it is truncated or cut in the manifest and that the withheld total drops by
    one.
  - **`tests/test_change.py::test_nothing_imports_change_yet`** becomes a test that only
    `runstate` (and later `results`) imports `change`.
  - **`tests/test_runstate.py::test_runstate_imports_only_git_config_discover_and_errors`** (near
    line 1148) adds `doodlebug.change` to its allowed set, and its name says so.
- [ ] **AC11, DD8's time budget.**
  - **Before any change in this leg,** measure the median of three runs of
    `DOODLEBUG_RECORD=0 uv run pytest tests/test_runstate.py -q`. Measure it again at the end.
  - **The growth is at most about 3 s.** Report both medians.
  - **Keep git-building tests few.**
    - At most about three new git-building tests, sharing one repository fixture that holds
      committed and uncommitted work, a test file, a `.md` file, a large file and a JUnit
      artifact.
    - Test `_build_diff`'s ordering, chunking and scan budget with a scripted fake `run`
      callable that returns canned `--raw`, `cat-file` and `-p` output.
    - Test the fill rules against `change.py` directly.
- [ ] **AC12.** `uv run pytest -m "not slow"` passes. `uv run ruff check . && uv run ruff format
  --check .` is clean.

## Verification Steps
- AC1–AC12: run `uv run pytest tests/test_runstate.py tests/test_change.py -q`, then the full
  fast suite and `ruff`.
  - The flight-log entry maps each AC to its tests and gives both AC11 medians.
  - Every full-suite run writes a new untracked record under `test-records/`. Leave those in
    place: they are committed with the flight.
- A quick manual check on doodlebug's own repository:
  `.venv/bin/python -c "from doodlebug import runstate, git, config; …"` captures the current
  branch with `target="main"`. Print the kept paths with their kind and recency. The committed
  Leg 1 files should show as `committed` once committed; this leg's edits should show as
  `uncommitted`. Paste the result.

## Implementation Guidance
1. **Measure AC11's "before" median first.**
2. **The probe and withholding.**
   - Keep the probe, and split the size test into `missing` and `> max_scan`.
   - Compute each entry's kind (`change.kind_of` against `_test_paths(tests)`) before
     withholding, so that withheld counts can be split by kind.
   - Add the path secret check beside `denied`.
3. **Recency** (AC6). Pass the set of uncommitted paths into `_build_diff`, or None to mean
   "all uncommitted".
4. **Order, chunks and the scan.**
   - Sort eligible entries by `(tier_of(kind, recency), path)`.
   - Add the byte cap to `_chunks`.
   - Group sections by path into `change.Unit`.
   - Run the secret scan per unit as each chunk arrives, and count the scanned bytes.
   - For the scan-budget cuts, make one `--numstat` call (AC4).
5. **The fill and the manifest** (AC8).
   - Replace `_Diff` with a richer private dataclass, and keep `_NO_DIFF` as the empty value
     with zeroed dicts.
   - The early returns (no entries, too many files, a patch mismatch) return no diff and no
     manifest, with the withheld counts so far.
6. **Tests:** see AC10 and AC11.
7. **`CLAUDE.md`:** the two sentences.

## Edge Cases
- **No base, against HEAD:** every file is `uncommitted`. No second list is made, and the
  artifact filter is not applied (as now).
- **An unborn HEAD:** `head_tree` is the empty tree. There is no base, so every file is
  uncommitted.
- **A `T` unit whose deletion section is clean but whose new section has a secret:** the whole
  unit is withheld, counted once, with the kind of its path.
- **A file in the scan-budget cut set that is also deny-listed:** withheld by name first. The
  scan budget only sees eligible files.
- **Every eligible file is cut,** by shares or by the scan budget: no diff and no manifest
  (DD4). `cut` still counts them, and `files` is 0.
- **`diff = False`** (`[results] diff = false`): no diff, no manifest and zero counts, as now.
- **The patch did not match the list** (an existing early return): no diff and no manifest,
  with a note as now.

## Citation Audit
Checked against `main` at `a423751` with Leg 1's working-tree changes, 2026-12-19:
- `_build_diff` `runstate.py:540`;
- the commit-mode artifact filter `:570-573`;
- the probe `:586-594`;
- the size clause `:609`;
- the content scan `:645-651`;
- `_chunks` `:655`;
- `recheck_diff` `:669`;
- `capture` `:729`;
- `for_commit` `:808`;
- `_TOP` and `_CHANGE` `:977-981`;
- `from_json` `:1012`;
- `check_state` `:1172`;
- `cli.py` `_begin` summary `:304-315`;
- `results._change_of` `:1790`;
- `tests/recording.py:126`;
- the tamper table near `test_runstate.py:630`.

All match. Leg 1 did not touch `runstate.py`.

## Files Affected
- `src/doodlebug/runstate.py`, `tests/test_runstate.py`, `tests/test_change.py`, `CLAUDE.md`,
  and the flight log.

---

## Post-Completion
Completion steps (status transitions, the flight-log update, checking the leg off in the parent
flight, and the commit) are Flight Control protocol, driven by the execution workflow. They are
not repeated here.
