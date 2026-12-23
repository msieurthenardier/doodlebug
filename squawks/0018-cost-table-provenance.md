# Squawk 0018: Name each cost-table row's record set

**Status**: completed
**Type**: servicing
**Severity**: routine
**Reported**: 2026-12-22
**Completed**: 2026-12-22

## Report
The "Training cost" table in `docs/interface.md` gives measured rows for the-one (CPU and GPU)
and doodlebug. It does not name each row's `--until` or `cases_digest`, and doodlebug's own
records grow with every pytest session.
- Add both to each row, or a footnote: the-one `--all` with no `--until`, digest `521862cc…`;
  doodlebug `--until 2026-12-22T07:52:33Z`, digest `41b6585d…`.
- State that CPU fits were deterministic on one host with torch 2.11, which is an observation,
  not a guarantee.

From the [Flight 04 debrief](../missions/02-learn-from-test-runs/flights/04-train-and-compare/flight-debrief.md)
(Documentation).

## Evidence
- `docs/interface.md`: the "Training cost" paragraph and table (about line 1189).
- The flight log's Leg 4 entry and the "Leg 4 follow-up: GPU cost" entry carry the runs' JSON
  paths. `cases_digest` is in each report.

## Corrective Action
- `docs/interface.md`, "Training cost": a list under the table gives each row's `--until` and
  `cases_digest`, and says the digest also depends on the target branch. The determinism sentence
  now reads as an observation on one host with torch 2.11, not a guarantee (the paragraph is
  re-wrapped).

The commits named (`657a2323` in the-one's clone, `50eef1b` here) are included because without
them the digests do not reproduce.

## Verification
Both digests were recomputed with `dbug measure --keyword-only` in scratch clones:

- **the-one:** `--all` at `657a2323` gives `521862cc…`, 29 scored cases and 12 on the eval side,
  as the flight log records. The working clone has since moved and now gives another digest.
  The flight log records the digest for the Leg 3 and keyword-only runs, not for the Leg 4 CPU
  and GPU rows. Those rest on this squawk's report; the log shows the same revisions for Leg 4's
  CPU run and the same eval-side results for both.
- **doodlebug:** `--until 2026-12-22T07:52:33Z` with `origin/main` at `50eef1b` gives
  `41b6585d…`, which is not in the flight log: it rests on this squawk's report and this
  recomputation. It gives 41 scored cases and 32 on the eval side. With today's `main` the same `--until`
  gives `30873189…` and 43 cases.

## Sign-Off
**Reviewer**: Reviewer agent (Sonnet), independent of the Developer
**Verdict**: confirmed
**Branch**: `squawk/turnaround-2026-12-22`
