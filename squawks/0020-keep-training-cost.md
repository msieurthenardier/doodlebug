# Squawk 0020: Keep a training run's cost in last-train.json

**Status**: completed
**Type**: servicing
**Severity**: routine
**Reported**: 2026-12-23
**Completed**: 2026-12-23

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

## Corrective Action
`train.train` now passes the `cost` dictionary it already built for the report to
`active.write_last_train`, under `cost`. Nothing else changed: readers of the file take named keys
only (`engine._latest` lists what status prints), so status output and its schema are as before.
`write_attempt` keeps the file's other keys, so a later attempt does not drop the cost.

Files touched:
- `src/doodlebug/train.py`: one line.
- `docs/interface.md`: `cost` added to the description of `last-train.json`.
- `tests/test_active.py`, `test_train_judges_switches_and_records_and_status_says_so`: the file's
  `cost` equals the report's and holds the phase seconds, peak memory, load and device; status's
  `latest` has exactly its previous keys.

## Verification
- `DOODLEBUG_RECORD=0 uv run pytest tests/test_active.py tests/test_waiter.py -q`: 50 passed
  (the fit is replaced by a fake in this test; no real training was run for this squawk).

## Sign-Off
**Reviewer**: Reviewer agent (Sonnet), independent of the Developer
**Verdict**: confirmed
**Branch**: `squawk/turnaround-2026-12-23`
