# Leg: local-models

**Status**: completed
**Flight**: [Train and compare](../flight.md)

## Objective
A trained model can be stored, identified, loaded and pruned as `local/<project>@<sha256>`
outside every repository, and `dbug measure --model <revision>` ranks every case with it as a
third ranker (`trained`), beside stock and keyword, on the same suites. The report and page
show the trained row and the trained-minus-stock paired differences.

## Context
- **Flight DD7 ("One encoding path"), DD8 (in full) and DD10 (the ranker parts).** Read them
  before starting.
- **No training happens in this leg.** Leg 3 writes `train.py`. Here a "trained" model is any
  model directory saved through the new storage API. Tests save a copy of the tiny random model
  (`tests/conftest.py`: `tiny_hub`, `tiny`, `TINY_REPO`).
- **Leg 1 landed** (uncommitted on this branch):
  - measure ranks per suite (tree, `M`);
  - `_search` takes the suite's `extra_tests`;
  - the report has `overlay`, `counts.bases`, `case_ids` and `cases_digest`.

  Read the Leg 1 entry in the flight log.
- **Layering:** measure keeps its import list (CLAUDE.md). It never imports the new storage
  module. `cli.py` resolves `--model` and passes measure a plain (repo, revision) pair and the
  model's metadata.

## Inputs
- `src/doodlebug/semantic.py`:
  - `snapshot_dir`, `snapshot_files`, `available`, `vector_spec` and `fetch`;
  - `Model.__init__`, which calls `from_pretrained(repo, revision=..., cache_dir=hub_cache(),
    local_files_only=True, trust_remote_code=False)`;
  - `Model.encode`, which does `torch.nn.functional.normalize(hidden[:, 0].float(), dim=-1)`;
  - `load`.
- `src/doodlebug/cache.py`:
  - `cache_dir()`;
  - `Cache.vector_key(spec)`;
  - the tables `vec_key`, `vec_done` and `vec_chunk`;
  - the degraded overlay views (`_vdone` and `_vchunk` switch to temp tables when degraded).
- `src/doodlebug/config.py`: `[model]` validation (`_MODEL_REPO`, `_HEX`) and
  `Config.model_source` (`"config" | "default"`).
- `src/doodlebug/measure.py`:
  - `RANKERS = ("stock", "keyword")`;
  - `_search` (`stock = ranker == "stock"`);
  - the ranker loops;
  - `rankers_out`, `paired_out` (`stock_minus_keyword`) and `excluded_from_stock`.
- `src/doodlebug/measure_html.py`: `RANKERS` imported and used (`present = [r for r in RANKERS
  if r in rankers]`, and `for rname in RANKERS` in the case rows).
- `src/doodlebug/pipeline/refresh.py:_load_model` and `pipeline/vectors.py` both read
  `p.config.model_repo` and `model_revision`. They need no change.
- `src/doodlebug/cli.py`: the `measure` command and the `model fetch` command.

## Outputs
- **`src/doodlebug/models.py`** (new): project id, save, list, resolve and prune.
- **`semantic.py`:** `pool`, `model_path`, local loading with its check, and a `fetch` refusal.
- **`cache.py`:** `models_dir()` and `Cache.drop_vectors(spec)`.
- **`config.py`:** refuses `local/` in `[model]`, and `model_source` documents `"local"`.
- **`measure.py`:** the `trained` ranker, per-run rankers, `excluded_from_trained`,
  `trained_minus_stock`, and `run.model`.
- **`measure_html.py`:** the trained row and paired section, with rankers taken from the report.
- **`cli.py`:** `dbug measure --model REV`.
- **Tests,** **`docs/interface.md`** and **CLAUDE.md**.

## Acceptance Criteria
- [ ] **One pooling function.** `semantic.pool(hidden)` returns
  `torch.nn.functional.normalize(hidden[:, 0].float(), dim=-1)`, and `Model.encode` calls it.
  The existing vector tests (`tests/test_semantic.py`) pass unmodified, so the bytes are
  unchanged.
- [ ] **`cache.models_dir()`** is `cache_dir() / "models"`.
- [ ] **`models.project_id(repo)`** is the first, in sorted order, of `git rev-list
  --max-parents=0 HEAD` (a new `git.root_commits` helper, sorted in Python).
  - A shallow repository (`git.is_shallow`) raises `UsageError("history is shallow: ...")`.
  - An unborn `HEAD` raises a `UsageError` with the reason.
- [ ] **`models.save(project, side, src_dir, meta) -> revision`:**
  - **`side`** is `"compare"` or `"shipped"`.
  - **It copies an explicit allowlist** from `src_dir` into a temporary directory
    `models_dir()/<project>/.tmp-<random>`:
    - `config.json` and `model.safetensors`;
    - the tokenizer files matching `semantic.FETCH_PATTERNS`' shapes (`tokenizer*`,
      `special_tokens_map.json`, `vocab*`, `merges.txt`, `added_tokens.json`).
    - Copy with `shutil.copyfile`, following symlinks (hub snapshots are symlink farms). Never
      `copy2` metadata, hard links or symlinks.
    - Sentence-transformers files (`1_Pooling/`, `modules.json`, `sentence_bert_config.json`)
      and a shard index are never copied: pooling is CLS in code.
  - **It hashes `model.safetensors` (SHA-256) while copying it,** so the weights are read once.
  - **It writes `doodlebug-train.json`:**
    - the given `meta`;
    - `sides`, a list holding `side`;
    - `revision`;
    - the copy's `size` and `mtime_ns`, from `stat` after copying;
    - `saved`: UTC ISO with microseconds; tests may inject it.
  - **It renames the directory to `<revision>`.**
  - **A crash before the rename** leaves only a `.tmp-*` directory. `list_models` and
    `model_path` never resolve `.tmp-*` or `.tomb-*` names.
  - **When the revision already exists** (identical weights, as from a deterministic retrain),
    the temporary directory is removed and `side` is added to the existing metadata's `sides`,
    rewritten through a temporary file and a rename. The first save's other fields stand.
  - **A rename that loses a race** to a concurrent save (`OSError` because the target exists) is
    treated the same way.
- [ ] **`models.list_models(project)`** returns the saved models with their metadata, newest
  first by `saved`, ties broken by revision. Unreadable or incomplete directories are skipped.
  - **A complete local model** has `config.json`, `model.safetensors` (no shard index), a
    tokenizer file and a readable `doodlebug-train.json`.
- [ ] **`models.resolve(repo, rev)`** accepts a full 64-hex revision or a unique prefix of at
  least 8 characters, among this project's models. It returns `(f"local/{project}", revision,
  meta)`. An unknown, ambiguous or short prefix is a `UsageError` naming the models found (up to
  5).
- [ ] **`semantic.model_path(repo, revision)`** is the one resolver used by `snapshot_files`,
  `available` and `Model`.
  - For `local/<project>`, it returns the absolute
    `models_dir()/<project>/<revision>`, and never falls through to the hub.
  - Both parts are validated first, so a bad value can never form a path: `<project>` must be
    40 or 64 hex, and the revision 64 hex. Anything else is not available.
  - Otherwise it returns the hub snapshot directory, as `snapshot_dir` does today.
- [ ] **Loading a local model:** `Model` loads it by absolute path (`from_pretrained(str(path),
  local_files_only=True, trust_remote_code=False)`, `use_safetensors=True`).
  - **The check, on load:**
    - a size different from `doodlebug-train.json` is refused at once;
    - otherwise, unless (path, size, `mtime_ns`) is already in the module-level memo
      `semantic._VERIFIED`, the weights are hashed;
    - a hash equal to the revision is accepted and memoised, so a restore or `cp -a` that
      changes only the mtime still loads;
    - a different hash is refused and never memoised.
  - **A refusal** raises `ValueError`, which `refresh._load_model` already turns into a
    keyword-only fallback with a note.
  - **`available()` never hashes.** For a local model, it checks the complete-model files and
    the size against the metadata.
    - Its reason for a local model is local: "the trained model local/<p>@<rev8> is missing or
      incomplete (it cannot be fetched)". It never says "run `dbug model fetch`".
    - A test asserts this text.
  - **Tamper tests** clear `semantic._VERIFIED` in a fixture first. They cover:
    - one byte flipped with the size kept: refused;
    - the mtime only touched: accepted, after one hash;
    - the size changed: refused without hashing.
- [ ] **`semantic.fetch` refuses `local/`** with `UsageError("local/... is a trained model:
  nothing to fetch")`.
- [ ] **`config.parse` refuses `[model] repo` values that start with `local/`,** checked
  before the `owner/name` pattern, which would accept them. The `ConfigError` text, pinned by a
  test: "[model] repo: trained models (local/...) are not used by searches yet; compare one with
  `dbug measure --model`".
  - `Config.model_source`'s comment lists `"local"`.
  - A config built with `dataclasses.replace(..., model_source="local")` passes through
    `engine` (no re-validation). A test shows `engine.status`'s model block reporting `source`
    `"local"` and the usable flag from `available()`.
  - The `semantic.py` module docstring mentions local models.
- [ ] **`Cache.drop_vectors(spec) -> int | None`** deletes the key's rows in one explicit
  transaction, returning the rows deleted.
  - The transaction: `BEGIN IMMEDIATE`, then DELETE from `main.vec_chunk`, `main.vec_done` and
    `main.vec_key`, in that order (`vec_key` last, because ids are reused), then `COMMIT`, with
    `ROLLBACK` on error.
  - The connection is autocommit (`isolation_level=None`), so `with conn:` would not make it
    one transaction.
  - **It returns None, touching nothing,** when the cache is degraded, the key is absent, or
    the database is locked past the connection's busy timeout (`sqlite3.OperationalError`). It
    never calls `_degrade()`.
  - **The caller chooses the wait:** `prune`'s caller opens the cache with
    `Cache.open(busy_timeout=5.0)`. The default 0.2 s is too short for a cleanup.
  - A test stores vectors under two specs, drops one, and finds the other intact.
- [ ] **`models.prune(project, keep=2, cache=None) -> dict`:**
  - `keep` is 0 or more;
  - per side, it keeps the newest `keep` models whose `sides` include that side;
  - a directory is removed only when no side keeps it;
  - only `train` (Leg 3), and throwaway scripts, call `prune`. `measure --model` never prunes;
  - each older one is renamed to `.tomb-<revision>-<random>`, then removed (`shutil.rmtree`);
  - with a cache, it calls `cache.drop_vectors(semantic.vector_spec(f"local/{project}",
    revision))` for each;
  - it returns the revisions removed and the vector rows dropped, plus a note when the cache
    was degraded;
  - a test saves 3 models of one side and 1 of the other, prunes with `keep=2`, and finds 2 + 1
    left with their vectors, and the oldest's vectors gone.
- [ ] **The `trained` ranker in measure:**
  - `measure.measure(..., trained: tuple[str, str] | None = None, trained_meta: dict | None =
    None)`.
  - **When given,** the run's rankers are `("stock", "keyword", "trained")`; otherwise
    `("stock", "keyword")`, and a report without `trained` is unchanged in shape. The module
    constant `RANKERS` stays `("stock", "keyword", "trained")`, the full order.
  - **Each suite is indexed under the trained config too:**
    `dataclasses.replace(config, model_repo=repo, model_revision=revision,
    model_source="local")`.
  - **`_search` treats `stock` and `trained` alike as semantic rankers:** `keyword_only=False`,
    and the same "keyword mode (no vectors)", "keyword mode" and "partial vectors" exclusions,
    each with its own config. `keyword` stays keyword-only.
  - **`counts.excluded_from_trained`** sits beside `excluded_from_stock`, and each case row
    gains `excluded_from_trained`, as it has `excluded_from_stock`.
  - **`counts.trained_calls` and a top-level `fused_share_trained`** sit beside `stock_calls`
    and `fused_share`, present only when trained is given.
  - **The trained index per suite** goes into the suite's `trees` row as a `trained`
    sub-object: `vectors`, `with_vectors`, `without_vectors`, `blobs_embedded`,
    `index_seconds`, `notes`, and `error` when its `engine.index` raised.
    - A trained index error does not skip the suite's cases: their trained searches are
      excluded as "error".
    - `_Tree` keeps the vector state per ranker, so `_search` checks the trained index's state
      for the trained ranker.
  - **`_coverage` and the diff pieces stay stock-only.**
  - **`paired.trained_minus_stock`** is per group, like `stock_minus_keyword`, using
    `measure.paired(rankeds["trained"]["primary"], rankeds["stock"]["primary"], g)`.
  - **`run.model`** is `{"repo", "revision", "meta"}` when trained is given, else null.
  - **`--keyword-only` with `--model`** is a `UsageError`, raised in `measure.measure` itself
    as well as in `cli`: the trained ranker needs vectors.
- [ ] **`dbug measure --model REV`:** `cli.py` resolves it with
  `models.resolve(repo, REV)` and passes `trained=(repo_id, revision)` and `trained_meta`.
  `measure.py` does not import `models`. A shallow repository or an unknown revision exits 2
  with the message.
- [ ] **The page** takes its rankers from the report (`report["rankers"]`'s keys, in
  `measure.RANKERS` order), never from the module constant alone.
  - A report with a `trained` row shows it in the recall table and the case rows, and a
    "trained minus stock" paired section.
  - The definitions gloss "trained ranker" only when the report has one: "the same search with
    this project's model, trained on the train side's records only". They also give the model's
    revision prefix and example counts from `run.model.meta` when present.
  - The verdict's "compares two rankers" wording and the static definitions follow the report's
    rankers.
  - The case table gains a "trained excluded" column, and the counts gain an "excluded from
    trained, by reason" row, both only when a trained row exists.
  - The existing page tests pass, with fixtures without `trained` rendering as before.
- [ ] **A test runs measure end to end with a saved tiny model** (`semrepo` style, `--all`):
  - the report has a `trained` row;
  - `fused_share_trained` is 1.0, and every case's `runs["trained/<kind>"]["mode"]` is
    `fused`;
  - `run.model.revision` is the saved revision;
  - the trained ranks equal stock's, because the weights are identical.
- [ ] **Layering:**
  - `models.py` imports only `cache`, `git`, `errors`, `semantic` (for `vector_spec` and
    `FETCH_PATTERNS`) and the standard library;
  - `semantic` does not import `models`; it uses `cache.models_dir()`;
  - `cli.py` imports `models`;
  - measure's existing import test passes;
  - an AST test pins that only `cli.py` (and, from Leg 3, `train.py`) import `models`;
  - CLAUDE.md gains a short `models.py` paragraph: where models live, the identity, the check,
    retention, and that searches do not use them until Flight 5.
- [ ] **Docs:** `docs/interface.md`'s `dbug measure` section documents `--model`, the trained
  row and `trained_minus_stock`. A short "Trained models" section gives the location, the
  identity, the check and retention.
- [ ] `DOODLEBUG_RUN_LABEL=agent:developer uv run pytest -m "not slow"` passes, and so do
  `uv run ruff check .` and `uv run ruff format --check .`.

## Verification Steps
- `uv run pytest tests/test_semantic.py tests/test_measure.py tests/test_measure_html.py
  tests/test_config.py -q`, plus the new `tests/test_models.py`.
- The quick suite and ruff, as above.
- `grep -n "import\|from" src/doodlebug/models.py`, checked against the allowed list.
- `grep -rn "models" src/doodlebug/measure.py` finds no import of `doodlebug.models`.
- **A real smoke run, not a training run:**
  - save a copy of the real granite snapshot as a `compare` model for the-one's clone, using a
    throwaway script in `/tmp/claude-1000/s/473987944388/scratchpad/f4/leg2`;
  - run `uv run dbug measure --repo workspaces/rec/the-one --all --model <prefix> --html
    /tmp/claude-1000/s/473987944388/scratchpad/f4/leg2/the-one.html`;
  - the trained row equals stock: identical weights give identical ranks, and
    `trained_minus_stock` is 0 at every budget;
  - log the seconds and the extra indexing (identical weights still get a new vector key, so
    the suites are embedded once more under it);
  - then remove it with `models.prune(project, keep=0, cache=Cache.open(busy_timeout=5.0))`,
    so Leg 3 starts with no models, and log the rows dropped;
  - the copy is about 190 MB under the real `~/.cache/doodlebug/models/`, which is why it is
    removed;
  - `git -C workspaces/rec/the-one status --porcelain` is empty.

## Implementation Guidance
1. **The pooling refactor** first. Run `tests/test_semantic.py`.
2. **`cache.models_dir`, `git.root_commits`, then `models.py`.** Keep `models.py` free of torch:
   it copies files and hashes bytes (`hashlib.sha256`, streamed in 1 MB blocks).
3. **`semantic.model_path`:**
   - route `snapshot_files` and `available` through it;
   - in `Model.__init__`, branch on the `local/` prefix: by path, with no `revision` and no
     `cache_dir`;
   - put the once-per-process check in a module-level dict.
4. **`config.parse`'s refusal,** and the `model_source` comment.
5. **`Cache.drop_vectors`:**
   - look up the key id with `vector_key(spec)` (no create);
   - guard on `self.degraded`;
   - run `BEGIN IMMEDIATE`, then the three DELETEs on the `main.` tables (`vec_key` last), then
     `COMMIT`; `ROLLBACK` and return None on `sqlite3.Error`, as `_write_vectors` handles errors
     but without degrading.
6. **Measure:**
   - add the parameters;
   - compute `rankers = RANKERS if trained else RANKERS[:2]` once;
   - replace every module-level `RANKERS` loop with `rankers`;
   - add the trained index call per suite, after the stock one, and count its model loads in
     `run.model_loads`;
   - give `_search` a `cfg` argument, and make it decide `semantic = ranker != "keyword"`;
   - add `rankers` to the report, as today's `rankers` keys.
7. **The page,** then **cli,** then **the end-to-end test,** **docs** and **CLAUDE.md**.

## Edge Cases
- **A trained model whose files went missing after `resolve`:** `available()` returns the
  reason, the trained searches run keyword-only, and they are excluded as "keyword mode (no
  vectors)". The report never scores them as trained.
- **`--model` names a model of another project:** `resolve` looks only under this repository's
  project id, so the result is "unknown".
- **A degraded cache during prune:** the directories are still removed, the vector drop is
  skipped, and a note says so.
- **Two processes pruning at once:** each rename either wins or fails with `FileNotFoundError`.
  Treat that as already removed.
- **`DOODLEBUG_CACHE` unset in tests:** the autouse fixture sets an isolated cache. Confirm that
  `models_dir()` lands under `tmp_path` in tests (check `tests/conftest.py:isolated`), and set
  it if not.
- **`project_id` with several roots:** sorted first, deterministic.

## Files Affected
- `src/doodlebug/models.py` (new).
- `src/doodlebug/semantic.py`, `cache.py`, `config.py`, `git.py`, `measure.py`,
  `measure_html.py` and `cli.py`.
- `tests/test_models.py` (new), `tests/test_semantic.py`, `tests/test_measure.py`,
  `tests/test_measure_html.py` and `tests/test_config.py`.
- `docs/interface.md` and `CLAUDE.md`.
- The flight log.

## Citation Audit
Checked against the working tree on 2026-12-21, after Leg 1 landed:
- `measure.py`: `RANKERS` at line 840, `_search` at 908 with `stock = ranker == "stock"` at 913,
  and `excluded_from_stock` present.
- `measure_html.py`: `present = [r for r in RANKERS ...]` at 263, and `for rname in RANKERS` at
  520.
- `config.py`: `_HEX`, `_MODEL_REPO` and `model_source` at 58.
- `semantic.py`: `Model.__init__` and `encode` as quoted.
- `refresh.py:_load_model` catches `OSError`, `ValueError` and `RuntimeError`.
- `cache.py`: `cache_dir`, `vector_key`, and `_vdone`/`_vchunk` as `main.` tables when not
  degraded.

All are current.

---

## Post-Completion
Completion steps — status transitions, flight-log update, checking off in the parent flight, and commit — are Flight Control protocol, driven by the execution workflow. Not repeated here.
