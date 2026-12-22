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

### 2026-12-21: execution start
- **Spec merged** (PR #12, `50eef1b`). Branch `flight/04-train-and-compare`, and the flight is
  `in-flight`. Crew file: `.flightops/agent-crews/leg-execution.md` (Developer and Reviewer on
  Sonnet).
- **Leg 1 `ranking-suite`: tiered high.** It changes the shared interface `engine.search` and
  `index` (DD3, consumed by `cli`, `mcp_server`, `report` and `measure`), changes measure's unit
  of indexing, and adds `results.collect(until=)`, shared with `status`. It gets a Developer
  design review.
- **Leg 1 design review** (Developer, Sonnet): **approve with changes**, with 2 high issues,
  both folded in:
  - **`case_ids` did not pin labels.** Entries now carry the sorted label ids, so a late record
    that adds a label changes the digest.
  - **Putting the note in `not_scored` would break `test_measure.py:1164` and `:1177`.** The
    per-label reason and `not_scored` stay as in 0.5.0; the note lives only in `overlay_note`.
  - **Mediums folded in:**
    - `first_add` takes all of a key's paths in one call (the last line is the oldest);
    - `overlay incomplete: N` and `overlay failed: <reason>` notes;
    - `counts.bases` is over ranked cases, and `case_ids` over scored cases after the caps;
    - `overlay.tests` is defined;
    - `index_seconds` per suite, tested;
    - an AST test pins the callers of the new git helpers;
    - `collect(until=)`'s semantics and a flake test;
    - the background hook is dropped when `extra_tests` is set;
    - `--until` is checked in `cli` and `measure`.
  - A second review was skipped: the changes tighten and clarify within the same design, with
    no new surface. The leg is `ready`.

## Leg 1: ranking-suite

**Implemented.**
- `git.first_add(repo, ref, paths, *, timeout)` and `git.added_paths(repo, commit, *, timeout)` (`HISTORY_TIMEOUT` 60 s), as specified (`:(literal)` pathspecs, `--no-renames`, `--end-of-options`, root commit against `empty_tree`).
- `extra_tests` (keyword-only) on `prepare._prepare`, `engine.search` and `engine.index`; non-`git` members raise `ValueError`, an id found by discovery wins, a repeated overlay id counts once, `search` drops a `background` hook when it is given. The query path never passes it (a test greps `cli.py`, `mcp_server.py`, `report.py`).
- `results.collect(until=)`, skipping after the read bounds and before `facts.add`.
- `measure.py`: `overlays()` (one `M` per key; notes `no target`, `target ref not found`, `history is shallow`, `no merge commit found`, `overlay failed: ...`, `overlay incomplete: N ...`), suites in place of trees, `parse_until`, `case_ids`, `cases_digest`, case `overlay` and `overlay_note`, `counts.bases`, `trees[].suite` and `overlay`, `run.target`, `target_source`, `until`, `run.index_seconds` keyed by suite. `measure_html.py` shows the basis in the tree cell, the counts per basis and a "Ranking suite" definition. `cli.py`: `--until`, and the target through `runstate.resolve_target` (measure's import rule intact).
- Docs: `docs/interface.md` (`dbug measure`) and the `CLAUDE.md` measure paragraph.
- Overlay rule (corrected, see Revision): one `M` per key, and every case of a key that has an `M` ranks against (its tree, `M`).

**Tests.** `uv run pytest -m "not slow"`: 976 passed, 2 deselected, about 92 s (after the revision). `ruff check` and `ruff format --check` clean. `test_the_command_maps_all_and_max_cases` had to change (it pins the exact kwargs `cli` passes to `measure`, which now include `target`, `target_source`, `target_note` and `until`); no other existing test changed.

**Revision (Flight Director's call: spec conformance, DD2 "one M per key", the same candidate set within a key).** My first version applied the overlay only to cases with an absent label. Now every case of a key with an `M` is ranked against (its tree, `M`); a path already in the tree still wins; keys with no absent label anywhere have no `M`. `overlay_note` texts are unchanged (`overlay incomplete` per case; `no target` and the other notes only for a case with an absent label). New test `test_every_case_of_a_key_shares_its_overlay` pins it (one case with an absent label, one with all labels present: both get the overlay, the second's suite holds `M`'s tests). `docs/interface.md` updated. The real runs below are the re-runs.

**Real runs** (scratch: `/tmp/claude-1000/s/473987944388/scratchpad/f4/leg1`; `git -C workspaces/rec/the-one status --porcelain` empty after all runs). Target `main` (from `[results] target`).
- **the-one, `--all --keyword-only`:** 29 cases, 29 scored, 0 unrankable; `counts.bases` merged 21, commit 8, base 0; 5 suite rows (825, 825, 831, 841, 841 tests); 4.4 s. Overlays per key: `flight/01-the-engine` `8cec1e34` 16 tests; `flight/02-seeing-and-stopping-them` `4c7f4e38` 6; `flight/03-sub-agents-left-running` `4b573043` 10. No `overlay_note`. Digest unchanged: `521862cc8893acafebe55ea692a436ed2b80761b1bdf757394f7aa9377ea3069`.
- **the-one, `--all` with the stock ranker (+ `--html`):** same cases, scored and bases; `fused_share` 1.0; 82 searches, 41 model loads; 42.1 s (fewer suites, so fewer indexes than the first version's 103 s).
- **doodlebug, `--keyword-only`:** 39 cases, 39 scored, 0 unrankable; bases merged 23, commit 16, base 0; overlays `flight/01-legs-5-6` `97815c78` 1 test, `flight/03-measure` `82cbb2d5` 1 test; 7 suite rows; 4.3 s (the records grew by one case since the first run: a pytest session recorded).
- **the-one `--until 2026-12-20 --keyword-only`** (first version, rule-independent): 28 cases, `run.until` `2026-12-20T23:59:59Z`.

### 2026-12-21: Leg 1 landed; Leg 2 design
- **Leg 1 `ranking-suite` landed** (see its entry below).
  - The Flight Director overrode one judgement call: the Developer had applied the overlay only
    to cases with an absent label. DD2 says every case of a key shares it, so the Developer
    revised it.
  - Final real runs:
    - **the-one:** 29 of 29 scored; bases 21 merged, 8 commit; stock `fused_share` 1.0 in 42 s.
    - **doodlebug:** 39 of 39.
- **Leg 2 `local-models`: tiered high.** It changes the shared interfaces `semantic.Model` and
  `available` (on the query path), `config.parse` and `Cache` (a new delete), and adds a
  storage lifecycle (save, check, prune) with cache freshness. It gets a Developer design
  review.
- **Leg 2 design review** (Developer, Sonnet): **approve with changes**, with 2 high issues,
  both folded in:
  - **`drop_vectors` would not be one transaction.** The connection is autocommit, so it now
    uses explicit `BEGIN IMMEDIATE` and `COMMIT`; a lock returns None without degrading.
  - **The tamper test conflicted with the memo.** The memo is a named seam, it stores successes
    only, a size mismatch is refused, and an mtime-only change falls to the hash.
  - **Mediums and lows folded in:**
    - `fused_share_trained`, `trained_calls` and a per-suite `trained` index sub-object;
    - per-ranker vector state;
    - `excluded_from_trained` per case and on the page;
    - the local `available` reason;
    - `saved` with microseconds;
    - shared-revision `sides`;
    - an explicit file allowlist;
    - path validation;
    - the config refusal is checked before the regex;
    - the smoke model is pruned with `keep=0`.
  - Not re-reviewed: the changes tighten the same design. The leg is `ready`.

## Leg 2: local-models

**Implemented.**
- `semantic.py`: `pool` (the one CLS pooling and L2 normalisation, called by `Model.encode`), `model_path` (the one resolver; a `local/` repo needs a 40- or 64-hex project and a 64-hex revision, else None, never the hub), `_VERIFIED` memo, `_verify_local` (size against the metadata, then a hash once per (path, size, `mtime_ns`); a failure is `ValueError`), local branch in `Model.__init__` (absolute path, no revision or `cache_dir`), `available()` with the local reason text, and `fetch` refusing `local/`. `snapshot_files` goes through `model_path`; for a local model it also refuses an index file or a size different from the metadata, without hashing.
- `cache.py`: `models_dir()` and `Cache.drop_vectors(spec)` (`BEGIN IMMEDIATE`, three DELETEs with `vec_key` last, `COMMIT`; None without degrading when degraded, absent or locked).
- `git.root_commits`, and `models.py` (`project_id`, `save`, `list_models`, `resolve`, `prune`), with the layering as specified.
- `config.py`: the `local/` refusal before the pattern (text pinned by a test) and the `model_source` comment.
- `measure.py`: `trained`/`trained_meta`, per-run `rankers`, a per-suite trained index (`trees[].trained`, `error` on a failed index), per-ranker vector state on `_Tree`, `_search` treating stock and trained as semantic, `excluded_from_trained` (counts and each case), `trained_calls`, `fused_share_trained`, `paired.trained_minus_stock`, `run.model`, and the `--keyword-only` error. `RANKERS` is now the full three-name order.
- `measure_html.py`: trained row, paired section, "trained excluded" column, counts rows, and the trained definition (with revision prefix and example counts from `run.model.meta.examples`); "compares two/three rankers" follows the report.
- `cli.py`: `--model REV` (resolved with `models.resolve`; `trained` kwargs passed only when given, so the pinned kwargs test is unchanged).
- Docs: `docs/interface.md` (`--model`, the trained row, a "Trained models" section) and `CLAUDE.md` (a `models.py` paragraph).

**Judgement calls (check against the spec).**
- `save` takes `saved=` as a keyword argument for tests, and `meta` keys are stored as given beside the fixed fields; the page reads `meta["examples"]` (a mapping of counts, or an int) for the gloss. Leg 3 should store its example counts under `examples`.
- `snapshot_files` for a local model also returns None on a size mismatch with the metadata (so `available()` reports "missing or incomplete" for a resized file, and nothing is hashed).
- `drop_vectors` also returns None when the cache's vector tables are overlays (`_vdone` not `main.`), not only when `degraded` is set.
- `prune` reports a vector row count of 0 for a key whose rows were already absent, and always lists a removed revision even if the directory had already gone.
- `run.model` is null (the key is always present) when no model is given; the spec said "else null".
- The AST layering test pins that only `cli.py` imports `models` (Leg 3 must extend it for `train.py`).

**Tests.** `DOODLEBUG_RUN_LABEL=agent:developer uv run pytest -m "not slow"`: all passed (1010 executions in the last record). New: `tests/test_models.py` (27), plus trained tests in `test_measure.py` and `test_measure_html.py`. `ruff check` and `ruff format --check` clean. The existing semantic tests pass unmodified.

**Smoke run** (the-one clone, `--all`, scratch `/tmp/claude-1000/s/473987944388/scratchpad/f4/leg2`; the clone's `git status --porcelain` is empty). The real granite snapshot was saved as a `compare` model (`dcbfaf2e...`, project `49f49fc0...`).
- 29 of 29 cases scored; `fused_share` and `fused_share_trained` both 1.0; no exclusions; 123 searches, 87 model loads.
- Trained ranks equal stock's on every label (0 mismatches), the trained and stock summaries are identical, and `trained_minus_stock` is 0.0 at every budget (1%, 5%, 10%, 25%, @10, @25) over 29 pairs.
- Time and extra indexing: identical weights still embed every suite under the new key. The first attempt was killed by my own 550 s timeout after 9 min (vectors persist per blob, so the rerun resumed); the rerun took 1917 s (32 min) of wall time and about 303 min of CPU on a loaded host (load average about 21). The five suites' trained indexes embedded 655, 21, 19, 18 and 23 blobs in that rerun, 1584 s for the first suite and 40-63 s for the others. Stock alone is about 42 s once its vectors are cached. This is the one-time cost of a new vector key; expect Leg 3's real runs to cost the same per distinct model.
- Prune: `models.prune(project, keep=0, cache=Cache.open(busy_timeout=5.0))` removed the model and dropped 12029 vector rows; the models directory is empty again.

### 2026-12-22: Leg 2 landed; Leg 3 design
- **Leg 2 `local-models` landed.** In the smoke run, trained equalled stock on 29 of 29 cases
  (`trained_minus_stock` was 0 at every budget), and prune dropped 12,029 vector rows.
  - **Cost found:** a new model key re-embeds every suite on the CPU. That took 1917 s, 1584 s
    of it the first suite's 655 blobs, at a load average near 21. This feeds DD11 (re-indexing
    dominates), and Leg 3's smoke run is a background command.
  - **Its judgement calls are accepted:**
    - `saved=` is injectable;
    - a size mismatch makes `snapshot_files` None;
    - overlay tables also return None from `drop_vectors`;
    - `run.model` is null when absent;
    - the example counts go under `meta["examples"]`.
- **Leg 3 `train`: tiered high.** It adds a new module and lifecycle, changes `refresh` on the
  query path (`document_chunks`), changes the page signature, and adds a CLI command. It gets a
  Developer design review.
- **Leg 3 design review, cycle 1** (Developer, Sonnet): **approve with changes**, with 3 high
  issues. The leg was rewritten:
  - **Memory:** training batch 16 without checkpointing needs about 10–17 GB of activations.
    Now there is gradient checkpointing, an OOM fallback that halves the batch, and non-diff
    anchors capped at 1024 tokens for training.
  - **Suites and members were not reachable through public functions.** `measure.suites` and
    `measure.capped` are extracted, and `train` imports `discover`.
  - **The sets were undefined.** The train and eval sets follow the pre-run split's keys; the
    all set is every capped case with a tree; each set is deduped on its own.
  - **Mediums folded in:**
    - the anchor uses the suite's `all_ids`, and `no_query` gives no example;
    - the page is rendered in `cli` (`train` imports no `measure_html`), and the path is checked
      before anything runs;
    - the meta holds flat example counts and its side;
    - the encoding check compares fp32;
    - dedupe covers every role, B = 1 steps are skipped, and first-fit batching is defined;
    - `comparison_valid` against the pre-run;
    - CPU peak memory from `VmHWM`;
    - encodes are memoised;
    - `json_text` moves to `keyword`;
    - missing blobs are skipped;
    - layering tests;
    - the hard-negative budget.
  - The changes were substantive, so a second review was spawned.
- **Leg 3 design review, cycle 2** (Developer, Sonnet): **approve with changes**, with no high
  issues. Cycle 1 is resolved; the pre-run and full split are equal by construction
  (`scored_cases` is keyed on `keyword/primary`).
  - Ten amendments were appended to the leg as a binding section:
    - the `activation_checkpointing_enable` API;
    - `measure.suites` returns errors and notes;
    - the primary query is defined;
    - CLAUDE.md's lazy-import rule covers `train.py`, with an AST test;
    - the divert covers fits only, with 40–60 minutes expected end to end;
    - the explicit call flags, the repo id, and freeing the base model before `fit`;
    - which meta wins.
  - The leg is `ready`.

## Leg 3: train

**Implemented.**
- **Shared pieces.** `keyword.json_text` (`pipeline/text._json_text` is that function), `semantic.document_chunks(path, data, tok)` (`refresh._read_chunks` calls it), `measure.capped` (the public `_cap`), `measure.records_dir`, and `measure.suites(repo, config, cases, *, target, scope, ids_of) -> (dict[(key_text, state), Suite], notes)` with `measure.Suite` (`tree`, `overlay`, `overlay_note`, `all_ids`, `in_scope`, `error`, `name`). `measure()` now calls `suites`. Checked against the old `measure.py` (a copy kept in scratch) on the mworld and world fixtures (keyword-only, with a target, none, and a missing ref): the reports are equal apart from timings, `counts` and `notes` included.
- **`src/doodlebug/train.py`** (new): the constants (pinned by a test), `build_examples`/`plan`, `make_batches`, `fit` (plain torch, fp32, AdamW, no schedule or clipping, activation checkpointing through `activation_checkpointing_enable` with the older name as a fallback, OOM halving to batch 2, peak memory by kind, seeds), `resolve_device` and `train` (the `doodlebug.train/1` report). `versions.TRAIN_SCHEMA`.
- **Page:** `render_html(..., training=None)` with a "Training" section before the Verdict (glosses for "example", "comparison model", "shipped model", "fine-tune"); `_trained_def` reads `meta["side"]`/`sides`. **CLI:** `dbug train [--all] [--until] [--device] [--html] [--repo] [--config]`; the page path is checked first, and the page is rendered in `cli.py` from `report["comparison"]` and `report["training"]`.
- **Docs:** `docs/interface.md` (a `dbug train` section), `CLAUDE.md` (Commands, `measure` and `models` importers, a `train.py` paragraph, the lazy-import rule, `drop_vectors`), and one README line (`test_every_subcommand_is_in_the_readme` requires it; Leg 4 owns the README's wording).

**Judgement calls.**
- `measure.suites` sets `error` only when `ids_of` raised. An overlay whose discovery failed stays a note on `overlay_note` (as `measure()` emits it today), so the before/after report is strict-equal; `notes` is always empty today.
- `measure.records_dir(repo, config)` is a new public wrapper, because `train` may not import `results`.
- `measure` is imported by `cli`, `train` and also `measure_html` (it already imported names from it); the AST test pins that set. `measure_html` is pinned to `cli.py`.
- The overlap counts the labels of the capped cases of the eval keys that are also labels of the train keys' cases (ids), not only labels that gave an example.
- A label whose group is `unknown`, a label not rankable in its suite, and a case with no query are counted in `examples.skipped` (`group unknown`, `label not rankable`, `no query`), as well as `label test not found`, `missing blobs`, `test not in git` and `tree error`.
- `test_models.py`'s importer test now expects `{cli.py, train.py}`.
- Not done (optional item 8): reusing the cache's stock vectors for base-model scoring. The encode-memo hit rate is logged in `cost.example_build`.
- I added a caution to the page's Training section after the real run (see Finding 1); the real run's page predates it.

**Tests.** `DOODLEBUG_RUN_LABEL=agent:developer uv run pytest -m "not slow"`: 1043 executions, all passed, about 100 s. `ruff check .` and `ruff format --check .` clean. New: `tests/test_train.py` (26 tests; constants, a red-first label through an overlay, per-set dedupe, hard-negative exclusions, no query, missing blobs, batching, a skipped B = 1 step, `fit`, OOM halving, the encoding check through `models.save` and `semantic.load` with `_VERIFIED`, the run below and above the minimum, 0 train examples, the digest-mismatch path, the CLI page, `--device cuda`, shallow, missing model, layering), plus tests in `test_measure.py` (`suites`, `capped`, `document_chunks`) and `test_measure_html.py` (the Training section, `training=None` identical, `_trained_def` by side).

**The real run** (`dbug train --repo workspaces/rec/the-one --all --html .../the-one.html`, CPU, scratch `/tmp/claude-1000/s/473987944388/scratchpad/f4/leg3`; exit 0; `git -C workspaces/rec/the-one status --porcelain` empty; the models directory holds 2 models and no `.tmp-*` or `.tomb-*`).
- **Host load (`uptime`):** before 7.03, 5.52, 8.24; after 15.55, 16.09, 15.28 (the run itself loads the CPU).
- **Examples against planning (the-one):** all 23 (6 new, 17 existing); train 13 (4 new, 9 existing); eval 10 (2 new, 8 existing). Planning had 23 and 13 (`option_e2.py`), so there is no difference. Nothing was skipped (`skipped` is empty). doodlebug was not run in this leg.
- **Shipped model:** trained (23 is at least 20).
- **Cases:** 29 scored, bases 21 merged and 8 commit; verdict **small** (eval side 12 cases from 2 keys, train side 17 labels). `comparison_valid` true (digest `521862cc...` equals the pre-run's). Overlap: 1 eval label whose file is also a train label (`tests/browser/test_flow_chats_subagent_tool_line.py`). Trained searches: `fused_share_trained` 1.0, nothing excluded.
- **Fits (CPU, fp32, checkpointing on):**

  | | examples | steps | batch used | s per step | fit seconds | peak memory (VmHWM since the fit began) |
  |---|---|---|---|---|---|---|
  | comparison | 13 | 12 | 13 | 6.8 | 82.9 | 2.77 GB |
  | shipped | 23 | 16 | 16 | 8.1 | 131.3 | 5.17 GB |

  Epoch losses, comparison: 1.49, 1.04, 0.89, 0.79; shipped: 2.03, 1.57, 1.33, 1.21. The comparison model made 12 steps, not 4: with every text in any role unique per batch, many examples share a hard-negative chunk and so cannot sit in one batch (3 batches per epoch; 4 for the shipped model). No CUDA, so no OOM fallback.
- **Time:** pre-run 5.6 s, examples 83.4 s (encode memo 599 hits, 541 misses), comparison fit 82.9 s, scoring 1647.1 s (re-indexing the five suites under the comparison model's new vector key dominates), shipped fit 131.3 s, prune 0.001 s, total 1951.6 s (32.5 minutes). No single fit came close to the 30-minute divert criterion.
- **Recall over all 29 scored cases** (`rankers.*.primary.all`):

  | | 1% | 5% | 10% | 25% | @10 | @25 |
  |---|---|---|---|---|---|---|
  | trained | 0.621 | 0.845 | 0.845 | 0.845 | 0.655 | 0.724 |
  | stock | 0.397 | 0.776 | 0.776 | 0.845 | 0.397 | 0.759 |
  | keyword | 0.414 | 0.776 | 0.810 | 0.845 | 0.414 | 0.69 |

  `trained_minus_stock` recall (29 pairs, 5 keys, no interval: under 8 keys): 1% +0.224, 5% +0.069, 10% +0.069, 25% 0.000, @10 +0.259, @25 -0.034.
- **Finding 1 (important): those numbers pool the train side.** `measure` scores every scored case, so the "all" figures include the 17 cases the comparison model was trained on; they are not a fair test. Recomputing from the report's case rows with `measure.group_summary` and `measure.paired` (a scratch script) on the **eval side only (12 cases, 2 keys; small)**: recall at 1% (also @10): trained 0.583, stock 0.042, keyword 0.500; at 5% and 10%: 0.625 for all three; at 25%: trained 0.625, stock 0.625, keyword 0.708; @25: 0.583 for all three. Trained minus stock on the eval side: +0.542 at 1% and @10, 0 elsewhere. On the train side (17 cases) trained minus stock is 0 at 1%, +0.118 at 5% and 10%. So the gain shows on the eval side's top ranks, from 2 keys, with one eval label also in the train side. It is not "trained is about stock". The page now carries a caution (added after the run). Whether the report should score the eval side alone is a design question for the flight director before the HAT.
- **Finding 2:** the CPU peak memory is the process's resident high-water mark since the reset, so it includes the base model and Python's baseline, not only the fit.
- The models stay in the per-user cache for Leg 4: `deaf17359f3...` (compare) and `3c356f3d83...` (shipped).

### 2026-12-22: Leg 3 landed; Leg 4 design
- **Leg 3 `train` landed.** The quick suite passed (1043 tests, about 100 s) and ruff is clean.
  - **The real CPU run on the-one took 32.5 minutes end to end:**
    - 23 examples in all, 13 on the train side, matching planning;
    - the shipped model trained;
    - fits of 83 s and 131 s;
    - scoring took 1647 s (re-indexing).
  - **Its judgement calls are accepted:**
    - `measure.records_dir`;
    - `measure_html` importing `measure`, pinned;
    - the skip reasons;
    - overlap counted per label;
    - the optional stock-vector reuse skipped.
- **Defect found by the Leg 3 Developer: the comparison is not held out.** `measure` summarises
  every scored case, so the trained row counts the 17 train-side cases its model learned from.
  DD10 step 4 says "score ... on the eval side". By hand on the eval side only (12 cases, 2
  keys), trained minus stock is +0.542 at 1% and 0 at 5/10/25%.
  - **The Flight Director's call:** this is a fix to the flight's own spec, not a new decision.
    Leg 3 is landed (immutable), so the fix is Leg 4's first criterion: `score_side="eval"` for
    `train` and for `measure --model` with a compare model.
- **Leg 4 `train-cost-release`: tiered high.** It changes the measure report (a shared
  interface with the page and train), adds an environment for the GPU run (owner approval
  pending), and makes the release. It gets a Developer design review.
- **Leg 4 design review** (Developer, Sonnet): **approve with changes**, with no high issues.
  - **Eleven amendments were appended:**
    - where the eval filter goes (the ranked lists and coverage, not the case rows);
    - what stays run-wide;
    - `side` may be null;
    - tolerant readers;
    - the verdict line follows the scored side;
    - `sides` rather than `side` for detection;
    - `--no-sources` for the GPU install, with a `+cpu` check;
    - the editable metadata refresh after the bump;
    - `--until` fixed before any pytest run;
    - the divert on fit seconds;
    - the docs' report reference.
  - The changes are clarifications, so there is no second cycle. The leg is `ready`.
- **The GPU run is pending the owner's approval** (asked twice). Leg 4 is implemented now
  with the CPU runs. The GPU row is recorded as "not measured (owner approval pending)", and if
  the owner approves before the flight review it runs as a follow-up.

## Leg 4: train-cost-release

**Implemented.**
- `measure.measure(score_side="all"|"eval")`: `side_of` is built right after `split`; in eval mode
  the `Ranked` lists and the coverage items are filtered to eval keys (the case rows are not).
  New fields: `run.score_side`, `counts.scored_eval`, `eval_case_ids` (both modes) and each case
  row's `side` (`train`, `eval` or null). An empty eval side gives empty summaries and the note
  "no eval-side case was scored". A bad value is a usage error.
- `train` passes `score_side="eval"`. `cli measure --model` passes it when
  `"compare" in (meta.sides or [meta.side])`, and appends the digest-mismatch note, or a
  "no side named" note for an old model, before printing.
- The page: a sentence above the numbers ("Scored on the eval side: N cases from K keys; the M
  train-side cases are listed but not counted" or "Scored over every case."), a side column, and
  the verdict line uses `scored_eval` and the eval keys. Readers use `.get` for older reports.
  The Training section's "read with care: pooled" caution is replaced by a sentence pointing at
  the first sentence (the numbers no longer pool).
- 0.6.0 in `__init__.py` and README (line 16 with a training sentence, both install URLs);
  `uv sync --offline --reinstall-package doodlebug` refreshed the editable metadata (no download),
  `uv.lock` unchanged. `docs/interface.md`: score-side paragraph, report field list, `--model`
  and `dbug train` text, and the "Training cost" table. CLAUDE.md names `score_side`.
- Tests added (6 in `tests/test_measure.py`, plus a `score_side == "eval"` assertion in
  `tests/test_train.py`): eval-only counts and paired pairs, unchanged default, empty eval side,
  bad value, an older report without the fields, and the CLI passing `eval` for `["compare"]` and
  `["shipped","compare"]` and nothing for `["shipped"]`.

**Judgement calls.** The "Read the numbers with care" paragraph in the Training section was
reworded, not kept, because it is false once the comparison is eval-only. The no-side note for old
models is mine (the leg's edge case asks for one). I did not run a test for the digest-mismatch note
path through the CLI beyond the manual code path.

**Tests.** `-m "not slow"` full suite passed (about 1050 executions recorded); ruff check and
format clean after one line-length fix; targeted files re-run after it.

**Real runs** (CPU, one at a time, background; the models directory holds 2 per side, no `.tmp-*`
or `.tomb-*`; `git -C workspaces/rec/the-one status --porcelain` empty; `uv.lock` unchanged).
JSON/HTML under `/tmp/claude-1000/s/473987944388/scratchpad/f4/leg4/`.

- **the-one** (`--all --device cpu`): the fits were deterministic, so the revisions equal Leg 3's
  (`deaf1735...` compare, `3c356f3d...` shipped) and the vectors were reused (scoring 79.85 s, not
  1647 s). Examples: all 23 (new 6, existing 17), train 13 (4/9), eval 10 (2/8). Compare fit 72.6 s,
  12 steps, batch used 13, peak 2.83 GB (VmHWM); shipped 148.0 s, 16 steps, batch 16, peak 5.06 GB
  (VmHWM). Example build 74.4 s, pre-run 4.2 s, total 380.2 s in the report (391 s end to end).
  Load average 1 min before 2.51 (uptime) and after 18.80. `comparison_valid` true; overlap 1
  (`tests/browser/test_flow_chats_subagent_tool_line.py`). `run.score_side` "eval",
  `scored_eval` 12 from 2 keys; verdict small (eval 12 of 20 cases, 2 of 5 keys; train 17 of 20
  labels). Eval-side recall (1/5/10/25%): trained 0.583/0.625/0.625/0.625, stock
  0.042/0.625/0.625/0.625, keyword 0.500/0.625/0.625/0.708. trained minus stock: +0.542 at 1%,
  0 at 5/10/25% (12 pairs, 2 keys, no interval), matching Leg 3's hand recomputation.
- **GPU:** not measured (owner approval pending). No `workspaces/gpu`, nothing installed.
  (When it runs, `dbug` there shares the per-user cache's models and vectors.)
- **doodlebug** (`--until 2026-12-22T07:52:33Z --device cpu`, run from the repository root): 25
  examples (new 9, existing 16; 2 labels skipped as not rankable), so over the 20 minimum and both
  models trained (measured, not a failure): train 8 (1/7), eval 17 (8/9). Compare fit 46.4 s, 12
  steps, batch used 8, peak 2.09 GB (VmHWM), revision `8c9f7469...`; shipped 129.9 s, 24 steps,
  batch 16, peak 4.00 GB, revision `91e49370...`. Example build 88.2 s, scoring 169.0 s (new
  revisions, so re-indexed), total 440.0 s (453 s end to end). Load average before 7.82 (report;
  uptime) and after 10.32. `comparison_valid` true; overlap 0. Scored eval side 32 cases (41 scored)
  from 3 keys; verdict small (3 of 5 keys, train 9 of 20 labels). Eval recall (1/5/10/25%):
  trained 0.656/0.656/0.781/0.875, stock 0.688/0.813/0.813/0.844, keyword
  0.688/0.844/0.844/0.875. trained minus stock: -0.031/-0.156/-0.031/+0.031 (32 pairs, 3 keys, no
  interval). Small samples; no claim is made from them.
- The two CPU runs shared the 20-core host with other load (averages 2 to 20), so seconds are
  indicative.

### 2026-12-22: Leg 4 landed; flight review
- **Leg 4 `train-cost-release` landed.**
  - **The comparison is now held out** (`score_side="eval"`). the-one's eval side reproduces the
    hand figure, +0.542 at 1% and 0 elsewhere, over 12 pairs from 2 keys.
  - **the-one's CPU fits are deterministic.** The same revisions as Leg 3 came out, so the
    vectors were reused and the run took 391 s end to end.
  - **doodlebug had 25 examples at the `--until`,** not planning's 17 (its records grew), so
    both models trained. Trained minus stock there is -0.031, -0.156, -0.031 and +0.031 (32
    pairs, 3 keys).
  - Both verdicts are "small". GPU: not measured (owner approval pending).
- **All autonomous legs have landed.** The flight review is next (Reviewer, Sonnet, over all
  uncommitted changes).
- **Flight review** (Reviewer, Sonnet): **`[HANDOFF:confirmed]`**, with no blocking issues.
  The quick suite passed (about 1m44s) and ruff is clean. No new public-key cryptography.
  - **Non-blocking, carried to the debrief:**
    - prune keeps a model while any of its sides retains it;
    - `measure.measure` has grown large (the eval filtering could become a helper).
  - Legs 1–4 are marked `completed` and checked off in the flight. Next: one commit and a
    draft PR. Leg 5 (HAT) follows.
- **Commit `004a939`** (legs 1–4), pushed; **draft PR #13** opened.
- **Leg 5 `hat-train-and-compare`** is designed as a lightweight guided leg, `in-flight`. The
  owner is walked through the page one step at a time.
- **HAT step 1** (the Training section): the owner said "looks good". Passed.
- **The owner approved the CUDA torch download.** A Developer was spawned for the GPU cost row:
  - the venv is `workspaces/gpu/.venv`, installed with `--no-sources --torch-backend auto`;
  - `dbug train --device cuda` runs on the-one's clone;
  - the docs' cost table is updated.
- **HAT step 2** (the scored side and the side column): passed ("yes").
- **HAT step 3** (the summaries and trained minus stock): passed. The owner was told that the +0.54 at 1% is entirely the one key's new tests (+1.00 over 7 pairs, existing 0).
- **HAT step 4** (the verdict, small: 12 of 20 eval cases, 2 of 5 keys, 17 of 20 train labels): passed.
- **HAT step 5** (the case rows: basis, side, ranks per ranker): passed.
- **HAT step 6:** the owner accepted the page as is. Leg 5 is `completed`. The flight lands once the GPU row is in.

## Leg 4 follow-up: GPU cost

The owner approved the CUDA torch download. `workspaces/gpu/.venv` (gitignored) was installed with
`--no-sources -e ".[semantic]" --torch-backend auto`: torch 2.11.0+cu130, `cuda.is_available()` True,
NVIDIA GeForce RTX 4060 Laptop GPU (8 GB; 1038 MiB in use before). `uv.lock` and the repository were
untouched; no model was fetched.

- **First attempt failed** at the first fit: with CUDA, transformers' hub-kernels hook
  (`kernels-community/rotary`) made a network call as the model went into training mode, and the
  offline guard blocked it (`ValueError`, log kept as `attempt1.err`). Re-run with the environment
  variable `USE_HUB_KERNELS=0` (no source change). The docs note this. Worth a squawk or a
  product decision: whether `dbug train` should set it itself.
- **Run:** `dbug train --repo workspaces/rec/the-one --all --device cuda`, exit 0,
  `comparison_valid` true. 23 examples (13 train, 10 eval).
  - Compare fit 15.0 s (13.6 s in the loop), 12 steps, batch used 13, peak 1.31 GB (CUDA max allocated).
  - Shipped fit 12.2 s (11.5 s in the loop), 16 steps, batch 16, peak 1.74 GB.
  - Example build 79.9 s; scoring 1597.2 s; prune 0.003 s; end to end 1711.8 s.
  - Load average 1 min: 7.76 before, 7.78 after (host shared).
  - New revisions: compare `8fc70b65`, shipped `66889075` (both differ from the CPU run's, as the
    device is part of the key). Prune removed nothing; 4 models remain for the project; no
    `.tmp-*` or `.tomb-*`.
- **Eval side** (12 pairs, 2 keys), recall at 1/5/10/25%: trained 0.583/0.625/0.625/0.625,
  stock 0.042/0.625/0.625/0.625, keyword 0.500/0.625/0.625/0.708. Trained minus stock:
  +0.542 at 1% and 0 elsewhere (same as the CPU run). Verdict "small".
- **Against the CPU row:** fits are about 5 times (compare) and 12 times (shipped) faster on the
  GPU, and use 1.3 and 1.7 GB of GPU memory against 2.8 and 5.1 GB of RAM. End to end is not
  shorter than the CPU's first-index run (1712 s against about 1950 s, not a like-for-like
  comparison) because re-indexing on new revisions is CPU-only and dominates; with vectors
  reused the CPU run took 391 s, which is faster than this GPU run. The GPU helps only when the
  fit is the bottleneck.
- `workspaces/rec/the-one` stays clean.

### 2026-12-22: GPU row measured; a CUDA defect fixed in flight
- **The GPU row is measured** (RTX 4060 Laptop, torch 2.11.0+cu130):
  - fits of 15.0 s and 12.2 s (CUDA peak 1.31 and 1.74 GB), against 72.4 s and 147.4 s on the
    CPU;
  - scoring re-indexed on the CPU (1597 s), because GPU revisions are new;
  - the eval side is the same as on the CPU (+0.542 at 1%).
- **Defect:** `dbug train --device cuda` failed as shipped. On CUDA, transformers' hub-kernels
  hook reaches for the network when training starts, and the offline guard blocks it. The
  measured run used `USE_HUB_KERNELS=0` set by hand.
  - **The Flight Director's call:** this breaks the flight's own GPU path (DD11), so it is
    fixed before landing as a flight-review fix, not a squawk. A Developer fixes it with a
    GPU fit check, and a scoped Reviewer follows.

## Flight review fix: hub kernels on CUDA

- **Cause:** with the model in training mode on CUDA, transformers 5.27's hub-kernels integration
  (`kernels-community/rotary`) reaches for the hub; the CLI's offline guard blocked it and the first
  fit failed. transformers reads `USE_HUB_KERNELS` at call time (`hub_kernels._kernels_enabled`), not
  at import.
- **Fix:** `semantic.no_hub_kernels()` does `os.environ.setdefault("USE_HUB_KERNELS", "NO")`; it is
  called just before transformers is imported in `semantic.Model.__init__` and `train._fit_once`.
  `setdefault` is enough because the read is at call time, and it respects an operator's value. No
  non-environment switch exists (`use_kernels` only opts in). The offline guard is unchanged.
- **Tests:** `test_semantic.py` and `test_train.py` pin that the variable is `NO` when
  `from_pretrained` runs and that an operator's `YES` survives.
- **GPU check:** with `USE_HUB_KERNELS` unset and the offline guard installed, `train.fit` on the
  real base model, 3 synthetic examples, device cuda, finished (4 steps, loss 1.10 to 0.74), no
  network attempt. `docs/interface.md` now says doodlebug disables hub kernels itself.
- **Hub-kernels fix review** (Reviewer, Sonnet, scoped): **`[HANDOFF:confirmed]`**, with no
  issues. The transformers paths were checked: `USE_HUB_KERNELS` is read at call time, and
  "NO" disables both `from_pretrained`'s `use_kernels` and `lazy_load_kernel`.
  - **Candidate squawk for the debrief:** the fix depends on transformers' `USE_HUB_KERNELS`
    name. A version note, or a GPU-gated test, would catch a rename.
- **Flight landed.** All 5 legs are completed; the flight is `landed` and checked off in the
  mission. `[COMPLETE:flight]`
