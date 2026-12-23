# Squawk 0020: Keep a training run's cost in last-train.json

**Status**: open
**Type**: servicing
**Severity**: routine
**Reported**: 2026-12-23
**Completed**: —

## Report
`dbug train` computes its cost (seconds per phase, peak memory, load, device) for its report, but
`last-train.json` leaves it out. A background run has no reader for its report, so its cost is lost:
Flight 5's figures had to come from outside sampling. Write the existing `cost` section to the file.
Leave status and its schema as they are. Separating paused time from a fit's `seconds` is not part of
this.

From the [Flight 05 debrief](../missions/02-learn-from-test-runs/flights/05-switch-and-background/flight-debrief.md).

## Evidence
- `src/doodlebug/train.py:train`: `cost = {` is built just before `active.write_last_train(`, whose
  dictionary has no `cost`.
