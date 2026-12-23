# Leg: real-run-and-release

**Status**: completed
**Flight**: [Switch and background](../flight.md)

## Objective
One real background run on a throwaway clone of the-one shows that training waits, gives way, trains,
indexes and switches as designed, with its cost measured; the docs then match what was seen, and the
version is 0.7.0.

## Context
- The owner approved this one run on this machine (2026-12-22): low priority, about 5 GB of memory.
- The flight's Verification section lists what to show; its Adaptation Criteria say when to divert.
- Everything lives in the session scratch directory: a fresh plain clone (`git clone` of
  `workspaces/rec/the-one`, which is itself never written to), a scratch `DOODLEBUG_CACHE`, a config
  outside the clone with `[train] auto = true` and `use = "trained"`, and all outputs. The real cache,
  the installed `dbug` and its MCP server are not touched.
- The-one's safety rules in doodlebug's `CLAUDE.md` apply: its tests run only through
  `scripts/run-tests.sh`, with `THE_ONE_TEST_NETNS=1` and `THE_ONE_TEST_HISTORY=0`, and never against
  ports 8484 or 8485.
- An earlier cold index of one model there took about 27 minutes on a loaded host, so expect the run
  to be long. Nothing else heavy runs on the host meanwhile, the test suite included.

## Acceptance Criteria

**The real run** (N, host load and times logged for each)
- [x] The starter is the-one's own runner: a small unit-test selection through `scripts/run-tests.sh`,
  with `DBUG` naming this branch's `dbug`. `dbug record` returns without waiting, and a second starter
  starts nothing.
- [x] The child runs at nice 19 and `SCHED_IDLE`. Ordinary CPU load alone holds it off, then it starts
  once idle by DD8's rule at its real thresholds.
- [x] A run marker drops a fit and pauses indexing, and both resume. The pointer and searches are
  unaffected throughout.
- [x] It trains, indexes and moves the pointer; the first search afterwards uses the new model.
- [x] Search time, 10 each, median and range: idle, during a fit, during indexing, and the first search
  with the new model (its weights are hashed on load). Under twice the idle median, or divert.
- [x] Reported: wall time by phase, idle and paused time, peak memory, and the idle signal's samples
  around the start.
- [x] `git status` in the clone shows only the expected record files; `workspaces/rec/the-one` and the
  real cache are unchanged (listing and sizes before and after; another session's own searches may
  change the real cache, so say what was seen).

**The three settings,** on that result, each applied to the next search
- [x] `trained` uses the new model; `auto` uses stock and gives the count of eval keys as the reason;
  `stock` uses stock. `dbug status` and the MCP `index_status` print the same `training` section.

**Release**
- [x] Docs corrected wherever the run differed from them, with the measured cost in
  `docs/interface.md`, labelled with its N, host and date. No Flight 5 placeholder remains there or in
  `CLAUDE.md`.
- [x] Version 0.7.0 in `src/doodlebug/__init__.py` and wherever the README names it.
- [x] Any code fix the run needed has a test, and the tests of the touched modules and ruff pass.

## Implementation Guidance
- **Tests and probes first, waiting last.** Do the load and second-starter checks while the child is
  still waiting; mark a run once during the first fit and once during indexing.
- **Start the watch as a background command** that logs samples, phases and process state to a file,
  and read the file; do not sit in a foreground sleep.
- **Leg 2's log entry** gives the state, lock, log and marker files and the log's line formats. Nothing has
  yet exercised the real `/proc/stat`, `getrusage` or `SCHED_IDLE` paths in a live child: check them on
  the first minutes of the log before waiting further.
- **Markers belong to a cache root.** Mark a run with `dbug begin` under the scratch cache, and clear it by
  removing that marker file or with `record --state` (which adds a record to the clone: count it).
- **A search during training must use the scratch cache,** or it measures nothing.
- **Load for the hold-off check** is a few normal-priority busy processes for a minute or two, stopped
  by their own pids.
- **If a threshold flaps,** log the samples and report before changing it: that is an allowed variation,
  but the change is the Flight Director's call.
- **Tagging and installing 0.7.0 are not part of this leg.**

---

## Post-Completion
Completion steps are Flight Control protocol, driven by the execution workflow.
