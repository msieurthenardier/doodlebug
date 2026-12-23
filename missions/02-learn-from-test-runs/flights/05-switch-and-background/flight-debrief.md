# Flight Debrief: Switch and background

**Date**: 2026-12-23
**Flight**: [Switch and background](flight.md)
**Status**: landed
**Duration**: 2026-12-22 (spec approved) - 2026-12-23 (landed)
**Legs Completed**: 4 of 4
**Plugin version**: 2.0.0

## Outcome
The objective was met: a trained model can reach its project's searches safely, training can run in the
background when a project opts in, and status explains both. Released in the branch as 0.7.0.

| Mission criterion | Result |
|---|---|
| Training never gets in the way | Met, on one real run: it waited, paused, dropped a fit and switched in one step. Searches took up to 1.87 times their idle median, under the limit of 2 |
| Each training says how it did | Met: the comparison, N, the verdict and the gate are in `dbug status` |
| The docs describe it | Met |

**What was not shown:** that a trained model ranks better. The real run's gate did not pass (4 of 8 eval
keys; recall difference +0.000 at 5% and 10%, 15 eval cases), so `auto` stays on stock. The switch was
shown with `use = "trained"`.

## Findings

### What worked
- **Design review before code, on the two high-risk legs,** found four high-severity faults: a deleted
  model silently moving searches to stock; a child respawned on every query; a cache wait that missed
  the comparison's own writes; and no test of the whole path.
- **The real run** exercised what tests only simulate (CPU readings, `SCHED_IDLE`, pausing), and found
  no defect in the child.
- **`active.py`, `pipeline/fallback.py` and `waiter.py`** are sound splits (Architect).

### Design
- **The gate accepts no gain.** DD1 asks for a recall difference of 0 or more, so the real run's
  +0.000 would pass with 8 keys. Either require a gain at one budget, or accept ties on purpose.
- **`auto` will not switch soon on the-one.** The eval side is the newest third of the cases, by whole
  keys, so it needs roughly twice today's failing keys (an estimate). No later flight should depend on
  an `auto` switch; estimate the date from how fast keys arrive.
- **A background switch indexes every test.** The run's own scoring leaves stock vectors for all tests,
  which meets DD2's 90% rule, so `all` was indexed (830 tests, not 267). This happens only when the
  switch indexes at all. Reading coverage before the scoring would fix it.
- **Scoring was the longest work, not indexing:** about 58 minutes against about 32, pauses left out.
  Scoring re-indexes old trees under each new model, so it grows with the records. Check it against the
  12-hour limit.
- **The gate cannot see an eval case that fails to index in both runs.** The log says a fix needs new
  report fields. A conservative one does not: fail on any `counts.skipped_tree_error`. Its cost is that
  one tree that can never be indexed would block the switch for good.
- **Peak memory was 5.8 GB, not about 5 GB.** The estimate came from a fit alone, not the whole process.
  The 8 GB start check covers it, but memory is not checked again when work resumes.
- **Search slowdown has little margin,** and only the smaller fit was timed (N = 1, 10 searches).
- **`--until` was missed in planning.** DD2 said foreground runs switch, and nobody asked what each flag
  should do; the flight review raised it. A run with `--until` still replaces status's latest comparison.

### Code
- **A run's cost is not kept.** `train` computes it, but `last-train.json` leaves it out, and a fit's
  `seconds` includes dropped attempts and pauses.
- **`engine.py` holds status wording** (`_training`, `_latest`), against its "entry points only" rule.
- **Growing pieces:** `background.py` is two features in one file (684 lines), and `train.train` has
  about 13 parameters. They belong with the deferred `measure.measure` split.
- **Model selection is on by default in `engine`,** so each new internal caller must remember
  `exact_model=True`.
- **The live readers have no automated test** (`waiter._reading`, `_memory`, the sampling thread). Only
  the one real run covered them.
- **`uv sync` misses a version change,** because the version is dynamic. One test failed until the
  package was reinstalled.

### Test metrics
One serial run per tier; no failures, skips or flakes. Load average before: 1.8 (quick), 2.3 (slow).

| Point | Tests | Quick tier |
|---|---|---|
| Flight 3 | 950 | 71 s |
| Flight 4 | 1,053 | 113 s |
| Squawk 0015 | 1,052 | 88 s |
| **Flight 5** | **1,102** | **113 s** |

- **This flight used up squawk 0015's whole saving** (+50 tests, +25 s), and its 75 s target is further
  away.
- **Two new files explain it:** `test_active.py` 14.7 s (20 tests) and `test_waiter.py` 11.8 s (30).
  Several of their tests each run a whole train, index and switch, and do not use `test_train.py`'s
  shared run. None is redundant.
- **Slow tier:** 5 passed in 13.9 s (2 in about 6 s at Flight 4; squawk 0015 moved three there).
- In four parallel parts, the whole suite takes about two minutes on a busy host.

## Methodology Observations
All with plugin 2.0.0.

- **An approval had no stated limit** (`/mission-control:flight`, prerequisites; `agentic-workflow` 2b).
  - **What happened:** the owner approved a real run "of about 5 GB". It used 5.8 GB, and the owner
    learned that afterwards.
  - **Expected:** an approval for a costly run states the bound that stops it, and the leg checks it.
  - **Cost:** none this time. Collecting approvals at planning, asked for in the Flight 4 debrief, worked.
- **The design review does not ask about existing options** (`agentic-workflow` 2a, "Review Leg Design").
  - **What happened:** a leg changed what `dbug train` does at its end, and neither the spec nor the
    review asked what that means for `--until`.
  - **Expected:** for a changed command, go through each of its existing flags.
  - **Cost:** one extra code change, review and full test run in the hands-on leg. The installed tool had
    already been upgraded, so it lacks the change.
- **"Non-blocking" covered real gaps against the design** (`agentic-workflow` 2d).
  - **What happened:** the review confirmed the flight, while four findings contradicted the spec (for
    example, a search that could fail). The skill says such issues alone start no new round; the Flight
    Director ran one anyway.
  - **Expected:** a finding that contradicts a design decision or criterion is blocking, or has its own
    class.
  - **Cost:** one more fix, review and test round; without it, three defects would have shipped.
- **A squawk batch as a flight's prerequisite has no branch guidance** (`squawk` complete 2 and 7;
  `agentic-workflow` Phase 1).
  - **What happened:** the flight was stacked on the unmerged squawk branch. After the squash merge it
    needed a rebase, a forced push and a new PR base.
  - **Expected:** the skills say whether to wait, stack, or put the squawks in the flight's PR.
  - **Cost:** a few minutes, and a merge order the owner had to follow.

## Action Items
Design work, for the next flight in this area:
- [ ] Decide whether the gate needs a gain, and what it does with a tree error (`skipped_tree_error`).
- [ ] Index at the switch only what was searched before the run's own scoring.
- [ ] Decide whether an `--until` run may replace status's latest comparison.
- [ ] Time searches during the largest fit, try fewer cores, and check memory again on resume.
- [ ] Add `background.py`, `train.train` and `engine.py`'s status wording to the deferred
  `measure.measure` split.

Release:
- [ ] After the merge: tag `v0.7.0`, and reinstall `dbug` from the tag (the installed copy lacks the
  `--until` change).

Logged as squawks:
- [ ] [Squawk 0020](../../../../squawks/0020-keep-training-cost.md): `last-train.json` keeps the run's cost, which `train` already computes.
- [ ] [Squawk 0021](../../../../squawks/0021-share-trained-run-in-new-tests.md): the heavy tests in `test_active.py` and `test_waiter.py` share a trained run.
- [ ] [Squawk 0022](../../../../squawks/0022-test-live-cpu-memory-readers.md): a test of `waiter`'s live CPU and memory readers.
- [ ] [Squawk 0023](../../../../squawks/0023-uv-sync-sees-version-change.md): `uv sync` rebuilds the package when the version file changes (`cache-keys` in `pyproject.toml`).
- [ ] [Squawk 0019](../../../../squawks/0019-remove-operator-paths.md): operator paths in ten tracked files (logged, open).
