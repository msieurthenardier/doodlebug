# Flight Log: Switch and background

**Flight**: [Switch and background](flight.md)

## Summary
Landed on 2026-12-23. The owner approved the spec on 2026-12-22; squawks 0015–0018 came first. All four
legs are done and reviewed, and the owner passed the hands-on session.

## Reconnaissance Report
Follow-ups from the [Flight 4 debrief](../04-train-and-compare/flight-debrief.md), checked at `ee9b7ba`.

| Item | Classification | Evidence | Recommendation |
|---|---|---|---|
| Split `measure.measure` | confirmed-live | `measure.py:1083` to the end of the file, 14 parameters | Defer to maintenance (owner agreed); mission Known Issues |
| Switch rule's minimum of 8 eval keys | confirmed-live | no switch exists | DD1 |
| Lift the `local/...` refusal | confirmed-live | `config.py` `parse` refuses it | Keep the refusal, reword it (DD4) |
| Collect approvals at planning | confirmed-live | process item | Two approvals listed in Prerequisites |
| Squawk 0015, faster train tests | confirmed-live | no shared fixture or `slow` mark in `test_train.py` | Turnaround first |
| Squawk 0016, hub-kernels guard | confirmed-live | no test calls `_kernels_enabled` | Turnaround first |
| Squawk 0017, prune's any-side rule | confirmed-live | the closest test (`test_models.py:415`) has no side that would drop the shared model | Turnaround first |
| Squawk 0018, cost-table provenance | confirmed-live | no digest in the table; "deterministic here" is unqualified | Turnaround first |

## Flight Director Notes

### 2026-12-22: planning
- **The owner accepted the recommendations** on the switch rule, background training, scope,
  config, HAT and follow-ups. The two approvals were not answered explicitly, so they stay open.
- **Current data** (read-only counts, `train.plan`): the-one at `c79bbc3c`, 147 records: 27
  examples at `all` and 10 at the default scope. doodlebug, 150 records: 26 examples.
- **Idle probe** (4 s samples, 20 cores): baseline foreground 6.5%; with 10 `SCHED_IDLE`, nice 19
  processes 7.2% (`nice` 49.2%); with 5 normal processes added 32.0%.
- **Cost of the project id:** `git rev-list --max-parents=0 HEAD` took 14 ms on the-one (983
  commits).
- **Design review** (Architect, Sonnet): **approve with changes**, 6 high issues. All were folded in:
  - H1, the trainer's own system time counts as foreground: subtracted (DD8);
  - H2, the index hook never fires when stock is complete: the fallback calls it (DD3);
  - H3, a search during training could drop vectors silently: longer cache waits, `saved` checked,
    and the gate fails on excluded cases (DD1, DD2, DD9);
  - H4, two projects could train at once: one training lock per machine and user (DD6);
  - H5, the attempt had no owner: `last-train.json` (DD7);
  - H6, the real run contradicted DD2 and would dirty the clone: a throwaway clone and
    `use = "trained"` (Verification).
  - Medium issues were folded in too. Branch records still count (DD7): `dbug train` already reads
    the working tree's records.
  - Not taken: splitting `background-training` into two legs. No human decision or hard-to-reverse
    step sits between the halves.
  - No second cycle: the fixes complete the decisions and replace none.
- **H1 was measured** with a real low-priority CPU fit (10 threads, at most 45 s): `nice` 28.4%, the
  fit's own system time 4.0%, foreground 51.1%. Foreground was 60.1% before and 59.2% after, from
  other work on the host, so the fit was not the cause.
- **The owner approved the spec, and both approvals** (2026-12-22): one real background run on this
  machine in Leg 3, and upgrading the installed `dbug` to 0.7.0 in Leg 4. The flight is `ready`.

### 2026-12-22: execution
- **Squawks 0015–0018 were done first** on `squawk/turnaround-2026-12-22`. The flight branch is stacked
  on it, so the flight does not wait for that PR to merge.
- **Leg 1 `model-switch`: high-risk.** It changes the engine's shared interface, which model every
  search uses, and a freshness rule (the pointer). The Developer reviews the design first.
- **Leg 1 design review:** 1 high, 2 medium and 5 low findings, all folded in. The high one: a deleted
  trained model would have moved searches to stock without a note. No second round: each fix
  completes a criterion and reverses none.
- **Leg 2 `background-training`: high-risk.** It starts processes, adds locks and a lifecycle (due,
  waiting, paused, attempt), and changes the cache's lock wait. Design review first.
- **Leg 2 design review:** 3 high, 7 medium and 4 low findings, all folded in. The high ones: a child that
  died before training was respawned on every query; the 30-second cache wait would have missed the
  comparison's own writes; and no test drove the whole path. The Developer re-checks the revision
  before editing (round 2).
- **Added to DD6:** turning `[train] auto` off stops a waiting child that the config started.
- **Leg 3 `real-run-and-release`: low-risk, no design review.** It changes no interface; the run is
  isolated by a scratch cache and a throwaway clone, and the owner approved it. A new Developer takes it,
  because the last one's context had grown very large.
- **Flight review:** no blocking issue. Four small gaps against the design went back for fixing anyway.
- **Accepted as a known limit, for the debrief:** an eval case whose tree cannot be indexed in both
  the keyword pre-run and the comparison is left out of the split, so the gate cannot see it. It
  shows in the report (`counts.skipped_tree_error`, the notes, the tree's error) but not by side.
  Closing this needs new `doodlebug.measure/1` fields, a shared-interface change that this flight did
  not plan. An error in only one of the two runs already fails the gate.
- **The owner decided (2026-12-23), in Leg 4:** a foreground `dbug train --until T` leaves the
  pointer alone, so reproducing an old evaluation does not switch searches to a model trained on
  fewer records.

## Leg Progress

### model-switch
**Status**: landed
**Started**: 2026-12-23T00:05:11Z
**Completed**: 2026-12-23T00:11:06Z
**Changed**: `[model] use`; new `active.py` (selection, pointer, `last-train.json`) and
`pipeline/fallback.py` (coverage and load fallback); engine applies both; `dbug train` judges the
gate, indexes, moves the pointer, then prunes (never the pointed model); status gains `training`.
**Files**: src/doodlebug/{active.py (new), pipeline/fallback.py (new), config.py, engine.py,
measure.py, models.py, scaffold.py, train.py, pipeline/notes.py, pipeline/state.py,
pipeline/vectors.py}; tests/{test_active.py (new), test_models.py, test_train.py}; README.md,
docs/interface.md, CLAUDE.md; this log and legs/01-model-switch.md; test-records/ (new records).
**Verified**: ruff check and format check pass. 422 tests of the touched modules passed
(active, config, models, train, semantic, background, query, measure, measure_html, mcp_server,
cli, summary, docs, render, guard, speed). The full suite was not run.
- Config: `test_use_needs_no_repo_and_rejects_other_values`, the `local/` message in test_models.
- Selection: the two `test_select_*` tests; missing-model note, pointer re-read, `exact_model` in
  `test_a_missing_trained_model_*`, `test_index_builds_*`, `test_measure_ranks_stock_*`.
- Gate: `test_the_gate_passes_only_when_every_condition_holds`.
- Train: `test_the_switch_*`, `test_a_failed_or_unsaved_index_*`, `test_prune_never_*`,
  `test_train_judges_switches_and_records_*`.
- Fallback: `test_the_coverage_fallback_*`, `test_the_fallback_starts_under_90_percent_*`,
  `test_a_trained_model_that_cannot_load_*`.
- Status: the coverage, index and train tests above; no load asserted by patching `semantic.load`.
- Docs: read against the code; `dbug init --print` parses; test_docs.

**Test changes to existing tests** (none weakens an assertion): the `local/` config message
(DD4), the `models` importer sets gain `active.py`, train's allowed imports gain `active`, and the
train report's key set gains `gate` and `switch`.

### background-training
**Status**: landed
**Started**: 2026-12-23T00:14:11Z
**Completed**: 2026-12-23T00:26:29Z
**Changed**: `[train] auto` and `DOODLEBUG_AUTO_TRAIN`; the starter, locks, log and run markers in
`background.py`; new `waiter.py` (due, idle, busy, wait, brakes); `train --background`; attempts in
`last-train.json`; status's `training.background` and `training.attempt`.
**Files**: src/doodlebug/{waiter.py (new), background.py, cli.py, mcp_server.py, train.py,
semantic.py, cache.py, config.py, active.py, engine.py, errors.py, models.py, scaffold.py};
tests/{test_waiter.py (new), conftest.py, recording.py, test_active.py}; README.md,
docs/interface.md, CLAUDE.md; this log and legs/02-background-training.md; test-records/.
**Verified**: ruff check and format check pass. 977 tests of the touched modules passed
(2 min 31 s); the three tests and the conftest and log-line changes added after that were run
again with test_waiter, test_recording and test_docs. The full suite was not run. No real child,
`dbug train` or query ran against the real cache. All in tests/test_waiter.py:
- Whole path: `test_the_child_waits_trains_indexes_and_switches`.
- Starting: `test_the_switch_*`, `test_the_parent_spawns_one_child_*`,
  `test_query_record_and_mcp_ask_once_*`, `test_one_training_at_a_time_*`, `test_the_sweep_*`,
  `test_a_waiting_child_leaves_*`, `test_the_child_without_the_base_model_*`.
- Due: `test_due_*`, `test_the_two_writers_*`, `test_an_attempt_that_cannot_*`,
  `test_the_child_with_too_few_*`, `test_a_failed_training_*`.
- Idle, busy: `test_the_foreground_share_*`, `test_the_start_rule_*`, `test_the_wait_*`,
  `test_a_running_training_*`, `test_a_dropped_fit_*` (tiny model, weakref),
  `test_encoding_pauses_*`, `test_the_child_stops_at_its_time_limit_*`.
- Markers: `test_markers_*`, `test_the_pytest_hook_*`.
- Throttle: `test_the_busy_floor_*`, `test_the_device_*`, `test_the_priority_*`; the floor and
  pacer are asserted reset in the child tests. Half the cores and `OMP_WAIT_POLICY` are asserted on
  the child's environment.
- Status: `test_status_says_what_training_is_doing`.
- Docs: read against the code; `dbug init --print` parses; test_docs.

**Test changes to existing tests**: `conftest.py`'s isolation also clears `DOODLEBUG_AUTO_TRAIN`
and `CI` and fails any training spawn, and its recording hook removes the run marker in a
`finally`; `test_active.py`'s inline fake fit became `fake_fit`, shared. No assertion weakened.

### Leg 1 `model-switch`: decisions
- **An index step also fails when the new model is unavailable** (`semantic.available`), even with
  vectors complete. Identical weights saved before have vectors already, so completeness alone let
  a damaged model take the pointer (found by a test).
- **A missing `semantic` extra is not reported as a missing model:** status gives the reason, and
  the query keeps its one "not installed" note.
- **A failed load falls back only when stock is available,** like the 90% rule; otherwise the
  answer stays keyword-only with the load error.
- **Status reads the pointer and `last-train.json` even under `use = "stock"`,** which takes a git
  call for the project id. Selection itself makes none.
- **A bare repository never switches:** train's index step needs a working tree.

### Leg 1 `model-switch`: deviations
- **DD3's stage is a new module,** `pipeline/fallback.py`, given the stock `Config`, since only
  `engine` among the pipeline's side may import `active`.
- **New notes for the stock stand-in** (`no_stock_vectors`, `partial_stock`) so none promises that
  `dbug index` fills stock.

### Leg 2 `background-training`: decisions
- **The cache's long wait moved to `cache.CHILD_BUSY_TIMEOUT`** (`background` re-exports it), with
  `cache.busy_floor`, so `train.py` can hold it without importing `background`.
- **A starter that finds an unfinished, attempt-less state with the lock free stamps it then,** so a
  killed child's ten minutes count from when it is noticed.
- **The child's `DOODLEBUG_CACHE` is made absolute,** because it starts in the repository root.
- **The log has a line per sample while waiting,** for Leg 3's thresholds.
- **A running foreground training shows as `training` even with the switch off.**

### Leg 2 `background-training`: deviations
- None from the flight's decisions. There is no override for the thresholds.

### Leg 2 `background-training`: anomalies
- (cosmetic, fixed) A first version of one test called `monkeypatch.undo()`, which also dropped the
  cache isolation. The next assertion failed before anything was started or written; the real cache
  held only the pytest hook's `auto/runs/`. It now uses `monkeypatch.context()`.

### real-run-and-release
**Status**: landed
**Started**: 2026-12-23T00:28:00Z
**Completed**: 2026-12-23T04:09:02Z
**Changed**: one real background run on a throwaway clone of the-one; its measured cost and search
times in `docs/interface.md`; README and `dbug init`'s example say about 6 GB and hours, not 5 GB
and minutes; version 0.7.0. No code fix: the run found no defect in the child.
**Files**: docs/interface.md, README.md, src/doodlebug/scaffold.py, src/doodlebug/__init__.py;
this log and legs/03-real-run-and-release.md; test-records/ (new records). Everything else is in
the session scratch directory (`f5/leg3`): clone, cache, config, samples, logs, scripts.
**Verified**: ruff check and format check pass. The test files that cover the touched modules:
929 passed, 1 failed, `test_installed_metadata_version_matches_module`, because the repository's
environment still holds the 0.6.0 metadata (installing was out of scope; `uv sync` fixes it, and
the test passed against scratch 0.7.0 metadata). The full suite was not run. `CLAUDE.md` and the
interface had no Flight 5 placeholder left.

**The run** (2026-12-22, local time; N = 1; 20 cores, 15 GB, CPU torch, 10 threads; times of day
are local, UTC-6). Clone at `c79bbc3c` (830 tests, 267 expensive; 27 examples at `all`, 15 eval
cases from 4 keys: small). Scratch cache, first filled by a stock `dbug index` of the default
scope (482 s, peak 0.65 GB). Starter: `scripts/run-tests.sh tests/test_naming.py
tests/test_time_zones.py` (116 passed, 1 skipped; netns on, history off). `dbug record` returned
0.3 s after it was called (script wall 3.4 s) with the child waiting. A following `dbug query`
started nothing (one `child N started` line, one process). Child: nice 19, `SCHED_IDLE`, half the
cores, `OMP_WAIT_POLICY=PASSIVE`, both auto switches off.

| What | Measured |
|---|---|
| Hold-off | 8 busy processes for 150 s (18:40:33 to 18:43:03); samples 32%, 41%, 31%, count 0 |
| Start | ten samples in a row at 1% (18:44:18 to 18:53:18), 12.2 GB available; started on the tenth |
| Examples | 1 min 49 s |
| Comparison fit | 1 min 17 s, 12 steps, 10 searches alongside; peak 2.9 GB |
| Scoring | 60 min 45 s, 2 min 55 s of it paused by a run mark |
| Shipped fit | 6 min 5 s: marked 19:57:28, fit dropped 19:57:47, resumed 20:00:22 (2 min of calm after the mark was removed), restarted from the base, saved 20:03:12; peak 5.83e9 bytes |
| Switch (index 267, then 830 tests) | 1 h 58 min 39 s, of it paused 20:08:49 to 21:08:19 (foreground 63%) and 21:22:35 to 21:49:34 (51%) by other work on the host, unmarked |
| Total | 13 min waiting; 3 h 8 min 33 s training, 1 h 32 min paused; about 1 h 50 min of waiting plus working time |
| CPU and memory | 5.9 CPU-hours; peak resident 5.83e9 bytes; lowest `MemAvailable` 6.7 GiB |
| While paused | child CPU 0.01 s (2 min), 0.28 s (58 min), 0.12 s (25 min) |
| Result | gate not passed (4 of 8 eval keys, recall difference +0.000 at 5% and 10%); 830/830 and 267/267 indexed; pointer moved (`use = "trained"`) |

Search wall time, `dbug query`, default scope, 10 each (seconds; load average at the first):

| When | Median | Range | Against idle | Load |
|---|---|---|---|---|
| Idle (child waiting) | 2.90 | 2.82 to 3.04 | | 1.2 |
| During the comparison fit | 5.42 | 4.11 to 5.60 | 1.87 | 4.9 |
| During scoring | 3.59 | 3.52 to 3.97 | 1.24 | 4.5 |
| During the switch's indexing | 3.84 | 3.62 to 6.42 | 1.32 | 7.2 |
| Trained model, after the run | 3.19 | 3.04 to 4.53 | 1.10 | 4.4 |

The first search with the trained model took 4.53 s. All sets are under twice the idle median.
Searches during the run answered from the stock model, complete, with the pointer absent.

**The settings,** each on the next search: `trained` used `local/...@bc590d5b`; `auto` used stock,
reason "the trained model's gate did not pass: 4 of 8 eval keys"; `stock` used stock, reason
`[model] use = "stock"`. For all three, `dbug status` and this branch's `dbug mcp` `index_status`
(over stdio) gave identical reports, `training` included.

**Unchanged:** `workspaces/rec/the-one` (HEAD, status, every file's size and mtime, its `.venv`
too), the-one's data directory, the main checkout's status and the real cache (listings before and
after are identical). The clone's `git status` shows one new record and nothing else.

### Leg 3 `real-run-and-release`: decisions
- **The clone used `--no-hardlinks`,** so nothing of the source repository changed.
- **The runner's `PYTHON` is `workspaces/rec/the-one`'s environment,** with `PYTHONPATH` set to the
  clone and no bytecode written; `the_one` was checked to import from the clone.
- **A stock index of the default scope was built before the starter,** so that searches during
  training measured a project that already searches.

### Leg 3 `real-run-and-release`: deviations
- **The leg was not set `in-flight` first;** it went from `ready` to `landed`.
- **The first child was started by a search, not the runner:** the idle-search set's first query is
  a starter. It was checked (nice 19, `SCHED_IDLE`, log, lock), stopped by pid and its state file
  removed, then the runner started the measured one. Its files are in `first-child/`.
- **The first run mark came too late to drop the comparison fit** (the ten searches filled the
  fit): it paused scoring's indexing instead. The drop was shown on the shipped fit, and the
  switch's indexing was paused by real host load, not by a mark.

### Leg 3 `real-run-and-release`: anomalies (not fixed, for the Flight Director)
- **Memory is above the approved "about 5 GB":** 5.8 GB at the shipped fit.
- **A background run always indexes `all` at the switch,** because its own scoring embeds every
  test with stock, meeting DD2's 90% rule. Here that was 830 tests instead of 267, and the longest
  phase. As designed; a design question.
- **The run's cost is not kept:** the child prints one summary line and `last-train.json` holds no
  timings, so this table comes from external sampling.
- **A fit's `seconds` includes its dropped attempt and pause** (365 s for a 170 s fit).
- **1.87 times the idle median during a fit** is close to the limit of 2.

### Flight review fixes
- **Fixed:** a hand-edited `gate` in the pointer or `attempt` in `last-train.json` no longer
  raises; the training child exits without an attempt in a bare repository; a new run marker
  deletes markers over a day old; the docs say projects sharing a first root commit share a
  pointer, and no longer say training only runs in the foreground; the Summary is up to date.
- **The gate and tree errors (no code change):** a tree error in the comparison run alone already
  fails the gate, because `cases_digest` then differs from the pre-run's (checked with a temporary
  test, since removed). An error that hits the keyword pre-run too leaves the case out of the
  split altogether, so it has no side; failing the gate for eval-side ones would need new
  `doodlebug.measure/1` fields. Left for the Flight Director.
- **Files:** src/doodlebug/{active.py, engine.py, waiter.py, cli.py, background.py};
  docs/interface.md, CLAUDE.md, this log; test-records/.
- **Test changes:** `test_select_by_use_gate_pointer_and_base` gains two malformed gates; new
  `test_the_child_in_a_bare_repository_never_waits` and
  `test_a_new_marker_deletes_day_old_ones_only`. 65 tests passed (test_active, test_waiter,
  test_docs, test_recording); ruff check and format check pass.

### Leg 4: `--until` leaves the pointer alone
- With `until` set, `dbug train` still trains, saves, scores, judges the gate and prunes (the pointed
  model stays protected), but does no switch indexing and never moves the pointer. `switch.reason`
  says so, in the existing fields; no schema change. `last-train.json` and status are as before.
- **Files:** src/doodlebug/{train.py, cli.py}; tests/test_active.py; README.md, docs/interface.md,
  CLAUDE.md, this log; test-records/.
- **Verification:** new `test_train_until_leaves_the_pointer_and_indexes_nothing_for_it` failed with
  `until` not passed to the switch (that run is recorded), and passes with it. test_active (20),
  test_train (29), test_waiter (30) and test_docs (4) passed; ruff check and format check pass.

### hat-switch-and-background
**Status**: completed
**Completed**: 2026-12-23
**Result**: the owner passed the session ("all good") on status and the `trained`, `auto` and `stock`
settings, in Leg 3's scratch clone.
**Decisions**: `--until` leaves the pointer alone (entry above); `CLAUDE.md`'s `slow` wording corrected,
as squawk 0015 had proposed; squawk 0019 logged and left open.
**Upgrade**: the installed `dbug` went from 0.5.0 to 0.7.0, from the flight branch at `f8a2931`, so
without the `--until` change; reinstall from the `v0.7.0` tag after the merge. A query, `status` and MCP
`index_status` answered, the last two with the same `training` section.
