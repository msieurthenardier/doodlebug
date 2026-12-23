# Squawk 0017: Pin prune's any-side retention rule with a test

**Status**: completed
**Type**: servicing
**Severity**: routine
**Reported**: 2026-12-22
**Completed**: 2026-12-22

## Report
`models.prune` keeps the newest `keep` models of each side, and a model survives while any side
keeps it. The docstring says so, but no test pins the case where one side would drop a model and
another keeps it. Add a test with three models: one saved as both `compare` and `shipped`, and
newer ones on one side only. Assert which revisions survive with `keep=1`.

From the [Flight 04 debrief](../missions/02-learn-from-test-runs/flights/04-train-and-compare/flight-debrief.md)
(Technical).

## Evidence
- `src/doodlebug/models.py:184`: `prune` ("a model survives while any side keeps it"), using
  `kept.update(m["revision"] for m in mine[:keep])` per side.
- `tests/test_models.py` covers prune's count and tombstones, but not a model shared across
  sides.

## Corrective Action
- `tests/test_models.py`:
  `test_prune_keeps_a_model_one_side_would_drop_while_another_keeps_it`. One model is saved as
  `compare` and `shipped`, with two newer `compare`-only models. With `keep=1` the shared model
  and the newest survive, and the middle one is removed. No source change.

The existing any-side test had no model that one side would drop and the other keep.

## Verification
The test passes. With `prune` changed to skip models that have two sides (a temporary edit,
reverted), it fails.

## Sign-Off
**Reviewer**: Reviewer agent (Sonnet), independent of the Developer
**Verdict**: confirmed
**Branch**: `squawk/turnaround-2026-12-22`
