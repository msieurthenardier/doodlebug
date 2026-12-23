# Leg: hat-switch-and-background

**Status**: completed
**Flight**: [Switch and background](../flight.md)

## Objective
The owner checks, by hand, that status explains itself, that searches switch to the trained model,
and that going back to stock works. Interactive: fixes are made inline.

## Context
- It uses Leg 3's scratch clone, cache and config, with `DOODLEBUG_AUTO_TRAIN=0`, so no training starts.
- The gate did not pass (4 of 8 eval keys), so `use = "auto"` stays on stock; the switch is shown
  with `use = "trained"`.

## Acceptance Criteria
- [x] From `dbug status` alone, the owner can say which model searches use, why, and how the last
  training did.
- [x] With `use = "trained"`, a query's report names the trained model.
- [x] With `use = "stock"`, the next query names the stock model.
- [x] With `use = "auto"`, status says why the trained model is not used.
- [x] The owner decides whether a foreground `dbug train --until T` may move the pointer.
- [x] The installed `dbug` is 0.7.0, and it answers a query and `index_status` (approved
  2026-12-22). Sessions with the old MCP server running are restarted afterwards.

## Verification Steps
Batch 1: status, then one query per setting, in the scratch clone. Batch 2: the upgrade, then
`dbug --version`, one query and the MCP `index_status`.
