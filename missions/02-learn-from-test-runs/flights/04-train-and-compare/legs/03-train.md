# Leg: train

**Status**: completed
**Flight**: [Train and compare](../flight.md)

## Objective
`dbug train` builds training examples from a project's records and trains a comparison model on
the train side. It scores that model against stock and keyword on the eval side, on the same
cases and suites. It then trains the model that ships on all examples (when there are at least
20), prunes old models, and prints a `doodlebug.train/1` report. With `--html`, it also writes
the comparison page with a Training section.

## Context
- **Flight DD6 (examples), DD7 (the loop), DD9 (the minimum), DD10 (`dbug train`).** Read them
  in full.
- **Legs 1 and 2 landed** (uncommitted on this branch). Read their flight-log entries.
  - `measure.measure` takes `trained`, `trained_meta`, `target`, `target_source`, `target_note`
    and `until`.
  - `models.save(..., saved=)` takes a keyword-only `saved`.
  - `semantic._VERIFIED` is the load-check memo.
  - The page reads a model's example counts from `meta["examples"]`.
  - The AST test pins `models` to `cli.py`, and this leg extends it.
- **The CPU is what this leg has.** The repository's torch is `2.11.0+cpu`, and GPU numbers
  are Leg 4's.
  - In Leg 2, a new model key re-embedded the-one's suites in about 32 minutes, at a load
    average near 21.
  - This leg's real run is a background command, planned at 40–60 minutes.
- **The expected outcome is trained ≈ stock.** Few examples and few steps at lr 3e-5 move
  little, and the report says what it measured.
- **Departures from the research recipe, stated in the docs:**
  - no warmup or schedule (the research used linear with 10% warmup);
  - fp32, not bf16;
  - batch 16, not 32;
  - in-batch negatives plus one hard negative, with gradient checkpointing instead of a cached
    loss;
  - anchors shaped like the search's queries.
- **The owner's rule for pages:** standard terms, glossed.

## Inputs
- `src/doodlebug/measure.py:measure`: the inline suite logic (`overlays(...)`, the overlay per
  key, a suite per case, and `all_ids` and `in_scope` including the overlay ids), `_cap`,
  `queries_for`, `split` and `test_ids_at`.
- `src/doodlebug/semantic.py`: `chunk`, `query_pieces`, `Model`, `pool`, `model_path` and
  `load`.
- `src/doodlebug/pipeline/refresh.py:_read_chunks`:
  `semantic.chunk(_json_text(m.path), keyword.normalize(data) or "", model.tok)`. `_json_text` is
  in `pipeline/text.py`.
- `src/doodlebug/pipeline/vectors.py`:
  - `keyword.analyze(text, p.all_ids)` gives `kind`, `files`, `diff_lines` and `no_query`;
  - the shape is `"b"` for a diff unless asked otherwise, and `"a"` otherwise;
  - the max length is `Q_MAX_A` for shape `"a"` or non-diff, else `DOC_MAX_LEN`.
- `src/doodlebug/discover.py:discover`, `git.present_blobs` and `git.read_blobs`.
- `src/doodlebug/models.py`, `cache.py` and `versions.py`.
- `src/doodlebug/measure_html.py`: `render_html` and `_trained_def`.

## Outputs
- **`keyword.json_text`:** `_json_text`, moved into `keyword.py` (a leaf both layers may import).
  `pipeline/text.py` keeps `_json_text = keyword.json_text`.
- **`semantic.document_chunks(path, data, tok)`:** the one place document text is shaped.
  `refresh` calls it.
- **`measure.capped(...)` and `measure.suites(...)`:** public helpers extracted from
  `measure()`, which now calls them.
- **`src/doodlebug/train.py`** (new).
- **`versions.TRAIN_SCHEMA`**.
- **`measure_html.render_html(..., training=None)`:** the Training section.
  `_trained_def` reads the side from the model's meta.
- **`cli.py`:** `dbug train`.
- **Tests:** `tests/test_train.py`, plus updates to the layering tests.
- **Docs:** `docs/interface.md` and CLAUDE.md.

## Acceptance Criteria

### Shared pieces
- [ ] **`keyword.json_text(s)`** is `_json_text` moved, and `pipeline/text._json_text` is that
  function. `semantic.document_chunks(path, data: bytes, tok)` returns
  `chunk(keyword.json_text(path), keyword.normalize(data) or "", tok)`, and
  `refresh._read_chunks` calls it. The vector tests pass unmodified.
- [ ] **`measure.capped(cases, max_cases)`** is the public `_cap`.
- [ ] **`measure.suites(repo, config, cases, *, target, scope, ids_of) -> dict[(key_text,
  state), Suite]`** is extracted from `measure()`.
  - A `Suite` holds `tree`, `overlay` (an `Overlay` or None), `overlay_note`, `all_ids` and
    `in_scope`, including the overlay ids.
  - `measure()` calls it, and its report is unchanged: the existing measure tests pass, and a
    test compares the report from a fixture repository before and after, apart from timings.

### Examples (DD6)
- [ ] **Which cases feed which set.** A pre-run `measure.measure(..., keyword_only=True)`, with
  the same scope, `until` and target, gives `split` and `cases_digest`.
  - **Train set:** the capped cases whose `key_text` is in the split's train keys.
  - **Eval set:** the capped cases in its eval keys. It is counted only; it is not trained on.
  - **All set:** every capped case with a tree. It feeds the shipped model.
  - **Each set is deduped on its own** by (SHA-256 of the primary query text, label id, label
    blob). Examples are built once over the all set, and the train set is a subset.
  - **Checked against planning:** the leg's log entry reports the all and train counts on the-one
    and doodlebug beside the planning figures (the-one 23 and 13; doodlebug 17 and 8, from
    `option_e2.py`), and explains any difference.
- [ ] **What makes an example:** for each case, each label rankable in its suite (in
  `in_scope`) and in the `new` or `existing` group gives one example, when the case's primary
  query exists.
- [ ] **The anchor, shaped exactly as the search shapes it:**
  - `q = keyword.analyze(text, suite.all_ids)`, using the same ids passed to `queries_for`;
  - when `q.no_query` is not None, there is no example;
  - the pieces come from `semantic.query_pieces(q.kind, text, q.files, q.diff_lines, "b" if
    q.kind == "diff" else "a", tok)`;
  - **the max length** is `DOC_MAX_LEN` for diff pieces. Non-diff anchors are capped at
    `ANCHOR_MAX = 1024` for training. Search encodes them at `Q_MAX_A` (2048); the research
    trained at 1024 for memory, and the docs say so.
- [ ] **The positive:**
  - the label test's members' `document_chunks`, with blobs read from git: the tree's members
    from `discover.discover(repo, config, rev=tree)`, or the overlay's `FoundTest` members at
    `M`;
  - a member that is not `source="git"` is skipped;
  - blobs are checked with `git.present_blobs` first, and an example whose blobs are missing is
    skipped and counted in `examples.skipped` by reason;
  - with several pieces, the anchor is the (piece, chunk) pair the base model scores highest,
    and the positive is that chunk.
- [ ] **The hard negative:**
  1. a keyword-only `engine.search` of the primary query at the suite (`rev=tree`,
     `extra_tests=overlay tests`), with `budget` at least `len(excluded) + 25`;
  2. the first ranked test not in `excluded`, which is every label of every case of the key
     (capped or not, scored or not) plus the overlay tests;
  3. that test's chunk that best matches the anchor under the base model.

  If no such test exists, the example has no hard negative.
- [ ] **Base-model scoring** uses `semantic.load(base)` (inference, fp16 output, as the search
  does). Encodes are memoised by the text's hash, so each chunk and piece is encoded once.

### The loop (DD7)
- [ ] **The constants, pinned by a test before any real training:**

  | Constant | Value |
  |---|---|
  | `TRAIN_MIN_EXAMPLES` | 20 |
  | `LR` | 3e-5 |
  | `EPOCHS` | 4 |
  | `BATCH` | 16 |
  | `SCALE` | 20.0 |
  | `WEIGHT_DECAY` | 0.01 |
  | `SEED` | 20261221 |
  | `KEEP` | 2 |
  | `PRUNE_BUSY_TIMEOUT` | 5.0 |
  | `ANCHOR_MAX` | 1024 |

  AdamW, with no schedule and no clipping.
- [ ] **`train.fit(examples, base_repo, base_revision, device, out_dir) -> dict`:**
  - **Loading:** `AutoModel` and `AutoTokenizer` from `semantic.model_path(base)`, fp32,
    `local_files_only`, `trust_remote_code=False`, then `.train()`.
  - **Gradient checkpointing** is enabled
    (`gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})`),
    and disabled before saving.
  - **The tokenizer** has `padding_side = "right"`, because CLS is index 0.
  - **Batches, built deterministically:**
    - **per epoch:** shuffle the examples with `random.Random(SEED + epoch)`;
    - **first fit** places each example into the first batch with room (capacity
      `min(BATCH, n)`) that holds none of its anchor, positive or negative texts in any role;
    - **then** the batches are shuffled with the same generator.
  - **The loss:**
    - `cross_entropy(SCALE * q @ d.T, arange(B))`, where `q` is the pooled anchors and `d` is
      the B positives followed by the batch's hard negatives;
    - a missing negative simply shortens `d`;
    - a step with B = 1 and no negative is skipped and counted.
  - **Out of memory:** a CUDA OOM (`torch.OutOfMemoryError`), or a `RuntimeError` naming "out
    of memory", halves the batch and restarts the fit from the base weights, down to batch 2.
    The batch used is reported.
  - **Seeds:** `torch.manual_seed(SEED)`, and `torch.cuda.manual_seed_all` on CUDA.
  - **Device:** `"auto"`, `"cuda"` or `"cpu"`. `"cuda"` without CUDA is a `UsageError`.
  - **Saving:** `save_pretrained(out_dir, safe_serialization=True)` for the model and the
    tokenizer.
  - **Peak memory:**
    - CUDA: `torch.cuda.reset_peak_memory_stats()` before the fit, and
      `max_memory_allocated` after;
    - CPU: write `5` to `/proc/self/clear_refs` before the fit, and read `VmHWM` from
      `/proc/self/status` after. Where that is unavailable, report the process high-water mark
      and label it so.
  - **Freeing:** the model and optimizer are deleted and `gc.collect()` runs after each fit.
  - **It returns:** `trained`, `seconds`, `device`, `peak_memory_bytes`, `peak_memory_kind`,
    `examples`, `steps`, `skipped_steps`, `batch_used`, `grad_checkpointing` and
    `epoch_loss`.
  - **0 examples:** it returns `{"trained": False, "reason": "no examples"}`.
- [ ] **The encoding check, as a test:**
  - fit the tiny model briefly;
  - save it through `models.save`;
  - its fp32 `semantic.pool` vectors through `semantic.load`'s model, one unpadded text at a
    time, match the reloaded trainer model's padded eval-mode vectors
    (`torch.allclose`, atol 1e-4);
  - the comparison is in fp32, not the fp16 `encode` output.

### The run (DD9, DD10)
- [ ] **`train.train(repo, config, *, target, target_source, target_note, scope, until,
  device) -> dict`:**
  1. Run the pre-run measure for the split and the digest.
  2. Build the examples (all set, train subset).
  3. Fit the comparison model on the train set (no minimum), and save it with
     `models.save(project, "compare", ...)`. Its meta holds:
     - `side`;
     - the base repo and revision;
     - `examples`: flat `{"total", "new", "existing"}` for the set it trained on;
     - `cases_digest`, `until`, `SEED`, and `fit`'s figures.
  4. Score with `measure.measure(..., trained=(repo_id, rev), trained_meta=<this meta>)`.
     - Then compare `cases_digest` and the split keys with the pre-run's. On a mismatch,
       `comparison_valid` is false, with a note naming what differed.
     - With no comparison model, measure runs without `trained` and the report says why.
  5. Fit the shipped model on the all set when it holds at least `TRAIN_MIN_EXAMPLES`. Save it
     as `"shipped"`. It is not scored.
  6. Prune with `models.prune(project, KEEP, Cache.open(busy_timeout=PRUNE_BUSY_TIMEOUT))`.
  7. Return the report, which holds the page's `training` summary.
- [ ] **The report** (`doodlebug.train/1`, `versions.TRAIN_SCHEMA`):
  - `schema` and `project`;
  - `examples`: `{all, train, eval}`, each `{total, new, existing}`, plus `skipped` by reason,
    and `minimum`;
  - `compare` and `shipped`: the meta `train` wrote (never read back), or `{trained: false,
    reason}`;
  - `comparison`, `comparison_valid` and `overlap` (the eval label ids whose file is also a
    train label: a count and a list);
  - `cost`: seconds for the pre-run, examples, each fit, scoring and pruning, plus each fit's
    peak memory, the load average before and after, and the device;
  - `prune` and `notes`;
  - `training`: the page's summary, with `examples`, `minimum`, `compare` (revision prefix or
    reason), `shipped` (the same), `overlap`, `cost` and `comparison_valid`.
- [ ] **The page:**
  - **`render_html(report, *, project, generated, training=None)`** renders a "Training"
    section before the Verdict when `training` is given;
  - **with `training=None`,** the output is identical to today's (a test compares the strings
    within the test; nothing is committed);
  - **glosses:** "example", "comparison model" and "shipped model";
  - **`_trained_def`** reads `meta["side"]` (or `sides`). It says "trained on the train side's
    records only" only for `compare`, and for `shipped` says "trained on every record,
    including the cases scored here".
- [ ] **`dbug train [--repo] [--config] [--all] [--until TIME] [--device auto|cuda|cpu]
  [--html FILE]`:**
  - `cli.py` checks the page path (`results.check_page_path`) before anything runs;
  - it resolves the target as `measure` does, and calls `train.train`;
  - it prints the JSON, then renders and writes the page, as `measure` does;
  - it exits 0 when it ran, even with 0 examples;
  - a missing `semantic` extra or base model exits 2 (`semantic.available`), and so does a
    shallow repository;
  - the offline guard applies.

### Layering, tests and docs
- [ ] **`train.py` imports only** `measure`, `models`, `semantic`, `engine`, `keyword`,
  `discover`, `config`, `cache`, `git`, `versions` and `errors`, plus the standard library.
  torch and transformers are imported only inside functions.
  - It never imports `runstate`, `report`, `pipeline`, `results`, `measure_html` or `change`.
  - Only `cli.py` imports `train`.
- [ ] **The AST tests:**
  - `models` is imported only by `cli.py` and `train.py` (update `tests/test_models.py`);
  - `measure` only by `cli.py` and `train.py` (new);
  - `train` only by `cli.py`, with its import allowlist (new);
  - `measure_html` only by `cli.py` (new, if not already pinned).
- [ ] **`tests/test_train.py`,** with the tiny model and about 6 examples or fewer, and epochs
  patched to 1–2 where needed:
  - the constants;
  - examples: a red-first label through an overlay, dedupe, the hard negative's exclusions,
    `no_query`, and missing blobs;
  - batching: first fit with no repeated text in any role, and a skipped B = 1 step;
  - `fit` runs with a finite loss and saves;
  - the encoding check;
  - the run: below the minimum (compare only), above it with the minimum patched (both), and 0
    train examples (no compare model, no trained row);
  - the `comparison_valid` mismatch path, by monkeypatching the second measure's digest;
  - the report's keys and the CLI page;
  - `--device cuda` without CUDA exits 2.
- [ ] **CLAUDE.md:**
  - the Commands block gains `dbug train`;
  - `measure` is imported by `cli` and `train`, and `models` by `cli` and `train`;
  - a new `train.py` paragraph (imports, lazy torch, foreground only, models via `models`);
  - `drop_vectors` is called only through `models.prune`.
- [ ] **`docs/interface.md`** gains a `dbug train` section: the sets, the example definition,
  the minimum, the recipe and its departures from the research, the report, and the page.

### The real run
- [ ] **On the CPU, in the background:**
  - `mkdir -p /tmp/claude-1000/s/473987944388/scratchpad/f4/leg3`;
  - then `uv run dbug train --repo workspaces/rec/the-one --all --html
    /tmp/claude-1000/s/473987944388/scratchpad/f4/leg3/the-one.html >
    /tmp/claude-1000/s/473987944388/scratchpad/f4/leg3/the-one.json 2>
    /tmp/claude-1000/s/473987944388/scratchpad/f4/leg3/the-one.err`;
  - run it in the background, polling until it finishes, with the load average logged before
    and after.
- [ ] **Logged in the flight log:**
  - the examples per set and group (against planning);
  - whether shipped trained;
  - trained, stock and keyword recall@k at 1/5/10/25%;
  - `trained_minus_stock`, the verdict, `comparison_valid` and the overlap;
  - the seconds per step, peak memory, steps and batch used.
- [ ] **If a single CPU fit passes 30 minutes, stop and report it** (the divert criterion
  covers the fit, not the re-indexing).
- [ ] `git -C workspaces/rec/the-one status --porcelain` is empty afterwards. The models stay
  in the per-user cache for Leg 4.
- [ ] `DOODLEBUG_RUN_LABEL=agent:developer uv run pytest -m "not slow"` passes, and so do
  `uv run ruff check .` and `uv run ruff format --check .`.

## Verification Steps
- `uv run pytest tests/test_train.py tests/test_semantic.py tests/test_measure.py
  tests/test_measure_html.py tests/test_models.py -q`.
- The quick suite and ruff.
- `grep -n "^import\|^from" src/doodlebug/train.py`, checked against the allowlist, with no
  torch at module level.
- The real run, with its numbers in the flight log.
- The models directory holds at most 2 per side, and no `.tmp-*` or `.tomb-*` directory is left.

## Implementation Guidance
1. **`keyword.json_text` and `document_chunks`.** Run the vector tests.
2. **`measure.capped` and `measure.suites`.** Refactor `measure()` to call them, and run the
   measure tests and the before/after report test.
3. **`train.py`:** constants and their test, then examples, then batching, then `fit`, then the
   encoding check, then `train` and the report.
4. **The page's Training section and `_trained_def`,** then cli, the layering tests and the
   docs.
5. **The real run last,** in the background.

## Edge Cases
- **Identical compare and shipped weights:** the same revision. `models.save` adds the side,
  and the report uses `train`'s own meta.
- **An interrupted fit:** nothing is saved, and `out_dir` (a temporary directory) is removed
  in `finally`.
- **No vectors for the trained ranker** (the load failed): measure excludes those searches, the
  report says so, and `train` does not crash.
- **A test with several members:** the positive's chunks come from every member.
- **A key whose cases fall on both sides:** impossible, because the split is by whole key.

## Files Affected
- `src/doodlebug/train.py` (new).
- `src/doodlebug/keyword.py`, `semantic.py`, `pipeline/text.py`, `pipeline/refresh.py`,
  `measure.py`, `measure_html.py`, `versions.py` and `cli.py`.
- `tests/test_train.py` (new), `tests/test_models.py`, `tests/test_measure.py` and
  `tests/test_measure_html.py`.
- `docs/interface.md` and `CLAUDE.md`.
- The flight log.

## Design Review Cycle 2 Amendments (binding; they override the text above where they differ)
1. **Checkpointing API.** Use `model.activation_checkpointing_enable(activation_checkpointing_kwargs={"use_reentrant": False})`
   and `activation_checkpointing_disable()` (transformers 5.27). Fall back to
   `gradient_checkpointing_enable` and `gradient_checkpointing_disable` when the attribute is
   absent. Checkpointing acts only in `.train()` mode.
2. **`measure.suites` keeps measure's error handling.**
   - **Input:** the cases that have a tree.
   - **It returns `(suites, notes)`:**
     - a `Suite` carries `error: str | None`, set when `ids_of` raised for its tree or its
       overlay's discovery failed;
     - `notes` are the overlay notes measure emits today.
   - **`measure()` keeps:**
     - grouping by suite;
     - the ordering;
     - `engine.index`;
     - `tests_in_scope` (`n`);
     - `skipped_tree_error` and the row `error`, now fed from `Suite.error`.
   - **The before/after report test is strict:** everything apart from timings is equal,
     `counts` and `notes` included.
3. **The primary query** is the diff text when `q.diff is not None and q.diff_no_query is None`,
   else `q.paths`. This is exactly what `measure` ranks as `keyword/primary`. `queries_for` is
   called with the suite's `all_ids`.
4. **CLAUDE.md's lazy-import rule** becomes "torch, transformers and numpy are imported only
   inside `semantic.py`'s and `train.py`'s functions". An AST test asserts that `train.py` has
   no top-level `torch`, `transformers` or `numpy` import.
5. **The divert criterion** covers a single fit only. The end-to-end real run is expected to
   take 40–60 minutes, dominated by re-indexing the suites under the comparison model. Log
   both.
6. **Calls spelled out:**
   - `git.present_blobs(repo, wanted, set())`, with the third argument explicit;
   - the hard-negative `engine.search` passes `refresh_budget=0`, `background=None` and
     `compact=True`, as measure's `_search` does;
   - `repo_id = semantic.LOCAL_PREFIX + project` (`local/<project>`);
   - the base `semantic.Model` used for scoring is deleted, with `gc.collect()`, before each
     `fit`, so two models are never resident.
7. **Identical compare and shipped weights:** the directory's `doodlebug-train.json` keeps the
   first save's fields and gains the side (Leg 2's rule). The report always carries the meta
   `train` built for each side, never one read back from disk.
8. **Optional, and logged if done:** base-model scoring may reuse the stock vectors already in
   the cache for the same (blob, path) units, instead of re-encoding. Log the example-building
   seconds and the encode-memo hit rate in `cost`.
9. **Explain count differences:** the train set can hold unscored cases of a key whose labels
   are unrankable. They yield no example, but the counts can differ from planning; explain any
   difference.
10. **The test also asserts** that the saved model loads through `semantic.load`, after
    `models.save`, with the local check (`_VERIFIED`) passing.

## Citation Audit
Checked on 2026-12-22, with Legs 1–2 landed:
- `measure.py` has `overlays`, `Overlay`, `_cap`, `queries_for`, `split`, `test_ids_at`,
  `measure(trained=...)` and the inline suite logic in `measure()`.
- `semantic.py` has `pool`, `model_path` and `_VERIFIED`.
- `models.py` has `save(saved=)`, `prune` and `resolve`.
- `refresh._read_chunks` uses `_json_text`.
- `vectors.py` has the `max_len` rule.
- `tests/test_models.py` pins `importers == {"cli.py"}`.

---

## Post-Completion
Completion steps — status transitions, flight-log update, checking off in the parent flight, and commit — are Flight Control protocol, driven by the execution workflow. Not repeated here.
