# Flight Log: Train and compare

**Flight**: [Train and compare](flight.md)

## Summary
Spec approved by the owner on 2026-12-21. The flight is `ready`.

## Flight Director Notes

### 2026-12-21: planning
- **The owner's decisions:**
  - the mission's Flight 4 is split: no preference was stated, so the recommendation stands;
  - the suite: E now, C later;
  - training on both groups;
  - a plain torch loop;
  - the minimum of 20 gates the shipped model only;
  - a HAT at the end.
- **The red-first cause was checked, read-only,** over `dbug measure --keyword-only --all` JSON
  (0.5.0) and git:
  - **the-one** (clone `workspaces/rec/the-one`, fast-forwarded to `657a2323`, 127 records,
    29 cases, 5 keys): all 13 "absent at tree" labels are new test files, uncommitted at the
    run.
    - Every one is on main now, added by its key's squash merge (`8cec1e34`, `4c7f4e38`,
      `4b573043`).
    - Later recorded commits on the key do not hold them.
    - 11 of the 13 cases are `over_budget`, with traces only.
  - **doodlebug** (32 cases, 5 keys): all 17 are the same, in `tests/test_measure.py` (16) and
    `tests/test_render.py` (1).
  - **Consequence:** A is retired, and C cannot be rebuilt from today's stored diffs. That leads
    to E (DD2).
- **E was checked on the data before the spec** (debrief recommendation 2), with a throwaway
  script in the session scratchpad: the merge commit per key, the overlay from discovery at
  `M`.
  - the-one: 29 of 29 scorable (17 under 0.5.0); merges add 6, 10 and 16 tests.
  - doodlebug: 32 of 32 (15 under 0.5.0).
- **Data:** `dbug status` on the-one gives 75 usable failures (26 new, 49 existing) from 18
  distinct tests. The planning estimate is about 29 training examples on all records and about
  17 on the train side.
- **Design review, cycle 1** (Architect, Sonnet): **approve with changes**, with 4 high issues.
  All were folded in:
  - **The example count was not defined and did not reproduce.** Recomputed with
    `option_e2.py`:
    - the-one: 32 (case, label), **23 distinct (query, label)**, 19 (key, label);
    - doodlebug: 32, 17 and 7.

    DD6 takes distinct (query text, label id, label blob). The-one's shipped model clears 20
    (23), and doodlebug's does not (17).
  - **The overlay rule was inconsistent, and the first script took a whole-tree difference.**
    Now the overlay is the tests `M` itself added (`diff-tree M^1 M`, `--no-renames`), and `M`
    is the oldest first-parent add over all of a key's absent labels. Re-measured: the-one
    29 of 29 with every label rankable; doodlebug 32 of 32.
  - **The `stored` member source would be misread at five sites.** Moot: the `stored` source
    left with C (DD4). Overlay members are all `git`. `all_ids` is extended.
  - **Measure groups by tree.** It now indexes per suite (tree, `M`), and `queries_for` and the
    checks use the suite's ids (DD3).
  - **Mediums:**
    - the target is resolved in `cli.py` (measure never imports `runstate`);
    - `local/` loads through one resolver, with a re-hash on load, a `fetch` refusal and a
      config refusal until Flight 5;
    - the shared pooling function, plus an encoding-equality test;
    - `Cache.drop_vectors`;
    - per-run `RANKERS`, with `trained` handled like `stock`;
    - `tree_from` kept, `overlay` added, so the schema stays /1.
  - **Lows:** the DD5 digest semantics; the 0 and 1 example edges; re-indexing dominating the
    CPU cost; the CPU threshold tightened to 30 minutes.
  - **Eval-label overlap:** 1 of 7 eval label files on the-one is also a train label. The report
    counts it.
- **The owner deferred C** (storing tested test files) after the review. The flight is now
  3 legs plus the HAT.
- **Design review, cycle 2** (Architect, Sonnet): **approve with changes.** Every cycle-1 issue
  is resolved, and the data premise reproduced (the-one 29 of 29, 23 examples, 13 train and
  10 eval; doodlebug 32 of 32, 17). No new high issues. Folded in without a third cycle (the
  limit is two):
  - **The load check:** the SHA-256 is computed at train time. On load, the size and mtime are
    checked and the file is hashed once per process; `available()` never hashes (the search
    path loads per call).
  - **Anchors** are shaped by `semantic.query_pieces`, the best piece when there are several,
    so there is no train/serve mismatch. The example count is unchanged.
  - **Hard negatives** exclude the overlay tests: `M`'s other adds are on-topic siblings.
  - **Leg 2 was split** into `local-models` (with every page change for a third ranker) and
    `train`. The flight is now 4 legs plus the HAT.
  - **CLAUDE.md:** "only `cli.py` and `train.py` import `measure`", with an AST test. Only
    `train` calls `drop_vectors`.
  - **Lows:**
    - the project id is the sorted-first root commit, and a shallow clone is refused;
    - the encoding test uses `allclose` at atol 1e-4;
    - pruning goes through a tombstone rename;
    - a degraded cache skips the drop;
    - a root `M` is diffed against the empty tree;
    - `model_source` gains `"local"`;
    - `excluded_from_trained` is added;
    - the GPU venv never rewrites `uv.lock`.
