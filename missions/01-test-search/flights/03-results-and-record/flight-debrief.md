# Flight Debrief: Results and record

**Date**: 2026-12-15
**Flight**: [Results and record](flight.md)
**Status**: landed
**Duration**: 2026-12-15 - 2026-12-15 (planned, flown and landed in one day)
**Legs Completed**: 4 of 4 (no hands-on leg, by the owner's choice)
**Plugin version**: mission-control 1.2.6

Inputs:
- the flight log, which is the ground truth;
- a Developer debrief interview (code, tests, metrics);
- an Architect debrief design review;
- the Flight Director's own checks of the crew's claims.

The flight log answers what a human interview would have asked, so none was held.

Some crew claims were checked against the repository and corrected; each correction is noted
where it applies.

## Outcome Assessment

### Objectives Achieved

Everything the flight set out to build was built, in one commit (`0a5c05a`, PR #2).

- **Engine split (Leg 1).** `engine.py` went from 948 lines to 246, split by stage into
  `src/doodlebug/pipeline/`.
  - Notes are now data: 24 codes in one template table in `pipeline/notes.py`.
  - Output is byte-identical across a 14-case gate. The gate was shown able to fail, and every
    one of the 24 note codes appears in captured output.
- **Record format (Leg 2).** `doodlebug.record/1` and the `doodlebug.results` library are in
  `src/doodlebug/results.py`.
  - The format has a compatibility rule (DD4), attempts that merge idempotently, caps on size,
    atomic writes, and a derived `verified`.
- **JUnit import (Leg 3).** A streaming `pyexpat` reader (`junit.py`) refuses any DOCTYPE and any
  root that is not JUnit. Mapping to test ids is in `mapping.py`, and the command is
  `dbug record`.
- **Triage and recipe (Leg 4).** `dbug tag` and `dbug init` (which now creates
  `.doodlebug/results/` with a README), plus `docs/ci-recipe.md` (GitHub Actions, the agent
  commits the record by default).
  - The results section of `docs/interface.md` was rebuilt; `README.md` and `CLAUDE.md` were
    updated.

Evidence, with N:

**Mapping against samples.** The runners' JUnit shapes were collected before the mapping rule
was frozen. The first nine samples map every case:

| Sample | Mapped / total cases |
|---|---|
| pytest xunit2 | 7 / 7 |
| pytest xunit1 | 7 / 7 |
| pytest-rerunfailures | 2 / 2 |
| Playwright | 5 / 5 |
| nextest fixture | 3 / 3 |
| Surefire basic | 1 / 1 |
| Surefire flaky | 2 / 2 |

These map nothing, as designed or as documented limits:

| Sample | Mapped / total cases |
|---|---|
| gotestsum | 0 / 60 |
| jest-junit without `addFileAttribute` | 0 / 1 |
| the Surefire docs snippet | 0 / 1 |
| nextest setup script | 0 / 1 |

Each sample is small, and every one is a single file.

**Retry outcomes** are as specified for pytest-rerunfailures, nextest, Surefire and Playwright
with `includeRetries`.

**Library read-back on real data.** One grafana real-CI case (PR 134268) was built as a record:
1,238 bytes, byte-identical when re-serialised. **N = 1, a single test path**, so it says nothing
about large records.

**End-to-end in a scratch repository.** `init` → `record` → `tag` (flaky, verified and not
verified; real with `broken_by`; a bad `--as`) behaves as specified.

**Not exercised:** the CI recipe has never run on GitHub. It was checked against GitHub's
documentation and a YAML parse check: 2 blocks, 0 problems.

### Mission Criteria Advanced

| Criterion | Flight 3 |
|-----------|----------|
| Measure it | Enabled, not met. The record format and the library call Flight 4 needs to express real-CI cases as records exist. They are proven on one grafana case (N = 1). |
| Stateless apart from caches (constraint) | Held. `record` and `tag` never open the cache or load the model; a subprocess test pins it. `record` writes only where the operator says, and doodlebug commits nothing. |
| Describe the tool as built | Advanced. The interface doc's results section, the README, `CLAUDE.md` and the CI recipe describe `record` and `tag` as built. Tests check that the docs match the code: the interface doc's JSON example is a valid record, the README names every subcommand, and each results heading appears once. |

Mission criteria stay unticked for the mission debrief, as with Flights 1 and 2.

## What Went Well

- **Real samples before the rule was frozen.** The Architect names this as the most valuable
  prerequisite. Samples were collected ahead of Leg 3's design, and they overturned three
  planning assumptions:
  - pytest-rerunfailures writes each retry as a separate bare `<testcase>`;
  - Playwright hides retries unless `includeRetries` is on;
  - only some runners write a `file` attribute.

  Leg 3's review then found that the first retry rule would have invented failures for jest
  duplicate titles, Go `-count` and pytest's xunit2 layout. The suite-counter gate replaced it
  before any code was written.
- **A gate that proves it can fail.** Leg 1's byte-identity gate was run from a `git archive` of
  the pre-split commit, sabotaged on purpose to show it detects a change, and paired with
  template coverage (24 of 24 codes). The refactor landed with zero output change.
- **Design reviews caught real defects before code**, at every level:
  - flight planning: GitHub's synthetic merge commit at depth 1; a `GITHUB_TOKEN` push leaving
    the PR head without checks;
  - Leg 1: patch-target lookup;
  - Leg 2: two format points that DD4 would have locked forever: outcomes grouped by attempt,
    and the identity of a library entry;
  - Leg 4: argparse `choices` bypassing the JSON error; `include-hidden-files`; artifact name
    collisions.
- **Design reviews ran in parallel with implementation.** Each next leg was designed and reviewed
  read-only while the current leg was being implemented in the one working tree. The four legs'
  eight design reviews added no wall time. It also let Leg 3's review amend Leg 2 before Leg 2
  was implemented (`Execution.suite`, `record_run(notes=...)`). That is cheaper than amending
  after landing.
- **The flight-wide review worked as designed.** The Leg 4 Developer's own checks missed a
  140-line duplicated block in `docs/interface.md`; the batched review caught it. The review
  also settled the `verified` wording (the code, two docs and the leg agreed on DD8) and turned a
  silent zero-case read of an HTML file into an error.
- **The core rules held without exceptions:**
  - `results.py` imports no engine code;
  - `record` and `tag` never touch the cache or the model;
  - `junit.py` never uses ElementTree;
  - no consumer names appear in `src/` or the docs.

  Each rule is pinned by a test, not only by review.

## What Could Be Improved

### Process

- **The flight artifact's checklists were not ticked at landing.** `flight.md` shows status
  `landed`, but these are still `[ ]`:
  - every checkpoint and every leg;
  - the completion checklist;
  - the "JUnit samples" prerequisite and its pre-flight line, though Leg 3 used the samples.

  Flight 2's `flight.md` has its lists ticked (45 items). This is the Flight Director's miss at
  landing (see Methodology Observations 1); it is corrected with the status change.
- **A leg's interface needs were found by the next leg's review.** Leg 2 had to be amended for
  Leg 3 before it was implemented. It was caught in time only because the reviews ran ahead.
  The interface between two legs (here: list of executions → `add_attempt`) belongs in the
  flight's design decisions, with the fields the consumer needs.
- **One review cycle skipped, then run.** After Leg 2's first design review, the Flight Director
  judged that adopting the reviewer's own recommendations needed no second cycle. The Flight
  Director then corrected the log and ran it; cycle 2 added ten clarifications.
- **Sabotage runs used `-x`**, so for some patch targets only the first failing test was seen. The
  flight-wide review's spot-check closed the gap. Future gates should run without `-x` and list
  every failing test.
- **The timing criterion was not verifiable on this host.** "Within 10% of the baseline" measured
  +6.1% after Leg 1, then +18.9% after Leg 4, and was accepted with an explanation. In this
  debrief the same suite took twice as long under host load, then 32.7 s when the load dropped
  (Test Metrics). A whole-suite percentage on a shared WSL host measures the host as much as the
  change.

### Technical

- **`results.py` is 1,227 lines and holds five concerns:**
  - the types;
  - the JSON codec;
  - validation;
  - merging: `add_attempt` alone is about 160 lines;
  - the git-aware `record_run`.

  This is the shape `engine.py` had before Leg 1. Both crew agents recommend splitting it before
  Flight 4 adds a second writer (records built from mined logs).
- **Validation is done twice:** `validate` and `_entry_from_json` each re-check what the other
  checks. This is harmless but will drift.
- **A green first run still runs discovery once** (Leg 3, deviation 1). `add_attempt` maps
  passing identities to count `unmapped`. It writes nothing and reads trees only. The plan did
  not say where `unmapped` is computed.
- **Mapping limits, documented and not fixed:**
  - flat pytest (no `file` and a one-part classname);
  - nextest unit tests in `src/`;
  - Go (per-package names);
  - jest-junit without `addFileAttribute`.

  Entries from these runners carry `id: null`.
- **Mapping uses today's globs** at the recorded commit's tree (DD5). Old commits can map
  differently from how they would have mapped then.
- **Known format trade-offs:**
  - Records hold only failing identities and their re-runs. A pass before a test's first failure
    is lost, so cross-run flake evidence depends on re-run attempts.
  - Records travel in the PR branch, so an abandoned PR loses its record. That is acceptable for
    training data, and the recipe states it.
- **Corrections to the Developer interview, checked by the Flight Director:**
  - The Developer reported `DOODLEBUG_CONFIG` resolution as still duplicated. It is not:
    `config.py:explicit_path` is the only reader (squawk 0001), and `grep` finds none elsewhere
    in `src/`.
  - The Developer reported the offline CLI test as "untrimmed". Squawk 0002 trimmed it; it is
    still the largest single test (see Test Metrics).
  - Several "untested" gaps it listed are tested in `tests/test_junit.py`: the size caps
    (`test_size_caps_count_bytes_read`, depth, execution and file-count caps), UTF-16 and a BOM
    across a chunk boundary, and shallow clones (9 cases in `tests/test_results.py`).
  - Concurrent writers to one record are out of scope by design (DD6: one writer per run id).

### Documentation

- **Design decisions revised by legs are still annotations.** DD3, DD5 and DD8 each carry
  "Revised in Leg N's design … the decision text above kept as planned". The Flight 2 debrief
  recommended updating the decision text itself and keeping the original as a dated note. This
  flight followed the skills' "preserve the original framing" instead. Both crew agents had to
  follow the pointers to know what was built.
- **The CI recipe's header says it has not been run on GitHub.** That stays true until someone
  runs it (Action Items).

## Deviations and Lessons Learned

| Deviation | Reason | Standardize? |
|-----------|--------|--------------|
| `iterparse` replaced by `pyexpat` handlers with reparse deferral (Leg 3) | No tree and no text kept; linear-time CDATA; the DOCTYPE refused at the handler | yes (done; `CLAUDE.md` rule) |
| Retry gate: a suite's `tests` counter below its testcase count | A plain repeat-name rule invented failures for jest, Go `-count` and xunit2 | yes (done) |
| Outcomes grouped by attempt; `tested_commit` per attempt (Leg 2 design) | Tell a within-run flake from a cross-run flake; DD4 would lock the choice | yes (done) |
| Leg 2 amended for Leg 3 before implementation | Leg 3's review found the mapper and notes plumbing missing | yes: write a leg-to-leg interface into the flight's DDs |
| Next leg's design review run during the current leg's implementation | One working tree; reviews are read-only | yes |
| A non-JUnit root became a `UsageError` (flight review, reversing Leg 3 deviation 6) | An HTML error page saved by CI would otherwise read as a green run | yes (done) |
| Flaky note and docs reworded to DD8 ("both a failure and a pass") | The leg text said "no pass after a failure"; DD8 is the authority | yes: state each derived rule in one sentence |
| A green first run still discovers once | Reopening Leg 2 was not worth it | no; revisit if `record` must be cheaper on green |
| Fast-suite growth accepted (+18.9% at Leg 4) | About 195 new tests; slowest tests predate the flight; noisy host | no: replace the whole-suite percentage (Recommendation 4) |

## Key Learnings

- **Collect the inputs before freezing a rule that parses them.** The samples changed the
  retry rule, the mapping candidates and the stated limits. Every "unmapped by design" claim
  made before the samples existed was a guess.
- **A format under a no-breaking-change rule must settle its shape in the leg's design, not in
  review of code.** Outcomes grouped by attempt and the identity of a library entry would have
  been permanent mistakes. The Leg 2 design review was the last cheap moment.
- **Derived values need one authoritative sentence.** `verified` was stated three ways (DD8, the
  Leg 4 note text, the docs) until the flight review aligned them.
- **Doc-versus-code tests are the no-snapshot answer for docs.** The tests check that the
  interface doc's JSON example is a valid record, that each heading appears once, and that the
  README names every subcommand. They catch drift without golden files.
- **For Flight 4 (benchmark and held-out set), from this flight:**
  - Real-CI cases become `source: "library"` records through `new_record`, `add_attempt` and
    `write`. Decide the `run.id` convention for log-mined records first (DD7 left it to
    Flight 4).
  - Any field Flight 4 needs is an optional additive key; no enum grows within `/1`.
  - Never trust a stored `verified`; recompute it.
  - Entries with `id: null` cannot be scored. The benchmark reports the mapped fraction, with N,
    rather than dropping those entries. Check grafana's, discourse's and nextjs's runners against
    the mapping limits before promising to express every case as a record.
  - The diff builders must exclude `.doodlebug/results/` and any `[results] dir`. Enforce it with
    an assertion in the benchmark builder, not only in prose: a record in a squash diff leaks
    the label.
- **Patterns worth keeping:**
  - notes as data with one template table;
  - stage functions called through their module so tests patch where they are defined;
  - a refactor gate that is shown able to fail;
  - a stated bound for every budgeted loop (DD10), checked in each leg's design review;
  - docs-assertion tests.

## Methodology Observations

All on mission-control 1.2.6.

1. **The landing does not tick the flight artifact's own checklists**
   (`/mission-control:agentic-workflow`, Phase 3, Flight Completion).
   - What the skill did: Phase 3 says to verify the legs are `completed`, update the flight
     status to `landed` and check the flight off in the mission. It does not mention the flight
     artifact's own lists: Checkpoints, Legs, the Pre-Flight Checklist and the Completion
     Checklist.
   - What happened: they stayed `[ ]` while the status read `landed`. Flight 2's were ticked.
   - Expected: Phase 3 to name these lists, or the flight format to say who ticks them and when.
   - Cost: the flight artifact contradicted the flight log until this debrief; found by
     comparison with Flight 2.
2. **Leg-revised design decisions left as annotations, again** (`/mission-control:flight` and
   `agentic-workflow` Phase 2a; the scope-change guidance "preserve the original framing").
   - This is Flight 2's observation 4, recurring.
   - DD3, DD5 and DD8 keep the planned text and append "Revised in Leg N's design".
   - Expected: guidance that separates a pivot (keep the framing) from a refinement of a
     decision (update the text, keep the original as a dated note).
   - Cost: reader effort in both debrief interviews; no rework. **Recurrence: 2 of 3 flights in
     this mission.**
3. **"Re-review if substantive" was unclear when the changes adopt the reviewer's own
   recommendations** (`agentic-workflow` Phase 2a, step 4).
   - The Flight Director first skipped Leg 2's second cycle on that reading, then ran it.
   - The second cycle added ten clarifications, among them the attempt-number precedence and the
     read-side invariants, so it was worth running.
   - Expected: the skill to say that adopted recommendations still count as substantive.
   - Cost: a corrected log entry; no defect escaped.
4. **Pipelined design reviews are not described, and worked well** (`agentic-workflow`
   Phases 2a → 2b → 2c read as strictly sequential).
   - The Flight Director designed and reviewed leg N+1 read-only while leg N was being
     implemented.
   - Gain: no idle time, and a cross-leg interface gap (Leg 2 lacking Leg 3's fields) was fixed
     before Leg 2's code existed.
   - Risk: a leg designed against code that is still changing. Here it was managed by touching
     disjoint files and re-checking citations at the spawn.
   - Recorded as a practice that may deserve a line in the skill.
5. **Test-metrics comparison is unreliable on a shared host** (`/mission-control:flight-debrief`,
   Phase 3, Test Metrics Capture; and timing criteria written into legs).
   - The debrief compares wall time against prior debriefs. The Developer's runs took 59–66 s
     against 26.5–33 s earlier the same day, with the host's load average at 15–19 on 20 cores
     (other sessions). A re-run 40 minutes later took 32.7 s.
   - Without a load figure, a sweep would read that as a 2× regression.
   - The under-load numbers also suggested a squawk (fixture sharing) that the quieter run
     showed was worth 0.2 s. The owner approved the squawk before that check, and it was
     withdrawn.
   - Expected: record the load (or CPU time) beside every timing, and have legs state per-module
     budgets rather than whole-suite percentages.
   - Cost: Leg 4's +18.9% needed an investigation that could not separate the change from noise.
     In this debrief it cost a second measurement and a withdrawn squawk.
6. **Batching the code review at flight end caught what a leg's own checks missed**
   (`agentic-workflow` Phase 2d).
   - The Leg 4 Developer reported its doc changes verified, yet a 140-line duplicated block was
     in `docs/interface.md`.
   - The flight-wide Reviewer found it in cycle 1, with three other items, and cycle 2 confirmed
     the fixes.
   - Recorded as the design working: one review over 54 files cost two cycles in all.

## Recommendations

1. **Split `results.py` before Flight 4 adds its second writer**, as Leg 1 did for `engine.py`:
   - types and codec (with one validator);
   - merging (`add_attempt`, `select`, `tag`, `verified`);
   - the git-aware `record_run`.

   Keep `doodlebug.results` as the public entry, and keep the output byte-identical (the same
   gate method). This could be Flight 4's first leg.
2. **In Flight 4's plan, enforce the label-leak rule in code:** the benchmark's diff builder
   asserts that no path under the results directory is in a diff it hands a selector. Report the
   mapped fraction of each repository's real-CI cases, with N, before scoring.
3. **Run the CI recipe once on a real GitHub repository** (a throwaway repository, not a
   consumer) before Flight 5's agent work depends on it. Check:
   - the hidden-artifact upload;
   - the record job after a re-run;
   - option (a)'s agent commit;
   - option (b)'s unchecked head.

   This needs real-environment observation, so write it as a behavior-test spec in Flight 4's
   or 5's planning.
4. **Replace whole-suite timing percentages with per-module budgets, and record host load with
   every timing.** Flight 4's baseline is 336 tests in 32.7 s (median of 3, load average 2–8). Any
   number taken under heavy load is no baseline: today's 59–66 s under load 15–19 shows why.
5. **Write leg-to-leg interfaces into the flight's design decisions** (the fields one leg's
   output must carry for the next), and state each derived rule (such as `verified`) as one
   sentence that code, docs and notes quote.

## Action Items

- [x] Before merge: tick `flight.md`'s criteria, prerequisite, checkpoints, legs, pre-flight and
  completion lists to match the flight log. Done with the status change to `completed` on
  2026-12-15, at the owner's confirmation. "Code merged" stays open until PR #2 merges.
- [ ] Flight 4 planning: the `results.py` split (Recommendation 1), the label-leak assertion and
  mapped-fraction report (Recommendation 2), and the `run.id` convention for log-mined records.
- [ ] Flight 4 or 5 planning: a behavior-test spec for the CI recipe on a throwaway GitHub
  repository (Recommendation 3).
- [x] Re-measure the fast suite on a quieter host for Flight 4's baseline: 32.7 s median, load
  average 2–8 (Test Metrics).
- [x] Squawk candidate dropped: sharing the git fixtures in `tests/test_results.py` and
  `tests/test_junit.py`. Its premise came from the under-load numbers. On the quieter host,
  setup in both modules totals 0.2 s; `test_results` already shares its repository at module
  scope, and `test_junit`'s tests write to theirs. The owner had approved logging it; the Flight
  Director withdrew it on the evidence.
- [ ] Mission debrief: carry Methodology Observations 2 and 5 (recurrence counts).

## Test Metrics

**Counts.**
- Fast suite (`uv run pytest -m "not slow"`): 336 passed, 0 failed, 0 skipped, 2 deselected.
- Full suite: 338 passed.
- No flakes across six runs: four by the Developer, two by the Flight Director.
- Ruff: check and format clean, 84 files.

**By file** (fast suite, test counts):

| File | Tests |
|---|---|
| `test_results` | 106 |
| `test_junit` | 58 |
| `test_config` | 37 |
| `test_query` | 32 |
| `test_background` | 28 |
| `test_semantic` | 24 |
| `test_discover` | 17 |
| `test_tag` | 14 |
| `test_keyword` | 10 |
| `test_docs` | 4 |
| `test_cli` | 2 |
| `test_guard` | 2 |
| `test_speed` | 2 |

**Wall time, first set, under load.** The fast suite took 59.4 s, 61.5 s, 63.4 s and 66.0 s
while the host's load average was 15–19 on 20 cores (other sessions).

**Wall time, second set, quieter host.** The Flight Director re-ran it about 40 minutes later
(load average 2–8):
- 49.8 s, 31.4 s and 32.7 s, a median of 32.7 s;
- the first of the three started cold;
- top tests: the offline CLI test 5.54 s, `test_real_detached_build_completes` 2.95 s,
  `test_summary_cells_and_n` 2.45 s.

This matches the flight log:

| When | Fast-suite wall time |
|---|---|
| Before the flight (140 tests) | 26.53 s |
| After Leg 1 (141 tests) | 28.16 s |
| After Leg 4 | 33.47 s |
| After the review fixes (median) | 32.56 s |
| This debrief, quieter host (median) | 32.7 s |

The 2× of the first set was the host, not the flight. Its top tests doubled together, and on the
quieter host they returned to Leg 1's numbers (5.58 s and 3.16 s).

**Across the flight:** +23% (26.5 s → 32.7 s) for 2.4× the tests (140 → 336).

**Seed for Flight 4:** 336 tests, about 32.7 s.

**Where the time goes** (fast suite, summed call, setup and teardown time, from the first set,
under load):

| File | Time |
|---|---|
| `test_semantic` | 21.1 s |
| `test_query` | 15.2 s |
| `test_background` | 10.0 s |
| `test_results` | 3.4 s |
| `test_speed` | 2.6 s |
| `test_discover` | 2.6 s |
| `test_junit` | 1.6 s |
| `test_config` | 0.5 s |
| `test_tag` | 0.3 s |

The three modules that predate this flight take about 46 of the roughly 58 summed seconds. The
largest tests:

| Test | Today (load) | Leg 1 (quieter) |
|---|---|---|
| `test_cli_index_status_query_offline_with_empty_stderr` | 10.4 s | 5.58 s |
| `test_real_detached_build_completes` | 5.7 s | 3.16 s |
| setup of `test_notes_and_json_for_each_background_state` | 4.3 s | — |

The offline CLI test is the one trimmed by squawk 0002, and it is still the largest single
test; it remains the only end-to-end offline-guard check.

**Cost of this flight's own tests.** About 5.3 s summed under load for 182 tests (`test_results`,
`test_junit`, `test_tag`, `test_docs`), which is perhaps 2.5–3 s on a quiet host. The largest
single test is the mapping scaling test, at 0.89 s after the review shrank it. Fixture setup in
`test_results` and `test_junit` totals 0.2 s on the quieter host:
- `test_results` already shares its repository at module scope;
- `test_junit`'s per-test repository is written to by its tests.

The rise from 28.16 s to about 33 s during the flight fits this, plus noise.

**Redundancy.** No test was made obsolete by the engine split: the moved functions are reached
through the public entry points, and patch targets were retargeted, not duplicated. One
subprocess test was moved in process in the flight review. Some of `test_tag`'s CLI tests
overlap `test_results`' library tests at negligible cost. Several `test_results` validation tests
could be parametrised, which would cut the test count but save little time.
