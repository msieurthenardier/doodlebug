# Leg: hat-records-reach-main

**Status**: completed
**Flight**: [Record every run](../flight.md)
**Type**: HAT (human acceptance test, guided one step at a time)

## Objective
The owner sees real records, a red-first run included, reach `main` in both projects. `dbug
status` on `main` shows them (flight DD10).

## Context
- **the-one:** PR #442 merged as `e060aa96`. From then on, every run of `scripts/run-tests.sh`
  records, as long as `dbug` 0.2.0 or later is on PATH.
- **doodlebug:** its own pytest runs record into `test-records/`. That directory already holds two
  records on `main`.
- **What the Flight Director may not do:** no doodlebug run writes into the owner's checkout. The
  owner runs the-one's steps there, and the Flight Director reads results that are already
  committed or on GitHub.
- **Fixes:** a failure found here is fixed through the fix-vs-feature gate.

## Verification steps
1. **the-one: a recorded run.** On the owner's machine, in the-one at `main`, run one cheap
   unit file through the runner. The stderr shows a `dbug record` summary, and one new
   `.doodlebug/results/*.json` appears with `label`, `counts` and `state`.
2. **the-one: `dbug status`** shows that record in its `results` section.
3. **the-one: a red-first run on a real branch.** In the owner's or an agent's real work, a new
   test fails first. Its record has an entry with `new: true` and a stored diff in
   `.doodlebug/results/changes/`.
4. **the-one: the records reach `main`.** The branch commits `.doodlebug/results/` and merges.
   On `main`, `dbug status` counts the records, and the failure is usable.
5. **doodlebug: the same, on this flight's branch.** A red-first run here (a new failing test,
   then the fix), the records committed, and the PR merged. On `main`, `dbug status` shows
   them.
6. **The owner's verdict.** Is anything in the records surprising, missing or too big?

## Acceptance Criteria
- [x] Steps 1–6 pass, or a failure is fixed and the step passes again.
- [x] The flight log records each step's outcome.
