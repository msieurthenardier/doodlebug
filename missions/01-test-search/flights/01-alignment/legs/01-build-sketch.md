# Leg: build-sketch

**Status**: completed
**Flight**: [Alignment](../flight.md)

## Objective

Assemble the throwaway query sketch in `docs/research_notes/Alignment sketch/`:

- its CPU query environment and GPU build environment;
- `index`, `query` and `preflight` commands;
- both test scopes, both query shapes, a keyword-only switch, evidence-carrying reasons, JSON
  output and an inner timing breakdown;
- an offline guard with tests.

Then prove it end to end on the-one.

## Context

- Flight design decisions that govern this leg: DD1 (location, throwaway), DD2 (ranking as
  measured), DD3 (read-only clones, offline git), DD4 (CPU-only query, offline guard, timing,
  GPU build environment), DD5 (two scopes), DD6 (inputs and outputs), DD9 (cache contracts).
  Read `../flight.md` in full first.
- This leg builds and checks the tool only. Choosing session changes, filling objects,
  pre-building vectors for the other five repositories, outer-clock timing runs and the
  GPU-against-CPU agreement check are Leg 2 (`prepare-session`). Do not do them here.
- No prior legs. The flight log has no outcomes yet.
- The sketch is **not** doodlebug code. Nothing in `src/doodlebug/` or `tests/` changes. The
  folder is excluded from the package's lint (`pyproject.toml`: `extend-exclude =
  ["docs/research_notes"]`), but keep it tidy anyway: it is on record.
- Machine: Intel i9-13900H (20 threads), 15 GB RAM, RTX 4060 Laptop (8 GB), WSL2. `hyperfine` is
  not installed (outer timing in Leg 2 will use `/usr/bin/time` or a small wrapper).

### Research code to refactor (do not import; it parses `sys.argv` and sets globals at import)

- `docs/research_notes/History check paths vs strings/histcheck.py`:
  - **Scope and file rules:**
    - `is_expensive_base` is the per-repository tier rules for the six keys `the-one`, `calcom`,
      `grafana`, `discourse`, `nextjs` and `rust`.
    - `rust_base` and `rust_bases` define rust test groups (`.rs` plus `.stderr`/`.stdout`
      siblings).
    - `is_code` (with `CODE_EXT`, `NONCODE_SEG`, `NONCODE_NAME`) decides which changed files
      count as code.
  - **Query terms:** `split_words`, `path_tokens`, `STOP_PATH`, `extract_tokens` (`IDENT_RE`,
    `LIT_RE`, `KEYWORDS`).
  - **Git reads:** `code_diff_lines`, `tree_tests`, `class Blobs`.
- `docs/research_notes/Time split co-change/replay.py`:
  - **Ranking helpers:** `avg_ranks`, `rrf` (`RRF_K = 60`), `final_ranks`, `subwords`,
    `doc_terms`, `class BM25`.
  - **Path words and SP:** the P2 path-word ranker and the SP fusion are inline in
    `evaluate()`. Under `# ---- P2` see `stopdyn` (words in more than 20% of tests),
    `code_toks`, and the `log(N / df[w])` weight. `put("SP", rrf(ranks_f["P2"],
    ranks_f["S1"]))` uses S1, the BM25 **without** sub-words.
  - **Tie key:** `np.random.default_rng(int(q["c"][:8], 16))`.
- `docs/research_notes/Embedding rung/common.py`:
  - **Model:** `MODELS["granite"]` (revision `2ab6fa8ea2d674564defd37171ae19079b864b33`,
    pooling `cls`, no prefix).
  - **Chunking:** `DOC_WIN, DOC_STRIDE, DOC_MAXCH = 480, 416, 32`.
  - **Query shapes:** A is `Q_MAX_A = 2048` with `query_text_A`. B is `Q_PIECE, Q_MAXPIECES =
    480, 16` with `query_pieces_B`.
  - **Encoding and scoring:** `chunk_doc`, `class Encoder` (AutoModel, `trust_remote_code=False`,
    CLS pooling, L2 norm, fp16 output), and `test_scores`: a test's score is the max over query
    pieces and its chunks.
  - **Environment:** `os.environ["USE_HUB_KERNELS"] = "NO"` and `HF_HUB_OFFLINE` are set before
    torch/transformers import.
- `docs/research_notes/Real CI failures/emb_score.py`:
  - `diff_files`;
  - the embedding fused with SP: `F_{TAG}_SP` is `final_ranks(1/(RRF_K+fe) + 1/(RRF_K+F["f_SP"]),
    tie)`.

  This is the "default" mode: embedding RRF SP. Notes:
  - Fusion uses the **fractional** (`avg_ranks`) ranks of the embedding score and of SP, not the
    integer ranks.
  - The embedding score of a test is `max(q @ M.T)` over its chunks, on L2-normalised fp16
    vectors (`test_scores` is the equivalent form).
  - For rust groups, the research embeds only the `.rs` blob (`k[0]`). BM25 uses the whole group
    (`.rs`, `.stderr` and `.stdout` together).
- **Two different diff readers, used for different purposes:**
  - `histcheck.code_diff_lines` gives the flat changed lines, used by P2 and S1.
  - `emb_score.diff_files` gives per-file lines (`ln[0] + " " + ln[1:].strip()[:300]`). This
    dict feeds `query_text_A` and `query_pieces_B`.
  - Both diff with `--no-renames`, as `histcheck.changes` does. A rename is a deletion plus an
    addition.
- **Research failure behaviour to avoid.** The research git code fails silently on missing
  objects:
  - `Blobs.fetch` treats a short header as `""`;
  - `code_diff_lines` and `diff_files` run `git diff` with `check=False`.

  With `GIT_NO_LAZY_FETCH=1`, `git cat-file --batch` dies (rc 128) on the first missing blob,
  which aborts the whole batch. The sketch's git helper must check every return code, keep
  stderr, and raise `NotAvailableOffline`.
- Research environment versions: Python 3.12, torch 2.11.0 (cu128), transformers 5.27.0. The
  research ran embeddings at bf16 on GPU.

## Inputs

- `workspaces/replay/the-one`: complete (bare clone, not shallow, 962 commits, no missing
  objects). It is used for parity and the end-to-end check.
- `workspaces/replay/{calcom,grafana,discourse,nextjs,rust}` are **shallow and blobless**.
  Commits near the shallow boundary can lack parents. This leg only needs `preflight` to report
  on them correctly. It does not index them.
- granite-small in `~/.cache/huggingface/hub` at the pinned revision.
- The `/data/` directory is gitignored at the repository root. `data/` does not exist yet.
- Network is available for installing the two environments.

## Outputs

- `docs/research_notes/Alignment sketch/`:
  - `README.md`: what the sketch is (throwaway, Flight 01), how to install both environments,
    every command with an example, and where data goes.
  - `pyproject.toml` + `uv.lock`: the **CPU query environment**:
    - Python `>=3.12,<3.13`;
    - torch from the PyTorch CPU wheel index;
    - `transformers==5.27.0`;
    - numpy;
    - pytest (dev).
  - `gpu-build/pyproject.toml` + `uv.lock`: the **GPU build environment**, with the same pins
    except CUDA torch (cu128 index, as the research used). It runs the same `sketch.py`; it does
    not hold a copy.
  - `sketch.py`: the single script (helper modules beside it are fine if it grows large).
  - `tests/`: the guard and behaviour tests, run in the CPU environment.
  - `.gitignore` if anything is written next to the code. Nothing should be: data goes to
    `data/sketch/`.
- `data/sketch/` (gitignored): the-one's vector store and per-revision indexes from the
  end-to-end check.
- Flight log: a `build-sketch` entry with what was built, the-one results and timings, and
  anything surprising.
- Leg status `landed`.

## Acceptance Criteria

- [ ] **AC1, environments.**
  - `uv sync` succeeds in both environments.
  - In the CPU environment, `torch.cuda.is_available()` is false and the torch version string
    carries `+cpu`. `transformers` is 5.27.0.
  - In the GPU environment, `torch.cuda.is_available()` is true. The pins are the same apart
    from torch's build.
- [ ] **AC2, offline guard.** Every sketch command installs, before importing torch or
  transformers:
  - a socket guard that makes `socket.socket.connect`, `socket.create_connection` and
    `socket.getaddrinfo` raise a clear error;
  - `HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1` and `USE_HUB_KERNELS=NO`, set as overrides,
    not `setdefault`;
  - for every git subprocess: `GIT_NO_LAZY_FETCH=1`, `GIT_TERMINAL_PROMPT=0` and
    `--no-optional-locks`.

  Tests prove:
  - (a) a socket connect and a DNS lookup raise under the guard;
  - (b) on a throwaway blobless clone, reading a missing blob through the sketch's git helper
    fails with `NotAvailableOffline` and does not fetch. Both the blob-read path and the
    diff path are tested. Setup:
    - the clone is made with `--filter=blob:none` from a local `file://` repository in the
      test's temp directory;
    - the source repository sets `uploadpack.allowFilter=true`;
    - the test asserts the clone really is a promisor clone;
    - "does not fetch" is asserted with the clone's `count-objects -v` and its pack listing;
  - (c) the model loads with the guard on. This test is skipped if the model is not cached, and
    marked slow.

  The guard also covers `socket.socket.connect_ex` and `socket.gethostbyname`.
- [ ] **AC3, index.** `sketch.py index --repo <clone> --key <key> --rev <commit-ish> --scope
  {tier,broad} [--device cpu|cuda] [--keyword-only]`:
  - reads only git objects;
  - writes a per-revision index keyed by (repo key, tree sha, scope, format version). BM25 is
    built over distinct content keys, as the research's `cid_of` is (tests with identical blob
    tuples share one document). So `n`, `df` and `avg` count distinct contents, as in the
    research;
  - fills a vector store keyed by (blob sha, **path**, model revision, chunking parameters,
    device, dtype, format version). Path is part of the key because `chunk_doc` prefixes every
    chunk with it. For rust groups, it embeds the `.rs` blob only, mirroring `emb_score.py`.
    The README and the flight log note that this is inconsistent with BM25's whole-group text,
    and that it is deliberate (research fidelity).

  The format version is in the file names under `data/sketch/<key>/`. On a mismatch in model,
  chunking or format, a load refuses and names what differs; it never mixes. Re-running `index`
  for the same key is a no-op that reports it reused the cached index and vectors.
  `--keyword-only` skips vectors.
- [ ] **AC4, scopes.**
  - `tier` reproduces `is_expensive_base` and the rust groups for the six keys.
  - `broad` finds tests by common conventions, independent of the key: at least `test_*.py`,
    `*_test.py`, `*_test.go`, `*.test.{js,jsx,ts,tsx}`, `*.spec.{js,jsx,ts,tsx}`, `*_spec.rb`,
    `*_test.rb`, and files under `tests/`, `test/`, `spec/`, `__tests__/` and `e2e/`
    directories, with rust UI tests grouped as in `tier`.
  - A unit test checks each scope on a small hand-made path list, including at least one
    rust-group case.
- [ ] **AC5, query inputs.** `sketch.py query --repo <clone> --key <key> --scope <s>` takes one
  of three inputs:
  - `--commit SHA`: the change is the commit against its first parent, and the index is the
    parent tree's;
  - `--diff FILE|-` with `--at REV`;
  - `--text "..."` with `--at REV`.

  Options: `--budget N` or `--budget P%`, `--shape {A,B}` (default B), `--keyword-only`,
  `--json`, `--explain`, `--threads N` (default 10, printed). If the index or vectors for the
  needed tree are missing, it says so and names the `index` command to run. It does not build
  them silently.
- [ ] **AC6, ranking fidelity.**
  - With `--keyword-only` the ranking is the research's SP: P2 path words fused by RRF (k=60)
    with S1 BM25 without sub-words, using the same tie rule. The tie key is
    `default_rng(int(c[:8], 16)).random(N)` over the sorted test list. For `--diff` and
    `--text`, use a fixed documented seed.
  - BM25 iterates query terms in **sorted** order, so float sums are the same in every process.
    Python's string hashing changes set order between runs.
  - The default fuses granite (shape A or B) with SP by RRF over fractional ranks, as
    `emb_score.py` does.
  - The CPU query encoder uses fp32 and states its dtype in the output.
  - For text input: P2 uses the words of the text in place of changed-path words; S1 uses the
    identifiers and literals extracted from the text; the embedding encodes the text, truncated
    as shape A. Shape B on text is the same as A, and the output says so.
- [ ] **AC7, research parity check.** The point is to catch refactoring mistakes, not to re-run
  the study.
  - **The oracle** is a separate script, `tests/parity_oracle.py`. It **may** import the
    unmodified research modules through the same `sys.argv` shim `replay.py` uses on itself
    (`sys.argv = ["histcheck", KEY, REPO, "/dev/null"]`, `sys.path.insert`, run with
    `python -I`). It reuses their `BM25`, `rrf`, `final_ranks`, `avg_ranks`, `tree_tests`,
    `changes` and `code_diff_lines`, plus a copy of the SP slice from `evaluate()`.
    `evaluate()` itself cannot be called: it needs co-change state.
    - Run it on the-one's replay clone, with `BM25` built over the parent tree's distinct
      contents.
    - In the oracle only, wrap the research BM25's term iteration in `sorted()`.
  - **The sketch** may not import research code. Oracle and sketch share no code, or the check
    is circular.
  - **Commits:** at least three the-one commits that meet the research qualification rule
    (non-empty `code`, and at least one modified expensive test).
  - **Pass:** the same integer ranks for the top 20 in the same order on every commit, with
    Spearman rank correlation over all N reported.
  - Save it as a sketch test that is skipped if the the-one clone is absent.
- [ ] **AC8, output.**
  - Human output lists rank, test, fused score and a one-line reason per test.
  - `--json` gives an object with the query (input kind, files, shape, mode), the results and
    the timings. Each result carries:
    - `path` (or a rust group);
    - `rank`;
    - per-ranker ranks (`P2`, `S1`, `emb`, `SP`) and the fused rank;
    - `path_words` matched, with weights;
    - the top BM25 terms, with contributions;
    - the best-matching passage (chunk index and up to about 300 characters).
  - `--explain` prints the RRF constant and tie rule.
  - A change with no code files (per `is_code`) gives a `no_query` result naming why (for
    example "test-only change" or "no code files") and exits 0.
  - No output ever includes CI failure data. The sketch never reads `eval/`.
- [ ] **AC9, timings.** Every query reports an inner breakdown in seconds:
  - since process start (read from `/proc/self/stat` starttime against `/proc/uptime`, so
    interpreter start-up is counted);
  - imports;
  - model load;
  - index load;
  - git and diff reading;
  - query encoding;
  - ranking;
  - total.

  Thread count, device, dtype and shape are included. The human output prints these on stderr
  and keeps stdout to results; JSON puts them in a field.
- [ ] **AC10, preflight.** `sketch.py preflight --repo <clone> --commit SHA [SHA...]` reports
  per commit, without fetching or writing, as a table and as JSON:
  - commit present and parent present;
  - in-scope tree blobs of the parent present (tier, for the given key), with the count
    missing;
  - changed blobs present, with the count missing;
  - model present.

  It runs correctly against a blobless clone, for example `workspaces/replay/nextjs` at a
  recent commit, reporting missing blobs without fetching any. The clone's
  `git count-objects -v` is unchanged.
  - Find missing objects as a set, never one `cat-file` per sha. Use `git rev-list --objects
    --missing=print` (missing objects print as `?sha`), or subtract the local set from the
    wanted set.
  - The preflight prints the git version and confirms `GIT_NO_LAZY_FETCH` is honoured.
- [ ] **AC11, the-one end to end.** On a recent the-one commit with code changes, in the tier
  scope:
  - `index` (CPU) succeeds;
  - `query --commit` works in both modes and both shapes;
  - `query --text` works;
  - `--json` parses;
  - one test-only or non-code commit gives `no_query`.

  The broad scope is also indexed and queried once. The clone's HEAD, refs and
  `git count-objects -v` are the same before and after. The commands, the top 5 of each query,
  and the inner timings are recorded in the flight log.
- [ ] **AC12, hygiene.**
  - Nothing under `src/`, `tests/` or the root `pyproject.toml` changes.
  - Root `uv run pytest`, `uv run ruff check .` and `uv run ruff format --check .` still pass.
  - The sketch's tests pass in its CPU environment.
  - No file from a clone is executed or imported. Clone content is only read as text through
    git.

## Verification Steps

- AC1:
  - `cd "docs/research_notes/Alignment sketch" && uv sync && uv run python -c "import torch,
    transformers; print(torch.__version__, torch.cuda.is_available(), transformers.__version__)"`
  - The same in `gpu-build/`, run against `../sketch.py`'s imports.
- AC2, AC4, AC6, AC10: `uv run pytest -q` in the sketch folder (CPU environment).
- AC7: the parity script's output, recorded in the flight log.
- AC3, AC5, AC8, AC9, AC11:
  - the commands recorded in the flight log;
  - `... --json | python -m json.tool`;
  - a second `index` run reports reuse;
  - before/after snapshots of `git -C workspaces/replay/the-one rev-parse HEAD`,
    `for-each-ref` and `count-objects -v`.
- AC10: preflight on `workspaces/replay/nextjs` (a recent commit), with `count-objects -v`
  before and after.
- AC12: `git status --porcelain` shows changes only under
  `docs/research_notes/Alignment sketch/` and the flight artifacts. Root `uv run pytest &&
  uv run ruff check . && uv run ruff format --check .` pass.

## Implementation Guidance

0. **Order of work.** This is a big leg, so work in two phases and write a progress note in the
   flight log after phase A:
   - **Phase A, offline core and keyword path** (the offline contract and the fidelity risk
     live here):
     - environments, guard and git helper, with their tests;
     - scopes;
     - keyword-only index and query (no torch import);
     - JSON, `--explain` and `no_query`;
     - preflight;
     - AC7 parity.
   - **Phase B, embeddings:**
     - vector store, chunking, shapes A and B and the CPU encoder;
     - default mode;
     - passage reasons;
     - timings;
     - the full the-one end-to-end run (AC11).

1. **Environments first.**
   - CPU: a `[[tool.uv.index]]` named `pytorch-cpu` at `https://download.pytorch.org/whl/cpu`
     (explicit), with `torch = { index = "pytorch-cpu" }`.
   - GPU: copy the research `Embedding rung/pyproject.toml` pattern (cu128).
   - Both use `package = false` and pin `transformers==5.27.0`. A torch 2.11.x is fine.
   - The GPU env runs the sketch as `uv run --project gpu-build python sketch.py ...` (or
     equivalent). Document it.
2. **Guard module.** Put the guard in its own small module, imported first by `sketch.py`.
   Lazy imports of torch and transformers happen after it. A tiny `git()` helper sets the
   environment and flags in one place, and maps "could not fetch" / "missing object" errors to
   a clear `NotAvailableOffline` exception naming the object and the cause.
3. **Refactor the research pieces into plain functions** with no import-time side effects, and
   pass the repo key explicitly. Keep the research constants identical. Mark the research origin
   of each function in a comment so differences are traceable.
4. **Storage.** Any simple layout works, under the DD9 keys. One SQLite file for the vector
   store (fp16 blobs per chunk, keyed by blob sha) and one per-revision index file (test list,
   chunk ownership, BM25 statistics) is a reasonable shape, and FTS5 is not required. Keeping
   the research BM25 class keeps parity simple. Write atomically (temp file and rename) so an
   interrupted build never leaves a file that loads.
5. **Index build.**
   - Embedding on CPU is slow, so print progress and passages per second.
   - The-one's tier (254 tests, 4.6 MB) is built on CPU here.
   - The-one's broad scope (about 790 files, about 13 MB, roughly 3 times the tier) may be
     built in the GPU environment. Record which device was used.
   - Do not build other repositories' vectors in this leg.
   - Record the-one's CPU passages per second and tokens per second in the flight log as an
     early data point.
6. **Query path.**
   - Load only what the chosen mode needs: `--keyword-only` must not import torch, so its
     timing shows the keyword-only cost.
   - Rank all tests, then cut to the budget.
   - Reasons come from the rankers' own intermediate values, not recomputed approximations.
7. **Parity check (AC7).** Pick commits from the-one's replay window. Recompute the research SP
   with the research functions (refactored copies are fine) on the same tree and change, and
   compare.
8. **Flight log.**
   - Add a `### build-sketch` entry under Leg Progress.
   - Add `### Flight Director Notes` entries only if the Flight Director asks. Otherwise write
     Session Notes.

## Edge Cases

- **Merge commits:** diff against the first parent. Say so in the output.
- **Renames:** use `--no-renames`, as `histcheck.changes` does. A rename is a deletion plus an
  addition.
- **Large files:** no size cap. The research had none, and a cap would break parity. The
  largest the-one tier blob is 142 KB. Report blob count and size in the index stats.
- **Root commit (no parent):** exit non-zero, naming the cause.
- **No extracted identifiers or literals, and no path words:** every ranker ties. Say in the
  output that the order is by tie key only.
- **`--diff -` with `--at` pointing at a tree whose blobs are missing:** `NotAvailableOffline`,
  naming the tree.
- **Text with no usable words:** treated like an empty query.
- **Rust key, path not in the rust test layout:** flag it in the output, not silently drop it.
- **Empty or whitespace-only text query:** exit non-zero with a usage message.
- **Budget larger than the suite:** return all tests and say so.
- **Unknown `--key` with `--scope tier`:** exit non-zero, listing the six keys. `broad` needs no
  key, but still accepts one for naming the data directory.
- **The model cache missing or at the wrong revision:** in default mode, a clear error that says
  `--keyword-only` still works. Never download.
- **Interrupted index build:** no partial file is ever loaded (atomic writes).
- **Diff hardening:** every `git diff` runs with `--no-ext-diff --no-textconv`. No filters or
  attributes drivers are ever invoked.

## Files Affected

- `docs/research_notes/Alignment sketch/` (new): `README.md`, `pyproject.toml`, `uv.lock`,
  `gpu-build/pyproject.toml`, `gpu-build/uv.lock`, `sketch.py` (plus any helper modules),
  `tests/`.
- `missions/01-test-search/flights/01-alignment/flight-log.md`: the leg entry.
- This leg file: status changes only.

## Citation Audit

Every symbol cited above was checked against the current files on 2026-12-13:
- `histcheck.py`: `is_expensive_base`, `rust_base`, `rust_bases`, `CODE_EXT`, `NONCODE_SEG`,
  `NONCODE_NAME`, `is_code`, `split_words`, `path_tokens`, `STOP_PATH`, `KEYWORDS`, `IDENT_RE`,
  `LIT_RE`, `extract_tokens`, `changes`, `tree_tests`, `Blobs`, `code_diff_lines`.
- `replay.py`: `RRF_K = 60`, `avg_ranks`, `rrf`, `final_ranks`, `subwords`, `doc_terms`, `BM25`,
  and `evaluate()` with the P2 block and `put("SP", ...)`.
- `common.py`: `MODELS["granite"]`, `DOC_WIN/DOC_STRIDE/DOC_MAXCH`, `Q_MAX_A`,
  `Q_PIECE/Q_MAXPIECES`, `query_text_A`, `query_pieces_B`, `chunk_doc`, `Encoder`,
  `test_scores`, and the `USE_HUB_KERNELS` / `HF_HUB_OFFLINE` lines.
- `emb_score.py`: `diff_files` and the `F_{TAG}_SP` line.

All are present. No line numbers are cited.
