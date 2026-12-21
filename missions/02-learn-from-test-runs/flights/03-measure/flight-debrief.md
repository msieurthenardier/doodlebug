# Flight Debrief: Measure

**Date**: 2026-12-21
**Flight**: [Measure](flight.md)
**Status**: completed
**Duration**: 2026-12-20 – 2026-12-21
**Legs Completed**: 6 of 6 (5 autonomous, plus the HAT)
**Plugin version**: mission-control 1.2.6

## Outcome Assessment

### Objectives Achieved
`dbug measure` turns a project's records into evaluation cases and scores the stock search on
them. It writes `doodlebug.measure/1` JSON, and `--html FILE` writes a readable page. The
release is version 0.5.0 (PR #10).

**On both projects the verdict is "small",** as the spec predicted.

| Project and scope | Scored cases / ranked | Changes | fused share |
|---|---|---|---|
| the-one `--all` | 11 / 17 | 2 | 1.0 |
| the-one, default scope | 2 / 17 | 1 | 1.0 |
| doodlebug | 12 / 24 (the count grows with each pytest session) | 3 | 1.0 |

- **On the-one `--all`,** stock recall@k at 1/5/10/25% is .45/.82/.82/1.0, against keyword
  .27/.82/.91/.91 and random .01/.05/.10/.25.
- **The sample cannot support a claim.** There are 11 cases from 2 changes, so intervals are
  not computed (`MIN_KEYS` = 8).

**Checkpoints:** all met.
- The metric constants were pinned by a test before any real data was scored (leg 3, before
  leg 4).
- Usable-entry parity with `dbug status` holds: 21/21 for doodlebug and 41/41 for the-one.
- The real-data runs are logged with N, verdict, fused share, model loads and wall time.
- The owner passed the HAT after four rounds of page fixes.

### Mission Criteria Advanced
- **Each training says how it did** (the parts that need no trained model):
  - the metric is fixed and pinned;
  - the time split and N are reported;
  - a small set is labelled "small";
  - the numbers are reported as they came out. Stock ties or trails keyword at some budgets,
    and the page says so plainly.
- **One command trains a project model** (its precondition):
  - what counts as a usable failure is now one shared definition (`results.usable`), used by
    `status` and `measure`;
  - the "about 20" threshold is measured on real data. Neither project is near it: the-one's
    training set has 7 labels of the 20 needed.
- **The docs describe it:** `docs/interface.md` has a `dbug measure` section, and the README
  and CLAUDE.md are updated.
- **Mission open questions:**
  - **The training query:** the stored diff, else the changed paths minus test paths. On real
    data, paths carry more than half the cases.
  - **Red-first labels are reported apart** (the "new" group). The data cannot score them yet,
    because none is rankable at the record's commit (see Key Learnings).
  - **Linking records to merged changes:** grouping by key was enough for cases and the split.
    The tree a case is ranked at is the open part.

## What Went Well
- **Design review before code paid off.** Two flight design cycles found 4 and then 2 high
  issues, and five leg design reviews each found at least one high. The catches included:
  - "stock" silently running keyword-only;
  - the paths query leaking the label;
  - flakes needing the whole read before filtering;
  - a change belonging to one attempt's state;
  - "newest" meaning read order;
  - unchecked trace paths;
  - search rows keyed by a dict.

  Every leg landed in one implementation pass, and the flight review found nothing blocking.
- **Parity by construction.** `results.usable` and `results.collect` give `status` and
  `measure` one definition of a usable failure, and they agreed exactly on both projects.
- **Metric first, data second.** The constants were pinned before the first real run, and none
  changed after. The verdict rule said "small" up front, so the result was a fact to report,
  not a disappointment.
- **Honest stock.** Each tree is indexed first, searched with `refresh_budget=0`, and every
  result's mode is recorded. The guard never fired (`fused_share` 1.0), and that is what lets
  the stock row be trusted.
- **The HAT caught what reviews could not.** It found a real defect (unscored cases invisible,
  `counts.unrankable` tallied over scored cases only), and the owner's direction on
  terminology:
  - keep the discipline's standard terms (recall@k, ranker, bootstrap CI, label);
  - gloss them on the page rather than replace them;
  - so the operator learns them and experienced readers can check the method.
- **The safety rails held.** The H5 Developer, given no clone path, aimed at the owner's real
  the-one checkout. Auto mode blocked it and nothing ran there. The pages were regenerated
  from the plain clone, which stayed clean throughout.

## What Could Be Improved

### Process
- **No real report was looked at before the HAT.** The unscored-case defect and the
  unrankable share showed up only when the owner read a rendered page of real data. Seven
  design reviews checked the design against the code, and none against the data's shape.
  Scoring one real project end to end before spec approval, even with a throwaway script,
  would have surfaced both. **Critical.**
- **The tree prerequisite was checked the wrong way.** "Every record's `commit` exists"
  confirmed the tree, not that the labels are in it. Red-first tests are, by construction,
  absent at the commit. **Critical** for Flight 4's design.
- **A prompt omitted the consumer path.** The H5 fix prompt said "exactly as before" without
  naming `workspaces/rec/the-one`. Every prompt that runs against a consumer must name the
  clone path. **Important.**
- **Six legs against the guidance of 1–4.** The split kept the two high-risk legs small, and
  each landed clean. But `cases` and `queries` share one data model and could have been one
  leg, and `metric` was thin. The cost was three extra leg design reviews. **Minor.**
- **Concurrent edits of the flight log.** The Flight Director and Developers both appended to
  it. One crew edit dropped a heading, and an early fold-in duplicated an entry. Both were
  repaired. A single writer per section would avoid this. **Minor.**

### Technical
- **`measure.py` is 1,834 lines,** in four jobs: cases and queries, the pure metric, the run,
  and the page (about 570 lines, already a pure function of the report). Split the renderer
  out. **Important.**
- **`effective_scope` duplicates `prepare`'s scope rule.** It is cross-checked per tree and
  pinned by a test, but there are two copies, and `effective_scope` has no direct unit test.
- **Page wording lives in Python strings** (`_defs_html`, `_verdict_html` and others). Every
  HAT wording change was a code edit. A wording table, as `pipeline/notes.py` does for query
  notes, would make the next one cheaper.
- **`--max-cases` bounds the `cases` list.** Flight 4 needs "the same cases", so the report
  should carry the full scored case-id list, or a hash of it, even when rows are bounded.
- **Recall equals hit everywhere** because every scored case has exactly one label. No test
  shows them diverging on a multi-label case.

### Documentation
- **CLAUDE.md:** the `measure.py` paragraph is in place. A line saying recall and hit coincide
  when each case has one label would answer the owner's question for the next reader (in
  `docs/interface.md`).
- **The owner's terminology rule** should be recorded where future user-facing reports are
  specified. **Owner direction:** standard terms, glossed.

## Test metrics
- **Full suite** (`DOODLEBUG_RECORD=0 uv run pytest`, model cached): 952 passed, 0 failed,
  0 skipped and no flakes, in **73.3 s** (two runs, in the same range).
- **The quick suite** (`-m "not slow"`, 950 tests) is **71.3 s**. The `slow` marker covers only
  2 tests, about 2 s.
- **Against Flight 2:**
  - the full suite went from 872 to 952 tests and from 69.5 s to 73.3 s (+5%);
  - every new test is in `tests/test_measure.py` (80 tests, about 6 s, the slowest 0.24 s);
  - the quick suite went from 59–61 s to 71.3 s, more than the new tests explain. Host and WSL
    variance, or different measurement in Flight 2, are the likely causes. This is unverified.
- **Cost centres:** `test_runstate.py` 15.9 s (Flight 2: 17.8 s), `test_semantic.py` 12.5 s,
  `test_query.py` 8.2 s. Squawk 0010 (faster runstate tests) still applies.
- **Redundancy:** none made redundant. The render tests assert wording substrings and overlap
  across the H-fixes. They could be merged table-driven, as squawk 0008 proposes for
  `test_render`.

## Deviations and Lessons Learned

| Deviation | Reason | Standardize? |
|---|---|---|
| A case with no fingerprint is one per record (`~<file name>`), not one per attempt | Matches status's flake grouping | yes |
| All six budgets always present; coinciding ones get a note, the page merges columns | Stable shape for Flight 4 | yes |
| `--all` on `dbug measure`; the real runs report both scopes | the-one's default scope makes its unit-test labels "outside scope" | yes |
| `TEST_SHAPE` drop in the paths query | Test files in an `against: head` diff are neither in the tree nor labels | yes |
| A trace's paths re-checked with `clean_path` | The record reader does not check them | yes |
| Additive JSON from the HAT: `cases[].scored`/`not_scored`, `run.effective_scope` | A report defect, and an honest scope line | yes: additive changes within a schema version |
| Plain-language rename on the page, then reverted to standard terms, glossed | Owner direction | yes: standard terms, glossed |

## Key Learnings
- **Most cases are unscorable at the record's commit,** because red-first tests do not exist
  there yet:
  - the-one `--all`: 6 of 17 unscored;
  - the-one default scope: 15 of 17 unscored (outside scope or absent);
  - doodlebug: about half.

  Every scored label is "existing", so the mission's red-first question cannot be answered on
  this tree choice. **The owner chose to settle the tree in Flight 4's planning.** The options
  recorded by the Architect:

  | Option | Leakage risk | Cost |
  |---|---|---|
  | **A.** A later commit on the key (the next commit, or the branch tip) | High: the ranked suite holds the label as written after the fix | Cheap |
  | **B.** The merge commit or default-branch tip | Highest: later tests, and a different N | Cheap |
  | **C.** The tested state (the fingerprint tree) | Low: the suite is what the agent saw, and only the change is queried | The tree is built in a private store and discarded. The fingerprint is a hash, not a way back. Rebuilding from base plus the stored diff is lossy when the diff was truncated or over budget |
  | **D.** Add the label to the candidate set | Inflates every metric | Cheapest. Only as a labelled secondary |

  **The Architect recommends C as the primary,** with a per-case `tree_basis`. If C cannot be
  rebuilt, the fix is upstream: `record` stores the tested tree's id or objects, a Flight 4
  prerequisite. A runs as a sensitivity check, never the headline.
- **Verify the cause first.** "Absent at the commit because uncommitted" is likely but not
  verified. One read-only query settles it: is each unrankable label present at a later commit
  on its key?
- **Data, not code, is now the constraint.** The-one gains about one key per flight. At that
  rate "supported" (about 15 keys) is months away. The mission's honest framing: measure is
  built and ready, and the verdict will move with the data.
- **doodlebug is a poor development set for ranker comparison.** Its suite of about 20 files
  makes 1% and 5% both one test. Its `test-records/` also grows with every pytest session
  (14, 19, then 24 cases within this flight), so Flight 4 needs a frozen snapshot of keys.
- **Report what is dropped, at the same grain as what is kept.** A metric with a filtered
  denominator must show the dropped cases, per case, with the reason.

## Methodology Observations
- **Design review checks code, not data** (flight skill, Phase 5b, and agentic-workflow 2a;
  mission-control 1.2.6).
  - The Architect and Developer reviews cross-reference the spec against the codebase. Both
    data-shaped surprises (unscorable red-first labels; unscored cases invisible in the report)
    passed seven reviews and surfaced only in the HAT, from a rendered real report.
  - **Expected:** a prompt in the review to check each premise against the real data's shape
    when the flight measures real data. The flight skill's "premise-audit the apparatus on both
    axes" covers act and observe, but not "does the data contain what the metric needs".
  - **Cost:** one HAT round (H3), a JSON change, and a Flight 4 design question left open.
- **Crew prompts may omit environment paths** (agentic-workflow, the HAT inline-fix spawn;
  1.2.6).
  - The Flight Director wrote a fix prompt saying "regenerate exactly as before" with no clone
    path. The Developer guessed the owner's real consumer checkout, and auto mode blocked it.
  - **Expected:** the leg or crew template carries a "consumer clone path" line whenever a leg
    runs against a consumer.
  - **Cost:** one blocked run, and the Flight Director regenerating two pages by hand. No
    damage.
- **Leg count above guidance** (flight skill, Phase 5, leg identification; 1.2.6).
  - Six legs against "typically 1–4". The design reviews pushed toward smaller high-risk legs,
    which worked, but added three leg design reviews.
  - **Cost:** about three Sonnet review spawns. Recorded, not judged.
- **Concurrent flight-log writers** (agentic-workflow, Phase 2; 1.2.6).
  - The Flight Director's notes and the Developers' leg entries share one file. A crew edit
    dropped the "Flight Director Notes" heading, and a fold-in script duplicated an entry when
    its first half failed but its second still ran.
  - **Cost:** two manual repairs.

## Recommendations
1. **Flight 4's first decision is the ranking tree.** Verify the red-first cause with one
   read-only query. Then choose the tested state (C) if it can be rebuilt, else make `record`
   store the tested tree's id as a prerequisite. Score the trained and stock rankers on the
   same cases and the same trees.
2. **Score one real project before approving a measuring flight's spec.** A throwaway script
   is enough to see the denominator and what gets dropped.
3. **Split `measure.py`'s HTML renderer into its own module** before more page changes.
4. **Freeze the evaluation set for Flight 4:** a snapshot of keys (or record hashes) per
   project, and the full scored case-id list in the report even when `--max-cases` bounds the
   rows.
5. **Name the consumer clone path in every crew prompt** that runs against a consumer.

## Action Items
- [x] Squawks logged (owner-approved, open, routine):
  - [0012](../../../../squawks/0012-split-measure-page-module.md): the page module split;
  - [0013](../../../../squawks/0013-one-scope-rule.md): one scope rule;
  - [0014](../../../../squawks/0014-multi-label-recall-test.md): the multi-label test.
- [ ] Flight 4 planning: the tree decision (Recommendation 1), the frozen evaluation set, the
  case-id list.
- [ ] Carry forward the open squawks 0004, 0005 and 0007–0011, of which 0010 covers
  `test_runstate.py`'s cost.
- [ ] After merge: tag `v0.5.0` and install it.
