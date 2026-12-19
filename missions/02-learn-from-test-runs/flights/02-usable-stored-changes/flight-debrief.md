# Flight Debrief: Usable stored changes

**Date**: 2026-12-19
**Flight**: [Usable stored changes](flight.md)
**Status**: landed
**Duration**: 2026-12-19 - 2026-12-19 (one long session, legs 1-12)
**Legs Completed**: 12 of 12 (10 planned, 2 added at the HAT; H5 of the HAT waived)
**Plugin version**: mission-control 1.2.6

## Outcome Assessment

### Objectives Achieved
A stored change now holds what a training query needs, judged by the owner on real data.
- **Releases:** two, both tagged and installed on this machine.
  - **0.3.0:** legs 1-8.
  - **0.4.0:** legs 11-12, from the HAT.
- **0.3.0 (legs 1-8):**
  - the pure fill module `change.py`: tiers, a test reserve, equal shares and truncation;
  - withholding by name, size or secret, with a scan budget;
  - the manifest sidecar bound to its diff by hash;
  - `runstate/2`;
  - the target resolved in one place, from `--target`, `[results] target` or `origin/HEAD`;
  - lean `ran` lists (a tier plus its exceptions);
  - a per-key change budget (160 KB, soft);
  - a trace for records that store no diff.
- **0.4.0 (legs 11-12, from the HAT):**
  - `[results] exclude` keeps project data out of stored changes, counted as `excluded`;
  - unused room widens kept-whole source files, then test files, up to 32 KB, one git call per
    level, with the fill id unchanged.
- **the-one:**
  - targets `main` and excludes `evals/**` (PRs #448 and #449, merged by its owner);
  - 12 stale records were removed;
  - its query interface is unchanged (DD12, checked against 0.2.0, 0.3.0 and 0.4.0, with
    identical rankings).

### Mission Criteria Advanced
- **Every test run is recorded:**
  - **The rebuild part, met:** a failing run stores its change against the merge base, and a
    green run keeps a trace. The red-first run's stored diff applies cleanly to its base.
  - **The budget part, met:** a per-key budget, the trace and the lean `ran` lists. The replay of
    sortie 31 went from 479 KB to 90 KB, and stored diffs saved 61.9%.
- **The docs describe it, met:** `docs/interface.md`, `CLAUDE.md` and the scaffold cover the
  fill order, the cut, withholding, the target, `exclude` and widening.
- **Recording works on two real projects:** advanced. The-one now records 0.4.0 changes against
  `main`. Proof from real new the-one work is the waived H5, now a follow-up.

## What Went Well
- **The pure core.** `change.py` (fill, truncation, manifest, widening) has no process and no
  repository. A `fetch` callback keeps git in `runstate`. That made exact unit tests cheap, and
  legs 1-3 shipped without replanning.
- **Design reviews caught real faults before code.**
  - Leg 6's `cut` overlap, which would have produced silent false flakes.
  - The Leg 7 split.
  - Leg 12's per-level git call, which was exact where pure re-hunking could not be.
  - Leg 12's fill id: a new id would have broken 0.3.0 readers.
- **The HAT paid for itself.** In one sitting, the owner's look at real stored diffs found the
  two biggest quality gaps: eval fixtures took 24% of a diff, and small diffs used 9% of the
  room. Both shipped the same day.
- **Replays before the owner looks.** The Flight Director's check of the Leg 12 replays caught
  `CLAUDE.md` taking 19,923 of 23,975 B before the owner saw a page.
- **Consumer safety held throughout.**
  - Every the-one step ran in the plain clone, read-only where it should be, with before-and-after
    proof.
  - Nothing touched `~/projects/the-one`.
  - Scratch branches were never pushed.
  - `git apply --check` used only a temporary index.
- **Old readers kept working.** Real 0.2.0 and 0.3.0 code, run from `git archive`, read every new
  record shape: `stored`, `trace`, `tier_except`, `excluded` and widened diffs.

## What Could Be Improved

### Process
- **Raw output was unreadable.** The owner asked "how am I supposed to make sense of those
  files?" A diff plus a JSON manifest only became judgeable as the rendered HTML page
  (`scratchpad/hat/render.py`). A viewer should exist the moment a flight produces output a
  person judges.
- **Status messages were too long and dense** (the owner's friction answer). Keep updates to
  what changed, what is needed from the owner, and the next step.
- **A release mid-flight, then another.** 0.3.0 shipped before the HAT, and 0.4.0 followed the
  same day. The owner chose to keep the look at real output at the end of a flight, and to
  release again if needed. Recorded as the owner's preference, not a defect.
- **External acceptance steps cannot close inside the flight.** H5 needed new the-one work after
  the release, and the owner held that work until a usable iteration existed, so H5 was waived.
  Replays of real past changes were the practical substitute.

### Technical
- **Module size.** `results.py` is 2,693 lines and holds the types, read/write, budget policy,
  trace, `ran` encoding, summary and flakes. `runstate.py` is 1,724 lines. Both are candidates
  for a split.
- **Coupled constants with no single home:**
  - `CAP` 64 KB, `PER_FILE` 8 KB, `TEST_RESERVE` 20%;
  - `WIDEN_TO` 32 KB, tied to the about 30 KB a query reads;
  - `KEY_CHANGE_BUDGET` 160 KB, `MAX_SCAN`, `SCAN_BUDGET`, `MAX_MANIFEST`.

  Their reasons live in flight prose, not beside the code.
- **Widening is not recorded.** The fill id stays `tiers-shares/1`, so a stored diff depends on
  `WIDEN_TO` and `WIDEN_LEVELS` as well. Bump the id, with a per-file context field in the
  manifest, at the next incompatible change, not before.
- **Release coupling through config keys.** 0.2.0 refused `target`, and 0.3.0 refused
  `exclude`. Each new `[results]` key forces "install first, then the consumer PR". Worth a
  policy, for example warning on an unknown key instead of refusing it.
- **`.html` is `source`.** That is correct generically. The-one's fixtures are handled by
  `exclude`. A heavy kind or path share is not surfaced anywhere, so a project only learns of it
  by looking.

### Documentation
- **`CLAUDE.md`'s stored-change paragraph** is still one long run-on line in places. Split it
  into bullets.
- **No operator-facing note** says that doodlebug, not the project's agent, picks the stored
  diff, or what the size limits and fallbacks are. The owner had to ask.
- **DD2's wording in `flight.md`** (the minimum, and the one extra recency call) was corrected at
  this debrief.

## Test metrics
- **The full suite: 872 executions, 69.5 s wall** (Developer interview, N = 3 clean runs, no
  failures or flakes).
- **Earlier numbers:**
  - Mission 01 Flight 3: 32.7 s;
  - Flight 1: 61.0 s for 575 tests;
  - this flight: the fast suite at 49.4 s before Leg 5, 53.5 s at the legs 1-8 review, 63.7 s
    after Leg 12, and 59-61 s after the review's merge pass.
- **Growth by file, against Flight 1:**
  - `test_runstate.py`: +4.2 s, to 17.8 s;
  - `test_summary.py`: +3.6 s, to 5.7 s;
  - `test_query.py`: +1.2 s;
  - pure `test_change.py` (54 tests) is cheap.
- **The cause** is many mid-sized cases that each build a git repo, not one slow test. Nothing
  new takes over 1.2 s.
- **No test was made redundant** that the Developer could show. Truncation is tested both end to
  end (`test_runstate.py`) and purely (`test_change.py`). Trimming the end-to-end cases is the
  likeliest saving.

## Deviations and Lessons Learned

| Deviation | Reason | Standardize? |
|-----------|--------|--------------|
| Leg 6's near form applied unconditionally | A 3-file run of a 90-file tier stored 87 exceptions; caught at flight review | Yes: a space-saving encoding states "only if smaller" and tests the break-even point |
| Leg 7 split into `key-budget` and `trace` | Two mechanisms with separate failure modes | Yes: split a leg at design review when its parts fail independently |
| DD13 and DD14 added mid-flight from the HAT | They served the flight's objective, and the consumer was paused | Yes, when both hold; otherwise defer |
| DD14's first rule widened every kind level by level | One replay showed docs crowding out source | Yes: any new fill-like mechanism reuses DD2's tier order from the start |
| Per-level git calls instead of pure re-hunking | Git's function-context tails and `diff=` drivers cannot be reproduced exactly | Yes: store git's own output; keep the pure core for decisions |
| Fill id kept at `tiers-shares/1` | A new id fails 0.3.0's readers | Until the next incompatible change |
| the-one's PR text carried 0.2.0 history | The owner asked for today's facts only | Yes: consumer docs state the current requirement |
| HAT H5 waived | It needed real the-one work after the release; replays stood in | Plan replays of real past changes as the HAT's main evidence |

## Key Learnings
- **Look at real output with a readable view.** Unit tests and fitness checkpoints passed, yet
  the owner's first look found two gaps in minutes. The view, not the data, was the bottleneck.
- **Replays of real past changes are a fast, safe iteration loop.** Each round took minutes.
  `for_commit` or `capture` ran read-only in the plain clone, with nothing released and nothing
  in the consumer touched.
- **Budgets interact.** The 64 KB cap, the 160 KB per-key budget, `WIDEN_TO` and the query's
  about 30 KB are a hand-tuned set. Stored size is now bimodal: small changes about 18-32 KB,
  large ones up to 64 KB thinly. Measure should say how many bytes a query really uses before
  any of these move.

## Methodology Observations
- **A HAT with output that cannot be read as it comes** (`/mission-control:agentic-workflow`,
  Phase 2b interactive legs, plugin 1.2.6).
  - **What happened:** the skill guided the owner one step at a time to "open" files. The files
    were a raw unified diff and a JSON manifest.
  - **Expected:** the HAT leg design names the view the human will judge, or the Flight Director
    builds one first.
  - **The cost:** one confused round ("how am I supposed to make sense of those files?") and an
    ad-hoc renderer, built mid-HAT.
- **The fix-vs-feature gate worked as written** (`/mission-control:agentic-workflow`, Phase 2b,
  1.2.6).
  - **What happened:** two owner requests mid-HAT were classed as features and given scoped
    design reviews. Both reviews changed the design materially (high-severity issues, a fill-id
    break).
  - **The cost:** nothing beyond the reviews. They paid for themselves.
- **A flight whose PR merges before the flight lands** (`/mission-control:agentic-workflow`
  Phase 2d/3, and `/mission-control:flight-debrief` Phase 1 step 3, 1.2.6).
  - **What happened:** the release legs needed the flight PR merged (to tag), and then legs 9-12
    followed. That took three PRs (#6, #7, then a debrief branch) and one "fly both first"
    interruption of the debrief.
  - **Expected:** the workflow has a step for a release inside a flight, with the remaining legs
    on a follow-on branch.
  - **The cost:** extra branch and PR handling, and a paused debrief.
- **Crew model names in attribution** (`/mission-control:agentic-workflow`, crew prompts, 1.2.6).
  - **What happened:** a leg told the Developer to sign the consumer commit as "Opus 5.5". The
    Sonnet Developer corrected it to its own model.
  - **Expected:** crew prompts say "your own model's attribution line".
  - **The cost:** one deviation entry.

## Recommendations
1. **Give every judged output a readable view from day one.** For doodlebug, turn the HAT
   renderer (diff and manifest to one page, widened and truncated files marked) into a
   supported command. It would also be the operator-facing answer to "what did doodlebug
   store?"
2. **Write down the size constants and their dependencies,** in one table in `docs/interface.md`
   and a comment block in code. Before changing any value, have Measure report how many bytes a
   training query actually reads.
3. **Decide a policy for unknown config keys,** for example warning instead of refusing, so a
   new `[results]` key stops forcing an install-then-consumer-PR order.
4. **Split `results.py`** (types and IO, summary, flakes, trace and budget) as maintenance
   before the next flight that touches records.
5. **Hold the suite's time.** It is 69.5 s against 32.7 s two flights ago. Share prebuilt repos
   across the git-building `runstate` cases, or trim end-to-end truncation cases that
   `test_change.py` already covers.

## Action Items
- [ ] **Review the first real 0.4.0 stored diff** from the-one's next flight (the waived H5).
  Not logged: the owner will check it during that flight.
- [ ] **Turn the HAT renderer into a `dbug` command or script** (Recommendation 1). A sortie
  candidate: it adds behaviour.
- [ ] **A constants table** in `docs/interface.md`, plus a code comment (Recommendation 2).
  **Squawk 0009.**
- [ ] **Split `CLAUDE.md`'s stored-change paragraph into bullets.** **Squawk 0011.**
- [ ] **Policy for unknown config keys** (Recommendation 3). A design decision for a later
  flight.
- [ ] **Split `results.py`** (Recommendation 4). Maintenance.
- [ ] **Suite time** (Recommendation 5): share the repo fixtures in `test_runstate.py`.
  **Squawk 0010.**
- [ ] **From the-one's debrief, still open:**
  - ranking below the file level;
  - a version key in the query JSON;
  - telling a schema change apart from "not installed".

  For a later flight.
- [ ] **Housekeeping:** delete the clone's local `scratch/red-first` branch and its untracked
  HAT files; the owner may delete the-one's remote branch `doodlebug/exclude-evals`.
