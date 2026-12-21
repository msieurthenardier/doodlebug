# Leg: rank-and-report

**Status**: completed
**Flight**: [Measure](../flight.md)

## Objective
Score the stock search for real. `dbug measure` does the following:
1. builds the cases (leg 1) and their queries (leg 2);
2. indexes each distinct tree once;
3. ranks every case with the stock (fused) and keyword rankers through `engine.search`;
4. turns the ranks into leg 3's `Ranked` input;
5. prints the `doodlebug.measure/1` JSON report.

Then run it on both projects' real data and log the numbers. The HTML page, the user docs and
the 0.5.0 release are the next leg.

## Context
- **The design:** flight DD4 (tree, suite, unrankable), DD5 (the call's arguments), DD6 (stock
  is really stock), DD10 (safety, cost) and DD11 (the JSON, per-case state). Read them.
- **The engine** (`src/doodlebug/engine.py`):
  - `index(*, repo, config, rev, scope, keyword_only, background=False) -> dict` returns
    `tests_in_scope`, `vectors` (`none`, `partial` or `complete`), `with_vectors`,
    `without_vectors`, `blobs_embedded`, `seconds` and `notes`. It embeds with no time budget.
  - `search(text, *, repo, config, rev, budget, scope, shape, compact, keyword_only,
    refresh_budget, background) -> SearchResult`. `to_dict()` has these fields:
    - `query` (`kind`, `mode` of `fused` or `keyword`, `pieces`);
    - `total_tests`, `returned` and `index` (`vectors`, `with_vectors`, `without_vectors`);
    - `no_query` (`{"reason"}` or None);
    - `notes`;
    - `tests`, rows with `id` and `rank`. **`id` is a dict,** `{"path": ..., "case": None}`
      (`render._id`). The rank map is `{row["id"]["path"]: row["rank"]}`. A path the renderer
      escaped (surrogates) does not match a label; treat it as not returned.
  - `refresh_budget=0` makes search embed nothing (`_refresh_vectors` returns at once).
  - The model loads inside each fused search (`refresh._load_model`).
- **Scope.** With no `scope`, `dbug query` ranks the default scope: the expensive tests when
  the config marks any. `--all` (`scope="all"`) ranks every test. The-one marks its browser tier
  expensive, so with the default scope its unit-test labels are "outside scope".
  - `dbug measure` takes `--all` exactly as `query` and `status` do (`cli._common`).
  - The real-data runs use both scopes on the-one, and log both.
- **The CLI's conventions** (`src/doodlebug/cli.py`):
  - `_common` gives `--repo`, `--config`, `--rev` and `--all`. Measure needs no `--rev`, so
    use `_common(p, rev=False)` and add `--all` itself, or extend `_common`;
  - `_dump` prints JSON;
  - a `DoodlebugError` becomes exit 2, with `{"error": ...}`;
  - the offline guard wraps every command except `model`.
- **The layering** (DD1, CLAUDE.md): `measure.py` may now import `engine`. It still never
  imports `report`, `runstate`, `change` or `pipeline`, and only `cli.py` imports `measure`.
  Update leg 1's AST layering test to allow `engine`.
- **The constants** are leg 3's, and pinned. This leg feeds them. It changes none.

## Inputs
- `src/doodlebug/measure.py` (legs 1–3), `engine.py`, `cli.py`, `versions.py` and `config.py`
  (`load`, `locate`, `explicit_path`).
- `tests/test_measure.py`, `tests/test_cli.py` and `tests/test_docs.py`. Check what
  `test_docs.py` asserts about CLI commands being documented. If it needs docs for a new
  command, add the minimum here; leg 5 writes the full docs.

## Outputs
- `versions.MEASURE_SCHEMA = "doodlebug.measure/1"`.
- `measure.measure(repo, config, *, scope=None, keyword_only=False, max_cases=MAX_CASES) ->
  dict`, the report.
- `dbug measure [--repo] [--config] [--all] [--keyword-only] [--max-cases N]`.
- Tests and the real-data log.

## Acceptance Criteria
- [ ] **AC1, the trees.**
  1. Group the scorable cases by `Case.tree`. A case with no tree is counted in
     `counts.skipped_no_tree` and is not ranked.
  2. For each tree, in a stable order (the earliest case's `created`), call `engine.index(repo,
     config, rev=tree, scope, keyword_only, background=False)` once, and
     `measure.test_ids_at(repo, config, tree)` once.
  3. Rank every case of that tree.
  4. Move on.

  The report's `trees` lists, per tree:
  - `tree` and `tests_in_scope`;
  - `vectors`, `with_vectors` and `without_vectors` after indexing;
  - `index_seconds` and `notes`.
- [ ] **AC2, the calls.** For each case, for each query leg 2 built:
  - **The queries:** the diff query when `diff_no_query` is None, and the paths query when
    `paths` is not None.
  - **The rankers:** `stock` (`keyword_only=False`), unless `--keyword-only`; and `keyword`
    (`keyword_only=True`).
  - **Each call:** `engine.search(text, repo=repo, config=config, rev=tree,
    budget=rank_budget(tests_in_scope), scope=scope, compact=True, keyword_only=...,
    refresh_budget=0, background=None)`.

  A label's rank is its row's `rank`, or None when the label is not returned.
- [ ] **AC3, unrankable labels** (DD4). The scope is decided from the one discovery per tree,
  with no extra search.
  - **`test_ids_at` returns both sets.** Change it to return `(all_ids, in_scope_ids)` from a
    single `discover.discover(repo, config, rev=tree)`. Leg 2's callers take `all_ids`.
  - **The scope rule.** `in_scope_ids` uses `prepare._prepare`'s rule, replicated in three lines
    (never import `pipeline`): `effective = "all" if scope == "all" or not any(e.expensive for e
    in config.tests) else "expensive"`. A test is in scope when `effective == "all"` or it is
    expensive. A test pins this against `engine.index` on a config with an expensive tier.
  - **Cross-check per tree:** `len(in_scope_ids) - index["skipped_missing_blobs"]` equals
    `index["tests_in_scope"]`. A mismatch is a tree note.
  - **The reasons:**
    - `"absent at tree"`: the label is not in `all_ids`, or it is in scope but was skipped for a
      missing blob (not returned and not rankable). Note the second.
    - `"outside scope"`: in `all_ids` but not in `in_scope_ids`.

  Unrankable labels get `rank` None and their reason, exactly as leg 3's `Ranked` expects.
- [ ] **AC4, stock is really stock** (DD6). Check a result in this order:
  1. **The engine's `no_query`** (which also yields keyword mode, since the semantic pass returns
     early). That query is not scored, and it is counted in `counts.no_query_mismatch`, not in
     the exclusions.
  2. **`query.mode == "keyword"`:** reason `"keyword mode"`, plus the vector state and the
     result's notes. This one branch covers `no_tokens`, `unavailable`, a load failure, vectors
     `none`, `config.mode == "keyword"` and a degraded cache. Add no separate branch for any of
     them.
  3. **`index.without_vectors > 0` on a fused result:** reason `"partial vectors"`. This is
     reachable: a blob too large to chunk, or a cache that cannot be written.
  4. **A search that raised a `DoodlebugError`:** reason `"error"`, with the message in the
     case's notes.

  An excluded result is **excluded from the stock row**. Two shortcuts and failures:
  - **No vectors:** when a tree's `index` reports `vectors == "none"`, its stock searches are
    skipped (each would load the model for nothing). Each such result is recorded as excluded,
    `"keyword mode (no vectors)"`, with the index notes. `run.searches` counts only calls
    actually made.
  - **A tree that fails:** an `index` or `discover` `DoodlebugError` (for example `GitError`)
    skips that tree's cases. They are counted in `counts.skipped_tree_error`, with a note, and
    the run goes on.

  An excluded case is not in the stock row's `Ranked`, but it is in the keyword row. The report
  gives `fused_share`: fused stock results over stock calls. Under `--keyword-only`, the stock
  row, `fused_share`, `at_cap` and stock-minus-keyword are absent, and `notes` says so.
- [ ] **AC5, engine agreement.** Leg 2 sends only queries it predicts will not be `no_query`:
  diffs with `diff_no_query` None, and non-empty paths. For both kinds:
  - an engine `no_query` is a disagreement, counted in `counts.no_query_mismatch` by query
    kind;
  - the case is not scored by that query.

  A test covers agreement on a tiny repository.
- [ ] **AC6, the report.** `measure.measure(...)` returns a dict with `schema` set to
  `versions.MEASURE_SCHEMA` and DD11's fields:
  - `verdict`: leg 3's `verdict(split)`, with `missing`;
  - `metric`: every leg 3 constant, echoed;
  - `split`: leg 3's `split(cases)`, over the scored cases;
  - `rankers`: for each ranker (`stock`, `keyword`) × query source (`primary`, `diff`,
    `paths`), and for each group (`all`, `new`, `existing`, `unknown`):
    - `group_summary`;
    - `bootstrap` for `recall` and `hit`;
    - `per_key` rows when the bootstrap is not computed.

    `primary` is each case's leg 2 `source`. `diff` and `paths` are the cases that had that
    query;
  - `paired`:
    - `stock_minus_keyword` (primary, stock-eligible cases);
    - `diff_minus_paths` (stock, or keyword under `--keyword-only`, over cases with both);
  - `coverage`: per group, the leg 2 `Coverage` summary (mean `content_share` over all and
    over diff cases, `source_present`, `over_budget`, `unparsed` and `unlisted`), plus `pieces`
    and `at_cap` (`pieces == versions.Q_MAXPIECES`, fused diff queries only), and
    `labels_in_change` per group;
  - `counts`:
    - `cases`, `keys`, `scored` and `usable_entries`;
    - `no_query`, by reason;
    - `unrankable`, by reason;
    - `excluded_from_stock`, by reason;
    - `skipped_no_tree`, `skipped_tree_error`, `unparsed`, `no_query_mismatch` (by query kind)
      and `paths_rescue`;
  - `trees` (AC1);
  - `cases`: one entry per scored case, with every DD11 per-case field, in `created` order.
    It holds no diff text and no query text;
  - `run`:
    - `seconds` (wall time) and `index_seconds` per tree;
    - `searches`;
    - `model_loads`: the fused results, plus the indexes that embedded
      (`blobs_embedded > 0`);
    - `scope` and `keyword_only`;
  - `notes`: leg 1's, leg 3's budget notes, and this leg's.
- [ ] **AC7, `--max-cases`.** `MAX_CASES = 1000` is the default. The cap works by **whole
  keys**, so a key is never cut:
  - take keys newest-first (by their latest `created`) while the total stays at most
    `max_cases`;
  - the newest key is always taken, even if it alone is over the cap.

  When the cap bites, a note says how many cases and keys were left out. The value must be at
  least 1; anything else is a `UsageError`.
- [ ] **AC8, the command.**
  - **Arguments:** `--repo`, `--config`, `--all`, `--keyword-only` and `--max-cases`, and
    **no `--rev`**. `_common(p, rev=False)` drops `--all` too, so add it explicitly. `_run`
    maps it to `scope="all"`, and a CLI test checks that.
  - **The config:** `config.load(config.locate(repo, args.config))`, which honours `--config`,
    then `DOODLEBUG_CONFIG`, then `doodlebug.toml` at the root, and raises `ConfigError` when
    there is none. Not `cli._config_for`, which swallows a missing config. Measuring needs the
    test globs.
  - **The engine calls:** pass the opened repository's root as `repo` and the loaded `Config`
    object as `config` (`_resolve_config` takes it as is). Call `engine.search` and
    `engine.index` through the module, never imported by name, so tests can monkeypatch them.
  - **Purity:** the engine calls live only in `measure()` and its tree loop. Legs 1–3's
    functions stay pure.
  - It finds the records with `results.results_dir(repo, config, None)`, builds the report and
    `_dump`s it. It exits 0 for any verdict.
  - It writes nothing into the repository. Only the per-user cache is written, by `index` and
    `search`.
- [ ] **AC9, the tests,** none loading the real model:
  - a tiny git repository with a config, two tests and records whose changes touch code. Run
    `measure.measure(..., keyword_only=True)` on it and check:
    - the ranks;
    - the report's keys and per-case fields;
    - `trees`;
    - an absent-at-tree label;
    - an outside-scope label (with an `expensive` tier);
    - `--max-cases` with a note;
  - stock exclusion, through a monkeypatched `engine.search` that returns `mode: "keyword"`,
    and another that returns `without_vectors: 1`;
  - `dbug measure --keyword-only` through `cli.main` on the same repository: exit 0, and the
    JSON parses with the schema;
  - the updated layering test: `engine` allowed; `runstate`, `report`, `pipeline` and `change`
    still forbidden;
  - a label found by its row's `id["path"]`;
  - a `config.mode = "keyword"` run: every stock result is excluded as keyword mode, and
    `fused_share` is 0;
  - the dumped report contains no diff or query text;
  - `.git` and the working tree are unchanged after a run, with the cache isolated as the
    conftest already does it.
- [ ] **AC10, the real-data runs.** Log each in the flight log: N (cases, keys), verdict,
  `fused_share`, `model_loads`, `index_seconds` per tree, wall time, and the primary recall and
  hit at each budget per group.
  - doodlebug's own repository: `uv run dbug measure` (records in `test-records/`), both
    `--keyword-only` and stock.
  - the-one's clone: `uv run dbug measure --repo workspaces/rec/the-one`, keyword-only and
    stock, each with and without `--all`.
    - Read-only: `index` and `search` read git objects and write only the per-user cache.
    - Run the stock runs in the background with a generous timeout. The first cold index of the
      the-one tier took 543 s on CPU (`docs/interface.md`). The-one's records name 3 distinct
      commits; doodlebug's name about 10.
    - Run the default scope first, so the `--all` run reuses its vectors. `--all` adds about
      566 unit-test files, and its cost is unmeasured; log it.
    - doodlebug's config has no expensive tier, so `--all` is a no-op there. Run it once only.
    - If the pinned model is not in the local cache, run keyword-only and say so; never fetch
      it without asking.
- [ ] **AC11, the checks.** `uv run pytest -m "not slow"`, `uv run ruff check .` and
  `uv run ruff format --check .` pass.

## Edge Cases
- **A tree with zero tests in scope:** its cases are skipped and counted, and nothing is ranked.
  This check comes before any search, since `rank_budget(0)` is 0, which `parse_budget`
  refuses.
- **A case whose diff and paths queries are both absent:** it is `no_query`, counted and not
  ranked.
- **`index` notes the model unavailable:** every stock result for that tree is keyword mode, so
  they are excluded. The tree's `notes` says why.
- **A label ranked by the keyword ranker but excluded from stock:** it is in the keyword row
  only. The paired comparison uses only cases present in both.
- **Records with no commit in the repository:** leg 1 marks no tree, and they are skipped and
  counted.

## Verification Steps
- `uv run pytest tests/test_measure.py tests/test_cli.py -x`, with a timeout, then the quick
  suite and lint.
- The AC10 runs, logged. Paste a compact table of the numbers into the flight log. The report
  JSON goes to the scratchpad, never into the repository.

## Implementation Guidance
1. `versions.MEASURE_SCHEMA`.
2. The tree loop and the calls (AC1, AC2), then unrankable labels (AC3).
3. Stock exclusion (AC4) and engine agreement (AC5).
4. Assemble the report (AC6) from legs 1–3's functions. Then `--max-cases` (AC7).
5. The CLI (AC8), and one README line naming `dbug measure`.
   `test_docs.py::test_every_subcommand_is_in_the_readme` requires it. Leg 5 writes the real
   docs.
6. Tests (AC9), the quick suite and lint.
7. The real-data runs (AC10). Keyword-only first, then stock in the background.

## Design Review
Cycle 1 (Developer, Sonnet): **approve with changes**. All findings are folded in. The two highs:
- **`rows[].id` is a dict:** ranks are keyed by `id["path"]`.
- **AC3 is decided:** the scope comes from the one discovery per tree, with the prepare rule
  replicated, pinned against `engine.index` and cross-checked per tree.

The mediums:
- the check order (`no_query` first) and the one keyword-mode branch;
- skipping stock searches for a `vectors: none` tree;
- tree-level errors skip and count;
- the config loaded with `config.locate`/`load`;
- `--all` explicit, with no `--rev`;
- the README line `test_docs` requires.

Also: `--max-cases` cuts by whole keys, and this leg follows leg 3 (both edit `measure.py`).

## Citation Audit
Citations are by symbol (`engine.index`, `engine.search`, `render.search_data`,
`render._query_info`, `render._id`, `prepare._prepare`'s scope rule, `cli._common`, `cli._dump`,
`config.locate`, `config.load` and `results.results_dir`).
They were checked against `main` at `dd4cbca` on 2026-12-20. The leg 1–3 symbols are as their
legs specify.

---

## Post-Completion
Completion steps are Flight Control protocol, driven by the execution workflow.
