# Leg: the-one-recording

**Status**: completed
**Flight**: [Record every run](../flight.md)

## Objective
Every run of the-one's `scripts/run-tests.sh` writes a doodlebug results record into the-one's
`.doodlebug/results/`:
- a plain pytest run (the unit tier, `make test`, `make test-unit`);
- a single browser lane (`--lane`);
- a `--parallel` run (`make test-browser`, `make gate`'s browser half).

It does this through `dbug begin` before pytest and `dbug record --state` after, and never
changes the runner's exit code, stdout or timing beyond a few seconds. The work is a PR on
the-one, made in a plain clone, which the-one's owner reviews and merges.

## Context
- **This is flight DD9.** doodlebug v0.2.0 is released and installed: `dbug --version` prints
  `doodlebug 0.2.0`. The hook needs:
  - `begin`, `record --state`, `--label` and `--complete`;
  - several JUnit files in one call.
- **The clone:** `workspaces/rec/the-one` in doodlebug's gitignored `workspaces/`, a plain
  `git clone` of the-one's GitHub remote at `main` `8150cea1`.
  - The owner's checkout `~/projects/the-one` is **never touched**. Another session is working
    there.
  - The PR branch is pushed from the clone.
- **the-one's rules bind this leg.** Read the-one's `CLAUDE.md` before running anything there.
  In particular:
  - its **Shell-write rule**: source, tests and scripts are edited only with the Edit and Write
    tools, never `sed -i`, redirects or heredocs;
  - only its own test entry points are used;
  - **no browser lanes run in this leg.** Host policy is at most 3 lanes host-wide, the unit
    tier never runs concurrently with lanes, and the owner's session may be running gates;
  - targeted unit test files run with pytest from the clone's own virtual environment, and only
    after checking that no browser lanes are running:
    `pgrep -af "run-tests.sh" | grep -E -- "--parallel|--lane"` must be empty;
  - **`THE_ONE_TEST_HISTORY=0` is set** for every runner invocation in the clone, so nothing
    writes to the-one's history store.
- **Runner shape** (`scripts/run-tests.sh`, 1,137 lines):
  - **The history recorder's model**, which this hook copies:
    - `history_on` (around line 492);
    - `history_py`, bounded by `timeout -k 5 60`, output to stderr, `|| true`;
    - the parallel parent's fingerprint before the first child (around lines 741–755) and its
      record after the summary (around lines 945–958), with `trap '' TERM INT USR1` and
      `summary_done=1` first;
    - the single-run block (around lines 1000–1025) and its record (around lines 1120–1132).
      A timed-out run is not recorded, and the temporary directory is removed there.
  - **Lane children** have `RUN_TESTS_PARENT_PID` set, and their JUnit is
    `$lane_dir/$l.xml` (around line 874).
  - **Plain pytest runs** (no `--lane`, no `--parallel`) never record history today. This hook
    covers them too, as the owner chose every run.
  - **The lane-definition region** is scanned by `scripts/test_map/shell_lanes.py`. New
    helpers go beside the history helpers, outside that region.
- **the-one's `doodlebug.toml`** names `tests/browser/test_*.py` as expensive and
  `tests/test_*.py`. It has no `[results]` table, so records go to `.doodlebug/results/`, which
  is not gitignored.
- **Existing runner tests** to extend:
  - `tests/_runner_helpers.py` (`FAKE_PYTHON`, `FAKE_HISTORY_PYTHON`, `_run_parallel`,
    `_history_env`, `_clean_env`);
  - `tests/test_run_tests_lanes.py`, `tests/test_run_tests_capped.py`,
    `tests/test_standard_gate.py`.

## Outputs (in the-one, on a branch such as `doodlebug-records`)
- **`scripts/run-tests.sh` helpers** (beside `history_on` and `history_py`):
  - **`dbug_on`** returns true only when all of these hold:
    - `DOODLEBUG_RECORD` is not `0`;
    - `THE_ONE_TEST_MAP_RAW` is empty;
    - `CI` is unset or false, unless `DOODLEBUG_RECORD=1`. CI workspaces are thrown away, so
      their records would be lost;
    - `command -v "${DBUG:-dbug}"` finds it;
    - its `--version` is 0.2.0 or later, compared with `sort -V`. The result is computed once
      per script run and kept in a variable.

    `DBUG` overrides the executable, for tests. It is independent of `history_on`: history can
    be off while doodlebug records.
  - **`dbug_run <args…>`**:
    - runs `( cd "$repo_root" && timeout -k 5 60 "$dbug" "$@" ) >&2 || true`;
    - never writes stdout, never fails, and passes `--repo "$repo_root"` where needed.
- **Single run** (plain pytest or a top-level lane, `RUN_TESTS_PARENT_PID` empty):
  - **Skipped** for `--collect-only`/`--co`, `--version`, `-h`/`--help`, `-p no:junitxml`, and
    `--lane … --list`, which already exits before this.
  - **Its own temporary directory**, from `mktemp -d`, outside the repository. That directory
    holds:
    - `state.json` from `dbug_run begin --out-state "$tmp/state.json"`, taken before pytest
      starts;
    - a JUnit path: the caller's `--junitxml` if given (made absolute, as history does), else
      `$tmp/run.xml` appended to the pytest args.

    It shares no file with the history hook. When both add a JUnit path, only one
    `--junitxml` may be passed: reuse the history hook's path when it added one, and be
    explicit about the order.
  - **After pytest,** unless timed out: `trap '' TERM INT USR1`, then
    `dbug_run record "$junit" --state "$tmp/state.json" --label "${DOODLEBUG_RUN_LABEL:-runner}"
    [--complete]`. The temporary directory is removed afterwards, and also by the EXIT trap if
    the script dies between `begin` and `record`.
  - A missing or empty state file means record without `--state`. A missing JUnit file means
    no record.
- **Parallel parent:**
  - `begin` runs before the first child, into the parent's own temporary directory.
  - After the summary, `record` runs once with **every lane's `$lane_dir/$l.xml` that exists**,
    with `--state` and the label.
  - A lane that left no JUnit file is not listed. The count of such lanes goes into one stderr
    line, and the run is never passed `--complete`.
  - An aborted run (the cleanup path) is not recorded, matching history.
- **`--complete`** is passed only when the runner knows each listed test file ran whole:
  - **a lane or parallel run** with no node-id selection entries (`sel_nodes` empty), not
    capped, and no `-k`, `-m` (other than the runner's own `-m browser`), `--deselect`, `--lf`,
    `--ff`, `--sw` or `-x` in the pytest args;
  - **and** no lane log (parallel) shows `deselected` in its pytest summary line. A single lane's
    output is not captured, so a single lane run passes `--complete` only under the first
    condition.
  - **Plain pytest runs never pass `--complete`.** The unit tier deselects by marker.
- **the-one's `CLAUDE.md`** gets one line in Testing:
  - the runner records each run into `.doodlebug/results/` with doodlebug v0.2.0 or later;
  - commit that directory with your work;
  - `DOODLEBUG_RECORD=0` turns recording off;
  - set `DOODLEBUG_RUN_LABEL` (for example `agent:developer`) to say who ran it;
  - `THE_ONE_TEST_HISTORY=0` does not turn it off.

  This edit goes through the Edit tool. `--help` in the runner gets a matching sentence.
- **Tests,** in the-one's existing runner test files, using a **fake `dbug`** (a script set
  through `DBUG` that logs its argv and, for `begin`, writes a state file):
  - a plain run calls `begin`, then `record` with the JUnit and `--state`;
  - a lane run, and a parallel run that records once with every lane's JUnit;
  - `RUN_TESTS_PARENT_PID` set gives no call;
  - `DOODLEBUG_RECORD=0`, `THE_ONE_TEST_MAP_RAW`, `CI=true`, a missing `dbug` and a `0.1.1`
    version each give no call;
  - `--collect-only` gives no call;
  - a timed-out run gives no `record`;
  - **`dbug` failing** (exit 1, or hanging past the limit, with the limit made short for the
    test through `DOODLEBUG_TIMEOUT`, default 60) leaves the runner's exit code and stdout
    unchanged;
  - `--complete` is present or absent per the rules above;
  - the caller's `--junitxml` is honoured;
  - history and doodlebug together pass one `--junitxml`;
  - the temporary directory is removed in every case.

## Acceptance Criteria
- [ ] Every case in the Tests list passes in the clone's virtual environment, run on the
  targeted files only, after the browser-lane check.
- [ ] the-one's `ruff check` and `ruff format --check` over `scripts/` and `tests/` are clean,
  and `shellcheck scripts/run-tests.sh` reports nothing new, if shellcheck is installed.
- [ ] **A real `dbug` on the-one's tree,** measured in the clone with `DOODLEBUG_RECORD`'s
  output going to a scratch `--out` directory, never into the clone's `.doodlebug/`:
  - `dbug begin` on a clean tree and a dirty tree, N = 3 each, with the load average;
  - `dbug record --state` with a synthetic JUnit of all 259 browser files passing, and one with
    3 failures, N = 3 each.

  The times, and the record and diff sizes against the DD2 budget (a full run's record at most
  64 KB), go in the flight log. **Divert** if begin plus record exceeds 10 s.
- [ ] The PR is open on the-one from a branch pushed from the clone. Its body says:
  - what records, and when not;
  - the opt-outs;
  - the commit-your-records line;
  - the measurements.

  The owner reviews and merges it. The leg lands when the PR is open and green, and completes
  when it is merged.
- [ ] Nothing was written to `~/projects/the-one`, the-one's history store or its default data
  directory. No port was used.

## Verification Steps
- The browser-lane check, then the clone's venv pytest on `tests/test_run_tests_lanes.py`,
  `tests/test_run_tests_capped.py` and `tests/test_standard_gate.py`, plus any new test file.
- `git -C ~/projects/the-one status` and `log -1` are unchanged from before the leg. Compare
  them only; never write there.
- The timing runs from the acceptance criteria.

## Edge Cases
- **`dbug` on PATH is a broken install:** `--version` fails, so `dbug_on` is false. No record,
  no error beyond one stderr line at most.
- **The state file is gone by record time** (the temporary directory was cleaned): record without
  `--state`, which captures at record time and adds a note.
- **A `--parallel --select` run with only whole files:** it records with `--complete`, and the
  ran set is the selected files.
- **A capped run:** no `--complete`.
- **xdist (`-n 4`) unit runs:** `--junitxml` works from the controller. The test confirms the
  path is passed once.
- **`set -u` and arrays:** the runner uses `set -euo pipefail`, if it does, so every new
  variable is defaulted.

## Design Review Amendments (cycle 1, binding)

These override the text above where they differ.

1. **Temporary directory and placement.**
   - A new variable, `dbug_tmp`, is set (with `|| dbug_tmp=""`, under `set -e`) **before**
     `begin` runs.
   - Its removal is added to **both** `cleanup()` (single run) and `parallel_cleanup` (before its
     `exit`). The existing `hist_tmp` leak, where TERM, INT or the netns `exit 2` leave it
     behind, is fixed in the same edit and named in the PR body.
   - **Single run:** `begin` runs after the traps are installed (around lines 1047–1049) and
     after the netns validation. Split that check out of the `if` that launches pytest, or
     accept a wasted `begin` that the EXIT trap removes. It also runs after every early exit
     (unknown lane, empty lane, `--list`, a bad `RUN_TESTS_SELECT_FILE`).
   - **Parallel parent:** `begin` runs after `trap parallel_cleanup EXIT` (around line 807) and
     before the first `launch_lane`. It runs after `--plan`, "no entries" and the capped-file
     exits.
   - `record` runs only on the normal path, after `summary_done=1; trap '' TERM INT USR1`.
     Then `rm -rf "$dbug_tmp"`, then `exit "$final"`. An aborted run is never recorded.
   - `begin` and `record` live in two functions, `dbug_begin` and `dbug_record_run`, used by
     both paths. The `--complete` logic lives once.
2. **Existing tests must never call a real `dbug`.** Add `DOODLEBUG_RECORD=0` to:
   - `_clean_env` in `tests/_runner_helpers.py`;
   - `_clean_env` in `tests/test_standard_gate.py`;
   - the `_history_env` base.

   New tests opt in with `DOODLEBUG_RECORD=1` and a fake `DBUG`. **Acceptance:** after the
   targeted test files run in the clone, `.doodlebug/` does not exist in the clone.
3. **`begin --junit`:**
   - A single run passes `--junit "$junit"`.
   - A parallel run passes `--junit "$lane_dir/$l.xml"` for every scheduled lane, including
     `selected-smoke` and `capped-N`.

   The tests assert it. **Real check:** a second `begin` after a recorded run, with
   `.doodlebug/results/` now holding a record, gives `dirty: false` on an otherwise clean
   clone.
4. **The `--complete` rules, made exact:**
   - **No `--complete`** when any pytest argument:
     - starts with `-k` or `-m` (other than the runner's own `-m browser`);
     - starts with `--deselect`, `--lf`, `--last-failed`, `--ff`, `--failed-first`, `--sw`,
       `--stepwise`, `--sw-skip`, `--maxfail` or `--exitfirst`;
     - is a short-flag cluster containing `x`;
     - contains `::`.
   - **No `--complete`** when any of these hold:
     - `THE_ONE_FLOOR_CASES` is set;
     - the run is capped;
     - the final `sel_nodes` (after filtering) is non-empty;
     - any listed lane has no non-empty JUnit file;
     - in parallel, a lane log's **last pytest summary line** contains `deselected`, or the
       log is missing.
   - **Engines.** `--complete` is passed only when the engines run include **both** `chromium`
     and `webkit`. A test id is file-level, so a Chromium-only pass must not confirm a WebKit
     failure as a flake. The engines are always stored with `--selection=--engines=<list>`, so
     Flight 2 can use them.
   - **The synthetic timing JUnit** uses the 258 lane files. `test_visual_snapshots.py` is the
     pixel file, not in a lane.
5. **Plain runs.**
   - The doodlebug block goes in the `else` branch before `set -- "${pytest_args[@]}"`.
   - One shared helper scans `pytest_args` for every `--junitxml` and `--junit-xml` form and
     makes the path absolute. History adds its path first, then doodlebug reuses it, so there
     is exactly one.
   - **Skipped,** with no begin and no record, for:
     - `--co`, `--collect-only`, `--version`, `-h`, `--help`;
     - `--markers`, `--fixtures`, `--fixtures-per-test`, `--setup-plan`, `--trace-config`;
     - `-p no:junitxml`.
6. **JUnit mapping, measured first.**
   - **The check:** after the browser-lane check, run a real pytest on 3 unit test files in
     the clone with `--junitxml` to a scratch path, with `THE_ONE_TEST_HISTORY=0` and
     `DOODLEBUG_RECORD=0`. Then run `dbug record` on that file with `--out` set to a scratch
     directory, and check that every case maps (`unmapped == 0`).
   - **If cases are unmapped:** the hook appends `-o junit_family=xunit1` when it adds its own
     JUnit path, with a test, and the PR says why.
7. **Timeout.** `DOODLEBUG_TIMEOUT` (default **30** s per call) is documented in `--help` and the
   CLAUDE.md line.
   - `--version` is bounded with `timeout 10`, and is lazy and memoized (`dbug_ok`). It runs
     only when about to record, never for `--list`, `--plan` or `--help`.
   - Strip the `doodlebug ` prefix. Unparseable output means off.
   - The objective's "a few seconds" holds when `dbug` is healthy. A hung `dbug` costs at most
     2 × the timeout, and the PR says so.
8. **The `CI` rule is dropped.** Concourse does not set `CI`, and `dbug` is not installed there.
9. **Tests and lines:**
   - New tests go in a new `tests/test_run_tests_doodlebug.py`. `test_run_tests_lanes.py` is
     about 1,050 lines; check the module-size allowance.
   - A matching "helpers outside the lane-definition region" test is added.
   - Fake `dbug` scripts are written with `Path.write_text` (the shell-write rule).
   - **More cases:**
     - TERM mid-pytest removes `dbug_tmp`. Count the directories under a scratch `TMPDIR`
       before and after;
     - the `exit 2` paths;
     - a relative `--junitxml`;
     - xdist `-n 4`, where the argument appears once;
     - an empty lane XML is not listed;
     - an old-version fake and a hanging fake (`DOODLEBUG_TIMEOUT=1`) leave the exit code and
       stdout unchanged.

## Files Affected (in the-one)
- `scripts/run-tests.sh`
- `tests/_runner_helpers.py`, `tests/test_standard_gate.py` (`_clean_env`), new
  `tests/test_run_tests_doodlebug.py`
- `CLAUDE.md` (one line)

## Citation Audit
Checked on 2026-12-17 against the-one `main` `8150cea1`:
- `history_on` at 492 and `history_py` at 498–504;
- the parallel fingerprint at 741–755 and the record at 945–958;
- the lane JUnit at 874;
- the single-run history at 1000–1025 and the record at 1120–1132;
- the Makefile `test`, `test-unit` and `test-browser` targets all go through `run-tests.sh`;
- `standard_gate.sh` uses `RUN_TESTS`.

All are present.

---

## Post-Completion
Completion steps — status transitions, flight-log update, checking off in the parent flight, and commit — are Flight Control protocol, driven by the execution workflow. Not repeated here.
