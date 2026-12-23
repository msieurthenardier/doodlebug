# Leg: background-training

**Status**: completed
**Flight**: [Switch and background](../flight.md)

## Objective
With `[train] auto` on, a run or a search starts one low-priority process that waits until training is
due and the machine idle, then trains, indexes and switches through Leg 1's `dbug train` path. It gives
way to test runs and other work, and `dbug status` says what it is doing (DD5–DD9, and DD11's
background part).

## Context
Read DD5–DD9 and DD11 in the flight in full; they are the specification. Leg 1's flight-log entry
gives the functions and file shapes to build on. The real, measured run is Leg 3: no test here starts
a real child, sleeps, or trains for real except on the tiny model. These points settle what the DDs
leave open:

- **`last-train.json` keeps the attempt apart from the latest comparison.** A foreground run on the
  default scope or with `--until` updates the comparison and leaves the attempt as it was.
- **A killed attempt has a start and no finish;** the 24 hours then count from the start. A stamp in
  the future counts as expired, as in `background.cooldown_until`.
- **The fit's temporary directory moves under the project's models directory.** In the system temp
  directory it could belong to another cache root's live training, so removing leftovers there would
  not be safe under this cache root's lock.
- **Two signals:** the fit drop, caught in `fit`, and the 12-hour stop, caught only at the child's top
  level. **Both derive from `BaseException`,** so neither the out-of-memory retry nor any
  `except Exception` or `except DoodlebugError` on the way swallows it. `train._switch` has such a
  handler: a stop during indexing must end as a failed attempt, not as a failed switch.
- **Today `last-train.json` is written only by a run that completes.** Attempts are recorded from the
  start of training here, and a failed or killed one keeps the last comparison readable.
- **The log is appended to,** with a size cap, and holds a short summary, not the full report.
  Otherwise the next child that finds nothing due would erase the log of the last failure.

- **Turning the switch off stops a waiting child.** The parent records whether the config or the
  environment turned it on. A child started by the config re-reads it while waiting and exits, with no
  attempt, once `auto` is off. One started by the environment has only its pid to stop it.
- **The shared starter lives in `background.py`** (which starts the process) and takes the project id
  and config from its callers. `mcp_server.py` gets the project id through `active`. The due count is
  handed to the waiter as a callable.

## Acceptance Criteria

**The whole path**
- [x] One in-process test drives `train --background STATE` with injected clock, sampler, memory and
  markers and the fake fit from `test_active.py`: it waits, trains, indexes and switches. It asserts
  the phases written, the attempt, the moved pointer and the log's summary.

**Starting (DD6)**
- [x] `[train] auto` (a boolean, default false) and `DOODLEBUG_AUTO_TRAIN=1|0` (a bad value is an
  error, as `DOODLEBUG_AUTO_INDEX`) decide the switch. Nothing starts when it is off, when `CI` is
  set, or off Linux (a note, at most).
- [x] `dbug record`, `dbug query` and the MCP `search_tests` each ask once, after their answer is
  ready. `train`, `index`, `begin`, `status` and the library never do. Failure in the starter changes
  neither the output nor the exit status.
- [x] The parent imports no torch and reads no record: with the switch off it does no git call for
  this; with it on, the project id, the state file and a lock. `background.py` does not import
  `models`; the project id is passed in.
- [x] One waiting child per project and cache root: a second starter starts nothing. The child runs
  `dbug train --background STATE` detached, with both auto switches off, and the index child also has
  both off.
- [x] One training lock per cache root. A foreground `dbug train` is refused (exit 2, a clear message)
  while another training runs, and is not refused while a child only waits. A child that finds the
  lock taken keeps waiting, and re-checks memory and "due" once it has it.
- [x] A child whose repository or config is gone exits without an attempt. So does one whose base model
  is not available, checked before it waits.
- [x] No respawn loop: the parent stamps the start when it spawns, and none starts for 10 minutes after a
  child that ended without recording an attempt, however it ended (tested for a clean exit, a crash
  and a kill).
- [x] A bad `DOODLEBUG_AUTO_TRAIN` fails `query` and `mcp` up front; `record` still writes its record and
  adds a note.
- [x] Every holder of the training lock writes its project and pid beside it right after acquiring. The
  refusal message and status show the pid, and the docs say how to stop a child. `_prune` never
  removes the training lock. A status probe at the same instant does not make a foreground
  `dbug train` fail (the acquire is retried briefly).
- [x] The next training removes leftovers of killed runs (`.tmp-*`, `.tomb-*` and the fit's temporary
  directories) under the lock, and never touches a complete model.

**When it is due (DD5, DD7)**
- [x] Pure function, tested at the edges: at least 5 (key, test id) failures not in the last attempt's
  set, and at least 24 hours since it finished. The count is taken from `measure.cases`, before the
  wait and again after it.
- [x] Background training uses scope `all`. The attempt is recorded as training begins and completed at
  its end, in every outcome: trained, too few examples (nothing trained), failed, killed. If it
  cannot be recorded, nothing is trained.
- [x] Below 20 examples a background run returns after building them: no comparison fit, and the pointer
  and the last comparison are untouched.
- [x] Writing `last-train.json` keeps what the writer does not own: a comparison keeps the attempt, an
  attempt keeps the comparison. Status shows a failed attempt, and a file with only an attempt gives
  no empty `latest`.
- [x] A foreground run counts as an attempt only when it covered all tests with no `--until`.
- [x] Not due: the child exits and none starts for 10 minutes; giving up after 12 hours of waiting is not
  an attempt either. Both are kept in the state file only.

**Idle, busy, paused (DD8)**
- [x] Pure decisions over injected clock, sampler, marker and memory inputs, with tests for: the start
  rule (10 one-minute samples in a row under 20%, no marker, 8 GB available; one busy sample starts the
  count again); busy at 40% or a marker; resuming after 2 minutes under 20% with no marker.
- [x] The foreground share is computed from two `/proc/stat` readings and `getrusage` as DD8 says
  (`nice` and the child's own system time, children included, left out), tested on literal readings.
- [x] During a fit, busy drops the fit, frees its memory and restarts it from the base when idle; the
  out-of-memory retry does not catch it (tested on the tiny model, with a weakref: the dropped model
  is dead by the time the wait begins). During encoding it pauses before
  the next text, with no cache transaction open (tested: another connection can write meanwhile).
- [x] A run not finished 12 hours after it began stops as a failed attempt, from a fit and from a pause,
  during indexing too.
- [x] The 12-hour limits use monotonic time, and a CPU sample with no elapsed ticks is skipped.
- [x] After any stop or failure the pointer still names the previous model.

**Run markers (DD8)**
- [x] `dbug begin` writes one under `auto/runs/`, named by a hash of the state file's resolved path;
  `dbug record --state` removes it, even when recording fails. doodlebug's pytest hook does the same
  through the library, for every session but a collect-only one (recording off included), named from
  the repository root and pid, and removes it on every way out. They are written whatever the switch says, expire when their age is over 2 hours in either direction (this host's clock can step
  back), and a marker
  that cannot be written fails nothing. `begin` and `record` still never open the cache database.

**Throttle (DD9)**
- [x] The child sets nice 19 and `SCHED_IDLE` before torch is imported, and gets half the cores and
  `OMP_WAIT_POLICY=PASSIVE`.
- [x] In every training process, foreground too, every cache write waits at least `CHILD_BUSY_TIMEOUT`: a
  process-wide floor applied when the cache is opened, over any timeout the caller asked for. Tested
  through `engine.index(background=False)`, which measure uses and which passes 0.2 seconds
  explicitly. Queries keep 0.2 seconds.
- [x] The floor and the pacer are reset when the training call ends, so nothing in the same process
  inherits them.
- [x] `semantic.set_pacer` is called by `Model.encode` before each text; only the background child
  sets it. `measure.measure`'s signature is unchanged.
- [x] The background device is CUDA only when at least 3 GB of it is free, else the CPU (tested with
  a stub).

**Status (DD11)**
- [x] `training.background` in `dbug status` and `index_status` is `off`, `idle`, `waiting`, `training`,
  `paused` or `cooling_down`, with the log's path and when a cooldown ends. The phase in the state file
  is believed only while the lock is held. A foreground training of this project shows as `training`;
  another project's does not. Status stays read-only: it creates no file.

**Docs and rules**
- [x] README, `docs/interface.md`, the `dbug init` example and CLAUDE.md describe `[train] auto`, when
  it starts, waits and pauses, its cost and the limits DD8 lists, and that older versions reject
  `[train]`. CLAUDE.md's rules on processes and on what `begin` and `record` write change with their
  tests.
- [x] `tests/conftest.py` clears `DOODLEBUG_AUTO_TRAIN` and `CI`, and an autouse fixture
  makes the starter's spawn fail the test. The spawn is looked up at call time, so the fixture works.
  A test that runs `dbug` as a subprocess never turns the switch on without `CI=1`.
- [x] `uv run ruff check . && uv run ruff format --check .` pass, as do the tests of the touched
  modules.

## Implementation Guidance
- **A dropped fit is still held by its exception's traceback.** Leave the `except` clause and collect
  garbage before waiting.
- **Limits to document beside DD8's:** with scheduler autogroups on, nice 19 does not yield to other
  sessions; and the background index child runs at nice 10, so the idle signal does not see it.
- **Markers are cheap to look for, samples are not.** The sampling thread can look for markers every
  few seconds and take the CPU sample every 30; the fit's step check then only reads a flag.
- **`background._prune` walks `auto/`** and deletes by age; keep it off `auto/runs/` and off the
  training files' held locks.
- **A foreground training needs to say which project it is for,** because the lock is shared by all.
  Its record is believed only while the lock is held.
- **Keep `background.py` readable:** a second module for the waiter's decisions is fine if it starts no
  process and the layering tests name it.
- **`train.py` may not import `background`:** hand it the stop check and wait as plain callables.
- **Test time is a cost.** Almost everything here is a pure decision; one tiny-model test should
  cover the dropped and restarted fit.

---

## Post-Completion
Completion steps are Flight Control protocol, driven by the execution workflow.
