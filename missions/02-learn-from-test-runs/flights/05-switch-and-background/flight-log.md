# Flight Log: Switch and background

**Flight**: [Switch and background](flight.md)

## Summary
Spec approved by the owner on 2026-12-22. The flight is `ready`. Squawks 0015–0018 come first.

## Reconnaissance Report
Follow-ups from the [Flight 4 debrief](../04-train-and-compare/flight-debrief.md), checked at `ee9b7ba`.

| Item | Classification | Evidence | Recommendation |
|---|---|---|---|
| Split `measure.measure` | confirmed-live | `measure.py:1083` to the end of the file, 14 parameters | Defer to maintenance (owner agreed); mission Known Issues |
| Switch rule's minimum of 8 eval keys | confirmed-live | no switch exists | DD1 |
| Lift the `local/...` refusal | confirmed-live | `config.py` `parse` refuses it | Keep the refusal, reword it (DD4) |
| Collect approvals at planning | confirmed-live | process item | Two approvals listed in Prerequisites |
| Squawk 0015, faster train tests | confirmed-live | no shared fixture or `slow` mark in `test_train.py` | Turnaround first |
| Squawk 0016, hub-kernels guard | confirmed-live | no test calls `_kernels_enabled` | Turnaround first |
| Squawk 0017, prune's any-side rule | confirmed-live | the closest test (`test_models.py:415`) has no side that would drop the shared model | Turnaround first |
| Squawk 0018, cost-table provenance | confirmed-live | no digest in the table; "deterministic here" is unqualified | Turnaround first |

## Flight Director Notes

### 2026-12-22: planning
- **The owner accepted the recommendations** on the switch rule, background training, scope,
  config, HAT and follow-ups. The two approvals were not answered explicitly, so they stay open.
- **Current data** (read-only counts, `train.plan`): the-one at `c79bbc3c`, 147 records: 27
  examples at `all` and 10 at the default scope. doodlebug, 150 records: 26 examples.
- **Idle probe** (4 s samples, 20 cores): baseline foreground 6.5%; with 10 `SCHED_IDLE`, nice 19
  processes 7.2% (`nice` 49.2%); with 5 normal processes added 32.0%.
- **Cost of the project id:** `git rev-list --max-parents=0 HEAD` took 14 ms on the-one (983
  commits).
- **Design review** (Architect, Sonnet): **approve with changes**, 6 high issues. All were folded in:
  - H1, the trainer's own system time counts as foreground: subtracted (DD8);
  - H2, the index hook never fires when stock is complete: the fallback calls it (DD3);
  - H3, a search during training could drop vectors silently: longer cache waits, `saved` checked,
    and the gate fails on excluded cases (DD1, DD2, DD9);
  - H4, two projects could train at once: one training lock per machine and user (DD6);
  - H5, the attempt had no owner: `last-train.json` (DD7);
  - H6, the real run contradicted DD2 and would dirty the clone: a throwaway clone and
    `use = "trained"` (Verification).
  - Medium issues were folded in too. Branch records still count (DD7): `dbug train` already reads
    the working tree's records.
  - Not taken: splitting `background-training` into two legs. No human decision or hard-to-reverse
    step sits between the halves.
  - No second cycle: the fixes complete the decisions and replace none.
- **H1 was measured** with a real low-priority CPU fit (10 threads, at most 45 s): `nice` 28.4%, the
  fit's own system time 4.0%, foreground 51.1%. Foreground was 60.1% before and 59.2% after, from
  other work on the host, so the fit was not the cause.
- **The owner approved the spec, and both approvals** (2026-12-22): one real background run on this
  machine in Leg 3, and upgrading the installed `dbug` to 0.7.0 in Leg 4. The flight is `ready`.
