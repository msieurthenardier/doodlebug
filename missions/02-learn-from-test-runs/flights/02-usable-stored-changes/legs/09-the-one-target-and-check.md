# Leg: the-one-target-and-check

**Status**: completed
**Flight**: [Usable stored changes](../flight.md)

## Objective
1. **Open the-one's PR** from doodlebug's own plain clone. It:
   - names `main` as the target in the-one's `doodlebug.toml` (DD7);
   - removes the 12 records that lost their anchor when the-one's branches were deleted, and the
     three stored diffs only they reference.

   The-one's owner merges it.
2. **Run a red-first run** in that clone, through the-one's own runner and under its safety
   rules. Show that 0.3.0 stores a usable change: source content kept, the rest named in the
   manifest, `against: base`. This is the flight's second fitness checkpoint.

## Context
- **The flight design decision implemented here:** DD7, and the checkpoint "Fitness on a real
  red-first run". Read them in `../flight.md`.
- **The order DD7 requires is met:** 0.3.0 is released (`v0.3.0` on doodlebug `57201bf`) and
  installed as the uv tool. `/home/cprch/.local/bin/dbug --version` prints `doodlebug 0.3.0`,
  and its receipt says `rev=v0.3.0`.
- **The deletion is the owner's decision.** The-one's owner deleted every branch except `main`
  (flight log, release entries). The records whose `commit` is not on `main` can no longer be
  rebuilt by anyone, and they are removed in this PR. The Flight Director listed them, read-only,
  at the-one's `6bc4ddb8`:
  - **11 records** at `0e4dfa06`: `branch-flight-01-the-engine-e647b6d5-20261218t14*` and
    `…t15*` under `.doodlebug/results/`, 11 files;
  - **1 green record** at `994fbe9c`:
    `branch-sortie-31-leaner-gates-picked-by-doodlebug-964ff9b9-20261219t000049z-c89fa02c.json`;
  - **3 diffs** referenced only by those records: `changes/377a1018….diff`,
    `changes/8dbefa00….diff` and `changes/f3849ce5….diff`. Take the full names from the tree.

  The other 41 records and 6 diffs stay, because their commits are on `main`.
- **The clone** is `/home/cprch/projects/doodlebug/workspaces/rec/the-one`, doodlebug's own
  plain clone. Its origin is GitHub, `msieurthenardier/the-one`.
  - `origin/main` is at `6bc4ddb8`; the local `main` is behind it. Base the work on
    `origin/main`.
  - It has a `.venv`, and `pyproject.toml` has not changed between `8cec1e34` and `6bc4ddb8`.
  - It has one untracked file left over from doodlebug's earlier replays,
    `.doodlebug/results/branch-main-20261218t042131z-fe6622b3.json`. It must never reach the PR:
    move it to the scratchpad first.
- **The-one's own rules apply.** Read its `CLAUDE.md` (at `origin/main`) before running
  anything. Copied in doodlebug's `CLAUDE.md`, and binding here:
  - never port 8484 or 8485, and never the-one's default data directory;
  - tests run only through `scripts/run-tests.sh`, with `PYTHON=.venv/bin/python`,
    `THE_ONE_TEST_NETNS=1` and `THE_ONE_TEST_HISTORY=0`, at most 3 lanes, and the unit tier never
    concurrent with browser lanes;
  - pytest gets `-x` and `--timeout`;
  - never print or log its credential or any token;
  - the-one's files are edited with the Edit or Write tools only, never `sed -i`, redirects or
    heredocs (its shell-write rule).
- **How the-one's runner records.** With no lane flags, `scripts/run-tests.sh` runs pytest with
  the given arguments. Every top-level run calls `dbug begin` before pytest and `dbug record
  --state` after, writing into `.doodlebug/results/`. It never changes the exit code. `dbug_ok`
  accepts any `dbug` from 0.2.0 on (`run-tests.sh:535-545`).
- **The PR touches one line of the-one's docs.** The-one's `CLAUDE.md:147` says "(doodlebug
  v0.2.0+)". With `[results] target` in the config, 0.2.0 refuses the config, so that line becomes
  "(doodlebug v0.3.0+: 0.2.0 refuses the config's `[results] target`)". That is the only addition
  to DD7's scope. The hooks and the picker are unchanged ("No hook change", DD7).
- **No `make gate`.** A `doodlebug.toml` change counts as one that shapes every gate
  (`scripts/test_map/rules.py:105`). A gate is the-one's own closing step for its own work, and
  costs about an hour of host load. The PR description says what was run (AC4), and that because
  the change is to `doodlebug.toml`, `make gate` would run the full suite. Whether to run it before
  merging is the owner's call.

## Inputs
- The clone, at `origin/main` (`6bc4ddb8`).
- The installed `dbug` 0.3.0.
- The-one's `CLAUDE.md`, `scripts/run-tests.sh` and `doodlebug.toml`.

## Outputs
- **A PR on `msieurthenardier/the-one`** from the branch `doodlebug/target-main`, with:
  - `[results] target = "main"`;
  - the removed records and diffs;
  - the `CLAUDE.md:147` line.
- **A local, never-pushed scratch branch** `scratch/red-first` in the clone, holding the red-first
  run's committed source change. Its uncommitted test, record, diff and manifest are left in place
  for the HAT.
- **Flight log entries.**

## Acceptance Criteria

### The PR
- [ ] **AC1, the branch.** In the clone:
  1. `git fetch origin`;
  2. move the stray untracked record to `/tmp/claude-1000/s/473987944388/scratchpad/`;
  3. `git switch -c doodlebug/target-main origin/main`. The base is whatever `origin/main` is
     after the fetch (`6bc4ddb8` if it has not moved). Record it. If it moved, re-check that the
     12 records and 3 diffs are still as listed before removing them.
- [ ] **AC2, the config.** `doodlebug.toml` gains a `[results]` table with `target = "main"`,
  edited with Edit or Write. A comment in the file's style says why: stored changes are diffed
  against the merge base with `main`, and it needs doodlebug 0.3.0 or later.
- [ ] **AC3, the removal.** `git rm` the 12 records and the 3 diffs listed in Context, and
  nothing else. Check before committing that no remaining record names a removed diff's hash.
- [ ] **AC4, checks, run before pushing:**
  - **The query path with the new config:** the installed `dbug` 0.3.0 runs DD12's query check
    in the clone (the environment, argv and fixed query from the flight's DD12). It passes: exit
    0, `doodlebug.query/1`, a non-empty ranking, under 60 s.
  - **A smoke check of the runner's doodlebug hook and the picker**, with `.venv`, through
    the-one's entry point: `PYTHON=.venv/bin/python THE_ONE_TEST_NETNS=1 THE_ONE_TEST_HISTORY=0
    DOODLEBUG_RECORD=0 TEST_TIMEOUT=1800 scripts/run-tests.sh tests/test_run_tests_doodlebug.py
    tests/test_test_history_picker.py tests/test_standard_gate.py -x --timeout 300`. They pass.
    - **What it does not cover.** These tests build their own configs and a fake `DBUG`, so they
      do **not** read the-one's real `doodlebug.toml`. The real config is covered by the query
      check above, by `dbug status` below, and by the red-first run (AC10). The leg and the PR
      text say so. These tests only guard the hook and picker code against a regression.
    - **`DOODLEBUG_RECORD=0`** keeps this check from writing a record into the PR.
    - **A timeout under load.** If a nested-runner case times out (squawk 0519's known risk),
      re-run that one file once and log both runs. Never drop `THE_ONE_TEST_NETNS`.
  - **`dbug status`** with the installed 0.3.0 on the clone's results directory reports
    `skipped_files: 0`, 41 records, and nothing `missing`.
- [ ] **AC5, the commit.** One commit, with the subject `doodlebug: target main for stored
  changes (0.3.0)`.
  - **The body:**
    - what changed;
    - why the 12 records were removed: their commits are no longer reachable on any branch;
    - that 0.3.0 must be installed first (DD7's order);
    - that `make gate` was not run, and what was.
  - **The attribution trailer:** the-one's commits carry `Co-Authored-By:` (with that casing),
    so end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`, this session's
    attribution line. Subjects follow `area: text`.
- [ ] **AC6, the PR.**
  1. `git push -u origin doodlebug/target-main`.
  2. `gh pr create -R msieurthenardier/the-one --base main`. The body:
     - covers the same points as the commit;
     - states DD7's order, and that 0.3.0 is installed on this machine;
     - lists the checks with their results;
     - ends with `🤖 Generated with [Claude Code](https://claude.com/claude-code)`.
  3. Do **not** merge. The owner merges.
  4. Report the PR URL.

### The red-first run (the second fitness checkpoint)
- [ ] **AC7, the scratch branch.**
  1. `git switch -c scratch/red-first doodlebug/target-main`, so the config names `main`.
  2. Make a small, real-looking **source** change to one module under `the_one/`, for example a
     helper's docstring or a constant's comment. It must not alter behaviour, and the module must
     stay under the-one's 800-line rule. Commit it locally.
  3. **Never push this branch.**
- [ ] **AC8, the failing test.** Write a new, **uncommitted** unit test file,
  `tests/test_zz_red_first_scratch.py`, that fails: for example, it asserts the opposite of a
  fact about the module just changed. It needs no server, browser, network or credential.
- [ ] **AC9, the run.** Exactly:
  `PYTHON=.venv/bin/python THE_ONE_TEST_NETNS=1 THE_ONE_TEST_HISTORY=0
  DOODLEBUG_RUN_LABEL=agent:developer TEST_TIMEOUT=600 scripts/run-tests.sh
  tests/test_zz_red_first_scratch.py -x --timeout 120`
  - It is run once.
  - It exits non-zero, because the test fails.
  - No browser lane runs.
  - Its `dbug` messages (stderr) are kept for the log.
- [ ] **AC10, the evidence,** read from the record the run wrote under the clone's
  `.doodlebug/results/`:
  - `target: main`, `target_source: config`, and `base` equal to `git merge-base HEAD
    origin/main`, the base recorded in AC1. `base_of` takes the remote's merge base, because the
    clone's local `main` is behind;
  - one failing test entry, whose id is `tests/test_zz_red_first_scratch.py`;
  - `change.against: base`, `change.hash` set, `change.manifest` set, and `stored` absent;
  - **the stored diff** (`changes/<hash>.diff`) holds the committed source change and the new
    test file, and `git apply --check` succeeds against the base. Run it against a temporary
    index that leaves the clone's own index untouched:
    `GIT_INDEX_FILE=<scratchpad>/idx git read-tree <base>`, then `GIT_INDEX_FILE=<scratchpad>/idx
    git apply --check --cached <diff>`. Never use `git worktree add`;
  - **the manifest** (`changes/<hash>.json`) lists exactly four paths, each with its kind and
    recency:
    - the source file: `source`, `committed`;
    - the test: `test`, `uncommitted`;
    - `doodlebug.toml` and `CLAUDE.md`: non-source kinds, `committed`.

    **Nothing under `.doodlebug/results/`** appears in the diff or the manifest, because
    `_build_diff` excludes the results directory (`runstate.py`, its pathspec). So the PR's 15
    deletions are neither counted nor able to crowd out the source. Assert this, together with
    `withheld == 0`;
  - **the key:** `scratch/red-first` is a new key, so DD9's first slot applies. There is no
    `stored` field and no `trace`;
  - **`dbug status`** (installed 0.3.0) shows the new record and its manifest, with nothing
    corrupt.
- [ ] **AC11, leave it for the HAT.** The scratch branch, the uncommitted test and the new
  record, diff and manifest stay in the clone. The clone is left on `scratch/red-first`. Nothing
  from the scratch branch is pushed.

### Log
- [ ] **AC12, the flight log** gets:
  - a `the-one-target-and-check` line under Leg Progress;
  - a session-notes entry with:
    - the PR URL and the base;
    - the AC4 results;
    - the AC9 command and its exit code;
    - the AC10 evidence: the record's fields, the diff's file list and byte size, the manifest's
      entries and byte size, and the `git apply --check` result;
  - any deviation, in its own section.

## Verification Steps
- AC4, and AC9 and AC10, are the checks themselves. Their outputs go in the flight log.
- The Flight Director confirms the PR's diff with `gh pr diff` before telling the owner.

## Implementation Guidance
1. Read the-one's `CLAUDE.md` (`git show origin/main:CLAUDE.md`), at least its "Testing",
   safety and shell-write sections.
2. AC1 to AC6: the PR. Push only after AC4 passes.
3. AC7 to AC11: the red-first run.
4. AC12: the log.

## Edge Cases
- **`.venv` is missing a dependency** for the selected tests. Report `[BLOCKED:venv]`. Do not
  install with network access without the Flight Director's word.
- **`unshare -rn` is unavailable** (`THE_ONE_TEST_NETNS=1` exits 2). Report
  `[BLOCKED:netns]`. Do not drop the variable.
- **The red-first record has `hash: null`.** Read its notes (withheld, cut, or a key-budget note).
  The key is `scratch/red-first`, which is new, so the first slot applies. Report what happened;
  do not retry with a different change unless the cause is the scratch change itself.
- **No pre-commit hook is installed** in the clone (`.git/hooks` has only samples). Run
  `.venv/bin/ruff check` and `.venv/bin/ruff format --check` on the one edited module before the
  scratch commit. Do **not** run `pre-commit install` or `pre-commit run`: they could fetch over
  the network.
- **pytest `addopts`** is the default `-m` expression and `--import-mode=importlib`, with no
  xdist. The `-x` flag marks the record's run incomplete, which is harmless.

## Citation Audit
Checked 2026-12-19, read-only, against the clone at `origin/main` `6bc4ddb8`:
- the-one's `CLAUDE.md:133-151`;
- `scripts/run-tests.sh:100-145` (usage) and `:518-560` (the doodlebug hook);
- `scripts/test_map/rules.py:105-107`;
- `doodlebug.toml`, which has no `[results]` table;
- the 12 records and 3 diffs listed above.

## Files Affected
- **In the-one** (via the PR): `doodlebug.toml`, `CLAUDE.md`, and the removed files under
  `.doodlebug/results/`.
- **In the clone only:** `scratch/red-first` and its uncommitted run output.
- **In doodlebug:** the flight log.

---

## Post-Completion
Completion steps (status transitions, the flight-log update, checking the leg off in the parent
flight, and the commit) are Flight Control protocol, driven by the execution workflow. They are
not repeated here.
