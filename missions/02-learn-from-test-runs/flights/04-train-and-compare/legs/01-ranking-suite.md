# Leg: ranking-suite

**Status**: completed
**Flight**: [Train and compare](../flight.md)

## Objective
`dbug measure` ranks each case against a suite that holds its failing tests: the case's tree,
plus the tests its key's merge commit `M` added (the `merged` basis). Each case reports its
overlay, the counts give cases per basis, and the record set can be frozen with `--until`,
checked by `case_ids` and `cases_digest`.

## Context
- **Flight DD2, DD3 and DD5.** Read the flight spec's DD2 ("Each case is ranked against a suite
  that holds its failing tests"), DD3 ("The engine takes an overlay") and DD5 ("The evaluation
  set can be frozen") in full before starting.
- **Planning data, from the flight log, measured with a throwaway script over 0.5.0 output:**
  - **the-one** (clone `workspaces/rec/the-one`, at `657a2323`): 29 cases, 17 scored today.
    With the overlay, 29 of 29 have every label rankable. The three merge commits add 16
    (`8cec1e34`), 6 (`4c7f4e38`) and 10 (`4b573043`) tests.
  - **doodlebug:** 32 of 32 (15 today).
  - The script is `/tmp/claude-1000/s/473987944388/scratchpad/f4/option_e2.py`. It is a
    reference for the rule, not code to copy.
- **Measure's import rule holds** (CLAUDE.md): measure never imports `runstate`, `report`,
  `change` or `pipeline`. `cli.py` resolves the target and passes it in.
- **This leg changes no ranker and loads no new model.** The trained ranker is Leg 2.

## Inputs
- `src/doodlebug/measure.py`:
  - `cases()` builds one `Case` per (key, state). Its tree is resolved by `resolve(commit)`,
    else the base (`measure.py:cases` — `tree, tree_from = resolve(commit), "commit"`).
  - `measure()` groups by tree: `by_tree`, one `engine.index(rev=tree)` per tree, and
    `_Tree(tree, n, vectors, all_ids, in_scope, index_notes)`.
  - `build()` labels a missing id "absent at tree", and one not in scope "outside scope".
  - The report's `trees` rows and `run.index_seconds` are keyed by tree.
- `src/doodlebug/engine.py`: `search(...)` and `index(...)` call
  `prepare._prepare(repo, config, rev, scope, cache)`.
- `src/doodlebug/pipeline/prepare.py:_prepare`:
  - in-scope tests come from `discover(repo, cfg, rev)`;
  - git-sourced member blobs are checked by `git.present_blobs`;
  - `Prepared.all_ids` is `list(disc.tests)`.
- `src/doodlebug/discover.py`: `Member(path, blob, source)` and `FoundTest(id, expensive,
  members)`.
- `src/doodlebug/git.py`: `run(..., timeout=...)`, `resolve_commit`, `is_ancestor`,
  `is_shallow`, `empty_tree`, and the `--end-of-options` pattern in `resolve_tree`.
- `src/doodlebug/results.py:collect(directory, *, max_files, max_bytes)`. `RecordFacts.created`
  matches `_CREATED` (`YYYY-MM-DDTHH:MM:SSZ`).
- `src/doodlebug/cli.py`:
  - the `measure` command (`elif args.command == "measure":`);
  - `runstate.resolve_target(repo, cfg, flag)`, already imported by `cli.py` for `begin`.

## Outputs
- **`git.py`:** two read-only helpers, `first_add` and `added_paths`, each with a timeout.
- **`engine.search`, `engine.index` and `prepare._prepare`** take a keyword-only `extra_tests`.
- **`results.collect`** takes a keyword-only `until`.
- **`measure.py`:**
  - the overlay pass;
  - suites in place of trees;
  - `--until`, `case_ids` and `cases_digest`;
  - the case `overlay` and `overlay_note` fields;
  - `counts.bases`;
  - suite rows in `trees`.
- **`measure_html.py`:** each case's basis on the page, and the counts per basis.
- **`cli.py`:** `dbug measure --until TIME`, with the target passed in.
- **Tests,** **`docs/interface.md`** (the `dbug measure` section) and a **CLAUDE.md** line on
  `extra_tests`.
- **Real runs** of both projects, logged in the flight log.

## Acceptance Criteria
- [ ] **`git.first_add(repo, ref, paths, *, timeout)`** returns the full id of the oldest
  commit on `ref`'s first-parent chain that adds any of `paths`, or None.
  - It is one call:
    `git log --no-renames --diff-filter=A --first-parent --format=%H --end-of-options <ref> --
    :(literal)<p1> :(literal)<p2> ...`, taking the last line.
  - Every hit sits on one first-parent chain, so the last line is the oldest. No `is_ancestor`
    loop is needed.
  - A test proves that a repository with `diff.renames=true` and a renamed path still finds the
    add.
  - A test proves that a path added only on a merged side branch (a true merge, not a squash) is
    found at the merge commit, not on the side branch.
- [ ] **`git.added_paths(repo, commit, *, timeout)`** returns the paths `commit` adds against
  its first parent (`diff-tree -r --no-renames --diff-filter=A --name-only -z`). The parent probe
  uses `--end-of-options`. A root commit is diffed against `git.empty_tree`, and a test covers
  it.
- [ ] **The git-helper tests live in `tests/test_results.py`,** beside
  `test_merge_base_and_shallow` and `test_is_ancestor_answers_both_ways`, using its `gitrepo`
  fixture.
- [ ] **`engine.search` and `engine.index`** accept `extra_tests: Sequence[FoundTest] | None =
  None`, passed to `prepare._prepare`. Inside `_prepare`:
  - an extra test whose id discovery already found is dropped (the tree wins);
  - the others go through the same scope filter (`effective == "all" or t.expensive`) and
    `present_blobs` check as discovered tests;
  - their ids are appended to `Prepared.all_ids`;
  - a member whose `source` is not `"git"` raises `ValueError`;
  - `engine.search` ignores a `background` hook when `extra_tests` is given. The hook would pin
    a background build to `p.rev` and miss the overlay. Measure passes none anyway.
- [ ] **The query path is unchanged.** `cli.py`'s `query`, `index` and `status`,
  `mcp_server.py` and `report.py` never pass `extra_tests`.
  - `tests/test_query.py` and `tests/test_mcp_server.py` pass unmodified.
  - A new test shows that `engine.search` with `extra_tests=None` returns the same `to_dict()`
    as with the argument omitted, except for timing fields.
- [ ] **An overlay test is searchable.** In a temporary repository, a test present only at
  another commit, given as `extra_tests`:
  - is returned by `engine.search` at the first commit;
  - is counted in `tests_in_scope` by `engine.index`;
  - is recognised as a test id when the query names its path (`keyword.analyze` against
    `all_ids`).
- [ ] **`results.collect(..., until=None)`:** with `until` set, records whose `created` is later
  are skipped before `facts.add`, so flakes, usability and `records` are as of `until`.
  - Skipped records still count against the read bounds (`max_files`, `max_bytes`), because
    they are read before they are skipped.
  - `status` and `report.py` never pass `until`, and their tests pass unmodified.
  - A test shows that a record after `until` that would verify a flake leaves the earlier
    failure usable.
  - `cases()`'s `counts.records` is the count after `until`.
- [ ] **The overlay pass in `measure`:**
  - **When it runs:** for each key with at least one label absent at a case's tree (not in
    `test_ids_at(tree)`'s all ids), after `cases()`.
  - **The ref:** `refs/remotes/origin/<target>`, else `refs/heads/<target>`, the first that
    resolves.
  - **`M`:** `first_add(ref, <all the key's absent label paths>)`.
  - **The overlay:** the tests discovered at `M` (`discover.discover(repo, config, rev=M)`, with
    the working tree's config, as `test_ids_at` uses) whose id is in `added_paths(M)`, within
    the effective scope.
  - **No overlay:** the case keeps its tree and gains `overlay_note`, one of:
    - `no target` (no target was given);
    - `target ref not found`;
    - `history is shallow` (`git.is_shallow`);
    - `no merge commit found`;
    - `overlay failed: <short reason>` (a `DoodlebugError` from a helper or from discovery at
      `M`, caught; the run continues).
  - **An incomplete overlay:** when `M` exists but some of a case's absent labels are still
    absent from its suite, the case's `overlay_note` is
    `overlay incomplete: N failing test(s) still absent`. This happens when a different commit
    added them, or a path was deleted and added again.
  - **The per-label reason and `not_scored` are unchanged.** The per-label `unrankable` reason
    stays exactly `"absent at tree"`, the key in `counts.unrankable`. `not_scored` keeps its
    0.5.0 text. The note lives only in `overlay_note`, so `tests/test_measure.py:1164` and
    `:1177` keep passing unmodified.
- [ ] **Suites replace trees:**
  - a suite is (tree, `M` or None);
  - `by_tree` becomes per-suite;
  - each suite is indexed once with its `extra_tests`;
  - its `all_ids` and `in_scope` are the tree's plus the overlay's;
  - `queries_for` and `build()` use the suite's ids.
- [ ] **Two keys sharing a commit tree with different overlays are two suites.** A test covers
  it: `trees` has two rows with the same `tree`, and `run.index_seconds` has two entries.
- [ ] **The report stays `doodlebug.measure/1`,** with additive changes only:
  - each case row gains `overlay` and `overlay_note` (a string or null). `overlay` is
    `{"basis": "merged", "commit": M, "tests": N}` or null, where `N` is the overlay tests
    passed to the engine: added by `M`, discovered there, and in scope;
  - `counts.bases` gives the case count per basis, `merged`, `commit` and `base`, over the
    ranked cases (`done`: every case that reached a search);
  - each `trees` row gains `suite` (the tree, or `<tree>+<M>`) and `overlay`, and keeps `tree`;
  - `run.index_seconds` is keyed by `suite`;
  - `run` gains `target`, `target_source` and `until`.
- [ ] **`--until TIME`** on `dbug measure` (`measure.measure(..., until=...)`):
  - accepts `YYYY-MM-DDTHH:MM:SSZ`, or `YYYY-MM-DD` meaning `T23:59:59Z` UTC (the help says
    UTC);
  - is checked in `cli.py` (exit 2) and again in `measure.measure`, which raises `UsageError`
    for a non-normalised value, as `max_cases` is checked in both;
  - anything else is a usage error (exit 2) naming both forms;
  - only records created at or before `TIME` are read.
- [ ] **`case_ids` and `cases_digest`:**
  - `case_ids` is the sorted list of `"<state> <key_text> <label ids, sorted, comma-joined>"`
    for every scored case (`scored_cases`), after `--until` and `--max-cases`;
  - the digest therefore pins the cases and their labels: a late record that adds a failing
    test to an existing case changes it;
  - `cases_digest` is the SHA-256 hex of `"\n".join(case_ids) + "\n"`;
  - both are present even when `--max-cases` cut cases, and both are empty-safe (an empty list
    has the digest of `"\n"`);
  - **A test shows the digest changes** when a record adds a new case, and when a record adds a
    label to an existing case, and that `--until` before those records' `created` restores it.
  - **The docs say what the digest pins:** cases and their labels, not query text or ranks.
- [ ] **The page shows each case's basis.** It shows `merged` with `M`'s short id and the
  overlay count, or `commit` or `base` with the `overlay_note` when present. The counts per
  basis go with the case totals, and standard terms are glossed (the owner's rule).
- [ ] **`cli.py` resolves the target** with `runstate.resolve_target(repo, cfg, None)` and
  passes `target` and `source` to `measure.measure`. The resolver's note joins the report's
  notes.
  - `measure.py` gains no import of `runstate`. The existing layering test
    (`test_measure_and_its_page_import_no_runstate_change_report_or_pipeline`) passes.
  - A new AST test asserts that `first_add` and `added_paths` are referenced only in `git.py`
    and `measure.py`.
  - CLAUDE.md's measure paragraph says measure finds `M` through those helpers.
- [ ] **Docs:** `docs/interface.md`'s `dbug measure` section explains:
  - the suite and the `merged` basis, with its leakage stated: overlay tests are scored as
    merged;
  - `overlay_note`;
  - `--until`, `case_ids` and `cases_digest`.

  CLAUDE.md says `engine.search` and `index` take `extra_tests` for measure (and, from Leg 3,
  train) only, and the query path never passes it.
- [ ] **Real runs, recorded in the flight log,** each with cases, scored cases, the counts per
  basis, and the overlays per key with `M` and test counts:
  - `dbug measure --repo workspaces/rec/the-one --all --keyword-only`;
  - the same with the stock ranker, plus `fused_share` and the seconds;
  - `dbug measure --keyword-only` on doodlebug.

  The-one must reach at least 80% of cases with every label rankable (the divert criterion).
  `git -C workspaces/rec/the-one status --porcelain` is empty after the runs.
- [ ] `uv run pytest -m "not slow"` passes (`DOODLEBUG_RUN_LABEL=agent:developer`), and so do
  `uv run ruff check .` and `uv run ruff format --check .`.

## Verification Steps
- `uv run pytest tests/test_measure.py tests/test_measure_html.py tests/test_query.py
  tests/test_mcp_server.py tests/test_results.py -q` (plus wherever the git-helper tests
  land).
- `DOODLEBUG_RUN_LABEL=agent:developer uv run pytest -m "not slow" -q`.
- `uv run ruff check . && uv run ruff format --check .`.
- `uv run dbug measure --repo workspaces/rec/the-one --all --keyword-only > <scratch>/the-one-kw.json`,
  then read `counts.bases`, `counts.scored` and each case's `overlay`.
- `uv run dbug measure --repo workspaces/rec/the-one --all --html <scratch>/the-one.html >
  <scratch>/the-one.json`, with the stock ranker. The model is cached; nothing is fetched.
- `uv run dbug measure --keyword-only` in the repository root.
- `uv run dbug measure --repo workspaces/rec/the-one --all --keyword-only --until 2026-12-20`
  runs, with fewer cases.
- `git -C workspaces/rec/the-one status --porcelain` is empty.
- Grep: `grep -n "extra_tests" src/doodlebug/cli.py src/doodlebug/mcp_server.py
  src/doodlebug/report.py` returns nothing.

`<scratch>` is `/tmp/claude-1000/s/473987944388/scratchpad/f4/leg1`. Never write the pages or
JSON inside either repository.

## Implementation Guidance

1. **The git helpers** (`git.py`):
   - `first_add` and `added_paths` go beside `merge_base` and `is_ancestor`.
   - Pass `timeout=` (a module constant, such as `HISTORY_TIMEOUT = 60.0`) to `run`.
   - Refuse a ref or commit that starts with `-`, as `resolve_tree` does.
   - Parse `-z` output with `_text`.
   - Find the parent with `rev-parse --verify --quiet --end-of-options <commit>^1` (`ok=(0, 1)`);
     an empty answer means a root commit, so use `empty_tree(repo)`.

2. **The engine overlay** (`prepare.py`, `engine.py`):
   - Add `extra_tests` to `_prepare`'s signature, keyword-only, default None.
   - Validate the members' sources first.
   - Merge after `in_scope` is computed and before the `wanted`/`present` check, so missing
     blobs are skipped and counted exactly like discovered ones.
   - Append the overlay ids to `all_ids`. Leave `disc` (the `Discovery`) untouched, so
     `prepared_notes` counts only real discovery.
   - In `engine.search` and `engine.index`, add the keyword and pass it through. In `search`,
     drop the `background` hook when `extra_tests` is given. Change nothing else.

3. **`results.collect(until=...)`:** skip a record whose `created > until` before
   `facts.add`. Strings in `_CREATED` form compare correctly as text.

4. **Measure's overlay pass** (`measure.py`):
   - Write a helper, `overlays(repo, config, cases, target, scope, ids_cache) ->
     dict[key_text, Overlay | str]`: an `Overlay(commit, tests)`, or a note string. Catch
     `DoodlebugError` (`GitError` and `UsageError` included) per key.
     - `tests` is the tuple of `FoundTest` from discovery at `M` whose id is in
       `added_paths(M)`.
     - Reuse one per-tree cache of `test_ids_at` results, and add an entry for `M`.
   - Build suites: `(c.tree, overlay.commit if overlay else None)`.
   - Order suites as trees are ordered today: by the earliest created case, then the suite
     label.
   - Index each suite with `engine.index(..., extra_tests=overlay.tests or None)`, and search
     with the same `extra_tests` in `_search`. Add a parameter. `_Tree` gains `overlay: str |
     None` and `extra: tuple[FoundTest, ...]`.
   - `all_ids` and `in_scope` for the suite: the tree's sets united with the overlay ids. For
     `in_scope`, only overlay tests within the effective scope.
   - Keep `tree_from` as it is. The basis for `counts.bases` is `"merged"` when the case has an
     overlay, else `tree_from`.
   - Leave the per-label reasons and `not_scored` text as they are. The notes go only in
     `overlay_note`.

5. **`--until`:**
   - `measure.measure(..., until: str | None = None)` passes it to `cases()`, and `cases()`
     passes it to `results.collect`.
   - Parse and validate it in `cli.py` (`_until(value) -> str`), as `--max-cases` is checked.
   - Record it in `run.until`.

6. **`case_ids` and `cases_digest`:** top-level report keys. Compute them over the scored
   cases after capping; use `hashlib.sha256`.

7. **The page** (`measure_html.py`):
   - Add a basis cell or line to each case row, as the "not scored" reason is shown today.
   - Add a "Ranking suite" line under the counts: N merged, N commit, N base.
   - Gloss "suite" once in the definitions: "the tests a case is ranked against".
   - Keep `render_html` a pure function of the report.

8. **cli:**
   - `dbug measure` gains `--until TIME` (help: "rank only records created at or before TIME:
     YYYY-MM-DD or YYYY-MM-DDTHH:MM:SSZ").
   - Resolve the target with `runstate.resolve_target(repo, cfg, None)` and pass `target=` and
     `target_source=`.
   - Put the note into the report's `notes`. Pass it to measure, which owns the list.

9. **Tests:** extend `tests/test_measure.py`, `tests/test_measure_html.py`,
   `tests/test_query.py` (the `extra_tests=None` identity), and `tests/test_results.py` (for
   `until`). Put the git-helper tests where `git.py`'s tests live (look for `is_ancestor` or
   `merge_base` in `tests/`).
   - **Building repositories:** follow the existing temporary-repository helpers in
     `tests/test_measure.py`.
   - **Squash merge:** commit the test file on main with a sibling test in a new commit after
     the branch commit, and do not merge the branch.
   - **True merge:** `git merge --no-ff`.
   - **Shallow clone:** `git clone --depth 1 file://...`.
   - **Tests that pin the `trees` rows** (`tests/test_measure.py` around lines 790, 822 and 944)
     keep passing. Rows keep `tree`, so the existing assertions hold.

10. **Docs** last. Then run the real runs and log them in the flight log.

## Edge Cases
- **A label absent at the tree, and also never added on the target** (an abandoned branch):
  `no merge commit found`, and the label stays "absent at tree".
- **A key whose cases sit on different trees:**
  - one `M` per key;
  - each case's suite is (its tree, `M`);
  - an overlay test already in that tree is dropped by `_prepare` (the tree wins).
- **The label is in the tree but outside scope:** not absent, and no overlay is needed for it.
- **`M` adds a file that is not a test:** it is not in discovery at `M`, so it is not in the
  overlay.
- **`M` adds a test outside scope:** it is left out of `in_scope`, as `_prepare` filters it.
- **`target` is None** (no `origin/HEAD` and no `[results] target`): every key that needs an
  overlay gets `no target`. Measure still runs.
- **A shallow clone:** `history is shallow`, with no git log call.
- **A path with special characters:** `:(literal)` stops pathspec magic. Test one path with
  `*` or `[` in its name if the existing tests do the same for discovery; otherwise rely on
  `:(literal)`.
- **A git error or timeout in a helper, or `discover` at `M` raising:** the key gets
  `overlay failed: <reason>`, its cases keep their trees, and measure continues.
  - A test monkeypatches `git.first_add` to raise `GitError` and checks the run completes with
    the note.
- **A suite whose index fails:** its row keeps `error` (`tests/test_measure.py:944`), and its
  cases count in `skipped_tree_error`, as today.
- **Old report fixtures:** the `tests/test_measure_html.py` fixtures have no `suite`, `overlay`,
  `overlay_note` or `counts.bases`. The page reads them with `.get` and renders as 0.5.0 did.
- **`--until` earlier than every record:** zero cases. The report is valid, with empty
  `case_ids` and the verdict "small".

## Files Affected
- `src/doodlebug/git.py`: `first_add`, `added_paths` and `HISTORY_TIMEOUT`.
- `src/doodlebug/pipeline/prepare.py`: `extra_tests` in `_prepare`.
- `src/doodlebug/engine.py`: `extra_tests` passed through `search` and `index`.
- `src/doodlebug/results.py`: `collect(until=)`.
- `src/doodlebug/measure.py`:
  - the overlay pass, suites, `until`, `case_ids` and `cases_digest`;
  - the report fields.
- `src/doodlebug/measure_html.py`: the basis per case and the counts per basis.
- `src/doodlebug/cli.py`: `--until` and the target.
- Tests: `tests/test_measure.py`, `tests/test_measure_html.py`, `tests/test_query.py`,
  `tests/test_results.py`, and the git-helper tests.
- `docs/interface.md` and `CLAUDE.md`.
- `missions/.../04-train-and-compare/flight-log.md`: the leg entry and the real runs.

## Citation Audit
Checked against `50eef1b` on 2026-12-21:
- `measure.py:cases`: the `resolve(commit)` snippet is present.
- The `by_tree`, `_Tree` and `build()` labels are present.
- `prepare._prepare`'s `wanted`/`present` check and `all_ids = list(disc.tests)` are present.
- `git.resolve_tree` uses `--end-of-options`.
- `results._CREATED` is present.
- `tests/test_measure.py` lines 790, 822 and 944 pin `trees` rows by `tree`.
- `cli.py` imports `runstate` and calls `resolve_target` (line 323).

All are current.

---

## Post-Completion
Completion steps — status transitions, flight-log update, checking off in the parent flight, and commit — are Flight Control protocol, driven by the execution workflow. Not repeated here.
