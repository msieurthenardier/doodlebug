# Flight: Switch and background

**Status**: completed
**Mission**: [Learn from test runs](../../mission.md)

## Contributing to Criteria
- [x] **Training never gets in the way:** background, low priority, only when enough new failures
  have arrived; never during a marked test run or while the machine is busy; one-step switch;
  back to stock by configuration.
- [x] **Each training says how it did:** `dbug status` shows the latest comparison and which
  model searches use.
- [x] **The docs describe it:** the switch-over, background training, and going back to stock.

---

## Pre-Flight

### Objective
A project's trained model reaches its searches, safely and without anyone waiting.
- **The switch:** `dbug train` ends by deciding which model searches should use. When that is the
  new shipped model, it is indexed first, then searches move to it in one step. By default they
  move only when the held-out comparison supports it; the config can force the trained or the
  stock model.
- **Background training:** opt-in. A run or a search may start one low-priority process, which
  waits for an idle machine, trains, indexes and switches.
- **Status:** `dbug status` says which model searches use and why, the latest comparison, and
  what background training is doing.

### Open Questions
All were settled with the owner on 2026-12-22 ("go with your recommendations").
- [x] When do searches switch? → DD1
- [x] Is background training on by default? → DD6 (no)
- [x] What starts it, and when is it due? → DD6, DD7
- [x] Which tests does it train on? → DD5 (all)
- [x] Can a config name one trained model? → DD4 (no)
- [x] A HAT? → yes, Leg 4
- [x] Split `measure.measure` here? → no, deferred to maintenance (mission Known Issues)

### Design Decisions

**DD1: `[model] use = "auto" | "trained" | "stock"`, default `auto`.**
- **`stock`:** searches use the configured `[model]`. This is the way back.
- **`trained`:** searches use the pointer's model (DD2) once it is indexed, whatever the
  comparison said.
- **`auto`:** as `trained`, but only when that model's gate passed. The gate needs all of:
  - `comparison_valid` is true, and no eval-side case was left out of the trained or stock ranking
    for an error, a keyword fallback or partial vectors;
  - at least 8 keys in `paired.trained_minus_stock.all` (`measure.MIN_KEYS`);
  - a mean recall difference of 0 or more at both 5% and 10% of the suite.
- **The gate is not a significance test.** It can pass on a small gain. Status prints the N, the
  differences and the bootstrap interval beside it.
- **The gate scores the comparison model,** not the shipped one, which trained on every record.
  Status and the docs say so.
- **Only the pointer's model counts.** If its gate fails, `auto` goes to stock, even when an
  older model had passed: the newer comparison is the better evidence.
- **It amends the owner's decision 4 of 2026-12-17** ("always, not gated"). Flight 4 measured
  doodlebug's trained model at −0.156 recall at 5% (32 cases, 3 keys, small).
- **Trade-off:** neither project switches under `auto` today (4 and 3 eval keys).

**DD2: One pointer per project, moved only when its model is ready.**
- **`<models>/<project>/active.json`:** the shipped revision, its base repo and revision, the
  gate (result, reasons, N, differences), and the time. Written by temp file and `os.replace`.
- **Order in `dbug train`:** fit and score the comparison, fit the shipped model, evaluate the
  gate, index, write the pointer, prune.
- **What is indexed:** the working tree's default scope, and also `all` when the model in use has
  vectors for at least 90% of `all`.
- **Complete** means the vectors were saved (`cache.saved`) and cover every in-scope test found
  when the build started. One more pass then picks up tests edited meanwhile; whatever it misses
  is refreshed by later searches. `engine.index` can report `complete` for vectors held only in
  memory, so `saved` is checked too.
- **If indexing fails or is incomplete,** the pointer does not move, searches keep the model they
  had, and the report says so.
- **Only a model that `use` would select is indexed.** When `auto`'s gate fails, the pointer moves
  without an index and searches use stock. Setting `use = "trained"` later needs one `dbug index`,
  or `[index] auto`; until then DD3 keeps searches on stock.
- **It applies to foreground `dbug train` too,** except with `--until`, which never moves the pointer
  (the owner, 2026-12-23, in Leg 4). No shipped model this time: the pointer stays.
- **Killed part-way:** the pointer still names the previous model, so searches are unaffected.
- **Freshness:** the pointer and config are read on every call, with no caching. Clones and
  worktrees of a project share the pointer, so a model trained from a branch's records serves
  them all.
- **A changed base:** a pointer whose base differs from the config's `[model]` is ignored, with a
  reason in status.

**DD3: Each search falls back to stock when the trained model would serve it worse.**
- After discovery, the selected trained model is used unless:
  - it is missing or unusable (`semantic.available`), or fails to load; or
  - it has vectors for fewer than 90% as many in-scope tests as stock has. This covers another
    revision, or `--all` when only the default scope was indexed.
- The fallback adds a note and is per search; the pointer is untouched.
- **With `[index] auto` on, the fallback itself calls the background hook,** with the selected
  model and that model's vector counts. Today's hook runs only when the served model lacks
  vectors (`pipeline/vectors.py`), so a complete stock index would otherwise hide the need.
- Missing tests within the 10% are ordinary `partial` vectors: refreshed within the budget.
- **`dbug index` always builds the selected model,** never the fallback, so it is the repair.
- **Rationale:** without this, a switch could turn a fully indexed `--all` search into a
  keyword-only one.
- **Trade-off:** one more vector-coverage lookup per search while a trained model is selected.

**DD4: One resolver, and measure and train opt out of it.**
- **New module `active.py`** does the selection; DD3's fallback is a pipeline stage, because it
  needs vector counts. `active.py` reads and writes the pointer and turns a `Config` into the one
  to search with (`dataclasses.replace`, `model_source="local"`). It imports only `models`,
  `semantic`, `git`, `cache`, `config` and `errors`, and loads no torch.
- **The engine applies it** in `search`, `index` and `status`, so the CLI, MCP and library agree.
- **`exact_model=True`** (keyword-only) turns it off. `measure` and `train` pass it at their
  four existing call sites and in DD2's index step. A `Config` that already has
  `model_source="local"` passes through unchanged. A test sets a pointer and asserts that measure's stock row still uses the
  configured model.
- **It never fails a search:** a shallow clone, an unreadable pointer or a git error means stock,
  with a reason. With no models directory it does no git call.
- **`[model] repo = "local/..."` stays refused.** Configs are committed, and trained models exist
  on one machine. The error names `use` instead. `use` works with or without `repo` and
  `revision`, which must still come together.
- **Older versions reject the new keys** (`[model] use`, `[train]`), and that breaks their
  `query`, `begin` and `record`. The docs say to upgrade every install before committing them.

**DD5: Train and compare on all tests; index only what is searched.**
- Background training uses scope `all`. Foreground keeps its `--all` flag.
- **Checked on 2026-12-22,** the-one at `c79bbc3c`:

  | Scope | Examples | Eval side |
  |---|---|---|
  | default (browser) | 10 | 8 cases, 2 keys |
  | `--all` | 27 | 15 cases, 4 keys |

  The default scope is below the minimum of 20. doodlebug has 26 examples and 3 eval keys.
- **Trade-off:** the comparison, and so the gate, describes all tests, not the browser tests
  the-one searches by default. The report and status name the scope.

**DD6: Background training is opt-in, and started from three places.**
- **The switch:** `[train] auto = true`, overridden by `DOODLEBUG_AUTO_TRAIN=1|0`. Default off.
  Never when `CI` is set. Linux only: elsewhere a no-op with a note.
- **The starters:** `dbug record`, `dbug query` and the MCP `search_tests`, after their answer is
  ready. The library never starts one, nor do `train`, `index`, `begin` or `status`.
- **The parent's work is cheap:** the switch, the project id, the state file and a lock. It
  imports no torch and reads no records. It never fails or changes the command's result.
- **The caller passes the project id in,** so `background.py` does not import `models`.
- **One waiting child per project,** through `background.py`'s lock and detached spawn. The child
  runs `dbug train --background STATE` with both auto switches off.
- **Training holds one lock per cache root,** so per machine and user, not per project: two CPU
  fits would need about 10 GB. Foreground `dbug train` takes it too, and is refused only while
  another training is running, not while one is waiting. A child that finds it taken keeps
  waiting, and checks memory again once it has it.
- **If its repository or config is gone,** the child exits, and that is not an attempt.
- **Leftovers of killed runs** (`.tmp-*` model directories, the fit's temporary directory) are
  removed under the training lock by the next training.

**DD7: When a training is due.**
- **Due:** at least 5 distinct (key, test id) usable failures not in the last attempt's set, and
  at least 24 hours since that attempt finished.
- **The source of truth is `<models>/<project>/last-train.json`:** when it finished, outcome,
  scope, and the failures seen, as hashes. Every training writes it, foreground too.
- **A foreground run counts as an attempt** only when it covered all tests with no `--until`.
  Otherwise it saw less than the background run would.
- **The count** comes from `measure.cases` in the child (0.08 s here: 23 pairs on the-one, 12 on
  doodlebug). It is checked before the wait and again after it.
- **Below 20 examples** the background run stops after building them, trains nothing, and counts
  as an attempt.
- **Not due:** the child exits, and no new one is started for 10 minutes. That time is kept in the
  background state file, apart from the attempt.
- **Failure or kill once training has begun** counts as an attempt (recorded as it begins), so a
  broken setup retries once a day, not on every search. Status shows the log.
- **Records come from the working tree that started it,** branch records included.

**DD8: Idle, busy and paused.**
- **The signal:** foreground CPU share from `/proc/stat`: user, system, irq and softirq over the
  total, leaving out `nice`, and minus the child's own system time (`getrusage`, children
  included). Linux counts low-priority user time as `nice` but not its system time.
- **Checked on this host:**
  - 10 processes at nice 19 moved the foreground share from 6.5% to 7.2%; five normal ones then
    raised it to 32%;
  - a real low-priority fit put 28% in `nice` and 4% of its own in system;
  - other work on the host, not visible as local processes, showed as about 60% before, during
    and after that fit. So the signal sees such load.
- **Start:** 10 one-minute samples in a row under 20%, no active run marker, and at least 8 GB
  `MemAvailable` (a CPU fit peaked at 5.1 GB). The child gives up after 12 hours of waiting; that
  is not an attempt.
- **Busy while working:** a run marker, or a 30-second sample at 40% or more, taken by a sampling
  thread. Work resumes after 2 minutes under 20% with no marker.
  - **During a fit:** the fit is dropped, its memory freed, and it restarts from the base when
    idle. Checked before each step, and raised as its own exception so the out-of-memory retry
    does not catch it.
  - **During encoding** (examples, indexing, scoring): it pauses before the next text. No cache
    transaction is open then.
  - **A run that has not finished 12 hours after it began** stops, as a failed attempt.
- **Run markers:** `dbug begin` writes one under the cache's `auto/runs/`, named by a hash of the
  state file's path; `dbug record --state` removes it. They are always written, because another
  project's training must see them, and they expire after 2 hours. doodlebug's pytest hook does
  the same through the library. A marker that cannot be written never fails the command.
- **Limits:** a light run that never calls `dbug begin`, a marked run longer than 2 hours, and
  load on the Windows side of WSL2 are not seen.

**DD9: Throttling.**
- nice 19 and `SCHED_IDLE` before torch starts its threads, half the cores, and
  `OMP_WAIT_POLICY=PASSIVE`.
- **Cache writes wait up to 30 seconds** in any training process (`bg_mod.CHILD_BUSY_TIMEOUT`), set
  process-wide like the pacer. At the default 0.2 seconds a concurrent search could push vectors
  into memory only, and the comparison would silently shrink. A search that meets the lock still
  answers at once, as today.
- **Encoding pauses through one hook,** `semantic.set_pacer`, called by `Model.encode` before each
  text. Only the background child sets it. This leaves `measure.measure`'s signature alone.
- **Device:** CUDA when available with at least 3 GB free, else the CPU. GPU use by other
  programs is seen only as memory.
- No CPU opt-in beyond `[train] auto`: the-one's CPU fits took 72 s and 147 s, under Flight 4's
  30-minute limit.

**DD10: The active model is never pruned.**
- `models.prune` gains `protect`, given the pointer's revision. Otherwise a run killed between
  saving and switching could leave the pointer's model third newest.
- If the pointer's model is deleted by hand, searches fall back to stock (DD3).

**DD11: What status and the reports show.**
- **`last-train.json`** (DD7) also holds the examples, the comparison's N, verdict, differences and
  interval, the gate, and any failure. Not the full report.
- **`dbug status` and `index_status`** gain `training`, additive to `doodlebug.status/1`:
  - `use`, the model searches use at this scope and revision, and the reason in words, DD3's
    fallback included;
  - the latest comparison and gate, such as "3 of 8 eval keys";
  - background: `off`, `idle`, `waiting`, `training`, `paused` or `cooling_down`, and the log.
    The child writes its phase to the state file; it is believed only while the lock is held. A
    foreground training shows as `training`.
- **`doodlebug.train/1`** gains `gate` and `switch`. Query output already names the model.
- Status stays read-only and loads no model.

### Prerequisites
- [x] **Base model** in the local hub cache (the example counts above encoded with it).
- [x] **the-one's plain clone** at `workspaces/rec/the-one`, at `c79bbc3c`, clean.
- [x] **Both projects have at least 20 examples** at scope `all`.
- [x] **The idle signal works on this host** (DD8).
- [x] **No download needed.** The installed `dbug` has CPU torch; the CUDA environment exists in
  `workspaces/gpu/`.
- [x] **Squawks 0015–0018 are done as a turnaround first.** 0015 matters most: this flight adds
  more training tests.
- [x] **Owner approval: one real background run on this machine** (Leg 3; given 2026-12-22). Low priority, up to
  about 5 GB of memory.
- [x] **Owner approval: upgrade the installed `dbug` from 0.5.0 to 0.7.0** (Leg 4; given
  2026-12-22). The MCP server
  and the-one's test runner both use it.

### Pre-Flight Checklist
- [x] All open questions resolved
- [x] Design decisions documented
- [x] Prerequisites verified
- [x] Validation approach defined
- [x] Legs defined

---

## In-Flight

### Technical Approach
1. **The switch** needs no background process, so it is built and tested first, with the tiny
   model: `active.py`, `use`, the engine's resolution and fallback, the gate, train's index and
   pointer steps, protected pruning, and status.
2. **Background training** adds to `background.py`: the train starter, the run markers, and the
   waiter as pure decisions over injected clock, sampler and marker inputs, so tests never sleep.
   `train.py` gains the stop check in the fit; `semantic.py` gains the pacer.
3. **The real run** uses a scratch `DOODLEBUG_CACHE` and a fresh throwaway clone of the-one, so the
   record it writes touches nothing kept. Its config, outside the clone, sets `[train] auto` and
   `use = "trained"`.
4. **Module rules** in CLAUDE.md and their AST tests change together:
   - `active.py` joins the importers of `models`; `engine`, `train`, `report`, `cli.py` and
     `mcp_server.py` may import `active`;
   - only `background.py` starts processes, and only `cli.py` and `mcp_server.py` ask it to;
   - `begin` and `record` may write run markers, but still never open the cache database.
5. **Tests never start a real child:** `tests/conftest.py` clears `DOODLEBUG_AUTO_TRAIN` and `CI`.
   The test pinning the old `local/` message changes with DD4.

### Checkpoints
- [x] With no pointer, the query, MCP, measure and train suites pass without weakened assertions.
- [x] With a pointer set, measure's stock row still ranks with the configured model.
- [x] A switch happens in one step: searches use the old model until the pointer moves.
- [x] The real background run waits, trains and switches, and writes only its test record to the
  throwaway clone.
- [x] The owner passes the HAT.

### Adaptation Criteria

**Divert if**:
- **A search during background training is over twice as slow** as on the idle machine (median of
  10). The throttle does not work as designed.
- **The real run cannot finish in 3 hours of idle time.** Re-plan what the background run scores.
- **`auto` would switch either project today.** That contradicts the counts above.

**Acceptable variations**:
- The idle and busy thresholds, if the real run shows they flap. Logged with the samples.
- Status field names.

### Legs

> **Note:** These are tentative suggestions, not commitments. Legs are planned and created one
> at a time as the flight progresses.

- [x] `model-switch` - `use`, `active.py`, the gate, the fallback, train's index and pointer
  steps, protected pruning, and status's model and comparison (DD1–DD4, DD10, DD11).
- [x] `background-training` - `[train] auto`, the starters, due and idle rules, run markers,
  pausing, throttling, and status's background state (DD5–DD9, DD11).
- [x] `real-run-and-release` - the measured background run on the-one's clone, docs and 0.7.0.
- [x] `hat-switch-and-background` - the owner reads status, sees a switch with
  `use = "trained"`, and goes back to stock; fixes inline.

---

## Post-Flight

### Completion Checklist
- [x] All legs completed
- [ ] Code merged
- [x] Tests passing
- [x] Documentation updated

### Verification
- `uv run pytest -m "not slow"`, the slow tier and ruff pass.
- **Nothing starts** when `[train] auto` is unset, under `CI`, or off Linux; `query` and the MCP
  search start one as `record` does; too few new failures starts no training (tests).
- **Real background run,** a throwaway clone of the-one, scratch cache, N and host load logged:
  - `dbug record` returns without waiting, and a second starter starts nothing;
  - the child runs at nice 19 and `SCHED_IDLE`, and ordinary CPU load alone holds it off;
  - it then trains, indexes and moves the pointer;
  - a run marker drops a fit and pauses indexing, and both resume;
  - search time is measured before and during training (10 each), the trained model's first-load
    hash included;
  - the clone gains only the expected record.
- **The three settings** on that result: `trained` uses the new model; `auto` uses stock and says
  "4 of 8 eval keys" (or the count then); `stock` uses stock. Each applies to the next search.
- `dbug status` and `index_status` print the same `training` section.
- README, `docs/interface.md`, CLAUDE.md and `dbug init`'s example config describe the switch, background training, its limits
  and the way back. The interface's Flight 5 placeholders are gone.
- The owner passes the HAT.
