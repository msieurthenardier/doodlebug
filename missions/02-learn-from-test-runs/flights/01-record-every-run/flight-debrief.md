# Flight Debrief: Record every run

**Date**: 2026-12-18
**Flight**: [Record every run](flight.md)
**Status**: landed
**Duration**: 2026-12-17 (planning) to 2026-12-18 (landed)
**Legs Completed**: 6 of 6 (`record-format-v2`, `run-state-and-change`, `flakes-and-status`,
`record-doodlebug-runs`, `the-one-recording`, `hat-records-reach-main`)
**Plugin version**: mission-control 1.2.6

**Where the code is.**
- doodlebug PR #2 (`2d64bd8`): Legs 1–4, plus `run.label`, `run.selection` and counts.
- Release `v0.2.0` (`e81d907`).
- doodlebug PR #3 (`97815c7`): Leg 5 and 6 progress, and squawk 0006.
- the-one PR #442 (`e060aa96`): the runner hook.
- the-one PR #443 (`8cec1e34`): the first records on the-one's `main`.

**Inputs to this debrief.**
- A Developer interview, which ran the full suite.
- An Architect design review.
- Two questions to the owner.
- The Flight Director's own check of the four diffs stored in the-one.

## Outcome Assessment

### Objectives Achieved

Every run of the tests in both projects now leaves a record, green or red, local or CI. The
records reach `main` with the branch that made them.

- **Format.** `doodlebug.record/2` stores:
  - what ran, per attempt (`ran`: tier or ids, `complete`, `partial`);
  - outcomes and counts;
  - the tested state's fingerprint, captured without writing to `.git` (a test checks this);
  - a `new` flag per failure;
  - a run label and the selecting arguments.

  Version 1 files are still read.
- **Flakes need no tagging.** `results.derive_flakes` marks a flake only from a pass and a fail
  of the same test at the same attempt fingerprint.
- **`dbug status`** (and MCP `index_status`, with identical output) reports a `results` section:
  records, usable failures, changes, and verified flakes.
- **doodlebug records itself.** Every pytest session writes to the committed `test-records/`,
  through `tests/recording.py`.
- **the-one records every run of `scripts/run-tests.sh`** (PR #442).
  - Lane children don't record.
  - `--complete` is set only for an unfiltered run on both engines.
  - A failure in doodlebug never changes the runner's exit status.
- **Real use.** the-one's own Mission 41 flight produced 18 records and 4 stored diffs, and they
  reached its `main`:
  - 2 full runs (14,894 and 5,582 cases) and 16 selected runs;
  - 1 red-first run with a `new: true` failure;
  - 0 unmapped cases.

  The owner's verdict: "records look good, cap is concerning."

### Mission Criteria Advanced

| Criterion (Mission 02) | Status after this flight | Evidence |
|---|---|---|
| Every test run is recorded: what ran, outcome per attempt | **met** | All 18 the-one runs and every doodlebug session wrote a record; counts match JUnit, 0 unmapped |
| …including red-first runs | **met** | the-one run `…130436z` (`new: true`, diff stored); doodlebug squawk 0006 red run (`new: true`, 30 KB diff) |
| …verified flakes without tagging | **met in code, not yet seen live** | `derive_flakes` with per-attempt fingerprints; 0 verified flakes so far (none expected yet) |
| …enough kept to rebuild the change after a squash merge | **not met in practice** | None of the 4 diffs stored in the-one holds a source or test file (see Technical). The format and the store work, but the content is the wrong part of the change. |
| …no added step, no change to how tests run | **met** | Hook and runner record silently; errors are one stderr line |
| …within a file budget | **met** | Records 1.5–5.4 KB (selected, budget 8 KB) and 17–27 KB (full, budget 64 KB); diffs 25–65 KB (cap 64 KB); 318 KB for the whole the-one flight |
| Recording works on two real projects, committed, reaches main | **met** | doodlebug `main` (5 records at close) and the-one `main` (18 records, PR #443) |

The flight's first "Contributing to Criteria" item is therefore only partly met. The flight lands
with that gap on record. Closing it is the new Flight 2, before Measure (now Flight 3) reads the
stored changes.

## What Went Well

- **The design review caught real defects before any code was written.** Two Architect cycles on
  the flight, and two Developer cycles on Leg 2, raised 4 high and 8 medium issues. They
  included:
  - the fast path losing staged-only changes;
  - symlinks being followed;
  - split index writing into `.git`;
  - run artifacts making every run look changed.

  None of these reached the code.
- **The `.git`-untouched guarantee held under test and in real use.** A byte-for-byte comparison
  of `.git` brackets `begin` and `record`. The owner's the-one checkout was unchanged before and
  after Leg 5 (85 dirty files, the same HEAD).
- **The flight review found the subtle bugs:**
  - a partial rerun counting as a pass for the whole file (fixed with `complete` and `partial`);
  - a later fixed attempt being called a flake (fixed with per-attempt fingerprints);
  - a privacy leak in `run.selection` (absolute paths, `--cov-report` targets), fixed with an
    allowlist.
- **Module seams stayed clean** (confirmed by the Architect):
  - `runstate` imports only `git`, `config`, `discover` and `errors`;
  - `report.py` is the single join between the cache and the records;
  - `git.run` takes an allowlist of environment variables and kills the whole process group on
    timeout.
- **Working in a plain clone of the consumer** (`workspaces/rec/the-one`) let the Flight
  Director run the-one's steps without touching the owner's checkout, which another session was
  using.
- **Sizes came in under budget** on real runs, at load average 20–30:
  - `begin` took 0.7–3.2 s and `record` 0.6–0.9 s, against the 10 s divert limit;
  - records and diffs stayed within DD2.

## What Could Be Improved

### Process

- **"Diff stored" was a checkpoint; "diff usable" was not.** Every checkpoint asked whether a
  diff exists, none asked what is in it. The evidence was there at Leg 4: doodlebug's own stored
  diffs kept `flight.md` and withheld planning files. A one-line check on the first real record
  would have caught the problem at Leg 5, a day earlier: does the diff contain any source or test
  file? For any stored artifact meant for later training, add a content-quality check to the
  checkpoints, not just a presence check.
- **The leg specs were long** (Leg 2 is 583 lines), and the two behaviours that hurt were in
  none of them:
  - the cap's fill order;
  - stop-at-first-overflow.

  Long specs still left the important edge unstated.
- **Prerequisites missed how the consumer is set up:**
  - whether the-one's hook resolves a merge base (it passes no `--target`);
  - what a typical working tree holds (mostly planning markdown).

  Both were findable at Leg 5 design.
- **The HAT steps depended on another session's work** (steps 3–4). That worked, but the flight
  waited on the-one's Mission 41. Steps 3–4 could be satisfied only by real work, which was the
  point; it is still worth saying so up front in a HAT leg.

### Technical

- **The stored diff misses what training needs.** The Flight Director checked the `diff --git`
  headers of the-one's 4 stored diffs:

  | Diff | Kept | Withheld | Cut |
  |---|---|---|---|
  | `f318bbd6…` 64.9 KB (red-first) | `CLAUDE.md`, `evals/baselines/m41-subagents.json` (57 KB) | 14 | 131 |
  | `377a1018…` 25.3 KB | a mission leg and a sortie flight log | 4 | 5 |
  | `8dbefa00…` 32.4 KB | the same plus `mission.md` | 5 | 11 |
  | `f3849ce5…` 33.1 KB | the same three | 5 | 11 |

  There are four causes, all in `runstate._finish` and the hook:
  1. **Order.** The sort key is `(p in test_paths, p)`, and every non-test file counts as "code",
     so planning prose, docs and data sort ahead of `src/`. Uppercase sorts first, which is why
     `CLAUDE.md` leads.
  2. **Stop at first overflow.** The `full` latch is one-way, so once one file does not fit,
     every later file is cut, even small ones. Three of the diffs are 25–33 KB, half the cap,
     because the next file did not fit.
  3. **The per-file limit equals the whole cap** (`MAX_DIFF`), so one 57 KB generated file can
     fill it alone.
  4. **No base.** the-one's hook passes no `--target`, so every diff is taken against HEAD
     (`against: head`, `base: null`). That leaves out everything already committed on the
     branch. On a flight branch that commits as it goes, that is most of the code.
- **Withholding is not observable.** 14, 4, 5 and 5 files were withheld. Paths are never named,
  correctly, but nothing records which rule fired: deny list, oversize, or secret pattern. The
  owner named "too many withheld" as one of the two concerns, together with "lost training
  signal".
- **Carried debt:**
  - **`change` and `state` can drift apart.** After a later failing attempt, they can describe
    different states (reviewer note, still untested). Training must decide which one it uses.
  - **Large modules.** `runstate.py` is 1,292 lines and `results.py` changed by about 1,100
    lines. `_build_diff` has several early-return paths.
  - **One leftover path.** A scratch path remains inside doodlebug's own stored diff from
    squawk 0006. It cannot be edited, because the file name is its hash.

### Documentation

- `docs/interface.md` does not say that `cut` is a prefix count after the first overflow, nor
  that "code" means every non-test file.
- Nothing tells a consumer to pass `--target` (or set one) so the diff covers the whole branch.

## Test Metrics

- **Full suite** on branch `flight/01-debrief`: 575 tests, all passed, 61.0 s wall time. `ruff
  check` and `ruff format --check` are clean (115 files). No flakes in this run (N = 1). The run
  wrote `test-records/branch-flight-01-debrief-…c6eb9c1d.json`.
- **Against earlier debriefs:** Mission 01 Flight 3 reported 32.7 s once host load dropped, and
  Sortie 01 reported no change. So this flight roughly **doubled** the suite (+28 s). Earlier
  debriefs gave totals only, so this one sets the first per-file baseline:

  | File | s | Note |
  |---|---|---|
  | `test_runstate.py` | 13.6 | new; builds real git repos per case, plus the `.git` byte checks |
  | `test_semantic.py` | 12.5 | unchanged |
  | `test_background.py` | 8.6 | unchanged |
  | `test_query.py` | 7.4 | unchanged |
  | `test_results.py` | 4.6 | +~425 lines this flight |
  | `test_speed.py` | 2.3 | |
  | `test_summary.py` | 2.1 | new |
  | `test_mcp_server.py` | 1.8 | |
  | `test_recording.py` | 1.6 | new; pytest-in-pytest |
  | `test_junit.py` | 1.5 | |

  The new and grown files account for about 22 s of the 28 s.
- **The slowest single tests predate this flight:**
  - `test_semantic.py::test_cli_index_status_query_offline_with_empty_stderr` (6.0 s), already
    the subject of an earlier squawk;
  - `test_background.py::test_real_detached_build_completes` (3.6 s).
- **Redundant tests: none of real cost.** Two items cost no measurable time, so they are noted
  only:
  - `test_render.py::test_cli_uses_the_same_function` overlaps the CLI and MCP parity check;
  - squawk 0006's duplicate assert.

## Deviations and Lessons Learned

| Deviation | Reason | Standardize? |
|---|---|---|
| Diffs stored only for failing runs (DD4 amended after Leg 4) | ~57 KB per dirty green run; green runs need no training query | yes |
| `ran.complete` and `ran.partial` added (flight review) | a partial rerun was counting as a pass for the whole file | yes |
| `run.label`, `run.selection` and counts added after Leg 4 (owner question: "how do we know which runs are which?") | a record must say who ran it and what was selected | yes |
| `run.selection` changed to an allowlist, with repository-relative paths | a privacy leak found in review | yes: any recorded argv is allowlisted |
| HAT steps run in a plain clone, at the owner's request | the owner's checkout was in use by another session | yes |
| Step 5 done through a real squawk (0006), test-first | the owner chose a real fix over a contrived one | yes |
| `--complete` also requires every lane rc to be 0 or 1 (Leg 5) | a crashed lane must not count as complete | yes |

## Key Learnings

- **What a capped store keeps is a design decision.** DD4 used one 64 KB number for two
  purposes, repository size and training value. It also assumed "non-test = code". Real working
  trees are full of prose and generated data, and a cap that fills in path order keeps the wrong
  files. A capped store needs four things:
  - an order chosen for the reader;
  - skip-and-continue instead of stop;
  - a per-file limit well below the total;
  - a manifest of what was dropped.
- **"Local runs diff against HEAD" was treated as the fallback, but it is the normal case.** In
  the-one it was the only case seen. The training query for a red-first run needs the branch's
  committed work as well as the uncommitted work.
- **Real use beats fixtures for data quality.** Every unit test passed, and the size budget held,
  but the content was only judged when someone opened a real stored diff. Look at real output
  early.
- **Records from a real flight are small and cheap.** 318 KB for 18 runs. The Architect projects
  about 3 MB a year for the-one at about 10 flights a year (an estimate, not a measurement).
  DD2's budget and committing records with the branch hold.

## Methodology Observations

Recorded, not judged. One flight cannot tell a defect from a bad afternoon. Plugin version
1.2.6.

1. **Checkpoints check that an artifact exists, not that it is fit for use.**
   - **Where:** `/mission-control:flight` (checkpoints and verification) and
     `/mission-control:agentic-workflow` (Phase 2a leg design; acceptance criteria).
   - **What happened:** the checkpoint "a red-first run is recorded and mapped, with its diff
     stored" passed. Nobody was prompted to ask whether the stored diff would serve its
     downstream consumer, the training query that Measure (now Flight 3) builds. The warning signs were in the flight log
     at Leg 4, where doodlebug's own diffs kept planning files.
   - **Expected:** when a flight produces data that a later flight consumes, the flight skill
     asks for one fitness criterion per artifact, checked on real output, much as the
     observability audit asks "can the apparatus observe?".
   - **Cost:** the gap was found only at the HAT. Measure now needs a corrective flight first (the new Flight 2),
     and the first real flight's diffs (4 failures) cannot be used for training.
2. **A HAT step can depend on work outside the flight.**
   - **Where:** `/mission-control:agentic-workflow`, interactive and HAT legs.
   - **What happened:** steps 3–4 could pass only when another project's flight committed its
     records and merged. The leg stayed in flight for most of a day, waiting, with no prompt to
     mark the dependency.
   - **Cost:** small (waiting only), so this may be a local lesson rather than a methodology
     issue. Recorded for the sweep.

## Recommendations

1. **Critical: a new Flight 2, before Measure, to make the stored change usable.** The fixes, all in
   `runstate._finish` and the record:
   - classify paths as source, test, or other;
   - fill source first, preferring files near the failing tests, then tests, then other; smallest
     first within a group;
   - skip and continue instead of the one-way `full` latch;
   - a per-file limit well below the 64 KB total;
   - a manifest of cut, non-withheld files: path, status, lines added and removed. Naming them is
     acceptable, since their content already passed the deny list and the secret scan;
   - withheld counts per reason (`name`, `size`, `secret`) and per kind (test, source, other),
     never per path;
   - a default target, so local runs diff against the merge base. Either `dbug` infers the
     repository's default branch, or a `[results] target` setting, or the-one's hook passes
     `--target main`; Flight 2 decides which;
   - document `cut` and the order in `docs/interface.md`.

   These fit `record/2` as optional fields, so no version bump. Raise the 64 KB cap only if a
   measurement after the fix calls for it. Compression stays a later option.
2. **Important: Measure (now Flight 3) adds a coverage measure.**
   - For each usable failure, measure the share of the change's files whose content survived,
     and whether at least one source file survived.
   - The "about 20 usable failures" threshold counts only failures whose stored change has
     usable content. Today that is 0 of the-one's 8.
   - Measure also settles which query it builds: the stored diff, falling back to the manifest's
     paths.
3. **Important: decide which state a record's training query uses** (`change` or `state`) when a
   later attempt fails. Either pin the behaviour with a test in Flight 2, or decide it in
   Measure's design.
4. **Minor: a content check on real output in every data-producing leg.** For example: "open the
   first real stored diff and list its files".
5. **Minor: suite time.** The suite went from about 33 s to 61 s.
   - Consider a marker for the git-building `test_runstate.py` cases so a quick run can skip
     them.
   - Keep merging tests rather than adding them.

## Action Items

- [ ] Flight 2, "Usable stored changes" (Recommendation 1), added to the mission.
- [ ] Flight 3 (Measure) design: coverage measure, usable-failure definition, query choice
  (Recommendations 2–3).
- [ ] Squawk 0007: a hook test that runs an inner pytest with `-k` (logged 2026-12-18).
- [ ] Squawk 0008: drop the redundant assert and identity test in `tests/test_render.py`
  (logged 2026-12-18).
- [ ] Carried: squawks 0004 (before Flight 4, Train and switch) and 0005; `dbug index` for the 2 the-one browser
  files without vectors.
