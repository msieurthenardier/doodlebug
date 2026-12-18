# Flight: Record every run

**Status**: completed
**Mission**: [Learn from test runs](../../mission.md)

## Contributing to Criteria
- [ ] **Every test run is recorded**: what ran, outcomes per attempt, every run including
  red-first runs, flakes verified without tagging, enough kept to rebuild the change after a
  squash merge, no added step, within a file budget.
  *Partly met: all but "enough kept to rebuild the change". The-one's stored diffs hold no
  source or test file; see the debrief's Recommendation 1.*
- [x] **Recording works on two real projects**: the-one and doodlebug record their runs, and the
  records are committed with the branch and reach main.
- [x] **The docs describe it** (the recording part).

---

## Pre-Flight

### Objective

Every run of a project's tests, local or CI, green or red, leaves a results record that says what
ran, what passed and what failed. It also keeps the working-tree state that was tested and the
change being tested, so the run can become a training example after the branch has been
squash-merged and deleted. doodlebug's own test runs record into a committed directory. the-one's
runner records through a PR in the-one. Records then reach main in both projects. Training and
evaluation are Flights 2 and 3. This flight only makes sure the data exists and is complete,
starting as early as possible.

### Open Questions
- [x] Format: extend version 1 or write version 2? → DD1
- [x] One file per run, or per branch? → DD2 (the owner had no preference)
- [x] How are passes stored without bloating files? → DD1
- [x] Is uncommitted work recorded? → DD3 (owner: yes, the tree as tested)
- [x] How does the change survive a squash merge? → DD4 (owner: store the diff, capped)
- [x] Must runners re-run failures? → no (owner: "we can't control the runs"); DD6
- [x] Which the-one runs record? → DD9 (owner: every run through the runner)
- [x] Are doodlebug's own records committed in the public repository? → DD8 (owner: yes)
- [x] What is the training query for a failure? → not settled here. This flight stores the
  change the run tested (DD4) and the tested state (DD3), so Flight 2 can choose between the
  branch diff and the diff at the failing state without needing new data.
- [x] Linking records to the merged change on main by PR number → not needed. Each record
  carries its own change (DD4). The PR-number link in `docs/interface.md` stays deferred.
- [x] The tree changing between the start of a run and its recording → DD3: the state captured
  before the run is kept, and a flag records the change.
- [x] A record whose diff file is missing → still counted as a run and as failures; `dbug status`
  reports how many diffs are missing; Flight 2 decides how training treats them.
- [x] A CI run with no working tree → its fingerprint is the commit's tree id and it is not dirty,
  so it groups with a clean local run of the same commit (DD3).
- [x] Small selected runs with no failures → recorded too (the owner chose every run).
- [x] Older tools meeting version-2 files → out of scope. Version 0.2.0 writes only version 2, and
  the-one's hook checks the `dbug` version before recording (DD9).

### Design Decisions

**DD1: Record format version 2.** `dbug record` writes `doodlebug.record/2`. The reader accepts
version 1 (converted on read) and version 2. Version 2 adds the following:
- **What ran, per attempt.** The test ids that ran, stored as "every configured test of a tier"
  when the set is exactly that, and otherwise as a sorted list of ids.
  - A test that ran and has no failed, errored or skipped outcome passed. So passes are implied,
    not listed per case.
  - Skipped ids are listed.
- **A run with no failures writes a record.**
- **The tested state**, from DD3: a fingerprint and a flag for whether it held uncommitted work.
- **A reference to the stored change**, from DD4, with its size and whether it was cut.
- **The failure entries are unchanged** (identity, id, outcomes per attempt, tag, reason,
  `broken_by`). The strict reader (`_take`) and validation are extended for the new fields, not
  loosened. New fields get new names: `tree` keeps meaning the commit's tree.
- **A tier shorthand carries its own check.** It stores the tier's id count and a hash of its
  sorted ids at the tested state, so a reader can see when the config has drifted. When the ran
  set is not exactly a tier, the list is used.
- **Empty input still writes nothing.** No test cases, or no file read, writes no record.
  `MAX_ENTRIES` (500) still caps failure entries only.
- **Tags round-trip.** `dbug tag` keeps every version-2 field. A version-1 file that is tagged
  stays version 1: records are never silently upgraded.
- **Pinned tests change on purpose.** Tests and text that pin the old behavior are inverted in
  the leg that changes it:
  - `record_run`'s "nothing to record" guard and its notes;
  - `tests/test_results.py`, `tests/test_junit.py`;
  - the scaffold README and its pin in `tests/test_query.py`;
  - the `record/1` pins in `tests/test_docs.py` and `docs/interface.md`;
  - `versions.RECORD_SCHEMA`, which becomes a set of accepted major versions.
- Rationale: no version-1 records exist anywhere (the CI recipe never ran), so a new version
  costs nothing. A version-1 file can still be read.
- Trade-off: two readers to keep. A per-case pass list (rejected for size) would have kept which
  case of a multi-case file passed. Ranking is per file, so the file-level id is what training
  needs.

**DD2: One file per run, every run.**
- **Local runs need no key or run id.** By default the key is `branch:<current branch>` (or the
  commit when HEAD is detached), and the run id is generated: UTC timestamp plus random hex.
- **CI usage is unchanged.** An explicit `--key` and `--run-id` still merge re-runs as attempts.
- Files are named per run, so two runs, two worktrees or two branches never write the same file.
- **Budget**, measured in Leg 1 and Leg 3, with a divert if exceeded by more than twice:
  - a record without its diff: at most 8 KB for a selected run, at most 64 KB for a full run of
    the-one;
  - stored diffs: at most 64 KB each (DD4).
- Rationale: there are no merge conflicts and no lost updates between concurrent runs, and the
  attempt model stays for CI.
- Trade-off: more files than one per branch. The owner chose capturing every run over fewer
  files.

**DD3: The tested state is the working tree as it was.**
- A local run records the fingerprint of the tested state: a git tree id of the working tree,
  including uncommitted changes and untracked, not-ignored files, with the results directory
  excluded.
- It is computed **without writing to the project's index, refs or object store**: a temporary
  index file and a temporary object directory outside the repository, with the real object store
  as an alternate (`read-tree HEAD`, `add -A` with the results directory excluded,
  `write-tree`).
  - The design review verified this in a scratch repository. It also found the trap: **every**
    command in the sequence needs all three variables. Setting only the index file on `add`
    wrote blobs into the real store.
  - `git.run` strips every `GIT_*` variable, so Leg 2 adds an explicit `env` parameter for this
    helper only.
  - The alternates path is absolute and comes from `git rev-parse --git-path objects`, so linked
    worktrees work. Any alternates the repository already has are chained.
  - Temporary directories are removed on error and on signals.
  - The step is time-bounded. A stray large untracked directory makes `add -A` slow.
  - A test runs the whole sequence and asserts that `.git` is byte-for-byte unchanged.
- **The state is captured before the tests run.** A run can take half an hour, and the tree may
  change meanwhile.
  - A separate subcommand, `dbug begin --out-state FILE`, captures before the run. The record
    contract stays unchanged.
  - It writes **only** the state file (`doodlebug.runstate/1`), at a path the caller chooses
    outside the repository and the results directory, one per run. The file holds:
    - the fingerprint, `commit`, `base` and `dirty`;
    - the **discovered test set**: each tier's ids, count and hash, and the path-to-id map;
    - the **diff text**, with DD4's rules (deny list, scan, cap, order) already applied, using
      the test classification at that tree.
  - Nothing is written to `changes/` at begin, so an aborted run leaves nothing behind.
  - `dbug record … --state FILE` maps cases with the begin-time test set and writes
    `changes/<hash>.diff`.
  - The state file is untrusted input: it is size-capped, schema-checked and hash-checked.
  - A missing state file, one for another repository or HEAD, or one older than 24 hours means
    the state is captured at record time, with a note saying so.
  - At record time the fingerprint is taken again. If it differs, the record keeps both
    fingerprints and sets `changed_during_run`. The begin-time state and mapping stand.
  - Without `--state`, the state is captured at record time and a note says so.
  - The cost of begin (discovery plus `add -A`) counts toward the 10-second divert.
  - doodlebug's own test hook calls the same library capture at session start.
- **A CI run with `--commit`** has no working tree. Its fingerprint is that commit's tree id and
  it is not dirty.
- **The fingerprint is only an equality key.** It reflects what `git add` sees, after clean
  filters and line-ending conversion. It is not comparable with discovery's blob ids, and can
  differ between machines with different line-ending settings. The docs say so.
- The record keeps `commit` (HEAD), `base` (the merge base with the target branch), the state
  fingerprint and a `dirty` flag. Identical states give identical fingerprints, which DD6 relies
  on.
- Rationale: the owner chose to capture the tree as tested. The red-first run of new tests
  usually happens before anything is committed.
- Trade-off: non-ignored build output in the working tree changes the fingerprint. That only
  makes two states look different, never two different states look the same.

**DD4: The change is stored next to the records.**
- The change a run tested is the diff of the tested state against `base`, including untracked
  files. Text only: binary files are listed but not diffed. The results directory is excluded.
- It is stored as `<results dir>/changes/<sha256 of content>.diff`, so the same change across
  runs and lanes is stored once.
- It is capped at 64 KB. Code files come before test files, so the cap cuts tests first. A cut
  diff is marked as cut in the record.
- The record refers to the change by its hash.
- **Amended at the flight review (owner decision, 2026-12-17): a diff is stored only for a run
  with a failure.** A run with no failed or errored result gets no `change` block and nothing
  written to `changes/`; its state and fingerprint are still recorded. An existing record with no
  change takes the change of a later failing attempt.
- No target branch or no merge base: the change is diffed against HEAD and the record says so in
  a note.
- **Nothing private goes into a committed diff.** Uncommitted work is exactly what gets captured,
  and doodlebug's records are public. These rules apply to **every** changed file: tracked,
  modified, renamed and untracked.
  - Files matching a fixed deny list are withheld. The list: `.env*`, `*.pem`, `*.key`, `id_*`,
    `*credential*`, `*secret*`, `*.p12`, `*.keystore`.
  - Files over 64 KB are withheld.
  - Files whose added lines match a secret pattern are withheld. The patterns include:
    - private-key headers;
    - `AKIA…` keys;
    - `ghp_`/`github_pat_` tokens;
    - `sk-` keys;
    - `xox[bp]-` tokens;
    - an assignment to `password`, `secret`, `token` or `api_key` with a literal value.
  - A withheld file is counted. Its **name is not recorded**, since a path can reveal too much.
  - `[results] diff = false` turns stored diffs off. Diffs are on by default, in doodlebug's
    repository too, with the scan required (the owner chose to store diffs).
- **Code files come before test files,** intentionally: the training query is the code change.
  - A path is a test when it is in the discovered test set at the tested state.
  - The cut falls at a file boundary and is marked.
  - A red-first run's new test files may be cut first. Their final text reaches main with the
    merge anyway.
- **A diff file is checked on read** against the hash in its name, so a corrupted file is
  detected.
- **A missing diff file is "absent", not an error.**
- Diffs that no record refers to are reported by `dbug status`, which reads at most a capped
  number of files in `changes/`. Nothing deletes them.
- Rationale: under squash merges a branch's commits, and any uncommitted state, are gone after
  the merge. Only a stored diff keeps the training query.
- Trade-off: this is the bulk of what recording adds to a project's history (the owner accepted
  it). The 64 KB cap loses the tail of very large changes.

**DD5: Tests are mapped at the tested state.** Test cases are mapped to test ids by discovery at
the working tree as tested, not at the HEAD commit's tree, so a new, uncommitted test file maps.
- This reuses `discover.discover(repo, config, rev=None)`, which imports only `git` and
  `config` and which `mapping.py` already uses. `lazy_mapper` gains a working-tree mode.
- CI runs with `--commit` keep mapping at that commit.
- **Module seam:** `mapping.py` imports `results`, so `results.py` cannot import `discover` or
  `mapping`.
  - The fingerprint, the change and the test-file classification live in a new module, for
    example `runstate.py`, which imports only `git`, `config` and `discover`.
  - `results.py` takes their output as arguments, as it takes `mapper` today.
  - `results.py` keeps its rules: no cache, no model, no engine or pipeline import.
- Rationale: red-first tests are new files, and HEAD's tree has no such file.

**DD6: Flakes verify themselves across records.**
- A test is a verified flake when records hold a pass and a failure for it on the same state
  fingerprint: in one record across attempts, as today, or across records.
- This is derived when records are read, by a library function, and is never written back into
  record files. Records stay immutable after their run except for tags.
- Runners are not asked to re-run anything.
- Rationale: doodlebug cannot control how projects run tests (the owner), and immutable files
  merge cleanly.

**DD7: `dbug status` shows the records.** A `results` section lists:
- runs recorded;
- failures by tag;
- **usable failures**, split into tests new since the base (red-first) and existing tests:
  usable means not tagged `flaky`, `broken_base` or `infra`, and not a verified flake;
- verified flakes;
- the results directory's file count and size.

It reads record files only: no cache, no model. This is the read path the HAT observes and that
Flight 3's minimum of 20 will count.
- **Where the summary is built.** One library function returns the whole status, the engine's
  status plus the `results` section. It lives in a small neutral module, not in `engine` and
  not in `cli`. Both `cli.py` and `mcp_server.py` call it, and `mcp_server` gains no second
  import of `cli`.
  - The status schema stays `doodlebug.status/1`, with `results` as an added key. The pin in
    `test_docs` is updated.
  - With no results directory, the section reports `exists: false` and zeros.
  - The MCP tool reads the same config and repository root as `dbug status`.
- **Red-first.** Whether a failing test is new since the base is decided **at record time** and
  stored in the failure entry: its file is absent from the base tree. `status` only reads it,
  with no discovery at base.
- **MCP parity.** The MCP `index_status` result must equal `dbug status` (Sortie 01). A test
  asserts that the two are equal with the records section present.
- **Freshness contract.** The source of truth is the record files. The summary is recomputed on
  every call and nothing is cached, so it is never stale. Reading is bounded: a cap on the files
  read, with the number skipped reported. The derived flakes from DD6 follow the same contract.
  The equality key is the fingerprint.

**DD8: doodlebug records its own runs into a committed directory.**
- doodlebug gains a root `doodlebug.toml` naming its tests, with `[results] dir` set to a
  committed directory, not under the ignored `.doodlebug/`.
- A plain `uv run pytest` records the session through a `tests/conftest.py` hook.
  - It captures the state at session start and calls the same library function `dbug record`
    uses at session end.
  - The leg picks how results are collected: built from pytest's reports, or JUnit read in
    `pytest_sessionfinish(trylast=True)` with any caller-given `--junitxml` reused.
- Recording never fails, slows noticeably or prints into the test run, and errors go to stderr
  as one line.
- It is off inside doodlebug's own test fixtures and subprocesses, and `DOODLEBUG_RECORD=0`
  turns it off.
- The records are committed with the branch, in the public repository (the owner accepted this).
  Every run counts, including a partial `-k` run. That is the main source of record churn, and
  the leg reports the count.
- `CLAUDE.md` states the exceptions explicitly:
  - "`.doodlebug/` stays gitignored" now sits beside a committed results directory;
  - "Data stays local" now has an exception for committed records;
  - who commits the records.
- Rationale: the same path a consumer uses, exercised on every development run.

**DD9: the-one records every run through its runner.** This is a PR in the-one, made in a plain
clone, reviewed and merged by its owner:
- `scripts/run-tests.sh` calls `dbug record` beside its own history recorder: after a single
  lane, in the `--parallel` parent (all lane JUnit files as one run), and for plain pytest runs
  (adding `--junitxml` when the caller gave none).
- It records only when `dbug` is on PATH at version 0.2.0 or later, `DOODLEBUG_RECORD` is not
  `0`, and the runner is not in its test-map mode (`THE_ONE_TEST_MAP_RAW`).
- **Lane children do not record.** A lane child has `RUN_TESTS_PARENT_PID` set, and its parent
  records the whole parallel run once, with every lane's JUnit file. A lane that left no JUnit
  file is reported as infra, not as ran.
- **The hook has its own temporary directory and JUnit path.** It does not reuse the history
  recorder's files, which do not exist when history is off.
- **When it does not record:**
  - **Plain pytest runs** add `--junitxml` only when the caller gave none. The hook skips runs
    with `-p no:junitxml`, `--collect-only`, `--version`, `-h` or `--lane --list`.
  - **Timed-out runs** are not recorded, matching history.
- **How it runs:**
  - It captures the state before pytest starts (`dbug begin`), skipped for the same runs that
    are not recorded. It records after the run.
  - The temporary files from begin are removed even when begin is killed.
  - Signals are ignored while it records, it is bounded by `timeout`, and it never changes the
    exit code or stdout.
- the-one's `CLAUDE.md` tells agents to commit `.doodlebug/results/` with their work.
- Nothing in doodlebug names the-one's lanes or paths (the core stays consumer-free).

**DD10: The HAT watches records reach main.** In both projects, a branch's runs, including a
red-first run, are recorded and committed, the branch merges, and `dbug status` on main shows the
records. the-one's part happens in its owner's real work after the PR merges. No doodlebug run
writes into the owner's checkout.

### Prerequisites
- [x] Sortie 01's debrief PR (#1) is merged and `main` is current (`f847eaa`).
- [x] Mission 02 is active (`cdb1009`).
- [x] the-one's main carries `doodlebug.toml` (`8150cea1`, PR #441). It does not ignore
  `.doodlebug/`.
- [x] the-one's runner writes JUnit per lane and has two history-record call sites (read at
  planning, `scripts/run-tests.sh` "History (M40 F1 DD5)").
- [x] doodlebug 0.1.1 is installed as a tool on this machine.
- [x] DD3's premise: verified in the design review on a scratch repository (temporary index plus
  temporary object directory, `.git` byte-identical).
- [ ] **Release v0.2.0 before Leg 5.** After the flight review, the PR merges, the version bumps
  to 0.2.0 and is tagged, and `uv tool install` reinstalls it. the-one calls the installed `dbug`,
  and 0.1.1 cannot read or write version 2, nor does it have `dbug begin`.

### Pre-Flight Checklist
- [x] All open questions resolved
- [x] Design decisions documented
- [x] Prerequisites verified (DD3 premise in the design review; the release is a planned step)
- [x] Validation approach defined
- [x] Legs defined

---

## In-Flight

### Technical Approach
- **The record library** (`results.py`, `junit.py`, `mapping.py`):
  - version 2 and the run defaults (DD1, DD2);
  - the tested-state fingerprint and the stored change through `git.py` (DD3, DD4);
  - mapping at the tested state (DD5);
  - the cross-record flake derivation (DD6).
- **`dbug status`** gains the records summary (DD7).
- **doodlebug's own runs** record through `tests/conftest.py` into a committed directory (DD8).
- **the-one's runner** gains a `dbug record` call (DD9).

All of it is offline. `results.py` keeps its rules: no cache, no model, no engine import.

### Checkpoints
- [x] Version-2 records written and read, with version 1 still readable, and tags round-trip.
- [x] The fingerprint is computed with the project's `.git` unchanged (asserted by a test).
- [x] A red-first run (new uncommitted test fails) is recorded and mapped, with its diff stored.
- [x] Sizes measured against the DD2 budget.
- [x] doodlebug's own `uv run pytest` writes a record into the committed directory.
- [x] The flight is reviewed and merged, and v0.2.0 is tagged and installed.
- [x] the-one PR merged by its owner.
- [x] Records on main in both projects, shown by `dbug status`.

### Adaptation Criteria

**Divert if**:
- The fingerprint cannot be computed without writing into the project's `.git`.
- Records or diffs exceed the DD2 budget by more than twice on a real the-one run.
- Recording a the-one parallel run takes more than 10 seconds.
- the-one's owner declines committing records. Records would then need a home outside the repo,
  which changes the mission.

**Acceptable variations**:
- Field names and the exact JSON shape of version 2.
- The name of doodlebug's committed results directory.
- The fingerprint method (a temporary object directory, or computed in Python).
- How the conftest hook gets JUnit from pytest.

### Legs

> **Note:** These are tentative suggestions, not commitments. Legs are planned and created one at a time as the flight progresses. This list will evolve based on discoveries during implementation.

Each leg updates the docs for what it changes (`docs/interface.md`, README, `docs/ci-recipe.md`,
the scaffold README, `CLAUDE.md`).

- [x] `record-format-v2` (high risk): version 2, the reader for both versions, green runs
  written, local-run defaults, the tier shorthand with its check, tag round-trip, and the pinned
  tests inverted.
- [x] `run-state-and-change` (high risk). Depends on Leg 1.
  - The `git.run` env parameter.
  - The `runstate` module: the fingerprint with `.git` byte-equality; discovery at the tested
    state; the change with the deny list, the content scan, the cap and the order.
  - `dbug begin`, the state file and `record --state`.
  - Mapping with the begin-time test set, which delivers DD5.
  - `changed_during_run`, the red-first flag stored per failure, writing and verifying
    `changes/`.
- [x] `flakes-and-status` (medium risk). Depends on Legs 1 and 2.
  - Cross-record flakes.
  - The shared status function with the `results` section, used by `dbug status` and MCP
    `index_status` with parity.
  - The counts of missing and unreferenced diffs.
  - The read caps.
- [x] `record-doodlebug-runs` (low risk). Depends on Legs 2 and 3.
  - doodlebug's `doodlebug.toml` and the committed results directory.
  - The conftest hook: capture at session start, record at the end.
  - The `CLAUDE.md` exceptions.
  - It reports how many records and diffs one leg of development produced.
- *Release:* flight review, PR merged, v0.2.0 tagged and installed. This is a Flight Director
  step with the owner, not a leg.
- [x] `the-one-recording`: the runner PR in a plain clone of the-one (its safety rules apply),
  tried with history off, then reviewed and merged by the owner. It measures the DD2 budget and
  the begin and record times on a real parallel run.
- [x] `hat-records-reach-main`: guided session. Records from real branches, a red-first run
  included, reach main in both projects, and `dbug status` shows them.

---

## Post-Flight

### Completion Checklist
- [x] All legs completed
- [x] Code merged
- [x] Tests passing
- [x] Documentation updated

### Verification
- The fast suite and `ruff` pass.
- New tests cover:
  - version 1 and version 2 reading;
  - green runs being written;
  - the `.git` byte-equality around the fingerprint;
  - a red-first run on an uncommitted new test;
  - diff dedup and the cap;
  - cross-record flake verification;
  - the status summary.
- On doodlebug's main after the merge, `dbug status` shows records from this flight's own
  development runs.
- On the-one's main after a merged PR made with recording on, `dbug status` shows records,
  including a red-first run, with its sizes within the DD2 budget.
