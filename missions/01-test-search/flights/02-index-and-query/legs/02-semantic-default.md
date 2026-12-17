# Leg: semantic-default

**Status**: completed
**Flight**: [Index and query](../flight.md)

## Objective

With the `semantic` extra installed and the pinned model in the local cache, `dbug query` ranks by
keyword plus semantic matching by default, refreshing vectors inside each query within a time
budget and never blocking on a cold build. `dbug model fetch` gets the model ahead of time,
`dbug index` and `dbug status` cover vectors, and every fallback answers keyword-only and says
why.

## Context

- Design decisions (`../flight.md`): DD3 (model id and revision, fetch ahead, safetensors only),
  DD4 (the optional extra, CPU fp32, dev install, tiny test model, quiet stderr), DD5 (vector
  entries, loading), DD6 (vector state, refresh budget, imputation, same ranking after a
  complete refresh, fallback precedence), DD7 (shapes A and B), DD8 (JSON), DD9 (commands,
  library), DD11 (research formulas), DD13 (guard in the CLI only).
- Leg 1 landed (flight log): `src/doodlebug/` has `guard`, `git`, `config`, `discover`, `cache`,
  `keyword`, `engine` (the query path: `engine.search`, `engine.index`, `engine.status`),
  `scaffold`, `errors`, `versions`, `cli`. The JSON already carries every field this leg fills
  (`query.mode`, `query.shape`, `ranks.semantic`, `index.vectors`, `with_vectors`,
  `without_vectors`). `config.Config` already has `model_repo`, `model_revision`,
  `model_source` and `refresh_budget` (default 3.0 s). `engine.search` rejects `shape=` until
  this leg. The CLI's subcommand options come after the subcommand.
- Measured in Leg 1 on rust (20,552 tests): a warm keyword query 1.3–1.9 s fresh; a cold keyword
  pass 4–6 s. Flight 1: model import plus load about 2.2 s; CPU encoding about 3,000–3,900
  tokens/s at 10 threads; vectors built on GPU and CPU differ in near-ties.
- Reference only (never imported or copied): `docs/research_notes/Alignment sketch/emb.py`
  (chunking, query shapes, encoder, `test_scores`) and `rank.py:fuse_emb`.
- The speed protocol on rust and the comparison with the sketch are Leg 3, not this leg.

## Inputs

- Leg 1's code and tests (uncommitted on the flight branch; 76 tests pass).
- The model in the local Hugging Face cache:
  `~/.cache/huggingface/hub/models--ibm-granite--granite-embedding-small-english-r2`, snapshot
  `2ab6fa8ea2d674564defd37171ae19079b864b33`.
- The research clones (read-only) and `eval/configs/`, `data/configs/the-one.toml`.

## Outputs

- `pyproject.toml` and `uv.lock`: the `semantic` extra; the dev group includes it; torch from the
  PyTorch CPU index on Linux.
- New `src/doodlebug/semantic.py` (model loading, chunking, encoding, query shapes, vector
  scoring); `cache.py` gains vector tables; `engine.py` gains refresh, fusion and the
  fallbacks; `cli.py` gains `model fetch`, `--shape`, `--keyword-only`, `--refresh-budget`.
- Tests with a tiny model built in a temp Hugging Face cache; real-model tests marked `slow`.
- README and `CLAUDE.md`: install with and without the extra (CPU-only torch for pip users),
  `dbug model fetch`, `--keyword-only`, the vector state.
- Flight log: Leg 2 entry.

## Acceptance Criteria

### Install
- [x] `pyproject.toml` defines the extra `semantic` (torch, transformers, huggingface_hub,
  safetensors, numpy) with bounds compatible with the sketch's measured versions (torch 2.11,
  transformers 5.27); `uv.lock` pins them. The dev group includes `doodlebug[semantic]`.
- [x] On Linux, `uv sync` installs torch from the PyTorch CPU index: no `nvidia-*` or CUDA
  packages are installed (`uv pip list` shows none). Other platforms resolve torch from PyPI
  (a platform marker on the source). `requires-python` agrees with the locked torch.
- [x] Without the extra (simulated in a test by making the imports fail), queries answer
  keyword-only with the note "semantic ranking is not installed…", exactly as in Leg 1.
  doodlebug's core imports no torch, transformers or numpy at import time (a test checks
  `sys.modules` after `import doodlebug` and after a keyword-only query).

### Model
- [x] `dbug model fetch` downloads the configured (or built-in default) repo at the exact revision
  into the Hugging Face cache (respecting `HF_HOME`/`HF_HUB_CACHE`), fetching only
  `*.safetensors`, `config.json` and tokenizer files. It refuses (exit 2) a revision that has
  no safetensors weights. It prints JSON with the repo, revision, files and local path. It is
  the only command that runs without the offline guard. When doodlebug's own completeness check
  (the same one `available()` uses) passes, it returns without calling the hub at all.
- [x] Every other path loads the model with `local_files_only=True`, `trust_remote_code=False`,
  `use_safetensors=True`, revision = the pin, CPU, float32. The library sets no process-wide
  environment variable (no `HF_HUB_OFFLINE` in `os.environ` after a library query).
- [x] Model absent → keyword-only answer, note naming `dbug model fetch` (exit 0).

### Vectors and the cache
- [x] Chunking follows the research: a chunk is `<member path>\n<text slice>`, windows of 480
  tokens with stride 416, at most 32 chunks per blob, model max length 512, no special tokens
  counted in the window. Each member of a group (owner and siblings) is chunked and embedded
  separately; a test's semantic score is the maximum cosine over all its members' chunks and all
  query pieces. CLS pooling, L2 normalisation, stored as float16.
- [x] Vector entries live in the same cache file, keyed by (blob sha, member path, model repo,
  revision, chunking parameters, device `cpu`, dtype `fp32`, vector format version). A blob's
  vectors are written with a "done" row in one transaction, so a half-written blob never reads
  as done. Changing any key part (a test changes the revision) leaves zero vectors under the new
  key: state `none`.
- [x] **Batch independence (DD6):** a chunk's stored vector does not depend on what else was
  encoded with it. The rule is chosen in this leg and recorded in the flight log; the default
  is to encode each chunk on its own, unpadded (batch size 1), unless a measurement on the real
  model shows that costs more than 1.5× the time of batched encoding, in which case fixed-length
  buckets with a fixed batch size are used and tested the same way. A test (tiny model) encodes
  the same chunks alone, in different batch compositions and in different orders, and asserts
  the stored bytes are identical. **Because the tiny model hides batch effects** (design review:
  identical bytes batched or not on the tiny model, while the real model's fp16 bytes differed
  in 33 of 40 rows under padded batches of 8), the test is structural: a spy on the model's
  forward asserts every call has batch size 1 and an all-ones attention mask; the byte check is
  secondary. A `slow` real-model test repeats the byte check, where it discriminates. Thread
  counts: on the real model 1 and 4 threads each differ from the default in most rows at fp16;
  this is recorded, not required (like the device, the thread count is a property of the
  machine; the CLI leaves torch's default).
- [x] **Same ranking after a complete refresh:** on a fixture repository with the tiny model, a
  cold `dbug index` and an incremental path (index an older commit, change and add test files,
  then let queries refresh until `complete`) give byte-identical stored vectors and identical
  query JSON (`tests` with ranks and scores). Runs in-process with the refresh seam below.

### Query
- [x] **Vector state** per (model key, scope), reported in `index.vectors` as `none` | `partial` |
  `complete`, with `with_vectors` and `without_vectors` counts. A test has vectors when every
  present member has them.
  - `none`: the model is not loaded (a test asserts it), nothing is embedded, the answer is
    keyword-only with the note to run `dbug index`; if vectors exist for these tests under a
    different model key, the note says the model changed.
  - `partial` / `complete`: the model is loaded; tests without vectors are embedded within the
    refresh budget, in keyword-rank order (best keyword matches first), one (blob, member path)
    at a time, each embedded once even when shared; `index.refresh_seconds` reports the time.
- [x] The refresh budget (default 3 s; `--refresh-budget SECONDS`, `[query] refresh_budget`; 0
  disables embedding in queries) counts only embedding new blobs. Model load and query encoding
  are not in it. **A blob is started only if its estimated cost (its chunk count × the running
  seconds per chunk, seeded at 0.2 s) fits the remaining budget**; blobs that do not fit are
  skipped for this query and later ones may still fit. So the overshoot is bounded by the
  estimate's error, and a blob too large for any budget waits for `dbug index` (counted in the
  partial note). A test is embedded when all its present members are done.
- [x] **Test seam:** the internal refresh function takes a clock and a blob limit (internal
  arguments, not public API and not CLI flags); tests use them in-process to force `partial`
  and to step a refresh deterministically.
- [x] **Fusion (research `fuse_emb`):** semantic fractional rank and the SP fractional rank fused
  by RRF with k = 60; final rank by fused score, ties by test id. `score` is the fused score.
  **Tests without vectors** are neither favoured nor penalised: their semantic rank is imputed
  as their SP fractional rank; the embedded tests' semantic fractional ranks are computed among
  the embedded tests and rescaled to the full set (`(r − 0.5) · N/M + 0.5`). With `complete`
  vectors the rescale is the identity, so the result equals the research's formula. Unit tests
  cover complete, partial and imputed cases.
- [x] **Shapes (DD7):** diff-shaped text uses shape B by default: per code file, a block
  `file: <path>\n` plus its changed lines written as `<+|-> <content stripped, at most 300
  characters>`, split into pieces of at most 480 tokens (a continuation piece starts again with
  `file: <path>\n`), at most 16 pieces; if no piece, one piece listing the changed code files.
  Shape A: `changed files:\n<paths>\n\n` plus the file blocks, one query truncated at 2048
  tokens. Free text is one query (2048 tokens) either way; `--shape b` on free text adds a note.
  `--shape a|b` and `search(shape=...)` override; `query.shape` reports it.
- [x] `--keyword-only` (and `[query] mode = "keyword"`) gives the Leg 1 answer without loading
  the model, with no "not installed" note; `query.mode` is `keyword`. Otherwise `query.mode` is
  `fused` when semantic ranks were used and `keyword` when a fallback applied.
- [x] Per test: `ranks.semantic` is the test's rank by semantic score among the embedded tests
  (null without vectors); `passage` is the best-matching chunk (member path, 1-based line range,
  text at most 300 characters) when the test has vectors, otherwise Leg 1's keyword passage;
  `reason` adds the semantic rank and the passage's similarity.
- [x] Fallback notes in DD6's order: not installed, model not in the local cache, vector state
  `none` (or model changed), cache not writable, then Leg 1's notes. With `partial` vectors a
  note says how many tests ranked on keywords only and hints `dbug index`. A test pins the order.

### Commands
- [x] `dbug index` embeds every test in the scope (default expensive, `--all`), with no time
  budget, after the keyword entries; JSON reports tests, chunks, vector state and seconds.
  `--keyword-only` skips vectors.
- [x] `dbug status` reports keyword and vector coverage for the scope without loading the model
  and without writing.
- [x] Success writes nothing to stderr, including when the model loads (transformers and
  huggingface_hub warnings and progress bars silenced by the CLI for its own process). A test
  runs `dbug query` and `dbug index` in a subprocess with the tiny model and asserts empty
  stderr.
- [x] The no-network test from Leg 1 also runs a fused query (tiny model present) under
  `unshare -rn` for both the CLI and a library call.

### Real model (slow tests and one check, results in the flight log)
- [x] Tests marked `slow` (skipped with a printed reason when the model is absent) load the real
  model, check the vector dimension and that a query's top result is plausible on a tiny
  fixture. `uv run pytest` runs them here; `-m "not slow"` is documented for quick runs.
- [x] On the-one (`--rev` at the tree Leg 1 used, `data/configs/the-one.toml`) and grafana:
  `dbug index` then three fused queries under `unshare -rn`; the flight log records index time,
  chunks, query times, and the top 5 of one query with keyword and semantic ranks. The batch
  independence measurement (batch size 1 vs batched, real model, chunks per second) is recorded
  here too.

### Quality
- [x] `uv run pytest` passes; ruff clean. README and `CLAUDE.md` as in Outputs.

## Verification Steps

- `uv sync && uv pip list | grep -i -E 'nvidia|cuda'` prints nothing.
- `uv run pytest` (including `slow` here); `uv run pytest -m "not slow"`; ruff check and format.
- `HF_HUB_CACHE=$(mktemp -d) unshare -rn .venv/bin/dbug query ...` → keyword-only with the
  `dbug model fetch` note, exit 0.
- `.venv/bin/dbug model fetch` (network on) → JSON naming the pin; then the same under the guard
  makes no network call.
- the-one and grafana runs as in the criteria, logged.

## Implementation Guidance

1. **Dependencies first.** Add the extra and the uv source (`[tool.uv.sources] torch = [{ index =
   "pytorch-cpu", marker = "sys_platform == 'linux'" }]`, the index `explicit = true`), put
   `doodlebug[semantic]` in the dev group, `uv lock`, `uv sync`, check for CUDA packages.

2. **`semantic.py`** imports torch, transformers and numpy lazily (inside functions), so the core
   stays importable without the extra. `available()` returns why semantic ranking is unavailable
   (not installed, model absent) or None, without importing torch when possible (check imports
   with `importlib.util.find_spec`, check the snapshot directory for `config.json`,
   `*.safetensors` and tokenizer files at the pinned revision under the HF cache path from
   `huggingface_hub.constants` or the documented environment variables).
   - `load(repo, revision)`: tokenizer and model as in the criteria, `.eval()`, inference mode.
   - `chunk(path, text, tok)` and `query_pieces(...)` per the research (emb.py `chunk_doc`,
     `query_pieces_B`, `query_text_A`, `file_block`), with the constants in `versions.py` and a
     chunking string (e.g. `win480-stride416-max32-len512`) in the vector key.
   - `encode(texts, max_len)`: per the batch-independence rule. Normalise in float32, store
     float16.
   - Scoring: query pieces × all in-scope chunks (one matrix product), max over pieces, then
     max per test over its members' chunks; best chunk kept for the passage.

3. **Cache.** Tables (names may vary): `vec_key(id INTEGER PRIMARY KEY, repo, revision,
   chunking, device, dtype, vformat, UNIQUE(...))`; `vec_done(key, blob, path, n, PRIMARY
   KEY(key, blob, path)) WITHOUT ROWID`; `vec_chunk(key, blob, path, idx, start, end, vec BLOB,
   PRIMARY KEY(key, blob, path, idx)) WITHOUT ROWID` (`start`/`end`: character offsets of the
   chunk's text slice, for the passage's line range). Loading: one query joining a temp table of
   the scope's (blob, path) members, into one float16 matrix plus an owner index. Same degraded
   modes as Leg 1 (read-only, locked, in-memory overlay): vectors computed in a degraded query
   are used for that answer and not stored, with Leg 1's note.

4. **Engine.** In `engine.search`: after discovery and the keyword pass, decide the mode
   (keyword-only flag; `available()`; vector state). For `partial`/`complete`: load the model,
   embed missing tests in keyword-rank order within the budget, encode the query, score, fuse,
   build ranks, passages and reasons. Keep the keyword-only branch identical to Leg 1's output
   apart from the documented fields. Existing tests that assert the "not installed" note change
   where the extra is now installed (see the resolutions below).

5. **Tiny test model.** In a session-scoped fixture: build a tokenizer (e.g. a `tokenizers`
   WordPiece over a small vocabulary saved as a `PreTrainedTokenizerFast`) and a randomly
   initialised model of the same architecture as the real model (read its `config.json`
   `model_type`; make the hidden size, layers and heads tiny), with a fixed seed, saved with
   safetensors into `tmp/hub/models--doodlebug-test--tiny/snapshots/<40-hex>/` with a matching
   `refs/main`. Point `HF_HUB_CACHE` at `tmp/hub` for the tests (monkeypatch the environment of
   the test or the subprocess only) and name `doodlebug-test/tiny` at that revision in the
   fixture's `doodlebug.toml`. No network.

6. **CLI.** `dbug model fetch` (guard not installed for it; `huggingface_hub.snapshot_download`
   with `revision`, `allow_patterns`, and a check for safetensors before loading anything);
   `query --shape a|b --keyword-only --refresh-budget S`; `index --keyword-only`. The CLI
   silences transformers and huggingface_hub logging and progress bars for its own process.

7. **Measurements** as in the criteria, logged with N and the machine.

## Design review 1 resolutions (authoritative where they differ from the text above)

1. **Hugging Face cache path at call time.** `huggingface_hub.constants.HF_HUB_CACHE` is frozen
   at import (verified). doodlebug resolves the hub cache itself on every call (`HF_HUB_CACHE`,
   else `HF_HOME/hub`, else `~/.cache/huggingface/hub`) and passes it as `cache_dir=` to
   `from_pretrained` and `snapshot_download`; `available()` uses the same path. An autouse
   fixture in `tests/conftest.py` points `HF_HUB_CACHE` and `HF_HOME` at an empty temp directory
   for every test, so no test touches the user's real model except the `slow` ones, which opt in
   explicitly.
2. **Signed diff lines.** `keyword.py` is in scope: the query analysis also keeps, per code file,
   the changed lines with their sign (a new field on `Query`, e.g. `diff_lines`), leaving
   `parse_diff`'s existing return shape and its tests unchanged. Shape B uses the research's
   order (`sorted(diff_lines) if diff_lines else sorted(code files)`) and an empty block
   `file: <path>\n` for a code file with no changed lines.
3. **`model fetch` details.** Pin bounds for `huggingface_hub` (the sketch has 2.7.0),
   `safetensors` and `numpy` in the extra too. Before downloading, list the revision's files
   (`HfApi.list_repo_files(revision=…)`) and refuse if there are no `*.safetensors`. Patterns,
   also the definition of "complete" in `available()`: `*.safetensors`,
   `model.safetensors.index.json`, `config.json`, `tokenizer*`, `special_tokens_map.json`,
   `vocab*`, `merges.txt`, `added_tokens.json`, `tokenizer.model` (whichever exist; complete =
   config, at least one safetensors weight (all shards if an index exists), and a tokenizer).
   `main()` is restructured so the guard wraps every command except `model fetch`. Tests
   monkeypatch the hub calls (no network, no fake server); one real fetch run (network on; the
   snapshot is already present, so it short-circuits) is logged.
4. **Existing tests and "extra missing".** With the autouse empty HF cache, a query's first
   note becomes "model not in the local cache; run `dbug model fetch`": update the Leg 1 tests
   that assert the old note (`tests/test_query.py` note text and note-order tests). "Extra
   missing" is simulated for subprocesses by a `PYTHONPATH` stub directory whose `torch.py`
   raises `ImportError` (test-only; no product switch), and in-process by monkeypatching the
   import check. `available()` also treats an `ImportError`/`OSError` on the real import (a
   broken install) as unavailable, with the error in the note at the same position. The
   "model not loaded in state `none`" assertion runs in a fresh subprocess and checks that
   `torch` is not in `sys.modules`.
5. **Cache format 2.** Bump `CACHE_FORMAT` to 2 (a new file; Leg 1's unreleased entries are
   simply rebuilt) and create the vector tables with the schema. Missing vector tables in any
   opened file mean state `none`. The degraded-mode overlay views are extended to the vector
   tables.
6. **Normalisation.** Chunk offsets, passages and `start`/`end` are over the normalised text
   (Leg 1's `keyword.normalize`: CRLF→LF, UTF-8 with replacement). This differs from the
   research, which did not normalise; recorded as a deviation. Changing `normalize` bumps the
   vector format version.
7. **Bounded tokenization.** Chunking tokenizes at most `32·416 + 64` tokens with offsets
   (identical chunks, bounded cost on huge generated files). The library quiets the
   transformers logger only around its own calls and restores it; the CLI silences warnings,
   loggers and progress bars for its process. The stderr test includes a long test file.
8. **Smaller points.** Pass `dtype=torch.float32` explicitly (the checkpoint is bf16). Check
   `requires-python` against the locked torch. Register the `slow` marker in `pyproject.toml`.
   `[query] mode` accepts `keyword` | `fused`, validated. Under `--keyword-only`,
   `index.vectors` reports the true state read from the cache without loading the model. The
   scoring product is float32 from the stored float16 vectors, as in the research; fused ties
   by test id. Record the design review's measurements (batch 1 vs 8/16: 3.78 s vs 3.29/3.19 s
   on 24 full-length chunks, 1.19×; 1.03× on mixed lengths; 33/40 fp16 rows differ under
   padded batches) as the evidence for the batch-1 rule.

## Edge Cases

- **Extra installed, model absent:** keyword-only, note names `dbug model fetch`.
- **Model pin changed:** state `none` under the new key; note says the model changed; old
  vectors unused.
- **Refresh budget 0:** no embedding in queries; `partial` stays partial.
- **A test with an empty or binary blob:** one chunk of just the path (research `chunk_doc`).
- **Sibling absent (Leg 1 rule):** the test is scored on its present members.
- **Query text with no tokens for the model:** keyword-only for that query, with a note.
- **Huge pasted diff:** shape B caps at 16 pieces; shape A truncates at 2048 tokens.
- **Read-only or locked cache:** vectors computed for this answer are not stored; note.
- **Concurrent queries embedding the same blob:** both succeed (`INSERT OR IGNORE`); the done
  row and its chunks are one transaction.
- **Tie between fused scores:** by test id.

## Files Affected

- `pyproject.toml`, `uv.lock` — extra, dev group, torch source.
- `src/doodlebug/semantic.py` — new. `cache.py`, `engine.py`, `cli.py`, `versions.py`,
  `config.py` (`[query] mode`), `keyword.py` (signed diff lines on `Query`) — extended.
- `tests/` — new semantic, fusion, refresh-equality, fetch and stderr tests; `conftest.py` tiny
  model fixture; existing tests adjusted only where the extra's presence changes a note.
- `README.md`, `CLAUDE.md`.
- Flight log.

## Citation Audit

Checked 2026-12-13: `src/doodlebug/engine.py:search` (raises `UsageError` on `shape`; note
"semantic ranking is not installed; ranked on keywords only"; `index.vectors: "none"`;
`ranks.semantic: None`), `src/doodlebug/config.py` (`DEFAULT_MODEL_REPO`,
`DEFAULT_MODEL_REVISION`, `DEFAULT_REFRESH_BUDGET = 3.0`, `model_source`),
`src/doodlebug/versions.py` (`CACHE_FORMAT = 1`, `TOKENIZER_VERSION = 1`), `cache.py:Cache`
(overlay for degraded modes). Sketch `emb.py`: `DOC_WIN, DOC_STRIDE, DOC_MAXCH = 480, 416, 32`,
`Q_MAX_A = 2048`, `Q_PIECE, Q_MAXPIECES = 480, 16`, `DOC_MAX_LEN = 512`, `chunk_doc`,
`query_pieces_B`, `query_text_A`, `file_block`, `Encoder` (CLS, L2, fp16 out, length-sorted
token-budget batches — the batching this leg replaces), `test_scores`; `sketch.py:emb_lines`
(`ln[0] + " " + ln[1:].strip()[:300]`); `rank.py:fuse_emb`. All present as cited.

---

## Post-Completion
Completion steps — status transitions, flight-log update, checking off in the parent flight, and commit — are Flight Control protocol, driven by the execution workflow. Not repeated here.
