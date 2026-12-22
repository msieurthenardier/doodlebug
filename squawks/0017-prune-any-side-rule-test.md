# Squawk 0017: Pin prune's any-side retention rule with a test

**Status**: open
**Type**: servicing
**Severity**: routine
**Reported**: 2026-12-22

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
