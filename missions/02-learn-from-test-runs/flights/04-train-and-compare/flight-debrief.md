# Flight Debrief: Train and compare

**Date**: 2026-12-22
**Flight**: [Train and compare](flight.md)
**Status**: landed
**Duration**: 2026-12-21 (spec merged, `50eef1b`) – 2026-12-22 (landed, `0bcbe3d`)
**Legs Completed**: 5 of 5
**Plugin version**: mission-control 1.2.6

## Outcome Assessment

### Objectives Achieved
- **`dbug train` (doodlebug 0.6.0):**
  - builds training examples from the results records;
  - trains a comparison model on the train side;
  - scores it against stock and keyword on the held-out eval side, on the same cases and
    suites (`score_side="eval"`);
  - trains the model that ships when there are at least 20 examples;
  - prunes old models;
  - reports `doodlebug.train/1`, with an HTML page (`--html`).
- **`dbug measure --model REV`** scores a stored model the same way. A comparison model is
  scored on the eval side only.
- **Red-first failures are now rankable** through the merged basis (option E): 29 of 29 cases on
  the-one and 39 of 39 on doodlebug, against 17 of 29 and 15 of 32 under 0.5.0.
  - `--until`, `case_ids` and `cases_digest` freeze an evaluation set.
  - `comparison_valid` was true in every real run.
- **What was measured** (eval side only; "small" means N is too low to support a claim):

  | Project | Eval side | Trained − stock recall @1% / 5% / 10% / 25% | Verdict |
  |---|---|---|---|
  | the-one | 12 cases, 2 keys | +0.542 / 0 / 0 / 0 | small |
  | doodlebug (`--until 2026-12-22T07:52:33Z`) | 32 cases, 3 keys | −0.031 / −0.156 / −0.031 / +0.031 | small |

  On the-one, the whole gain is one key's new tests (+1.00 over 7 pairs). The existing tests
  show 0. There is no confidence interval: the bootstrap needs 8 keys.
- **Cost** (DD11; the table is in `docs/interface.md`):
  - a fit takes 72–148 s on the CPU and 12–15 s on an RTX 4060 Laptop GPU;
  - the first run under a new model revision re-indexes every suite on the CPU: about 27
    minutes on the-one;
  - CPU fits were deterministic on this host, so a rerun reuses the vectors (391 s end to end).
- **The owner accepted the comparison page at the HAT** with no changes.

### Mission Criteria Advanced
- **Train a project-specific model from its own records and measure it against stock on held-out
  cases:** this is met, for comparison. Both projects have a measured, reproducible comparison.
  It is not yet significant (small N).
- **Switching searches to a trained model and background training** are Flight 5's ("Switch and
  background"). `[model] repo = "local/..."` is still refused by config.

## What Went Well
- **Real-data checks before the spec paid off.** The red-first cause check, `option_e2.py` and
  the example count (23 and 13) were planned on real records, and the real runs matched them
  exactly (29 of 29 rankable; 23 and 13 examples).
- **Design reviews on high-risk legs caught real defects before code existed:**
  - Leg 1: `case_ids` did not pin labels;
  - Leg 2: `drop_vectors` was not one transaction on an autocommit connection;
  - Leg 3: training memory of 10–17 GB without checkpointing, and suites that public functions
    could not reach.
- **Honest measurement held.** Every real run logged N, the host load and the basis counts. Both
  results are reported as "small". The Developer who found the train-side leak recomputed the
  eval side by hand, rather than reporting the pooled number.
- **Refactor equality tests.** Extracting `measure.suites` was proved by comparing reports from
  the old and new `measure.py`, with everything apart from timings equal. That pattern is worth
  keeping.
- **Layering stayed pinned.** AST tests and matching CLAUDE.md text now cover who may import
  `models`, `train`, `measure` and `measure_html`.
- **A short HAT** of six one-question steps. The owner reported no friction.

## What Could Be Improved

### Process
- **The held-out scoring was in the spec but not in the mechanism.**
  - DD10 step 4 and Leg 3's objective both said "score on the eval side". But DD10's mechanism
    ("reuses measure's run") scored every case, and no acceptance test asserted otherwise.
  - Two design reviews of Leg 3 looked at memory, suites and layering, and missed it. It
    surfaced only when the Leg 3 Developer read the real run. Fixing it made Leg 4 larger.
  - The owner chose to note this, not to add a rule.
- **An approval was asked mid-flight, and asked repeatedly.**
  - DD11 flagged the CUDA download as needing the owner's approval, but it was asked during
    execution, four times, while Legs 3–4 went ahead without it.
  - The GPU row then slipped to a follow-up after the flight review.
  - **The owner's preference:** collect every approval (downloads, installs) when the spec is
    approved.
- **Leg 4 was overloaded.** It held the held-out fix, both real runs, docs and the release, and
  later the GPU run and the hub-kernels fix as follow-ups.

### Technical
- **`measure.measure` is now about 540 lines with 14 parameters** (`measure.py` is 1,626 lines).
  - Rankers (Leg 2) and the scored side (Leg 4) were each added to the signature of one long
    function.
  - The `doodlebug.measure/1` report grew only by additions, so readers now need `.get` for
    `side` and `score_side`.
  - Split it into stages (select cases, suites, rank, score, assemble) before Flight 5 touches
    it, proved by the same equality test.
- **The CUDA fix depends on transformers' `USE_HUB_KERNELS` name**
  (`semantic.no_hub_kernels`). A rename would bring back the offline failure silently, and no
  automated test runs on CUDA.
- **Prune keeps a model while any of its sides retains it.** This is deliberate, but it is
  pinned neither by a test of the rule nor by the model docs.
- **`measure.records_dir`** exists only so `train` need not import `results`. It is a mild
  smell, accepted.

### Documentation
- **The model store's lifecycle** (retention, the any-side rule, revision prefixes) is spread
  across `interface.md` and docstrings.
- **The cost table** should name the `--until` and digest it used. doodlebug's own records grow
  with every pytest session.
- **CPU determinism held on one host with torch 2.11.** It is an observation, not a guarantee,
  and the docs should say so.

## Test Metrics
- **Quick tier** (`-m "not slow"`): 1,053 tests in 113 s, with no failures and no errors.
  Pytest's progress line showed 4 skipped and 1 xfail. It was one run, with no flakes seen.
- **Slow tier:** 2 tests passed in about 6 s, with the real model cached.
- **Trend:**

  | Flight | Tests | Quick tier |
  |---|---|---|
  | Flight 1 | 575 | 61 s |
  | Flight 2 | 872 | 60 s |
  | Flight 3 | 950 | 71 s |
  | Flight 4 | 1,053 | 113 s |

  This flight added about 100 tests and **about 40 s (+58%)**. Earlier flights added 3–10 s
  each.
- **Where it went:**
  - `tests/test_train.py`, new, takes 19.1 s. It has 37 tests, six of them at 1.3–3.4 s each,
    because each runs a real torch fit on the tiny model.
  - `tests/test_measure.py` went from about 6 s to 17.0 s, from the trained-ranker and
    eval-side runs.
  - `tests/test_models.py` (29 tests) takes 1.0 s.
  - `test_runstate.py` (16.4 s) and `test_semantic.py` (11.1 s) are unchanged.
- **The cheapest fix:** one module- or session-scoped trained-model fixture in `test_train.py`,
  instead of a fit per test, and the heaviest train and measure runs marked `slow`. No tests
  were made redundant. The CLI page test repeats a fit that other tests already exercise.

## Deviations and Lessons Learned

| Deviation | Reason | Standardize? |
|-----------|--------|--------------|
| Leg 1 applied the overlay only to cases with an absent label; the Flight Director overrode it to DD2 | The Developer's judgement call contradicted the spec | Yes: check judgement calls against the DDs at each landing |
| Gradient checkpointing, an OOM halving fallback, and non-diff anchors capped at 1024 tokens (Leg 3 review) | Batch 16 needed 10–17 GB of activations | Yes: a training DD states memory and steps per run, not only epochs and batch |
| 12 steps per fit, not 4 | Unique text in every role, plus shared hard-negative chunks, forced about 3 batches per epoch | No (correct); state derived step counts in the DD |
| The comparison scored every case until Leg 4 (`score_side` added) | DD10's "reuse measure's run" carried measure's every-case assumption | Noted only (owner's choice) |
| doodlebug had 25 examples, not 17, so its shipped model trained | doodlebug's own pytest records grow by design | Yes: specs check that both branches of a rule are tested, not a snapshot count |
| `USE_HUB_KERNELS` defaults to `NO` (a fix after the flight review) | On CUDA, transformers fetched hub kernels at `train()`, and the offline guard blocked it | Yes: a new device path gets a small smoke run under the guard before the cost leg |
| The GPU row was measured after the flight review | The approval was pending through Legs 3–4 | Yes: ask for approvals at spec approval |

## Key Learnings
- **Re-indexing, not training, is the cost.** A new revision costs a full CPU re-embed (about
  27 minutes on the-one, on a loaded host). A GPU shortens only the fit. Flight 5's background
  training should plan around the index, and reuse vectors when a revision repeats.
- **A device path is also an offline path.** The offline guard held on the CPU. A dependency
  behaved differently on CUDA. Running anything new on a device is a test of the offline rule.
- **Freezing gives comparability, not a stable N.** `--until` and the digest made the runs
  comparable. doodlebug's count still moved from 17 to 25 between planning and execution.
- **A held-out claim needs its own test.** "On the eval side" was a sentence in three places and
  a field nowhere until a real run exposed it. The paired test now pins it
  (`test_eval_side_paired_differences_use_only_eval_pairs`).
- **Small N is the binding constraint.** With 2–3 eval keys, the two projects' signs disagree.
  Flight 5's switch rule cannot rest on this comparison alone. It needs a minimum number of eval
  keys (the bootstrap's 8), or stock stays the default until one exists.

## Methodology Observations
- **Approvals were raised mid-flight instead of at planning** (`/mission-control:flight` Phase
  4–6 and `/mission-control:agentic-workflow` Phase 2; plugin 1.2.6).
  - **What happened:** the flight spec recorded "the owner is asked before the CUDA download"
    as a DD11 prerequisite, but no planning step collected the approval. During execution the
    Flight Director asked four times, across Legs 3–4, while autonomous work continued.
  - **Expected instead:** the flight skill's prerequisites check gathers every owner approval
    (downloads, installs, external effects) when the spec is approved.
  - **Cost:** the GPU row slipped past the flight review into a follow-up run. That follow-up
    found a real defect (the hub kernels), which then needed its own fix and review cycle after
    the "last autonomous leg". There were also repeated prompts to the owner.
  - **The owner's stated preference:** ask at flight planning.
- **Leg immutability pushed a spec defect into the next leg**
  (`/mission-control:agentic-workflow` Phase 2a "Legs are immutable once in-flight"; 2c; plugin
  1.2.6).
  - **What happened:** Leg 3 landed with the comparison not held out. The defect was against
    the flight's own DD10. Because Leg 3 was landed, the fix became Leg 4's first criterion.
  - **Expected:** this worked as designed, but the workflow gives no guidance for a landed
    leg's defect found before the flight review: a new leg, the next leg, or the review's fix
    loop. The Flight Director chose the next leg and logged why.
  - **Cost:** Leg 4 grew. There was no rework.
- **Design review cycles checked mechanisms, not statements of outcome**
  (`/mission-control:agentic-workflow` 2a, the "Review Leg Design" prompt; plugin 1.2.6).
  - **What happened:** two Developer reviews of Leg 3 checked memory, reachability and layering
    against the code, but neither traced "scored on the eval side" in the objective to a
    function and test.
  - **Expected:** the review prompt asks, for each sentence in the objective, which code and
    which acceptance test make it true.
  - **Cost:** one defect reached a real run, and Leg 4 grew. The owner chose not to add a
    project rule. It is recorded here for the sweep.
- **The follow-up work after the flight review had no named place in the workflow**
  (`/mission-control:agentic-workflow` Phase 2d/3; plugin 1.2.6).
  - **What happened:** the approved GPU run and its fix ran after the flight review had
    confirmed and the commit was made. The Flight Director ran a scoped Developer fix plus a
    scoped Reviewer, then a second commit, modelled on the squawk flow.
  - **Cost:** two extra spawns. It worked, but it was improvised.

## Recommendations
1. **Split `measure.measure` into stages before Flight 5 changes it** (select cases, suites,
   rank, score, assemble), proved by the old-against-new report equality test. Plan a
   `doodlebug.measure/2` when the next field is needed.
2. **Collect owner approvals at flight planning.** Downloads, installs and external effects are
   listed and approved with the spec, so no leg waits on one.
3. **Bring the quick tier back under about 75 s:**
   - one shared trained-model fixture in `tests/test_train.py`;
   - the heaviest train and measure runs marked `slow`.
4. **Flight 5's switch rule must not trust this comparison alone.** Require a minimum number of
   eval keys (8, the bootstrap's) before a trained model can replace stock, and plan the
   re-indexing cost, not the fit, as the cost of a switch.
5. **Guard the transformers coupling:** pin the `USE_HUB_KERNELS` behaviour with a test, and
   note it beside the transformers pin, so a rename surfaces on upgrade.

## Action Items
- [ ] [Squawk 0015](../../../../squawks/0015-faster-train-tests.md): one shared trained-model fixture in `tests/test_train.py`, with the
  heaviest runs marked `slow` (servicing).
- [ ] [Squawk 0016](../../../../squawks/0016-hub-kernels-coupling-guard.md): a version note beside the transformers pin for `USE_HUB_KERNELS`, and a
  test that `no_hub_kernels` runs before every model build (servicing).
- [ ] [Squawk 0017](../../../../squawks/0017-prune-any-side-rule-test.md): a test and a `models.py` docstring line pinning prune's any-side
  retention rule (servicing).
- [ ] [Squawk 0018](../../../../squawks/0018-cost-table-provenance.md): the cost table in `docs/interface.md` names the `--until` and digest of
  each row, and says CPU determinism was observed on one host only (servicing).
- [ ] Flight 5 planning: split `measure.measure` (recommendation 1). This is design work, not a
  squawk.
- [ ] Flight 5 planning: the switch rule's minimum eval keys, and lifting the
  `[model] repo = "local/..."` refusal.
