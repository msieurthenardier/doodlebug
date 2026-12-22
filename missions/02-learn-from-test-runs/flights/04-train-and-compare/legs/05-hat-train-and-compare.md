# Leg: hat-train-and-compare

**Status**: completed
**Flight**: [Train and compare](../flight.md)

## Objective
The owner reads the-one's comparison page from `dbug train` and accepts it, or asks for fixes.
Look-and-feel fixes are made inline. A request that adds behaviour goes through a scoped design
review first.

## Context
- **The page:** `dbug train --repo workspaces/rec/the-one --all --device cpu --html ...`, from
  Leg 4 (scratchpad `f4/leg4/the-one-cpu.html`).
- **The comparison is scored on the eval side:** 12 cases from 2 keys. The verdict is "small".
- **The owner's standing preference:** standard terms, glossed; a readable view of judged
  output.

## Acceptance Criteria (verification steps, one at a time)
- [x] **1.** The Training section is clear. It covers:
  - examples per set;
  - the minimum of 20;
  - both models' revisions;
  - the overlap;
  - the cost.
- [x] **2.** The "Scored on the eval side" sentence and the side column make it clear which
  cases count.
- [x] **3.** The summary tables and the trained-minus-stock section read correctly.
  - The trained row is glossed.
  - The +0.542 at 1% is shown, with N and no overclaim.
- [x] **4.** The verdict explains "small" and what would make it "supported".
- [x] **5.** The case rows are usable: the basis (commit or merged), the side, and the ranks
  per ranker.
- [x] **6.** The owner accepts the page, or the fixes requested are made and re-checked.

## Files Affected
- `src/doodlebug/measure_html.py`, only if fixes are requested.
- The flight log.
