# Flight Log: Measure

**Flight**: [Measure](flight.md)

## Summary
Spec approved by the owner on 2026-12-20. The flight is `ready`.

## Flight Director Notes

### 2026-12-20: planning
- **The owner's decisions:**
  - scoring in the package (`measure.py`, `dbug measure`);
  - diff and paths queries scored separately;
  - red-first failures reported apart;
  - a HAT at the end on a readable report.
- **Data at planning,** read with `dbug status`, read-only:
  - **the-one's clone at `83242553`:** 73 records, 41 usable failures (9 new, 32 existing),
    12 distinct tests, and only **3 keys**. Its latest flight's branch wrote 2 stored 0.4.0
    diffs (about 64 KB each), then 8 failing records went `over_budget` with traces only.
  - **doodlebug:** 54 records, 16 usable failures, 4 distinct tests.
- **Consequence:** statistically N is the number of changes, not failures, so intervals
  bootstrap over keys (DD2, DD5). A comparison is not supportable yet (DD7), and the report
  must say so plainly.
- **These are the first real 0.4.0 diffs** (Flight 2's waived H5). On a long branch, two 64 KB
  diffs fill the 160 KB per-key budget. Measure's coverage (DD8) reports how often a failure
  falls back to paths.

- **Design review, cycle 1** (Architect, Sonnet): **approve with changes**, with 4 high
  issues, all folded in:
  - "stock" could silently be keyword-only: vectors exist only after `engine.index(rev)`, and
    the refresh budget is 3 s. Measure now indexes each tree first, records `query.mode` per
    case, and keeps keyword-mode cases out of the stock row (DD6);
  - the paths query leaked the label (the failing test's own file), and diff queries drop test
    files. Test paths are now dropped from the paths query, `no_query` is counted, and the
    share of labels in the change is reported (DD3);
  - usable parity holds for entries before deduplication, not cases. There is now a shared
    predicate and a per-record reader (DD2);
  - intervals over 3 keys are meaningless: `MIN_KEYS = 8`, with per-key rows below it. The
    verdict is expected to read "small" (DD5, DD7).
- **Mediums folded in:**
  - unrankable labels are excluded from recall and reported as a share (DD4);
  - "bytes used" is replaced by `pieces` and a cap-hit flag, so the query path is unchanged
    (DD8);
  - the `budget`, `compact` and `background` arguments are pinned;
  - an `unknown` group.
- **Legs re-split by data model,** as the reviewer suggested: `cases`, `metric`,
  `rank-and-report`, then the HAT.
- **The changes are substantive,** so a second review cycle runs.

- **Design review, cycle 2** (Architect, Sonnet): **approve with changes**. All cycle-1 highs
  are resolved. Two new highs, both folded in:
  - a record's change is bound to one attempt by `Change.fingerprint`, so cases now pair by
    fingerprint (DD2);
  - verified flakes need the whole read, so usability is decided in two stages (collect,
    `finish()`, filter) with a shared check (DD2).
- **Mediums folded in:**
  - an integer budget of `max(25, 25%)` with *k* capped at N;
  - `refresh_budget=0` after `engine.index`, tree by tree, with exclusion reasons including
    partial vectors;
  - test paths from the manifest's `kind`, with `discover` as the fallback;
  - the 0.2.0 header paths through `path_ok`;
  - every per-case state in DD11;
  - the `--html` refusal checked against the measured repository;
  - `results` wrappers so measure never imports `runstate`.
- **The Flight Director's answers to its questions:**
  - cases deduplicate across records by (key, fingerprint), and an attempt with no fingerprint
    is its own case;
  - ranking uses `commit` whatever `against` is, and `against` is reported;
  - a diff `no_query` falls back to paths only when the non-test paths are non-empty.
- **Legs re-split** to keep the high-risk legs small: `cases`, `queries`, `metric`,
  `rank-and-report`, `html-docs-release`, then the HAT.
- **That was the second and final design cycle.** Remaining detail goes to each leg's own
  design review.

## Leg Progress

## Decisions

## Deviations

## Anomalies

## Session Notes
