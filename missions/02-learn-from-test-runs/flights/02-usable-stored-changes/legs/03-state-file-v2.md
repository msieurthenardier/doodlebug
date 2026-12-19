# Leg: state-file-v2

**Status**: completed
**Flight**: [Usable stored changes](../flight.md)

## Objective
The state file becomes `doodlebug.runstate/2`:
- it carries the manifest, the new counts and `target_source`;
- `read_state` validates them strictly;
- `check_state` rechecks the manifest with the diff;
- `begin`'s summary shows them.

The leg ends with the replay of real output at the-one's `0e4dfa06`, the first fitness
checkpoint.

## Context
- **Split from `state-v2`** after its design review (see the flight log). It is that leg's AC10–AC13
  and AC17–AC19.
- **Flight design decisions implemented here:**
  - DD4's state-file part;
  - DD5's `target_source` in the state file. Today a target comes only from `--target`, so it
    is `"flag"` when `target` is set and null otherwise. The `default-target` leg adds
    `config` and `inferred`.
- **Depends on `withhold-and-fill`** (landed, uncommitted). After it, `RunState` carries
  `manifest`, `manifest_hash`, `truncated`, `withheld_by`, `withheld_kinds` and `fill`, but
  the state file (`runstate/1`) does not. Read `runstate.py` as that leg left it.
- **`withhold-and-fill`'s outcomes that matter here** (from the flight log):
  - `_build_diff` takes `filter_artifacts`, `head_tree`, `recency`, `max_scan`,
    `scan_budget`, `per_file`, `test_reserve` and `cap`. `capture` and `for_commit` pass
    through `max_scan`, `scan_budget`, `per_file`, `test_reserve` and `cap`. The replay's
    `per_file` comparison (AC10) uses those.
  - `test_state_file_round_trip` (`test_runstate.py:608`) compares against the captured state
    with the new fields reset, because `runstate/1` does not carry them. **Restore plain
    equality** in this leg.
  - `tests/test_runstate.py`'s median is 9.97 s at the end of that leg. It was measured at
    17.17 s at the start, which the Developer attributed to load. This leg's AC6 "before" is
    taken fresh.
  - **An anomaly worth reporting in the replay:** a long single-line file (for example
    minified code) is always cut, because a line cannot be divided.
- **Code** (cited against the working tree after `withhold-and-fill`):
  - `SCHEMA` (`runstate.py:45`);
  - `recheck_diff` (`:797`);
  - `to_json` (`:1089`);
  - `_TOP` and `_CHANGE` (`:1139-1143`);
  - `from_json` (`:1174`);
  - `check_state` (`:1334`);
  - `cli.py` `_begin` (`:282`), whose summary `change` object is at `:309-314`;
  - the tamper table, with its `runstate/2` row at `test_runstate.py:645`;
  - `test_begin_summary_and_refusal_inside_the_tree` (`:803`).
- **`results.py` stays unchanged.** Writing the manifest into `changes/` and the record's fields
  belong to the `records-and-status` leg.

## Inputs
- `runstate.py`, `change.py` and their tests, as the previous legs left them.
- The plain clone `workspaces/rec/the-one`: a `git clone` owned by doodlebug, at `8cec1e34`,
  with `origin/flight/01-the-engine` (whose history holds `0e4dfa06`) and `origin/main`.
  Nothing of the-one's runs in this leg.

## Outputs
- **`runstate.py`:** `runstate/2`, the reader, and the recheck.
- **`change.py`:** `unlisted_extra`, with one new test.
- **`cli.py`:** `begin`'s summary.
- **`tests/test_runstate.py`.**
- **`runstate.py`'s module docstring:** the state file is `runstate/2`.
- **The flight log:** this leg's entry, with the replay's figures.

## Acceptance Criteria

### The state file (`runstate/2`)
- [ ] **AC1, the schema.** `SCHEMA = "doodlebug.runstate/2"`.
  - **`RunState` gains `target_source: str | None`,** a defaulted field. It sits beside the
    fields the `withhold-and-fill` leg added (`manifest`, `manifest_hash`, `truncated`,
    `withheld_by`, `withheld_kinds` and `fill`).
  - **`to_json`** writes those six in `change`, and `target_source` at the top level.
  - **`_TOP` and `_CHANGE`** gain exactly those keys.
  - **Older files.** A `runstate/1` file is refused with "not a doodlebug.runstate/2 file".
    `record` then captures at record time with its existing note. The `runstate/1` pins are
    inverted (AC5).
- [ ] **AC2, the reader.** `from_json` validates the new fields:
  - **The manifest exists exactly when the diff does,** and `fill` equals `change.FILL` exactly
    then, null otherwise.
  - **The manifest text** encodes to at most `change.MAX_MANIFEST` bytes, and its sha256 equals
    `manifest_hash`.
  - **It parses** with `change.parse_manifest(data, diff_hash, path_ok)`, where `path_ok` is
    `not denied(p) and not has_secret(p)`.
  - **It matches the diff:** `change.check_against_diff` passes.
  - **The counts:**
    - `files` equals the number of `whole` plus `truncated` entries;
    - `truncated` equals the number of `truncated` entries;
    - the listed entries plus `unlisted` equal `files + cut`.
  - **The withheld dicts** have exactly their keys, as non-negative ints that each sum to
    `withheld`.
  - **`target_source`** is null when `target` is null, and otherwise one of `flag`, `config`
    or `inferred`.

  A manifest with a denied or secret-shaped path is **refused** here, not dropped as the
  recheck would drop it: a state file is untrusted input.

  A test per rule tampers one field of a good state file and expects `read_state` to refuse
  it with a reason. Add them to the existing tamper table (`test_runstate.py:630` area).
- [ ] **AC3, the recheck.** `check_state` → `recheck_diff` rechecks the kept text by name, by
  path secret and by content secret. It no longer rechecks section size. `recheck_diff`
  returns each dropped path with its reason (`name` or `secret`). `check_state` re-parses
  `state.manifest` with `change.parse_manifest` to find each dropped entry's kind.
  - **When it newly withholds a file,** it drops the file's section and its manifest entry, and
    updates `files`, `truncated`, `withheld`, `withheld_by` and `withheld_kinds`. The kind comes
    from the dropped entry.
  - **It re-serialises the manifest** with the new diff hash and
    `unlisted_extra=<the old unlisted>`. `change.manifest_bytes` gains `unlisted_extra: int =
    0`. It is counted in both the size estimate (the `unlisted` digit count) and the written
    value, so the result stays within `max_bytes`. The new test crosses a digit boundary
    (99 to 100) right at the byte cap.
  - **When nothing is left kept,** the diff and the manifest both become null.

  `test_a_file_withheld_only_at_record_time_is_dropped_from_a_tampered_state` is extended to
  check the manifest and the dicts.
- [ ] **AC4, `begin`'s summary** gains, in its `change` object:
  - `truncated`;
  - `withheld_by` and `withheld_kinds`;
  - `manifest_bytes`, which is 0 when there is no manifest.

  `test_begin_summary_and_refusal_inside_the_tree` (`test_runstate.py:803`) asserts the old key
  set exactly. It is updated to the new set.

### Tests and budget
- [ ] **AC5, tests changed by this leg,** renamed rather than deleted and re-added:
  - the `runstate/1` schema pins;
  - the tamper-table row that expects `runstate/2` to be refused;
  - `test_begin_summary_and_refusal_inside_the_tree`'s key set;
  - `test_a_file_withheld_only_at_record_time_is_dropped_from_a_tampered_state` (extended,
    see AC3);
  - `test_state_file_round_trip` returns to plain equality.

  A `runstate/1` file is refused, and `record` falls back to capturing at record time.
  `test_a_bad_state_file_falls_back_with_a_note` gains a `runstate/1` case.
- [ ] **AC6, DD8's budget.**
  - Measure the median of three runs of `DOODLEBUG_RECORD=0 uv run pytest tests/test_runstate.py
    -q`, before and after this leg.
  - The reader and recheck tests are pure, over states built in memory or tampered JSON. They
    add no new git-building test beyond one `begin` + `record` round trip, if needed.
  - Report both medians, and the growth against the `withhold-and-fill` leg's "before" figure.
- [ ] **AC7.** `uv run pytest -m "not slow"` passes. `ruff check` and `ruff format --check` are
  clean.

### The replay at `0e4dfa06` (first fitness checkpoint)
- [ ] **AC8, the setup.** In a fresh plain clone made only for this, under
  `workspaces/f2-replay/` (gitignored, like all of `/workspaces/`):
  ```
  git clone -q workspaces/rec/the-one workspaces/f2-replay/the-one
  cd workspaces/f2-replay/the-one
  git fetch -q origin refs/remotes/origin/flight/01-the-engine:refs/heads/engine
  git checkout -q --detach 0e4dfa06
  ```
  Then, with the development build, `.venv/bin/dbug` from doodlebug's root, run `dbug begin
  --repo <clone> --target main --out-state <scratch>/state.json` and time it.
  - `origin/main` in the new clone is `rec`'s `main` (`8cec1e34`), so the base is
    `merge-base(0e4dfa06, origin/main)`. Record it; `e060aa96` is expected.
  - The state file goes to the session scratchpad, never into either clone.
  - Nothing of the-one's runs: `begin` only reads git.
  - The clone stays under the gitignored `workspaces/` for the later legs. It is never
    committed.
  - **The replay's limits:**
    - a clean tree at a detached HEAD, so every file is `committed`;
    - 153 files, all `A` or `M`.

    The uncommitted tier, `D` and `T` paths, and the scan-budget cut are exercised only by
    synthetic tests. Say so in the flight log. The red-first run in the-one, in the
    `the-one-target-and-check` leg, covers the uncommitted tier on real data.
- [ ] **AC9, the expected content.** A short Python snippet reads the state file and prints
  the kept paths with their kinds and the manifest's entries. The leg pastes the summary into
  the flight log. Expected:
  - at least one `source` file kept whole or truncated;
  - `the_one/db/repositories.py`, `the_one/db/schema.py`, `the_one/interfaces/web/api.py`
    and `the_one/interfaces/web/app.py` (verified with `git diff --stat e060aa96 0e4dfa06`)
    present in the manifest as whole, truncated or cut, never withheld;
  - at least one test file kept, when the change has tests;
  - no `other` file kept while a `source` file is cut for lack of budget;
  - `begin` under 10 s;
  - the manifest at most 128 KB.

  Report:
  - the counts by kind and `kept`;
  - `withheld_by`;
  - the scanned bytes;
  - the reserve's use;
  - the number of files cut because their first hunk cannot be divided;
  - the diff bytes and the manifest bytes;
  - the time;
  - the **peak RSS** of `begin` (`/usr/bin/time -v`) and the time spent in `change.fill`.

  If the peak RSS passes about 1 GB, report it as an anomaly and propose a lower
  `SCAN_BUDGET`; do not raise `begin`'s time.
- [ ] **AC10, `PER_FILE`.** The replay is repeated through the library (`runstate.capture` with
  `per_file` set to 6, 8, 12 and 16 KB), and the number of source files with content is
  reported for each.
  - **The rule:** keep 8 KB unless another value gives a clear gain: at least 10% more source
    files with content (N is about 80, so small differences are noise). Then set
    `change.PER_FILE` to that value and say so in the flight log.
  - **`SCAN_BUDGET`:** if the replay's scanned bytes come within 25% of it, report that as an
    anomaly instead of raising it.

## Verification Steps
- AC1–AC7: the tests, then the full fast suite and `ruff`. The flight-log entry maps each AC to
  its tests.
- AC8–AC10: the commands in AC8. The flight log gets:
  - the base and the time;
  - the counts table;
  - the four core files' `kept` values;
  - the peak RSS and the fill time;
  - the `PER_FILE` comparison and the decision.
- **Divert.** If a divert criterion of the flight triggers, stop and signal
  `[BLOCKED:divert …]` with the figures. The criteria: `begin` over 10 s, no source kept, a
  manifest over 128 KB, or `git apply --check` failing on the stored diff.
- **`git apply --check`** of the replay's stored diff:
  1. in the replay clone, run `git checkout -q --detach <base>`;
  2. write the state file's diff text to a scratch file and run `git apply --check` on it;
  3. run `git checkout -q --detach 0e4dfa06`.

  Report the result.

## Implementation Guidance
1. **Measure AC6's "before" median first.**
2. **`to_json` and `from_json`** (AC1, AC2).
   - Manifest path checks live in `change.parse_manifest`. Do not duplicate them.
   - `MAX_STATE_BYTES` (8 MB) is unchanged.
3. **`change.manifest_bytes(unlisted_extra=…)`**, with its digit-boundary test.
4. **The recheck** (AC3).
5. **`begin`'s summary** (AC4).
6. **The tests** (AC5, AC6): extend the tamper table instead of adding new functions.
7. **The module docstring.**
8. **The replay** (AC8–AC10), last.

## Edge Cases
- **A state file with a manifest but `unlisted > 0`:** the count relation in AC2 uses
  `unlisted`. A recheck keeps the old `unlisted` through `unlisted_extra`.
- **A recheck that drops every kept file:** the diff and the manifest both become null. `cut`
  keeps counting the cut entries, which are no longer listed anywhere.
- **No target:** `target_source` is null, and a state with a target but no `target_source` is
  refused.
- **A `runstate/2` file read by the installed 0.2.0:** it is refused as an unknown schema, and
  0.2.0 captures at record time. This matches DD4's upgrade table.

## Files Affected
- `src/doodlebug/runstate.py`, `src/doodlebug/change.py`, `src/doodlebug/cli.py`,
  `tests/test_runstate.py`, `tests/test_change.py`, and the flight log.

---

## Post-Completion
Completion steps (status transitions, the flight-log update, checking the leg off in the parent
flight, and the commit) are Flight Control protocol, driven by the execution workflow. They are
not repeated here.
