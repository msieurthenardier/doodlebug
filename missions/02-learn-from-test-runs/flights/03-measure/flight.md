# Flight: Measure

**Status**: in-flight
**Mission**: [Learn from test runs](../../mission.md)

## Contributing to Criteria
- [ ] **Each training says how it did**, the parts that need no trained model:
  - the metric is fixed before any data is scored;
  - the time split, with N, and a small set labelled small;
  - the numbers reported whichever way they come out.

  Flight 4 adds the trained side of the comparison and `dbug status`'s line.
- [ ] **One command trains a project model**, its precondition: what counts as a usable failure
  and a usable example, and the "about 20" threshold measured on real data.
- [ ] **The docs describe it**: the measure command and the report.
- **Mission open questions this flight settles:**
  - what the training query is: the stored diff, or the changed paths when no diff is stored;
  - red-first labels: reported apart from failures of existing tests;
  - linking records to merged changes: whether records carrying their own change, grouped by
    key, are enough.

## Pre-Flight

### Objective
`dbug measure` turns a project's records into evaluation cases and scores the stock search on
them, with a metric fixed by this spec. It reports:
- recall at fixed fractions of the suite;
- N in cases and in distinct changes;
- a time split ready for Flight 4's trained model;
- how much of each change its query could see;
- a plain verdict on whether the data can support a with-versus-without-training comparison
  yet.

The report is JSON and, for a person, one readable HTML page.

### Open Questions
- [x] Where does scoring live? → in the package: `doodlebug/measure.py` and `dbug measure`, so
  Flight 4 reuses it (the owner, 2026-12-20).
- [x] Query when only paths are stored? → score both, separately: diff queries and path queries
  (the owner).
- [x] Red-first failures? → reported apart, and both are usable (the owner).
- [x] A HAT? → yes, at the end, on the readable report (the owner).
- [x] Which tree is ranked? → the commit, else the base, else skipped (DD4). Every record's
  commit survives in both projects' data (the Architect, cycle 1).
- [x] Unrankable labels, the paths-query leak, the parity unit, vectors for "stock", and a
  minimum number of keys for intervals → DD2–DD6 (design review, cycle 1).

### Design Decisions

**DD1: Measure is a library module with a command.**
- `src/doodlebug/measure.py` builds cases and scores them. `dbug measure` prints a
  `doodlebug.measure/1` JSON report, with `MEASURE_SCHEMA` in `versions.py`. `--html FILE` also
  writes the readable page.
- **Imports:** `engine`, `results`, `config`, `discover` and `git`. It reads stored diffs and
  manifests through thin `results` wrappers over `runstate.read_change` and
  `runstate.read_manifest`. Leg 1 adds them; measure never imports `runstate`. It never imports `report`, and nothing imports it except
  `cli.py`.
- **Layering:** CLAUDE.md names `report.py` as the one place that joins the cache and the
  records. `measure.py` becomes the second. CLAUDE.md says so.
- **What it never does:**
  - write into the project (DD9 refuses an `--html` path inside the tracked tree);
  - start a process beyond git;
  - make a network call (the CLI's offline guard applies);
  - start background indexing (`background=None`).
- **Pure Python**, with no `numpy` (the bootstrap uses `random.Random(seed)`).
- **It is not on the query path.** `dbug query` and `doodlebug.query/1` are unchanged.

**DD2: A case is one failing tested state; usable is shared with status.**
- **Usability is decided in two stages.** Verified flakes are known only after every record
  has been read: a failure in one record and a pass in another, for the same state. So:
  1. collect lightweight per-attempt facts, under the same `MAX_FILES` and `MAX_READ` bounds and
     the same newest-first order as status. The facts are: key, `created`, `commit`, `base`,
     `against`, the attempt fingerprint, the record's change or trace, and the failing entries
     with tag and `new`;
  2. derive the flake set (`finish()`);
  3. filter.

  The tag check and the `(id, state) in flakes` check are one shared function in `results.py`,
  called by `summarize` and by measure. As in `summarize`, an entry whose states include a
  verified flake is not usable. A partial read is a note in the report.
- **A change belongs to one state.** A record stores one `change`, bound to one attempt by
  `Change.fingerprint`. A case uses the record's change or trace **only when its fingerprint
  equals the case's attempt fingerprint**. Otherwise the case has "no stored change". For a
  record whose attempts carry no fingerprint (version 1, or a 0.2.0 attempt that stored none),
  the change is used only when the record has a single failing attempt. A test pins this
  pairing.
- **Parity, entries before deduplication:** measure's count of usable failing entries equals
  `dbug status`'s `usable.total`, pinned by a test and checked on both projects.
- **The unit:** a record attempt with at least one usable failure, deduplicated by (key,
  attempt fingerprint) **across records**. An attempt with no fingerprint is its own case. Its labels
  are its distinct usable failing test ids.
- **Groups,** each with its own N:
  - by label: **existing**, **new** (red-first) or **unknown** (`new` absent). Each label is in
    its own group;
  - by query source: **diff** or **paths** (DD3).
- **N is always given twice,** for example "17 cases from 3 changes". The key (branch or PR) is
  the unit of independence.

**DD3: The query is the stored change, or its non-test paths.**
- **diff query:** the stored diff text, sent to `engine.search` as a change query. The engine
  drops test-suite files and non-code files from a diff query (`keyword.analyze`). A diff that
  touches only tests gives `no_query`, typical of red-first work. That diff-side outcome is
  counted with its reason.
- **paths query:** the changed paths **minus the test paths**, one per line, so the label's own
  file never leaks into the query.
  - **Which paths are tests:** the manifest's `kind` first. For a trace or a 0.2.0 diff, the
    test set `discover` finds at the ranked tree.
  - **Where the paths come from:** the manifest, else the trace, else, for a 0.2.0 diff without
    a manifest, the paths the engine would parse from its headers. Every path goes through
    `runstate.path_ok` (exposed via `results`). A path that fails is counted as "unparsed" and
    dropped. A test feeds a hostile header (NUL, `..`, absolute, quoted).
  - **It is a text query,** so non-code paths such as docs stay in it. A case can therefore be
    `no_query` by diff yet scoreable by paths. That combination is counted.
  - **An empty paths query** after the test paths are dropped is not sent, and counts as
    `no_query` (reason: test-only change).
  - The trace's `unlisted` count is reported.
- **Every case with a diff is scored both ways.** The paired diff-versus-paths difference is
  reported only over cases with both, with its own N.
- **Reported per group:** the share of labels whose own test file is in the change. These are
  tests edited with the code, the "free" label in `docs/interface.md`.
- **A case with no stored change at all** is counted as "no query", not scored.

**DD4: Ranking happens at the commit, else the base; unrankable labels are kept apart.**
- **The tree:** the record's `commit` when the repository has it, else its `base`, else none
  (the case is skipped and counted). The report says which, per case.
  - On the real data every `commit` survives in both projects.
  - This holds whatever the change's `against` (`base` or `head`). With `against: head`,
    including every 0.2.0 record, the diff is the uncommitted delta on `commit`, so it can hold
    more than the tree has. `against` is reported per case.
- **The suite** is what `dbug query` would rank at that tree:
  - tests discovered at the rev, with the config from the working tree or `--config` (the
    config is never read from a rev);
  - the default scope.

  The report gives "N tests ranked" per tree.
- **Unrankable labels:** a label missing from the ranked suite. It is **excluded from recall**,
  with its reason recorded:
  - **absent at the tree:** typically a red-first test that was never committed;
  - **outside the default scope.** Its share is reported per group, so
  "new" recall is over rankable labels only and stays honest.

**DD5: The metric is fixed now, before any data is scored.**
- **Per case,** recall at *k* is the share of its rankable labels ranked within the first *k*
  tests. *k* is 1%, 5%, 10% and 25% of the ranked suite (at least 1), and 10 and 25 tests.
  - A budget clamped to the same *k* as another is reported once, with a note. doodlebug's suite
    of about 25 files makes 1% and 5% both one test.
- **Per group,** the mean over cases, plus **hit@k**, the share of cases with at least one label
  within *k*. A random baseline is reported as its expectation, *k* over the suite.
- **The rankers:**
  - **stock:** the default fused search;
  - **keyword:** `keyword_only=True`.
- **Each call** passes an integer budget of `max(25, ceil(0.25 × N))`, with N the tree's
  `tests_in_scope` from `engine.index`, plus `compact=True` and `background=None`. *k* is capped
  at N, and a capped budget is noted. A label not returned has rank greater than *k*max, which
  every metric can use.
- **Intervals:** a 95% bootstrap over keys, 2,000 resamples, seed fixed. The denominator is keys
  with at least one scored case.
  - **Paired differences** (stock minus keyword, diff minus paths) use the same resamples, and
    count only cases scored by both rows. For stock minus keyword, that means stock-eligible
    cases only.
  - Computed only when a group has at least **`MIN_KEYS = 8`** keys. Below that, the report
    says "not computed (N keys)" and gives per-key rows instead.
- **These definitions are constants in `measure.py`,** pinned by a test, and are not tuned
  during the flight.

**DD6: The stock ranker is really stock, or it is not counted as stock.**
- **One tree at a time:**
  1. Cases are grouped by tree.
  2. Measure runs `engine.index(rev=tree)` once. It embeds everything (`budget=None`), writes
     only the per-user cache and is incremental. Vectors are keyed by blob and path, so one
     tree never prunes another.
  3. It searches every case for that tree with `refresh_budget=0`, so search never embeds.
  4. Then it moves to the next tree.
- **Per case,** the result's `query.mode` and `index.vectors`/`with_vectors`/`without_vectors`
  are recorded. A case is **excluded from the stock row**, with its reason, when any of these
  holds:
  - `keyword` mode;
  - `fused` with `without_vectors > 0` (partial);
  - the model is unavailable or fails to load;
  - `no_tokens`.

  The report gives the fused share.
- **`--keyword-only`** skips the model and the stock row entirely.
- **The model loads once per search call.** The run reports load count, indexing seconds per
  tree and total wall time. If loads dominate, batching is an adaptation, not a redesign.
- **Cache contract:**
  - keyword entries are keyed by blob, and vectors by model, revision, chunking, device and
    dtype;
  - the source of truth is the git blob, a missing entry is the only rebuild trigger, and
    nothing is stale;
  - a device change demotes vectors, and that shows up as excluded cases, never as silent
    keyword "stock";
  - measure leaves one tree's worth of cache entries per distinct tree, and says so in the
    docs.

**DD7: The time split and the verdict are rules, fixed now.**
- **The split:**
  - keys are ordered by their earliest `created`;
  - the eval side takes the newest keys, whole, until it holds at least a third of the cases;
  - the train side is the rest;
  - a key never straddles the split.

  Each side's cases, keys and dates are reported. Flight 3 scores the stock rankers on both
  sides and on all cases. Flight 4 trains on the train side and scores the eval side.
- **The verdict:**
  - **"supported"** when the eval side holds at least **20 cases from at least 5 keys**, and the
    train side at least **20 usable labels**. Together that means about 15 or more keys in all.
  - **"small"** otherwise, naming every minimum that is missing.
- **The expected result now:** "small" on both projects (the-one has 3 keys). That is the
  honest answer, stated up front, not a failure.
- **Keys are branches that live for days,** so the order is coarse. The report shows each key's
  date range.

**DD8: Coverage: what each query could see.** Per case:
- the share of changed files with stored content (`whole` or `truncated`, of `files + cut`);
- whether at least one source file has content;
- the stored bytes;
- the query's `pieces` from the result, and **at the cap** when `pieces` is 16. The vector side
  reads at most 16 pieces of 480 tokens, and the keyword side reads the whole diff. This is
  known only for fused diff queries: keyword mode gives no pieces, and a text query is one
  piece;
- whether the case fell back to paths because of DD9's budget (`stored: "over_budget"`) from
  Flight 2.

These are summarised per group. No new field is added to the query result (DD1).

**DD9: The readable view.** `--html FILE` writes one self-contained page, with nothing fetched
and no scripts:
1. the verdict;
2. the rankers by group, with N and intervals, or per-key rows;
3. the split;
4. coverage and every count above (`no_query`, unrankable, excluded from stock, skipped);
5. one row per case, as in DD11's per-case state.

- Ids and paths are escaped. **The page contains ids and paths, but no diff text.**
- **Where the page may go.** The check runs against the **measured** repository.
  - **Refused:**
    - a path that resolves inside that repository's root and is not ignored (`git.is_ignored`);
    - anything inside `.git`;
    - a symlink, a directory, or an existing non-regular file, as `runstate.check_out_path`
      refuses.
  - **Allowed:** paths outside the repository, and ignored ones such as `.doodlebug/`.

**DD10: Safety and cost on real data.**
- **On the-one,** it runs only in doodlebug's plain clone `workspaces/rec/the-one`, which it
  reads. It runs no tests and writes nothing to the clone. Indexing and search write the
  per-user cache only.
- **Real-data runs and stock-ranker runs are outside the test suite.** They are logged with N,
  verdict, fused share, model loads, indexing time and wall time.
- **The sealed held-out rules are unaffected.** Records are the project's data, not
  `eval/sealed/`, and nothing in this flight is tuned on any of it.

**DD11: The JSON is a contract for Flight 4.**
- `doodlebug.measure/1` has these fields:
  - `verdict` and `metric` (the DD5 constants echoed);
  - `split`, `groups` and `rankers`;
  - `coverage` and `counts` (`no_query`, unrankable, excluded, skipped, unparsed);
  - `trees`, with `tests_in_scope` per tree;
  - `cases` (bounded by `--max-cases`), `run` (wall time, model loads, indexing seconds per
    tree) and `notes`.
- **Per-case state,** in the JSON and in the HTML row:
  - key, `created`, `tree` (commit, base or skipped) and `against`;
  - the label group (new, existing or unknown), and the labels with their ranks per ranker;
  - unrankable labels, as a count and a list with reasons;
  - `query_source` (diff or paths), and `no_query` with its reason, or "no stored change";
  - `mode` and `vectors` (none, partial or complete, with counts);
  - `excluded_from_stock` and its reason;
  - `pieces` and `at_cap`;
  - `trace_unlisted`;
  - coverage.

  The cases a ranker saw are listed, so Flight 4 scores the same cases.
- **Under `--keyword-only`,** the stock row, `at_cap`, the fused share and stock-minus-keyword
  are absent, and the JSON says so.
- The output follows `cli.py`'s `_dump` and exit-code conventions.
- Flight 4 adds a ranker (the trained model). The shape stays.

### Prerequisites
- [x] doodlebug 0.4.0 on `main`, with every record version readable.
- [x] **The plain clone** `workspaces/rec/the-one` at the-one's latest `main` (`83242553`):
  - 73 records, of which 41 are 0.2.0 and 32 are 0.4.0;
  - 41 usable failure **entries**, 12 distinct tests and 3 keys;
  - about 17 distinct failing states;
  - every `commit` present.
- [x] **doodlebug's `test-records/`:** 54 records and 15 failing records on 3 keys, 9 of them
  with a diff. The suite is one tier of about 25 files.
- [x] **The pinned model** is in the local cache, for the stock ranker. `dbug status` gives
  `model.usable: true` (2026-12-20).

### Pre-Flight Checklist
- [x] Open questions resolved
- [x] Design reviewed (Architect): two cycles, both folded in
- [x] The owner approves the spec (2026-12-20)

## In-Flight

### Technical Approach
- **`results.py`:**
  - the shared usable predicate and the per-record reader (DD2);
  - `summarize` calls the predicate, and its counts are unchanged, pinned by the existing
    status tests.
- **`measure.py`,** in stages, pure except `rank`:
  - `cases(...)` (DD2, DD4);
  - `query_for(case)` (DD3);
  - the metric, split, bootstrap and verdict (DD5, DD7);
  - `rank(tree, cases, ranker)` via `engine.index`/`engine.search`, one tree at a time (DD6);
  - `coverage` (DD8);
  - `render_html` (DD9).
- **`cli.py`:** `dbug measure [--repo] [--config] [--keyword-only] [--max-cases N] [--html
  FILE]`.
- **Tests:**
  - pure tests of the metric, split, bootstrap and verdict on hand-built cases;
  - one tiny git-building end-to-end test with `keyword_only=True`, loading no model;
  - **no golden files.**

### Checkpoints
- [ ] The metric constants (DD5, DD7 and `MIN_KEYS`) are pinned by a test before any real data
  is scored.
- [ ] Measure's usable entries before deduplication equal `dbug status`'s `usable.total` on both
  projects.
- [ ] `dbug measure` runs on doodlebug's `test-records/` and on the-one's clone. The report's
  N, verdict, fused share, model loads and wall time are logged.
- [ ] The HAT: the owner reads the HTML report and judges it.

### Adaptation Criteria
- **If indexing or model loads make the stock run too slow** on the-one, log the cost, ship the
  keyword run first, and batch model loads in a follow-up.
- **If most cases are `no_query` or paths-only,** report it plainly. That is a finding for the
  debrief, not a design change.

### Legs
- [ ] `cases` (high risk):
  - in `results.py`: the two-stage reader with the shared usable check, and the `results`
    wrappers for `read_change`, `read_manifest` and `path_ok`;
  - in `measure.py`: case building and deduplication across records, the change-to-state
    pairing by fingerprint, groups, and the tree choice;
  - entry parity with `dbug status`, tested.
- [ ] `queries` (medium risk):
  - diff and paths queries, with test paths dropped (manifest `kind` first, `discover` at the
    tree as the fallback);
  - the 0.2.0 header fallback through `path_ok`, with a hostile-header test;
  - `no_query` reasons and coverage (DD8).
- [ ] `metric` (medium risk): the pure metric, unrankable handling, the integer budget, the
  split, the key bootstrap with `MIN_KEYS`, and the verdict, all on hand-built cases. The
  constants are pinned.
- [ ] `rank-and-report` (high risk):
  - ranking tree by tree through `engine.index`/`engine.search`, with stock exclusion reasons;
  - the `doodlebug.measure/1` JSON with every per-case state, and `dbug measure`;
  - `versions.MEASURE_SCHEMA`;
  - real-data runs on both projects, logged.
- [ ] `html-docs-release` (medium risk):
  - `--html` with the path refusal;
  - docs: `interface.md`, the README, and CLAUDE.md's layering and cache note;
  - version 0.5.0.
- [ ] `hat-measure-report` *(optional; the owner opted in)*: the owner reads each project's
  rendered report. The expected verdict is "small" on both, so the HAT judges whether the page
  makes the data's state and the stock search's numbers clear.

## Post-Flight

### Completion Checklist
- [ ] All legs completed
- [ ] Code merged
- [ ] Tests passing
- [ ] Documentation updated

### Verification
- The fast suite and `ruff` pass. The suite grows by no more than about 3 s (Flight 2's debrief
  flagged suite time).
- **Tests cover:**
  - the metric at each budget, including the minimum of 1;
  - hit@k;
  - the key bootstrap's determinism with a seed;
  - the split: no key straddles, and the eval side holds at least a third;
  - the verdict at both sides of each minimum;
  - deduplication by (key, fingerprint);
  - unrankable labels;
  - diff and paths queries, and the trace fallback;
  - usable counts equal to `summarize`'s;
  - the HTML escaping ids, containing no diff text, and refusing a tracked path;
  - `no_query` counting, unrankable labels kept out of recall, and test paths dropped from the
    paths query;
  - a keyword-mode case excluded from the stock row.
- **Real data:** both projects' reports, with N, verdict and wall time, in the flight log.
