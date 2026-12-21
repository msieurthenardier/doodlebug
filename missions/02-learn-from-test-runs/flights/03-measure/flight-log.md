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

### Leg 06 HAT H1 fix (Verdict wording)

The page's wording only (`measure.render_html`; the JSON report, metric and `verdict()` are unchanged). The Verdict now leads "Not enough data yet to compare rankers." / "Enough data to compare rankers.", states the rule once, and lists only the short minimums. Plain terms throughout: change (branch or PR) for key, failing test for label, evaluation set / training set for eval side / train side; singular and plural are correct; change keys render as `branch: x` / `pr: 12`. Render tests updated and extended; the three pages regenerated.

### Leg 06 HAT H2 fix (definitions and headers)

HTML only (the JSON, its budget names and the metric are unchanged). "The search's numbers" opens with a definitions box (`<dl class=defs>`): Ranker, stock, keyword, Random expectation (baseline), @k (top k), Recall@k, Hit@k, Label, Primary query, 95% bootstrap confidence interval, Training set / evaluation set. The discipline's terms are kept and glossed (the owner revised an earlier rename). Budget columns read "1% (top 1% of suite)" ... "@10 (top 10 tests)"; merged columns join the names. The interval line reads "{ranker}: 95% bootstrap confidence interval not computed. It needs at least 8 changes, and there are n here. Per-change results are below."; when computed, "95% bootstrap CI: low-high". The first prose use of the labels reads "failing tests (labels)". Tests extended; the three pages regenerated.


### Leg 06 HAT H3 fix (unscored cases were missing)

This changed the JSON (additive within `doodlebug.measure/1`). `counts.unrankable` was tallied over scored cases only, so cases whose every failing test is absent at the recorded commit (6 of 17 on the-one `--all`) never showed their reason, and `cases` listed scored cases only. Now `counts.unrankable` is over every ranked case, and `cases` holds every ranked case with `scored` and, when false, `not_scored` (for example `every failing test unrankable: absent at tree`). Metric, split, verdict, `paired` and coverage are unchanged: they still use scored cases only (the group summaries' `unrankable` already counted all ranked cases). The page: unscored rows are muted with "not rankable (absent at the recorded commit)", the Cases table gains `state` (8 hex digits, "record" for a `~` stand-in) and `scored` columns, and the counts table is followed by a sentence naming the unscored cases and why. Tests added; the three pages regenerated.

### Flight Director Notes
- **2026-12-20, the flight starts** on `flight/03-measure`, from `main` at `dd4cbca`, after the
  owner merged spec PR #9 and asked to "run agentic workflow". The status is now `in-flight`.
  The crew file is `.flightops/agent-crews/leg-execution.md`, with Developer and Reviewer on
  Sonnet.
- **Leg 1 `cases`, designed.**
  - Checked against the real records: every failing record has exactly one failing attempt.
    The-one has 17 failing states, with 10 changes paired by fingerprint and 8 0.2.0 changes
    with no fingerprint. doodlebug has 10 states, with 14 changes paired and 1 with no
    fingerprint. No change is mismatched.
  - **Refinement:** an attempt with no fingerprint takes status's `~<file name>` stand-in, so
    it is one case per record, not per attempt. This matches how status groups flake evidence.
  - **Risk tier: high.** It refactors `summarize`'s usable rule, which status's existing
    consumers depend on, and adds a shared reader. A design review runs.
- **Leg 1 design review, cycle 1** (Developer, Sonnet): **approve with changes**, with three
  highs:
  - "newest" was read order (by key), so it is now `created`;
  - no-fingerprint pairing now counts states, not attempts;
  - the entry list is shared through a `Failing` NamedTuple rather than recomputed.

  All of them, and the mediums, are folded in. These were clarifications of the leg's own rules,
  with no change to the flight's design, so there is no second cycle. The leg is `ready`.

- **Leg 1 `cases`, landed (Developer).**
  - Built: `results.usable`, the `Failing` NamedTuple, `_attempt_state`, `RecordFacts`,
    `Collected`, `collect` and the `read_change`/`read_manifest`/`path_ok` wrappers; `summarize`
    now calls `usable`. New `src/doodlebug/measure.py` (`Label`, `Case`, `CaseSet`, `cases`) and
    `tests/test_measure.py` (16 tests, covering AC1-AC8). Quick suite and ruff pass; CLAUDE.md
    has the one-sentence note.
  - Real data (read-only), `usable_entries` equals status's `usable.total` on both:

    | | usable_entries / status | cases | keys | unpaired | no_tree | stored (diff / over_budget / trace / none) | labels (new / existing / unknown) | records |
    |---|---|---|---|---|---|---|---|---|
    | doodlebug `test-records/` | 21 / 21 | 14 | 4 | 0 | 0 | 8 / 6 / 0 / 0 | 6 / 8 / 0 | 62 |
    | the-one clone | 41 / 41 | 17 | 3 | 0 | 0 | 10 / 7 / 0 / 0 | 6 / 11 / 0 | 73 |

    Both have unmapped 0, change_unreadable 0, manifest_unreadable 0, no notes, not partial.
    (doodlebug's `test-records/` grows with every run, so its numbers are as of this run.)
  - A malformed commit cannot exist in a valid record, so the `UsageError` path is tested by
    stubbing `results.collect`.
- **Leg 1 landed** (`[LAND:leg]`). Parity holds on both projects: 21 of 21 entries for
  doodlebug and 41 of 41 for the-one. The-one gives 17 cases on 3 keys, with 10 diffs and 7
  over-budget traces.
- **Leg 2 `queries`, landed (Developer).**
  - Built: `results.clean_path`; `Case.change_files/change_cut/change_bytes`; in `measure.py`
    `test_ids_at`, `TEST_SHAPE`, `Coverage`, `Queries` and `queries_for`. 11 new tests in
    `tests/test_measure.py` (27 in all) cover AC1-AC9, including hostile headers and a hostile
    trace. Quick suite (not slow) and ruff pass.
  - Notes: the spec says lock files fail `path_ok`; they do not (only deny-listed dirs and
    names, and secret shapes), so the tests use `.env`, `keys/id_rsa` and an AWS-shaped name.
    The writer refuses a hostile trace, so that test builds the case in memory. A diff that is
    unreadable at query time still gets its paths from a readable manifest, so it is
    `source = paths` with `paths_rescue` (AC6 as written). Drop rules take the first match, so
    a label that the manifest marks `test` counts under `manifest_kind`.
  - Real data (read-only; `discover` at each case's tree, the-one with its own
    `doodlebug.toml`):

    | | doodlebug (19 cases, 4 keys) | the-one (17 cases, 3 keys) |
    |---|---|---|
    | source diff / paths / none | 7 / 12 / 0 | 9 / 8 / 0 |
    | no_query reasons | none (no case unscoreable) | none |
    | paths_rescue | 12 | 8 |
    | paths_from manifest / trace / headers | 7 / 11 / 1 | 2 / 7 / 8 |
    | labels_in_change (new / existing) | 11 / 8 (of 11 / 8 labels) | 1 / 1 (of 6 / 11 labels) |
    | dropped test_id / manifest_kind / label / test_shape | 34 / 5 / 8 / 4 | 10 / 9 / 0 / 10 |
    | unparsed (unlisted) | 0 (3) | 0 (180) |
    | mean content_share, all cases | 0.409 (n=19) | 0.254 (n=17) |
    | mean content_share, stored diff | 0.971 (n=8) | 0.433 (n=10) |
    | source_present True / False / None | 7 / 1 / 11 | 9 / 1 / 7 |

    Small sets: labelled as such. doodlebug's `test-records/` grows with each run (14 cases at
    leg 1, 19 now). Over-budget and trace cases are all rescued by paths (none is `no_query`),
    which is why the paths side carries more than half the cases.
- **Leg 2 `queries`, designed.**
  - **Risk tier: high.** It parses untrusted diff headers from 0.2.0 changes, and its test-path
    drop guards the paths query against leaking the label. A design review runs.
  - The leg adds `keyword` and `discover` to measure's imports, and `results.clean_path` as the
    path check (only `runstate` and `results` may import `change`).
- **Leg 2 design review, cycle 1** (Developer, Sonnet): **approve with changes**. One high:
  trace paths are not re-checked on read (`_trace_from_json`), so they now go through
  `clean_path` too. Also, a `TEST_SHAPE` drop catches test files in an `against: head` diff
  that are neither in the commit tree nor a label. The rest are clarifications. These are
  local rules, so there is no second cycle. The leg is `ready`.
- **Leg 3 `metric`, designed. Risk tier: low.** It is pure functions and constants, additive in
  one module, so there is no design review. The flight-end review covers it. **Refinement:**
  all six budgets are always present in the result (a stable shape for Flight 4). Where
  budgets coincide, the metric adds a note rather than dropping one, and the HTML may merge
  the columns.
- **Leg 2 landed** (`[LAND:leg]`). On the-one: 9 diff and 8 paths cases, and 8 0.2.0 cases
  whose paths come from the headers. Only 2 of 17 labels are in their own change, against all
  19 for doodlebug. No `no_query`, and nothing unparsed.
- **Leg 4 `rank-and-report`, designed. Risk tier: high.** It is the first use of the engine,
  writes the per-user cache, and adds a new CLI command. A design review runs in parallel with
  the leg 3 implementation, which touches only the pure functions.
  - **Scope decision:** `dbug measure` takes `--all` as `query` and `status` do. The-one marks
    its browser tier expensive, so the default scope makes its unit-test labels "outside
    scope". The real-data runs report both scopes.
  - **Prerequisite checked:** the pinned model is cached (`model.usable: true`).
- **Leg 4 design review, cycle 1** (Developer, Sonnet): **approve with changes**. Two highs:
  - search rows key ranks by `id["path"]` (the id is a dict);
  - AC3's scope test is decided: one discovery per tree, with `prepare`'s scope rule
    replicated and cross-checked against `index`'s `tests_in_scope`.

  The rest are folded in as well. The Flight Director's answers to the reviewer's questions:
  - replicate the scope rule rather than change the engine's contract;
  - a tree-level error skips and counts that tree's cases;
  - a `vectors: none` tree skips its stock searches.

  These are local design calls, so there is no second cycle. The leg starts after leg 3 lands.
- **Leg 3 `metric` landed** (`[LAND:leg]`). The pure scoring half is in `measure.py`: the DD5 and
  DD7 constants, `Ranked`, `budgets`, `rank_budget`, `budget_notes`, `case_scores`,
  `group_summary`, `per_key`, `bootstrap`, `paired`, `split` and `verdict`. **The constants were
  pinned by `test_constants_are_pinned` before any real data was scored.** Leg 3 ran no real
  data. No `numpy`: the bootstrap uses `random.Random(SEED)`, with nearest-rank percentiles.
  - Choices: `verdict` returns `{"verdict", "missing"}`. `paired` returns `pairs`, `keys`,
    `recall` and `hit` mean per budget, and a `bootstrap` per statistic. `budget_notes` says
    "both" for two coinciding budgets and "all" for more. `unrankable_counts` is a separate helper.
  - Quick suite and ruff pass.
- **Leg 4 `rank-and-report` landed** (`[LAND:leg]`). `measure.measure(...)`, `dbug measure` (`--repo`,
  `--config`, `--all`, `--keyword-only`, `--max-cases`), `versions.MEASURE_SCHEMA`, a README line
  and the tests. The quick suite, `ruff check` and `ruff format --check` pass. No test loads the
  real model. JSON went to the scratchpad only; the-one's clone was only read (`git status` clean).
  - **AC3's scope** is computed from one `discover` per tree: `test_ids_at(repo, config, tree,
    scope)` returns `(all_ids, in_scope_ids)`, with `prepare`'s rule replicated in three lines. A
    test pins `len(in_scope) == index.tests_in_scope + skipped_missing_blobs` for both scopes,
    and each tree is cross-checked at run time (a mismatch is a tree note). It showed no mismatch
    on the real data.
  - **AC10 numbers.** All runs `rc=0`; verdict `small` throughout. Recall = hit here (one label
    per scored case). The budgets are 1%, 5%, 10%, 25%, @10, @25; "primary" is the all-labels
    group (every scored label is "existing"; no "new" or "unknown" labels were scored).

| Run | cases / keys (scored) | fused_share | model_loads | index_seconds per tree | wall |
|---|---|---|---|---|---|
| doodlebug, keyword-only | 24 / 4 (8 scored, 2 keys) | n/a | 0 | 0.18, 0.01, 0.07, 0.06 | 2.5 s |
| doodlebug, stock | 24 / 4 (8, 2) | 1.0 | 35 | 29.4, 0.13, 21.1, 21.5 | 93 s |
| the-one, keyword-only | 17 / 3 (2, 1) | n/a | 0 | 0.001, 0.001, 0.000 | 2.0 s |
| the-one, stock | 17 / 3 (2, 1) | 1.0 | 26 | 0.001 each (vectors cached) | 31 s |
| the-one `--all`, keyword-only | 17 / 3 (11, 2) | n/a | 0 | 0.69, 0.13, 0.06 | 3.7 s |
| the-one `--all`, stock | 17 / 3 (11, 2) | 1.0 | 29 | 803.8, 52.0, 30.7 | 918 s |

  Primary recall (= hit) at 1% / 5% / 10% / 25% / @10 / @25, with N scored cases:

| Run | ranker | recall at the six budgets | N (cases) |
|---|---|---|---|
| doodlebug (N~19 tests) | stock | .625 .625 .875 1 1 1 | 8 |
| doodlebug | keyword | .625 .625 .875 1 1 1 | 8 |
| the-one default (N 259-261) | stock | 0 .5 .5 1 .5 .5 | 2 |
| the-one default | keyword | 0 .5 .5 1 .5 .5 | 2 |
| the-one `--all` (N 809-825) | stock | .455 .818 .818 1 .455 .818 | 11 |
| the-one `--all` | keyword | .273 .818 .909 .909 .273 .636 | 11 |

  - Random-ranking recall at the same budgets is about .01 / .05 / .10 / .25 (and .01 / .03 for
    @10 / @25 on the-one `--all`). These are all small sets (2 to 11 cases from 1 to 2 keys; the
    bootstrap is not computed below 8 keys), so none of it is evidence of "better".
  - Unrankable labels: doodlebug 16 "absent at tree"; the-one default 9 "outside scope" and 6
    "absent at tree"; the-one `--all` 6 "absent at tree". No `no_query` mismatches, no excluded
    stock results, no skipped trees or cases without a tree.
  - **The-one's cold `--all` index was 918 s wall** (550 unit-test blobs embedded in the first
    tree: 804 s; the later trees reused them: 52 s and 31 s). The default-scope vectors were
    already in the per-user cache, so that run embedded nothing. Doodlebug's own stock run embedded
    about 17 + 1 + 7 + 6 blobs.
  - On doodlebug the stock row equals the keyword row at every budget. The suite is about 19 files, so a 1%
    or 5% budget is 1 test; fused and keyword agree on those ranks, but this is a small-suite fact,
    not a result.
  - "absent at tree" (cause not verified, likely): the labels are test files that exist only in the tested (uncommitted)
    state, not at its commit's tree, so they cannot be ranked there (doodlebug's records come
    from branches whose new tests were uncommitted).
  - **Deviations/choices:**
    - `measure()` takes an optional `directory` (default `results.results_dir`) for tests.
    - `cases` lists scored cases only (as the spec says); the rest are counted in
      `counts.ranked_unscored`. Added counts: `cases_total`, `skipped_empty_tree`,
      `keyword_failed`, `stock_calls`, `ranked_unscored`.
    - A label that is in scope but skipped for a missing blob cannot be told from one ranked below
      the cut, so it counts as not returned, and the tree's `notes` says so (the spec's second
      "absent at tree" case is only noted, not labelled).
    - `fused_share` counts a fused result even when it is excluded for partial vectors.
    - `paired.diff_minus_paths` carries a `ranker` field (`stock`, or `keyword` under
      `--keyword-only`).
    - The AST layering test now allows `engine`, and still forbids `runstate`, `change`, `report`
      and `pipeline`.
- **Leg 4 landed** (`[LAND:leg]`). It is the first real scoring, and every verdict is `small`.
  Most cases are unscored because their labels are unrankable:
  - doodlebug: 8 of 24 cases scored, with 16 labels absent at the tree;
  - the-one, default scope: 2 of 17 scored, with 9 labels outside scope and 6 absent;
  - the-one, `--all`: 11 of 17 scored.

  `fused_share` is 1.0 everywhere. A cold `--all` index of the-one took 804 s. **For the
  debrief:** red-first labels are mostly absent at the record's commit, so DD4's tree choice
  costs most of the data. A later tree, or the fingerprint tree, is a question for Flight 4.
- **Leg 5 `html-docs-release`, designed. Risk tier: high.** It writes a file to a path the
  user names, with a refusal rule. A design review runs.
- **Leg 5 design review, cycle 1** (Developer, Sonnet): **approve with changes**. Two highs, on
  the path refusal: symlinked parents, and `is_ignored` raising for submodules. Both are now a
  resolve-then-check algorithm in a new `results.check_page_path`.
  - The Flight Director's answers: the date and project name are `render_html` parameters, so
    the JSON contract is unchanged; a failed page write still prints the JSON and exits 2; a
    bare repository is refused.
  - These are local rules, so there is no second cycle.
- **Leg 5 `html-docs-release`, implemented (landed).** `measure.render_html(report, *, project,
  generated)`, `results.check_page_path` and `results.write_page`, `--html FILE` on `dbug
  measure`, the docs (`docs/interface.md` "`dbug measure`", README, CLAUDE.md) and 0.5.0.
  Quick suite, the full suite (slow tests included), `ruff check` and `ruff format --check` pass.
  - **Pages** (scratchpad `/tmp/claude-1000/s/473987944388/scratchpad/measure/`, warm cache,
    run wall times from the report's `run.seconds`):
    - `measure-doodlebug.html`, 28.5 s: 8 scored cases, verdict small;
    - `measure-the-one.html`, 72.7 s: 2 scored cases, verdict small;
    - `measure-the-one-all.html`, 35.4 s: 11 scored cases, verdict small.
    Each has the verdict and the stock table, with no script, no URL and no diff text.
  - **Path-check route:** `check_page_path` (realpath of the parent, refuse a symlink, a
    directory or a non-regular file, refuse git's directory, allow outside the root, inside the
    root ask `git.is_ignored` with the realpath-relative path). A `GitError` (a submodule, a
    path beyond a symlink) becomes a `UsageError`. A nested repository that is not ignored is
    refused as not ignored.
  - **Deviations:** none from the spec. `uv sync --reinstall-package doodlebug --offline` was
    needed so the installed metadata read 0.5.0 (`test_installed_metadata_version_matches_module`).
    The page says "1 changes" for a single change (the spec's "C cases from K changes" form).
- **Leg 5 landed** (`[LAND:leg]`). The full suite, slow tests included, passes.
- **Flight review** (Reviewer, Sonnet): `[HANDOFF:confirmed]`, with no blocking issue. Two
  nits are accepted as is:
  - the engine calls sit in `measure()`'s private helper `_search`, which only `measure()`
    reaches;
  - `measure.py` is 1,634 lines. Splitting the HTML renderer out is a candidate for the
    debrief.

  `tests/test_measure.py`'s 79 tests run in about 8 s, and no redundancy was found. Legs 1–5
  are `completed` and committed. The HAT leg remains.
- **The HAT, with the owner, steps H1–H5:**
  - H1: the plain verdict wording;
  - H2: a definitions box. **Owner direction:** keep the discipline's standard terms (recall@k,
    ranker, bootstrap CI, label), glossed rather than replaced, so the operator learns them and
    experienced readers can check the method;
  - H3: a report defect, fixed. `counts.unrankable` was tallied over scored cases only, and
    unscored cases were missing from `cases`. The JSON gains additive `cases[].scored` and
    `not_scored`;
  - H4: passed as is;
  - H5: the scope line words what was actually ranked (additive `run.effective_scope`), and the
    @k example uses the page's own suite size.

  The owner passed every step. The owner asked "recall and hit are the same in every field,
  is that expected?" Yes: every scored case so far has exactly one label.
- **The H5 Developer was blocked by auto mode** when it aimed `--repo` at `~/projects/the-one`,
  because my prompt had not named the clone path. Nothing ran there. The Flight Director
  regenerated the two the-one pages from the plain clone `workspaces/rec/the-one`, which
  stayed clean. All three pages now carry the H5 wording. Lesson: name the clone path in every
  prompt that runs against a consumer.
- **HAT fixes reviewed** (Reviewer, Sonnet): `[HANDOFF:confirmed]`. The flight is `landed`,
  and Flight 3 is checked in the mission. `[COMPLETE:flight]`.

### Leg 06 HAT H5 fix (scope line and @k example)
HTML plus one additive JSON field. `run.effective_scope` (`all` or `expensive`) is computed by the new `measure.effective_scope`, the rule `test_ids_at` already replicated; documented in `docs/interface.md`. The scope line now reads "all tests (`--all`)", "all tests (the config marks none expensive)" or "the default scope, the expensive tests only (`--all` ranks every test)". The @k definition's example uses the page's largest `trees[].tests_in_scope` and `budgets(N)` for 5%, and drops the clause when there are no trees. Tests added for each wording and the example. Quick suite, ruff check and format pass. `measure-doodlebug.html` regenerated; the two the-one pages were not (the run was refused by auto mode, no clone path given). The Flight Director then regenerated them from `workspaces/rec/the-one`.

## Decisions

## Deviations

## Anomalies

## Session Notes
