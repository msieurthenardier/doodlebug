# Flight Log: Record every run

**Flight**: [Record every run](flight.md)

## Summary
Landed 2026-12-18. Six legs completed. doodlebug's code shipped in PRs #2 and #3 and the v0.2.0
release; the-one's runner change in its PR #442. Records from real work have reached `main` in
both projects. The owner accepted the records and flagged the 64 KB diff cap as a concern for the
debrief.

---

## Flight Director Notes

### 2026-12-17: planning
- **The owner's answers:**
  - capture the tree as tested, uncommitted work included;
  - store the tested change as a capped diff;
  - every run through the-one's runner records;
  - doodlebug's own records are committed in the public repository.
- **Earlier owner decisions:**
  - capture every run (red-first TDD runs are the most valuable);
  - one file or many does not matter;
  - doodlebug cannot control runs, so no runner is asked to re-run failures.
- **Read at planning, read-only:** the-one's `scripts/run-tests.sh` (main `8150cea1`). It writes
  JUnit per lane, its history recorder runs after a single lane and in the `--parallel` parent,
  and its plain pytest runs are not recorded today. the-one squash-merges (`… (#N)`) and does not
  ignore `.doodlebug/`.
- doodlebug has no root `doodlebug.toml`, which Leg 2 adds.
- No record files exist anywhere (the CI recipe never ran), so the version 2 format has nothing
  to migrate.

### 2026-12-17: design review, cycle 1 (Architect)
- **Verdict:** approve with changes.
- **DD3 verified** on a scratch repository: a temporary index plus a temporary object directory
  with the real store as an alternate kept `.git` byte-identical. Setting only the index file on
  `git add` wrote blobs into the real store, so every command needs all three variables.
  `git.run` strips `GIT_*` and needs an `env` parameter.
- **High findings, all folded in:**
  - the v0.2.0 release was missing before the-one's leg;
  - the state must be captured before the run, not at recording time (a run can take about 30
    minutes);
  - code and tests pin "a green first run writes nothing", and must be inverted on purpose.
- **Medium findings, all folded in:**
  - tags round-trip, with no silent upgrade from version 1;
  - the tier shorthand carries a count and a hash;
  - the status summary is built in the library, not through the engine, with MCP parity and a
    freshness contract;
  - the conftest hook mechanics;
  - the deny list for private files in public diffs, and the `CLAUDE.md` exceptions;
  - the-one runner gates: lane children, test-map mode, its own JUnit path, timeouts and skip
    flags;
  - the `runstate` module seam, which avoids a circular import through `mapping.py`.
- **Leg 1 split into three** (format, state and change, then mapping, flakes, status and docs).
- The release is a Flight Director step before the-one's leg.

### 2026-12-17: design review, cycle 2 (Architect)
- **Verdict:** approve with changes. The cycle-1 fixes were confirmed against the code.
- **High findings, folded in:**
  - begin-time capture must include the discovered test set, or mapping and tier hashes race
    the tree;
  - public diffs could leak secrets in ordinary edited files. A content scan was added, the deny
    list now covers every changed file, and withheld files are counted without their names.
- **Medium findings, folded in:**
  - `dbug begin` became its own subcommand;
  - the state file has a schema, is untrusted, falls back on a missing or stale file, and
    writes nothing to `changes/` at begin;
  - one shared status function serves the CLI and MCP, keeping the schema at `status/1` with
    `results` added;
  - the red-first flag is stored at record time instead of discovering the base tree at status
    time.
- **Low findings, folded in:** each leg's ownership and dependencies, begin gated on the
  runner's skip flags, cleanup when begin is killed, and both fingerprints kept when the tree
  changes during a run.
- **Docs:** each leg updates the docs for what it changes. No separate docs leg.
- **This was the second and final design-review cycle.** No high issue remains open.

---

## Leg Progress

### 2026-12-17: execution start
- Crew file `.flightops/agent-crews/leg-execution.md` loaded: Developer and Reviewer on Sonnet.
- Branch `flight/01-record-every-run` was created from `mission/02-planning` (`2f43b8a`), so the
  mission and flight plans ride in this flight's PR. Flight marked `in-flight`.
- **Leg 1 (`record-format-v2`): tiered HIGH.** It changes a shared on-disk format and the
  `record` CLI contract, and it inverts pinned behavior. It goes to design review.
- **Leg 1 design review, cycle 1 (Developer):** approve with changes. Folded in as binding
  amendments:
  - `ran` is aggregated per test id across identities, using `old.id` for stored identities;
  - the missed pins: `test_results.py:302`, the green-run text in `interface.md:280` and
    `ci-recipe.md:166/306`, the parser help, the docstring and the `cli` comment;
  - the green-first-run test is rewritten and split, not renamed;
  - edge cases for the universe, with `universe()` allowed to run discovery;
  - the default key follows the resolved `--commit`;
  - version-aware key validation;
  - field order after `extra`, with `ran` as an optional known key;
  - caps of 5000 ids per attempt and 50000 per record;
  - `schema_of`, a lowercase run id, and a docs example generated from code.

  **No second cycle.** The changes clarify the implementation and close pins inside the same
  design. No decision was reversed. Leg 1 marked `ready`.

### Leg 1: record-format-v2
- **Status:** landed (not committed).
- **Changed:**
  - `versions.py`: `RECORD_SCHEMA` is `doodlebug.record/2`, and `RECORD_MAJORS = (1, 2)`.
  - `results.py`:
    - `Record.version` and `Attempt.ran` (appended after `extra`), and the new `Ran` type;
    - `schema_of`, `ran_hash`, the `commit` key kind (`parse_key`, `_key_problem`, `file_name`);
    - validation of `ran`, with `MAX_RAN = 5000` and `MAX_RAN_TOTAL = 50000`;
    - `add_attempt` builds `ran` per test id over every identity (stored identities use
      `old.id`), with the tier shorthand, and a version-1 file stays version 1 with a note;
    - `record_run` records green runs (only empty input writes nothing) and gives the local
      defaults (branch key, or commit key when HEAD is detached or `--commit` is not HEAD; a
      lowercase run id from the one injected clock and a `token` callable).
  - `git.current_branch`; `mapping.lazy_mapper` returns a third callable, `universe`, and runs
    discovery itself when needed; the `cli` `record` options are optional, the summaries use
    `schema_of`.
  - Docs: `docs/interface.md` (synopsis, defaults, record format with a generated example,
    compatibility), `docs/ci-recipe.md`, `README.md`, `CLAUDE.md`, the scaffold README.
  - Pins updated by rename or rewrite: the green first run test was split into
    `test_green_first_run_writes_a_record` and `test_empty_input_writes_nothing`.
- **Verification:**
  - Fast suite: 387 passed, 2 deselected, 40.8 s wall (baseline 347 in about 30 s; this host
    ran slower than the baseline; the run timed 49 s once, with a cold cache).
  - Slow tests: 2 passed.
  - `ruff check` and `ruff format --check`: clean.
- **Deviations:**
  - `MAX_RAN` is 5000 (amendment 8 overrides the leg's 20000).
  - `skipped` is capped like `ids` (at most `MAX_RAN` per attempt and inside `MAX_RAN_TOTAL`);
    it is cut silently, because `truncated` counts only `ids`.
  - `ran.hash` is validated as 64 hex only, not recomputed from `ids`.
  - A `ran` that names a tier must have `truncated == 0`.

### Flight Director: Leg 1 check, and Leg 2 design
- **Leg 1 re-run by the Flight Director:** 387 passed, 2 deselected, in 54.9 s. Load average was
  7.2 to 8.3, from other work on the host. The slowest tests are unchanged code
  (`test_cli_index_status_query_offline_with_empty_stderr` took 8.6 s, against 5.0 s at the
  Sortie 01 debrief), so the wall time reflects load, not Leg 1. Per-file timings are rechecked
  at the flight review.
- **Leg 2 (`run-state-and-change`): tiered HIGH.** It is a security-sensitive surface (secrets in
  public diffs, writes near `.git`), a new on-disk format (the state file), and new record
  fields. It goes to design review.
- **Leg 2 design review, cycle 1 (Developer):** approve with changes. It ran experiments in
  scratch repositories. Findings folded in as binding amendments:
  - **H1:** `new` was None whenever there was no base. It now falls back to the HEAD tree.
  - **H2:** the scan covered only added lines. It now covers every line, sizes files by the
    larger of old and new, and withholds oversize sections.
  - **H3:** an untrusted state file's diff is re-scanned and re-checked at record time.
  - **H4:** re-runs on existing records keep the first state and change, and no orphan diffs
    are left.
  - **M5:** the capture method changed. It now copies the index, then `hash-object -w
    --no-filters` into a temporary object directory, then `update-index --index-info`, so no
    clean filter or textconv from the repository's config runs.
  - **M2:** a clean-tree fast path.
  - **M3:** tighter and wider secret patterns.
  - **M4:** the diff is parsed raw first and fails closed.
  - **M6:** state-file read and write hardening.
  - **M1:** run artifacts are excluded.
- **The owner decided (2026-12-17):**
  - untracked files are included except run artifacts;
  - a scan hit withholds the whole file.
- **Cycle 2 is needed.** The capture method changed substantively.
- **Leg 2 design review, cycle 2 (Developer): needs rework.** All of it was specifiable without
  a redesign, and it was verified on git 2.43 in scratch repositories.
  - **High:**
    - the clean-tree fast path lost staged-only changes;
    - `hash-object` followed symlinks, which leaked an outside file's content, and a dangling
      symlink crashed capture;
    - `core.splitIndex` wrote a `sharedindex.*` into the real `.git` past 20% of paths changed.
  - **Medium:**
    - run artifacts falsely set `changed_during_run`;
    - argument-length limits (E2BIG near 40k paths);
    - type changes broke fail-closed section counting;
    - quoted-name paths were silently wrong in non-`-z` batches;
    - an unmerged deleted path appeared in both sets;
    - parsing headers at record time.
  - Folded in as binding cycle-2 amendments F1–F11, each with a test.
- **Escalated to the owner:** the protocol allows two design-review cycles, and the second asked
  for rework.
- **The owner chose "implement now" (2026-12-17).** The tests attached to each finding, plus the
  flight-end code review, are the check. Leg 2 marked `ready`. `[HANDOFF:review-needed]`

### Leg 2: run-state-and-change
- **Status:** landed (not committed).
- **Changed:**
  - `git.py`:
    - `run(env=, timeout=)`: `env` accepts only `GIT_INDEX_FILE`, `GIT_OBJECT_DIRECTORY` and
      `GIT_ALTERNATE_OBJECT_DIRECTORIES` (a `ValueError` otherwise). git now runs under `Popen` in
      its own session, and a deadline kills the whole process group. An `OSError` (E2BIG, say)
      becomes a `GitError`. Any other exception also kills the group.
    - `git_path`, and `core.splitIndex=false` in `_BASE`.
    - `timeout=` on `ls_files_stage`, `ls_files_others` and `diff_files`.
  - New `runstate.py` (imports `git`, `config`, `discover`, `errors` only):
    - `RunState`, `capture`, `for_commit`, `refingerprint`, `check_state`, `read_state`,
      `write_state`, `store_change`, `read_change`, `SECRET_PATTERNS`, `denied`, `has_secret`.
    - Capture follows amendments A, B, C and F1–F11: a copy of the real index; raw hashing into a
      temporary object store; `update-index -z --index-info`; `write-tree --missing-ok`; a raw
      `diff-tree` list, then a patch per chunk of at most 500 paths; fail-closed section counts;
      withholding by name, size and content (every line); code before tests; the 64 KB cap.
  - `results.py`:
    - `State`, `Change` and `Entry.new`, with validation, JSON and v1 rejection.
    - `record_run(state=, artifacts=)`: the first attempt keeps its state and change; a later one
      adds a note; a v1 file takes none. `store_change` runs only when the record is written.
    - `capture_state`, `rel_in_repo`, `resolve_rev`, `head_or_none`.
  - `mapping.py`: `mapper_for` and `universe_for`. `config.py`: `[results] diff`.
  - `cli.py`: `begin` (`--out-state`, `--target`, `--out`, `--junit`) with a SIGTERM/SIGINT
    handler; `record --state`; `--commit` now defaults to None (HEAD, or the state's commit); the
    `record` summary adds `state`, `change` and `seconds`.
  - Docs: `docs/interface.md` (`begin`, `--state`, the state and change section, the privacy
    rules, `new`, the example regenerated from code), `docs/ci-recipe.md` (the CI path, the diffs
    in both commit paths), `README.md`, the scaffold README and `CLAUDE.md`.
  - Existing pins updated: `notes` in two `record` tests now hold the "captured after the run"
    note, the key lists in `test_key_order_and_roundtrip_is_byte_identical` gained `state`,
    `change` and `new`, and the v1 tag test strips them.
- **Verification:**
  - Fast suite: 532 passed, 2 deselected, 51 to 57 s wall (Leg 1: 387). `uptime` load average
    4.9 before, 4.6 after (it was 20 to 29 at the first look, from other work on the host).
  - Slow tests: 2 passed. `ruff check` and `ruff format --check`: clean.
  - New `tests/test_runstate.py` (145 tests). It holds:
    - the `.git` content and file-list equality over the whole `begin` and `record --state`
      sequence, in five cases (plain, split index past 20%, index extensions, linked worktree,
      shared clone with alternates);
    - the marker test (fsmonitor, `diff.external`, textconv, clean, smudge, process filters, a
      hooks path): nothing runs;
    - every deny pattern and every scan pattern, hits and near-misses;
    - symlink, dangling link, FIFO, conflicted merge, file-to-symlink swap, a 9 MB untracked file
      (nothing of that size lands in the temporary store), run artifacts;
    - the state file (tamper, over-size, FIFO, duplicate keys, deep nesting, age, future, another
      repository, a denied file with a space in its name inside a forged state);
    - `for_commit`, red-first with and without `--target`, `new` for a rename and for a sibling,
      the dedup, `diff = false`, the fallbacks, a change during the run, the begin-time mapping,
      first-state-wins, v1 existing records, and a real process run.
  - **Found by the marker test, fixed:** `git diff-files` (discovery's existing call too) runs a
    clean filter on a stat-dirty file, and git runs one when it writes an index with a racily
    clean entry. Both are fixed with `--attr-source=<empty tree>`: in `git.diff_files`, which also
    changes the query path, and on every temporary-index command.
  - **Capture cost, this repository, N = 3** (the `seconds` each command reports; wall time with
    `uv run` start-up in brackets; load average 9.7 at the time):

    | case | seconds |
    |---|---|
    | `begin`, clean tree (a fresh clone of this repository) | 0.063, 0.063, 0.060 (wall 0.16 to 0.17) |
    | `begin`, dirty tree (19 files modified, 3 untracked; 7 files and 54 KB of diff, 17 cut) | 0.117, 0.108, 0.132 (wall 0.21 to 0.27; a later run 0.115, 0.120, 0.140) |
    | `record --state` on the dirty tree (reports `seconds`) | 0.122, 0.123, 0.126 |
    | the index step: copy of the real index (190 entries) | 4.7, 4.9, 4.4 ms |
    | the index step: `read-tree HEAD` instead | 5.1, 4.4, 4.5 ms |

    There is no `doodlebug.toml` here, so discovery was skipped; a configured project adds its
    discovery time. Nothing was written into this repository (`git status` unchanged, no
    `.doodlebug/`); the state and records went under the scratchpad.
  - **Secret-scan false positives.** This repository has **5 commits**, not 200, so all of them
    were measured: 191 file sections, 0 by name, 2 over 64 KB, **1 secret hit**: a test literal
    for the rejection of URL user information, `https://u:p@x/y` in `tests/test_results.py`
    (commit 31d0543), which the URL-credentials pattern correctly withholds. The uncommitted
    working tree was measured too: the files that talk about the patterns (the docs list, the
    scanner's own regex source, the test's near-miss list, and this flight's leg files) tripped
    `AccountKey=`. The first three were reworded so they no longer match themselves
    (`Account(?:Key)=`, a concatenated test literal, "Azure `AccountKey` connection strings");
    the leg and flight artifacts still would be withheld from doodlebug's own diffs. Over the
    working tree: 1 withheld of 19 tracked sections (the docs, fixed), and 1 oversize file.
- **Deviations from the leg:**
  - Symlinks are hashed through a temporary file holding the link text, in the same
    `hash-object --stdin-paths` batch, not one `--stdin` process per link. The result is the
    same blob, and no target content is read.
  - The raw list and the patch come from `diff-tree <ref> <tree>`, not `diff --cached`: the tree
    from `write-tree` is all the diff needs, and `diff-tree` never touches an index. It carries
    `--no-ext-diff --no-textconv` anyway.
  - `core.splitIndex=false` is in `_BASE` for every call. I **could not reproduce** the
    `sharedindex.*` write that the cycle-2 review saw, with the final copy-then-`--index-info`
    design (scratch repositories, six of ten paths staged or changed). The split-index case is in
    the test, but flipping the option to `true` does not make it fail: it is defence, not a pin.
  - A record-time capture that times out is an error (exit 2), not a fallback; only the
    record-time re-fingerprint falls back (a note, `changed_during_run` false). `begin` failing
    on a timeout is exit 2, as every `DoodlebugError`.
  - Added beyond the leg: `begin --out` and `--junit` (what `record` leaves out of the
    fingerprint must be left out at `begin` too), `RunState.target` and `.notes` (so the
    explicit `--target` rule and the base notes work), `Config.results_diff`, `seconds` in the
    `record` summary, `--commit` defaulting to None. `Change.hash` is None for an empty diff
    (the block still carries `against` and the `withheld` count).
  - A scan value needs 16 or more characters (cycle 1 overrides the body's 8). `lazy_mapper` is
    kept for library callers and tests but the CLI no longer uses it.
  - `git ls-files -o` never lists a FIFO, so the "odd file" note is reached only by a tracked
    file replaced by one; the test does that.
  - `new` costs one `cat-file` process per new failing entry (at most 500 a record).
- **Out of scope, noted:** the planning artifacts (flight, leg files) quote the secret patterns,
  so doodlebug's own diffs withhold them; nothing to fix, but worth knowing at Leg 4.

### Flight Director: Leg 2 check, and Leg 3 tiering
- **Leg 2 re-run:** 532 passed, 2 deselected, in 61.4 s. Load average was 2.9 to 4.8.
- `--attr-source` (git 2.40 and later) is within `MIN_GIT = (2, 43)`.
- **`tests/test_runstate.py` alone takes 22.7 s** (145 tests). The fast suite went from about
  30 s before this flight to about 61 s, most of it this file. **This goes to the flight review
  as a finding:** CI time is a cost, so redundant or slow tests should be consolidated (shared
  fixtures, fewer repositories built).
- No stray files were left in the repository (no `test-records/`, no `.doodlebug/`).
- **Leg 3 (`flakes-and-status`): tiered HIGH.** It changes the shared status output consumed by
  the MCP tool (an existing consumer, under a parity contract) and adds a new derived state, so
  it goes to design review.
- **Leg 4 (`record-doodlebug-runs`): tiered LOW.** It is test infrastructure and config,
  additive, so no design review.
- **Leg 3 design review, cycle 1 (Developer): approve with changes.** Findings:
  - **High:** a later attempt after a fix (same key and run id) would have been called a flake,
    hiding a real failure. The state was only per record.
  - **High:** `changed_during_run` records are unreliable as an equality key.
  - **Medium:** status error branches contradicted today's behaviour; config was resolved
    twice; reading was unbounded; the pass rule under a tier needed precision; v1 and v2 were
    mixed; counting semantics were unspecified.
- **Decisions, folded in as binding amendments 1–7:**
  - a per-attempt `fingerprint` and `changed`, an additive field in the unreleased record/2;
  - evidence by (id, attempt fingerprint), with no version mixing;
  - status fails as today on a missing config, and never newly fails because of records;
  - limits of 5,000 files and 256 MB, newest first, with partial-count notes;
  - `verified_flakes` counts distinct ids, plus `usable.distinct_tests`.
- **No second design cycle.**
  - The amendments narrow and specify rather than redesign.
  - The usage window was at about 89% of its peak.
  - Each fix has an acceptance test, and the flight review covers the code.
- **Leg 3 marked `ready`.** `[HANDOFF:review-needed]`

### Leg 3: flakes-and-status
- **Status:** landed (not committed).
- **What changed:**
  - `results.py`:
    - `Attempt.fingerprint` and `Attempt.changed`, written for every version 2 attempt (optional on
      read, rejected in a version 1 file). `record_run` sets them on each added attempt, and the
      record-time re-fingerprint now runs for every added attempt, not only the first.
    - `load_records`, `derive_flakes` (with `FlakeEvidence`), `summarize` and `empty_summary`.
      Records are reduced to small facts as they are read, newest name first, 5000 files and
      256 MB. Only regular files are read (`lstat`, `O_NONBLOCK`, `fstat`; symlinks never followed,
      in `changes/` either). Each distinct diff hash is checked once.
  - New `src/doodlebug/report.py`: `status` is `engine.status` plus `results`. The config is loaded
    once and passed on. A bad results directory or an unreadable one is a note with `exists: false`.
    `cli.py` and `mcp_server.py` call it (the MCP description mentions the records).
  - Docs: `docs/interface.md` (a "`dbug status` reports the records" section, the attempt fields in
    the example and the compatibility paragraph), `README.md`, `CLAUDE.md`.
  - Tests: new `tests/test_summary.py` (27 tests, hand-built records, no git repository except the
    fixture one for `record_run` and the status CLI). Pins updated in `test_results.py`,
    `test_tag.py`, `test_runstate.py` (version 1 stripping) and `test_semantic.py` (the status
    guard test now patches `report.status`; the import check uses it).
- **Verification:**
  - Fast suite: all passed (this repository now collects 559 non-slow tests). Wall **130 s** at a
    load average of 28 before and 26 after, from other work on the host (Leg 2: 51 to 61 s at load
    3 to 5). The time is not comparable.
  - `ruff check` and `ruff format --check`: clean.
  - **Timing, `summarize` over 1,000 synthetic records** (300 ids each, one failing entry), N = 3
    per run, three runs: 0.84, 0.68, 0.63 s; 0.72, 0.83, 0.75 s; 0.74, 0.72, 0.69 s; 0.65, 0.62,
    0.74 s, at load 17 to 27. Under the 2 s limit.
- **Deviations and notes:**
  - `usable.distinct_tests` and `versions.other` come from the amendments. `other` counts files
    rejected as written by a newer doodlebug; they are also in `skipped_files`.
  - `load_records` returns a list and is a convenience; `summarize` streams.
  - A version 1 record, or an attempt with no stored fingerprint, gets a per-file stand-in state,
    so its within-outcome flakes still make its own failures unusable.
  - The tier-pass "skipped list cut" test is an estimate: a skipped list that fills its cap
    (`MAX_RAN`, or what is left of the record's budget) is treated as cut.
  - A symlinked `.diff` is counted as corrupt when a record names it, and is not counted in
    `changes.files`.

### Leg 4: record-doodlebug-runs
- **Status:** landed (not committed).
- **What changed:**
  - New root `doodlebug.toml` (one `[[tests]]` entry over `tests/test_*.py`, none expensive, with a
    comment; `[results] dir = "test-records"`) and `test-records/README.md` (committed, not ignored).
  - New `tests/recording.py` (a `Recorder`: capture at start through `runstate.capture`,
    executions from pytest reports, `results.record_run(..., state=, mapper=, universe=,
    source="library")` at the end) and glue in `tests/conftest.py` (`pytest_configure` registers
    it only when the session's root is this repository; sessionfinish is `trylast`).
  - It does not record when `DOODLEBUG_RECORD=0`, in a collect-only session, or when nothing ran.
    Every error is one stderr line (`doodlebug: recording skipped: ...`); the exit status is never
    changed. On success one line to stderr: `doodlebug: recorded <path> (N executions)`.
  - Docs: `CLAUDE.md` (the `test-records/` line, the automatic-recording line, the "Data stays
    local" exception), `README.md` (one line in Development).
  - New `tests/test_recording.py` (6 tests, in a temporary project with the hook's functions
    called directly: no real `test-records/` write, no real pytest subprocess).
- **Acceptance:**
  - `pytest -m "not slow"` (full fast run): one record, `ran.tier = "all"` (17 test files),
    `state.captured = "begin"`, key `branch:flight/01-record-every-run`, a stored diff.
  - `pytest tests/test_tag.py`: one record, `ran.ids = ["tests/test_tag.py"]`.
  - `DOODLEBUG_RECORD=0 pytest tests/test_tag.py` and `pytest --co tests/test_tag.py`: no record.
    (The `=0` check ran on one file, not the whole suite.)
  - A forced `record_run` failure: one stderr line, no exception (unit test).
  - `dbug status` at the root: `results.exists` true, 2 records, no failures, 0 missing or corrupt
    diffs. `git check-ignore test-records/x.json test-records/changes/x.diff`: nothing ignored.
  - **Wall time.** Fast suite 130 s (Leg 3, load 28) against 140 s with the hook (load 24 to 28).
    The host load makes the comparison meaningless beyond "within noise". Measured directly, the
    hook's `start()` (capture) takes 0.20 to 0.22 s (N = 3, load about 25), and the record write is
    about the same again, under 0.5 s a session in all.
- **This leg's own records** (the acceptance runs only; every other run of the leg used
  `DOODLEBUG_RECORD=0` or called the hook functions in a temporary project): 2 records
  (1486 and 1449 bytes) and 2 stored diffs (56,895 and 58,456 bytes); with the README the
  directory is 118,837 bytes.
- **Planning artifacts and the secret scan:** each stored diff has 7 files included and 3 withheld,
  with 21 to 22 more cut by the 64 KB cap. The included files include `flight.md` and the Leg 1
  file, so not every planning artifact is withheld; which three were withheld is not recorded (a
  withheld path never is). Leg files 02 to 04 and the flight log are the likely ones. This is
  expected.
- **Notes:**
  - Each dirty-tree run stores a diff of up to 64 KB, named by its hash, so `test-records/changes/`
    grows by up to 64 KB per distinct tree state. Worth a retention decision at the flight review.
  - A source `library` attempt has null counts by design (`Counts()`), so `cases`, `failed` and
    the rest read null in these records; the entries and `ran` carry the facts.

### Flight Director: Legs 3 and 4 landed, and the diff-retention decision
- Legs 3 and 4 landed together, from one Developer spawn, to save usage.
  - Fast suite: 559 passed in 130 s, at load average 26–28 (another workload on the host), so
    not comparable with earlier figures.
  - `summarize` over 1,000 records takes 0.62–0.84 s. The recording hook costs under 0.5 s per
    session.
- **Finding (Developer): diffs grow quickly.** Each distinct dirty state stores up to 64 KB.
  The two acceptance runs stored about 57 KB each.
- **The owner decided (2026-12-17): store a diff only for runs with a failure.** That includes
  red-first runs. Every run still gets a record and a fingerprint, since flake checks use
  fingerprints, not diffs.
  - This amends flight DD4: a green run's `change` block is omitted, and nothing is written to
    `changes/`.
  - It is implemented in the flight-review fix loop.
  - The records and diffs written before the rule (development acceptance runs) are deleted
    before the commit. The final verification run writes the first committed records.
- **Flight review started:** a Reviewer (Sonnet) over all uncommitted changes.

### Flight Director: flight review, cycle 1
- **Reviewer verdict: not confirmed.** One HIGH, two MEDIUM, several LOW. Security has no
  blocking issue, and no public-key cryptography was added.
- **HIGH: a fixed failure could be called flaky.** `ran.ids` is file-level, so a same-state
  partial rerun (`-k`, `-m`, a node id) counted as a pass for a whole file.
  - **Flight Director decision:** `Ran` gains `complete: bool | None` and
    `partial: list[str]`. A ran-based pass counts only when `complete is True` and the id is not
    in `partial`.
  - The pytest hook sets `complete: True` and lists the files with deselected items in
    `partial`.
  - `dbug record --complete` lets a runner state that each listed file ran whole. Without it,
    `complete` is None and there are no ran-based passes.
  - Within-record passes for the same identity are unchanged.
- **The fix loop applies:**
  - the HIGH fix, plus a regression test;
  - truncated attempts are ineligible;
  - the `pytest_configure` import guard;
  - the deny-list additions;
  - `check_state` resolves `base`;
  - the `cli._record` name shadowing;
  - the README note that records are public;
  - a cached `empty_tree`;
  - the test consolidations the Reviewer named;
  - the owner's failing-runs-only diff rule;
  - deleting the development records before the commit.

### Flight review fixes, cycle 1
- **HIGH, flake soundness: fixed.**
  - `Ran` gains `complete: bool | None` and `partial` (ids with a deselected case, capped within the
    50000 budget; a cut list makes `complete` null). Both are serialized in record/2 (optional on
    read), validated and round-trip through `tag`.
  - `_Facts.add` counts a ran-based pass (ids or tier) only when `complete is True`, the id is not
    in `partial`, and neither `ran.truncated` nor `counts.truncated` is positive. Within-record
    passes are unchanged.
  - `add_attempt` and `record_run` take `complete` and `partial` (executions for the cases left
    out, mapped to ids by the mapper). `dbug record --complete` sets `complete` true; otherwise it
    is null.
  - The pytest hook sets `complete: True` and fills `partial` from `pytest_deselected` (so `-k`,
    `-m`, `--deselect` and `--lf` are covered). Where a per-file answer is not sound it leaves
    `complete` null: a node-id argument (`file::test`), and a stopped session (`-x`, `--maxfail`,
    an interrupt).
  - Regression tests: a failing file then a same-fingerprint rerun is a flake when whole, and not
    when `partial`, `complete` null or false, or truncated (ids and tier forms); plus plumbing and
    hook tests.
- **Owner decision, diff only for failing runs: done.** A run with no failed or errored result gets
  no `change` and nothing in `changes/`; an existing record with no change takes the change of a
  later failing attempt. Docs updated (interface.md, ci-recipe.md, README.md, CLAUDE.md, scaffold
  README, test-records/README.md, flight DD4 note). Tested both ways.
- **MEDIUM/LOW, done:** `pytest_configure` guard (one stderr line, never fails the run; also around
  `sessionfinish`); `check_state` resolves `state.base` (an unknown base refuses the state with a
  note, so the state is captured now); `cli._record` local `report` renamed `parsed`; deny list
  extended with nine entries, in the parametrized test; interface.md notes the assignment-secret
  rule is heuristic; both READMEs say records and diffs are public in a public repository;
  `git.empty_tree` is asked once per opened `Repo` (kept on that instance, so a repository opened
  again, possibly in another object format, is asked again).
- **Test consolidation.**
  - test_runstate.py: one module-scoped template repository copied per test (`copytree`); bad-state
    cases cut to `garbage` and `other`; the plain-repository untouched test dropped (its `withheld`
    assertion moved to the linked-worktree one); the three run-artifact tests merged; the two
    version 1 tests merged; the two `feat` repository tests of `new` merged and the red-first test
    absorbed the existing-test case; the fingerprint tests run as steps on one repository; the
    real-process begin/record test dropped (the in-process one and the many `dbug` subprocess tests
    cover it). 154 tests became 140 in that file.
  - **Deviation:** `test_runstate_imports_only_git_config_discover_and_errors` is kept. The
    heavy-import subprocess check was covered by test_results.py and test_semantic.py (dropped),
    but nothing else checks that runstate imports no results, mapping, engine, pipeline, semantic
    or cache module; the AST test is cheap.
  - **Deviation:** the "four `new` tests on one repository" were merged where they shared a setup,
    not parametrized (their setups differ).
  - test_summary.py: 1,000 records became 300 with the bound 2.0 s becoming 0.6 s; the MCP status
    test folded into `test_index_status_equals_the_command` (test_mcp_server.py), which now writes
    records first.
- **Timings** (load average 2.0 to 5.5 throughout, another workload on the host):
  - Full fast suite with `DOODLEBUG_RECORD=0`, before the consolidation: not timed (559 tests, about
    130 s at load 26 to 28 in the previous entry). After: 70 s wall at load 4.1 to 5.5, with
    recording on, all green.
  - test_runstate.py: before, 154 passed (wall time not captured); after, 140 passed in 13.6 to
    16.6 s wall, 4.9 s user, at load 2.3. No clean "before" wall time exists, so no speed-up is
    claimed; the saving is git processes (each copy replaces an init and a commit).
  - test_summary.py: after, 2.8 s wall for 30 tests at load 2.5 (the 1,000-record test took
    0.62 to 0.84 s before, now 300 records, 1.3 s under suite load).
- **First committed record:** `test-records/branch-flight-01-record-every-run-865b23bd-20261218t015540z-6de2765f.json`,
  1,369 bytes, from the green fast suite (565 executions); `change` is null and `changes/` does
  not exist. Development records and diffs were deleted first. `ruff check` and `ruff format
  --check` pass. Nothing committed.

### Flight Director: flight review, cycle 2, and the commit
- **Reviewer (cycle 2): `[HANDOFF:confirmed]`.** No blocking or high issues. It could not build
  a way for a deterministic failure to become a verified flake. No public-key cryptography.
- **The Flight Director's re-run:** 565 passed, 2 deselected, in 60.1 s at load 3.0–3.7
  (`DOODLEBUG_RECORD=0`). Ruff is clean.
- **Suite time:** the fast suite went from about 31 s (the Sortie 01 debrief) to about 60 s
  over this flight. Consolidation took `test_runstate.py` from about 23 s to 14–17 s. New
  flake and diff coverage absorbed the rest.
- **The Reviewer's low notes,** carried as follow-ups rather than fixed now:
  - no CLI test for `dbug record --complete`;
  - no test for the `base` branch of `check_state`;
  - after a later failing attempt adds a change, the record's `change` and `state` can describe
    different states (the "different state" note already marks this);
  - no inner-pytest `-k` test of the hook.
- Legs 1–4 marked `completed`. They are committed as one flight commit, with a draft PR.
- **Next:** release v0.2.0 (the owner merges, then the tag), then Leg 5 (`the-one-recording`)
  and Leg 6 (the HAT).

### Follow-up: run label, selection and counts

Owner request on the open PR: a record should say which run is which. Additive to
`doodlebug.record/2` (optional on read, always written, kept by `dbug tag`).

- **`counts`** are now computed for hook-recorded (`library`) attempts, as for JUnit ones.
  Nothing downstream read them as null (only `ran` and the entries feed flake logic).
- **`run.label`:** `dbug record --label`, else `DOODLEBUG_RUN_LABEL`, else `ci` when `CI` is
  true-ish (`1`, `true`, `yes`, `on`), else null. At most 64 of `A-Za-z0-9._:/-`; an invalid
  one is dropped with a note. The pytest hook uses `results.resolve_label`.
- **`run.selection`:** the hook stores only positional paths (repository-relative, `<outside>`
  otherwise) and `-k -m --deselect --lf --ff --sw -x --maxfail` with values; `dbug record
  --selection=ARG` (repeatable; `=` form so `-k` is not read as an option). At most 32 entries
  of 200 characters; an entry that trips the secret scan becomes `<withheld>`.
- Tests: one per field, plus the two earlier low gaps (`record --complete` through the CLI;
  `check_state` with an unknown `base`). Docs: interface, ci-recipe, README, CLAUDE.md,
  test-records and scaffold READMEs. The interface example is regenerated from the code.
- Full fast suite with recording on and `DOODLEBUG_RUN_LABEL=agent:developer`: 570 executions,
  all passed, 82 s wall at load about 6; its record is in `test-records/`.
- **Review fix (privacy, HIGH):** the hook's `selection_args` was a denylist, so values of
  unknown options (`--deselect=/abs/...`, `--cov-report xml:/abs`, `--override-ini k=v`,
  `--tb short`) and Windows paths were stored. It is now an allowlist: positionals and
  `--deselect` nodes (taken from pytest's invocation directory, kept only if they exist inside
  the repository, else `<outside>`), `-k`/`-m` text, `--maxfail N` (digits), `--lf --ff --sw -x`;
  every other option is dropped with the value it may take. `clean_selection` (so also
  `dbug record --selection`) turns any absolute-looking (`/`, `~`, `\`, drive) or `..` value into
  `<outside>`; a label may not start with `/`. Tests cover each case reviewed.

### Flight Director: the v0.2.0 release, and Leg 5 design
- **PR #2 merged** (`2d64bd8`).
- **v0.2.0 released** (`e81d907`, tag `v0.2.0`). Before the release, the suite passed 569 of
  570; the one failure was the installed-metadata version, fixed by reinstalling the local
  package. The owner's `dbug` was reinstalled at 0.2.0 on CPU torch.
- **The clone for Leg 5:** `workspaces/rec/the-one`, a plain clone of the-one at `main`
  `8150cea1`.
- **The-one facts that shaped the design:**
  - all Makefile test targets go through `run-tests.sh`;
  - the doodlebug config already names unit and browser tests;
  - `.doodlebug/results` is not ignored;
  - a fake-pytest runner harness exists (`tests/_runner_helpers.py`).
- **Leg 5 tiered HIGH:** it changes a consumer's shared test runner and its exit-code and
  signal handling. A design review follows.
- **No browser lanes run in this leg.** Real `dbug` timing is measured on the-one's tree with
  synthetic JUnit instead.
- **Leg 5 design review, cycle 1 (Developer): approve with changes.** Four high findings:
  - the EXIT traps do not remove temporary directories (and history's `hist_tmp` already
    leaks);
  - `begin` placement against early exits and traps;
  - existing runner tests would call a real `dbug` and write records;
  - `begin --junit` was missing.

  Medium findings: exact `--complete` rules, including engines; the plain-run block placement
  and one `--junitxml`; JUnit family mapping; the timeout cost. Low: the CI rule is a no-op on
  Concourse.
- **Decisions, folded in as amendments 1–9:**
  - `--complete` only when both engines ran, since ids are file-level, and the engines are
    always stored in `--selection`;
  - JUnit mapping measured on a real unit run first, with `junit_family=xunit1` added only if
    needed;
  - `DOODLEBUG_TIMEOUT` defaults to 30 s and is documented;
  - the CI rule is dropped;
  - the `hist_tmp` leak is fixed in the same edit and named in the PR.
- **No second design cycle:** the amendments fix placement and rules without a redesign, and
  the PR gets the flight Reviewer and the-one owner's review. Leg 5 marked `ready`.
  `[HANDOFF:review-needed]`

### Leg 5: the-one-recording

- **Changed (in the-one's clone, branch `doodlebug-records`, uncommitted, for the Flight Director
  to commit and push):**
  - `scripts/run-tests.sh`: helpers beside the history helpers (`dbug_on`, lazy memoized `dbug_ok`
    with `timeout 10` and a `sort -V` 0.2.0 floor, `dbug_run`, `dbug_prepare`, `dbug_begin`,
    `dbug_record`, `dbug_args_whole`, `dbug_log_whole`, `ensure_junit`); plain and lane runs begin
    after the traps and netns check and record before the history block; a parallel parent begins
    before the first child (with `--junit` for every scheduled lane) and records once after
    `summary_done=1`. `--help` documents the knobs. The `hist_tmp` leak is fixed (removed in
    `cleanup()`), and `dbug_tmp` is removed in `cleanup()`, `parallel_cleanup` and the normal paths.
  - `tests/_runner_helpers.py` and `tests/test_standard_gate.py`: `DOODLEBUG_RECORD=0` in
    `_clean_env`. `tests/test_run_tests_lanes.py`: one string pin moved from `hist_junit` to
    `run_junit`.
  - New `tests/test_run_tests_doodlebug.py` (fake `dbug` and pytest, `TMPDIR` leak counts, TERM
    mid-pytest, aborted parallel, netns `exit 2`, caller and relative `--junitxml`, xdist, history
    plus doodlebug sharing one junit path, the `--complete` matrix, hang and failure leave rc and
    stdout unchanged). `CLAUDE.md`: one Testing line.
- **Tests:** the six targeted files (doodlebug, lanes, capped, standard_gate, python_module_size,
  shell_write_hook): 291 passed in 91 s, run with no browser lanes running; `.doodlebug/` does not
  exist in the clone afterwards. `ruff check` and `ruff format --check` clean on touched files.
  shellcheck is not installed. `bash -n` clean.
- **JUnit mapping check:** a real pytest on 3 unit files (48 tests) gave `mapped 48, unmapped 0`,
  so no `junit_family=xunit1` is needed.
- **Measurements (real `dbug` 0.2.0, scratch `--out`, host load average 20 to 30 during the runs,
  so upper bounds):** `begin` clean 0.70/0.74/0.79 s; `begin` dirty (6 files) 1.29/0.99/3.15 s;
  `record --state` of 258 files x 2 engines all passing 0.63/0.62/0.70 s, with 3 failures
  0.85/0.79/0.74 s (516 mapped, 0 unmapped). Begin plus record at most about 4 s, under the 10 s
  divert limit. Record 16.5 KB (full) and 18.1 KB (3 failures) against the 64 KB budget; stored
  diff 39 KB; state file 93 KB clean, 134 KB dirty (outside the repo). A second `begin` after a
  record sat in `.doodlebug/results/` reported `dirty: false` (scratch clone).
- **Deviations:**
  - `--complete` also requires every lane (or the single pytest) to exit 0 or 1; an extra guard
    beyond the amendments.
  - A lane run's doodlebug record goes before the history block, because history's cleanup removes
    the shared junit path.
  - Amendment 6 was not triggered, and the CI rule stays dropped (amendment 8).
  - `-*x*` is the short-cluster test, so a rare flag like `-rx` also withholds `--complete`
    (conservative).
- **Not done here (Flight Director):** commit, push, open the PR; the draft body is at
  a scratch file outside the repository.
- **Owner checkout untouched:** `git -C ~/projects/the-one status --short | wc -l` was 85 before
  and after; `log -1` stayed `8150cea124c7c5c85c7d1957d5f289b1b22c1ab0`.
- **Review fixes applied (Leg 5):** `dbug_args_whole` now withholds `--complete` when
  `PYTEST_ADDOPTS` is non-empty (tests for five values, lane and parallel). The ini `addopts` in
  pyproject holds only the default `-m 'not live and not browser and not pixel and not
  requires_bwrap'` (overridden by the runner's `-m browser`) and `--import-mode=importlib`; no
  other deselecting option, so nothing more to handle. The CLAUDE.md line is trimmed to one short
  line; the duplicate old-version test is folded into `test_no_call` (which now checks the exit
  code and stdout); the PR draft says lane and parallel runs store the engines. Result: 240 passed
  (doodlebug, lanes, shell_write_hook), ruff clean, no `.doodlebug/` in the clone.
- **Leg 5 review (Reviewer): `[HANDOFF:confirmed]`.** No blocking or high issues.
  - **Fixed after review:** `PYTEST_ADDOPTS` withholds `--complete`; the `CLAUDE.md` line is
    trimmed; a duplicate test is folded; the PR wording is corrected.
  - **Tests:** 240 passed on the touched runner tests. The leg's first targeted run was 291
    passed over six files.
- **the-one PR #442 opened** from the clone branch `doodlebug-records`, commit "test runner:
  record each run with doodlebug". The leg completes when the owner merges it.

### Leg 6 (HAT): hat-records-reach-main
- **Leg 5 completed:** the-one PR #442 merged as `e060aa96`.
- **Step 1: passed.** The owner asked the Flight Director to run it. It ran in the doodlebug
  clone `workspaces/rec/the-one` at `e060aa96`, not in the owner's checkout, which holds
  another session's uncommitted work:
  - `THE_ONE_TEST_HISTORY=0 DOODLEBUG_RUN_LABEL=owner PYTHON=.venv/bin/python
    scripts/run-tests.sh tests/test_naming.py -q`;
  - 58 passed, exit 0;
  - one record, `branch-main-…json`, 1,452 bytes;
  - label `owner`, counts 58 of 58, 58 mapped and 0 unmapped, `ran.ids` the one file, a clean
    state captured at begin, no change (green), and `dbug record` took 0.10 s.
- **Step 2: passed.** `dbug status` in the clone gives `results.exists` true, 1 record, 1
  version-2 file and 1,452 bytes, with no notes.
- **A first attempt hit the pre-#442 runner,** because the clone's `main` had not been pulled.
  No record was written then, which is correct for the old runner.
- **Step 5 (doodlebug red-first): done on the branch,** through squawk 0006, test-first, at the
  owner's choice. The red run (`…042245z-9e96c4ce`) marks the `tests/test_render.py` entries
  `new: true` and stores a 30,140-byte diff (4 files, none withheld, none cut). The green runs
  stored no diff.
  - `dbug status`: 5 records; usable 3 (new 3, 1 distinct test); one change file.
  - The Reviewer confirmed the squawk.
  - **Finding:** a failing run's diff publishes whatever is uncommitted, planning documents
    included. One local scratch path (not a home path) is in that stored diff and was left
    there, since editing it would fail its hash check. It was removed from the flight log.
- **Step 5: passed on `main`.** PR #3 merged as `97815c7`. On doodlebug's `main`, `dbug status`
  shows 5 records, usable 3 (new 3, 1 distinct test), 1 change file of 30,140 bytes, none missing
  or corrupt, 39,716 bytes in all, 0 verified flakes.
- **Steps 3–4: passed.** The-one's flight branch `flight/01-the-engine` committed its records,
  and the-one PR #443 merged as `8cec1e34`. Checked from the clone (`git fetch`, `git ls-tree
  origin/main -- .doodlebug`): 18 records and 4 diffs on the-one's `main`, 22 files, 317,663
  bytes.
  - **Runs:** 2 by the Flight Director (a full unit run, 557 files and 14,894 cases; a full
    browser run on both engines, 260 files and 5,582 cases, `complete: true`), and 16 by the
    Developer (1 to 557 files each).
  - **Red-first:** run `…130436z` failed one case marked `new: true`
    (`test_flow_studio_tools_subagents.py`) and stored a diff; the next run of the file was green.
    Three later runs failed 1, 2 and 4 existing cases, each stored a diff, and each was followed
    by a green run.
  - **Mapping:** 0 unmapped cases in every record. Every state was dirty (uncommitted work).
  - **`dbug status`** in the clone at `8cec1e34`: 19 records (the 18 plus the step-1 record),
    8 failures, usable 8 (new 1, existing 7, 4 distinct tests), 4 changes (155,723 bytes, none
    missing, corrupt or unreferenced), 0 verified flakes.
  - **Budget (DD2), within limits:** full unit run 26.9 KB and full browser run 17.4 KB (limit
    64 KB); selected runs 1.5–5.4 KB (limit 8 KB); diffs 25.3, 32.4, 33.1 and 64.9 KB (limit
    64 KB).
  - **The cap bites.** The first red-first diff filled the 64 KB cap: it kept 2 files, cut 131
    and withheld 14. The other three kept 2–3 files, cut 5–11 and withheld 4–5. Cut files are
    the ones that did not fit, code before tests, each group by path, so what survives is chosen
    by name, not by relevance to the failure.
  - **No leak found:** no home path or private key in any record or diff.
- **Step 6: passed.** The owner: "recodes look good, cap is concerning."

### Flight Director: the flight lands
- All six legs are completed; the flight is `landed` and checked off in the mission.
- **Carried to the debrief:**
  - the diff cap: on a dirty tree most of the change is cut, and the cut is by path order;
  - the scratch path left inside doodlebug's stored diff from squawk 0006;
  - reviewer low notes: no inner-pytest `-k` hook test; a record's `change` and `state` can
    describe different states after a later failing attempt;
  - squawk 0006's two optional redundant-assert notes; open squawks 0004 and 0005;
  - two of the-one's browser files lack vectors (`dbug index`).
