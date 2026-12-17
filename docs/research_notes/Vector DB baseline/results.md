# Plain vector database baseline: what does "drop the tests into a vector DB and query with the diff" get you?

Date run: 2026-12-12. Anchors the question "why not just use a vector database?". The baseline, **VDB-default**, is Chroma with every default left alone, scored on the same two evaluations as the embedding rung and the real-failure study, reusing their data, cases, budgets and scorers. Their scripts were copied, not modified (`aggregate_rf.py` here is a byte copy of the real-failure study's `aggregate.py`). Read-only on git; nothing from any clone was run, installed, built or imported; no test was run; the only downloads were the `chromadb` wheels and Chroma's default model archive.

Scripts next to this file: `vdb_common.py` (Chroma setup, query pieces, fresh-index build, scoring of a full ranking), `vdb_replay.py` (replay set), `vdb_real.py` (real failures), `bench.py` (idle-machine timing), `agg_replay.py`, `agg_real.py`, `aggregate_rf.py`, `run_all.sh`, `pyproject.toml` (uv environment). Paths in `run_all.sh` point to the scratch directory used for the run. Inputs: the rung's `s1_<repo>.pkl` and E0 score pickles (unchanged), and the real-failure study's `scored_emb/*.scored.json` with their `.full.pkl`.

## Answers, as measured

1. **A default vector database is clearly worse than word matching, and far below the better embedding setups.** Pooled over the 215 real-failure cases (filtered set, 498 failing tests), change-level recall of VDB-default (naive raw-diff query) is 14.0% at 1%, 27.9% at 5%, 40.9% at 10% and 54.9% at 25% of the suite, and 30.7% at 25 tests and 55.3% at 100 tests. SP (path + BM25, no model) gets 32.6, 44.7, 59.1 and 70.7%, 48.8% and 70.7%. VDB-default minus SP is -16.7 points at 5% (95% case-bootstrap interval [-23.3, -10.7]) and -18.1 at 10% [-24.7, -11.6]; all six budgets have intervals below zero. It is above RANDOM (10.0% at 5%, 18.1% at 10%) by +17.9 [+12.2, +23.7] and +22.8 [+16.3, +29.0], so it carries a real signal, a weak one. Against granite (47M, same sort of small model, per-file pieces, chunked documents) the difference is -22.3 [-28.8, -15.8] at 5%.
2. **Same on the co-change replay set.** Mean over six repos, pair recall at 5% of suite: VDB-default 20.4%, SP 42.5%, E0 Qwen 45.1%, E0 granite 42.3%, RANDOM 5.2%. VDB-default is below SP in all six repos, every interval below zero (-14.8 to -29.5 points).
3. **Part of the gap is the query, part is the model and document handling.** With the rung's variant-B query (per-file pieces, each cut to the model's 256-token window, best over pieces) the same database and model get 25.6% (replay mean, 5%) and 31.2% (real failures, 5%). VDB-B minus VDB-default is +0.6 to +9.9 points on the replay set (interval above zero in five of six repos) and +3.3 [-2.8, +8.8] at 5% on real failures, +9.8 [+4.7, +14.9] at 25%. VDB-B is still -13.5 [-19.5, -7.4] under SP at 5% on real failures, so a better query alone does not close it. This does not isolate the model from the document side: the rung's models see each test cut into 480-token chunks and score the best chunk, Chroma sees one document cut to its first 256 tokens (see "What the 256-token cut does").
4. **Fusion does not rescue it.** RRF(VDB-default, SP) is below SP on the replay set in all six repos at 5% (mean 37.3% vs 42.5%; intervals below zero in five of six, grafana [-10.6, +3.1]) and on real failures -1.4 [-6.5, +3.3] at 5%, -8.4 [-12.6, -4.2] at 10%. RRF(VDB-B, SP) is level with SP in discourse, next.js and grafana on the replay and at 5% on real failures (+1.9 [-2.3, +6.0]), below it in the-one (borderline), cal.com and rust. RRF(Qwen, SP) is above SP in all six replay repos (the rung): a weak ranker fused with a good one dilutes it.
5. **Cost** (CPU only, 20 logical cores, onnxruntime, nothing else running): about 28 to 38 documents per second to build the index, so 77 tests take 2.3 s, 563 tests 15.6 s, 1,841 tests 50 s and 20,556 tests (rust) 564 s. A query for all results takes a median of 136 to 154 ms (naive query, 236 ms at 20k tests) and 250 to 500 ms for the 8 to 15 piece variant (1.45 s on rust). Table below.

N: real failures next.js 35 cases, grafana 98, discourse 82, cal.com none (215 pooled); next.js is small. Replay commits / pairs: the-one 99 / 700, cal.com 109 / 248, grafana 130 / 325, discourse 400 / 1,050, next.js 307 / 777, rust 100 / 1,695; the-one, cal.com, grafana and rust are small by commit count. No choice here was tuned on the evaluation sets; VDB-default and VDB-B were each run once, as specified.

## Setup

- **Library**: chromadb 1.5.9 (Python client, in-memory `EphemeralClient`), onnxruntime 1.32.0 (CPU), tokenizers 0.23.3, numpy 2.4.6, Python 3.11 (uv environment, `pyproject.toml`).
- **Default embedding function**: Chroma's `DefaultEmbeddingFunction` = all-MiniLM-L6-v2 exported to ONNX, downloaded by Chroma from its own storage as `onnx.tar.gz` (sha256 `913d7300ceae3b2dbc2c50d1de4baacab4be7b9380491c27fab7418616a16ec3`, verified by Chroma; `model.onnx` sha256 begins `4f148ba8ae9c2c7f`). Chroma pins that archive, not a Hugging Face revision, so there is no HF revision to record. 384 dimensions, mean pooling, L2-normalised. **Every document and every query is silently truncated to its first 256 word-pieces** (the tokenizer is set to `enable_truncation(max_length=256)`; no warning, no chunking). That is kept as the out-of-the-box behaviour.
- **Collection**: `create_collection(name)` with no configuration. Reported defaults: space `l2` (on normalised vectors this ranks like cosine), HNSW `ef_construction` 100, `ef_search` 100, `max_neighbors` 16, `sync_threshold` 1000. Ids = test paths; documents = the test file text exactly as the rung read it (rust: the `.rs` plus its `.stderr`/`.stdout` siblings joined by newlines); no path prefix, no metadata.
- **Fresh index per evaluation point.** For each evaluation commit (replay) or case (real) a new collection holds exactly the tests at the parent / merge base. Document vectors come from Chroma's default embedding function (cached per content, so unchanged tests are not re-embedded) and are given to `add()`; the query text is embedded by the collection's own function. Incremental maintenance (upsert changed tests, delete removed ones) was run first: it left a few documents per query unreachable by an all-results query, and the scores were the same to within 0.1 point at 5% (replay mean 20.3% vs 20.4%; real pooled 27.9% in both), so the fresh builds are the reported ones.
- **Query A, VDB-default**: the raw unified diff of the commit's (replay) or PR's (real) code files, `git diff --no-color --no-renames --no-ext-diff <parent> <commit> -- <code files>` (git default 3 lines of context, with `diff --git`, `index`, `---`, `+++` and `@@` lines), pasted as one query. The only cut made by the script is 200,000 characters, to bound tokenizer work; the model reads 256 tokens either way. `n_results` = number of tests in the collection; rank = position in the returned order (distance ascending). A case with no code file gets the stand-in query "changed files:" with no paths, so it is effectively random, as for the other rankers.
- **Query B, VDB-B** (same database, same model): the rung's variant-B construction (`file: <path>` plus the `-U0` added/removed lines, each line cut at 300 characters, per-file pieces, at most 16 pieces) with the piece size set to the model's window (254 tokens of its own tokenizer, instead of 480, which Chroma would cut anyway). One Chroma call with all pieces as `query_texts`, all results each; a test's score is its best (smallest) distance over pieces.
- **Tests Chroma did not return.** With `n_results` = N and default `ef_search` = 100, collections above 1,000 documents use approximate HNSW search and sometimes return fewer than N results. Those tests are ranked last (tied, ordered by the case's random key). Counts are in the cost table (none in the-one, cal.com, grafana; 2 over 400 discourse queries; 69 over 307 next.js queries, about 0.2 per query; 162 over 100 rust queries, 1.6 per query of about 21k tests); in the real-failure cases at most 1 per query. This is the library's out-of-the-box behaviour.
- **Reused**: replay inputs from the rung's stage 1 (commits, universes, content keys, SP ranks, tie keys, link pairs, RANDOM draws) and its E0 Qwen3-Embedding-0.6B and granite-small-r2 variant-B scores; real-failure cases, SP, Qwen (`EMB`) and granite (`EMBg`) ranks from the study's scored files. Budgets, recall, tie-breaking (per-case seeded key), RRF (k=60, tied scores share their mean rank), RANDOM (20 draws) and the case-bootstrap (2,000 resamples, seed 7) are the originals; the replay interval is the rung's commit-level bootstrap of pooled pair recall. The reference columns reproduce the earlier tables (real-failure pooled at 5%: SP 44.7%, Qwen 51.2%, granite 50.2%, RANDOM 10.0%).

## Results: real failures

#### Pooled, filtered set, N = 215 cases, 498 failing tests

#### Pooled change-level recall

| budget | SP | Qwen | granite | VDB-default | VDB-B | RRF(VDB-default,SP) | RRF(VDB-B,SP) | RRF(Qwen,SP) | RRF(granite,SP) | RANDOM |
|---|---|---|---|---|---|---|---|---|---|---|
| 1% | 32.6% | 39.5% | 34.4% | 14.0% | 19.1% | 25.1% | 28.4% | 36.3% | 34.4% | 2.7% |
| 5% | 44.7% | 51.2% | 50.2% | 27.9% | 31.2% | 43.3% | 46.5% | 51.6% | 53.5% | 10.0% |
| 10% | 59.1% | 59.5% | 55.3% | 40.9% | 47.0% | 50.7% | 55.3% | 60.9% | 60.5% | 18.1% |
| 25% | 70.7% | 72.6% | 66.0% | 54.9% | 64.7% | 69.3% | 73.0% | 75.8% | 72.1% | 36.9% |
| @25 | 48.8% | 51.2% | 48.8% | 30.7% | 33.5% | 43.3% | 44.7% | 54.4% | 54.0% | 12.1% |
| @100 | 70.7% | 69.8% | 68.4% | 55.3% | 59.5% | 67.9% | 68.4% | 72.6% | 73.0% | 36.5% |

#### Pooled test-level recall

| budget | SP | Qwen | granite | VDB-default | VDB-B | RRF(VDB-default,SP) | RRF(VDB-B,SP) | RRF(Qwen,SP) | RRF(granite,SP) | RANDOM |
|---|---|---|---|---|---|---|---|---|---|---|
| 1% | 16.3% | 19.1% | 17.1% | 7.4% | 9.8% | 13.1% | 14.9% | 17.9% | 16.9% | 1.2% |
| 5% | 26.9% | 30.9% | 30.3% | 18.1% | 20.1% | 27.7% | 29.1% | 31.9% | 32.3% | 5.1% |
| 10% | 39.2% | 40.2% | 36.9% | 27.3% | 33.1% | 34.7% | 38.4% | 42.8% | 42.6% | 10.3% |
| 25% | 52.6% | 55.2% | 50.6% | 44.4% | 52.0% | 54.4% | 57.4% | 57.4% | 55.8% | 24.7% |
| @25 | 29.7% | 33.3% | 32.1% | 21.7% | 25.3% | 28.9% | 30.7% | 35.1% | 35.3% | 7.4% |
| @100 | 57.2% | 58.6% | 57.8% | 49.6% | 54.0% | 57.8% | 59.2% | 59.2% | 58.4% | 29.3% |

#### Paired differences in change-level recall, percentage points, 95% case-bootstrap interval

| A - B | 1% | 5% | 10% | 25% | @25 | @100 |
|---|---|---|---|---|---|---|
| VDB-default - SP | -18.6 [-24.7, -12.6] | -16.7 [-23.3, -10.7] | -18.1 [-24.7, -11.6] | -15.8 [-21.9, -9.3] | -18.1 [-24.2, -12.1] | -15.3 [-21.9, -8.8] |
| VDB-default - granite | -20.5 [-26.5, -14.9] | -22.3 [-28.8, -15.8] | -14.4 [-20.5, -8.4] | -11.2 [-17.2, -5.1] | -18.1 [-24.7, -11.6] | -13.0 [-19.1, -7.0] |
| VDB-default - Qwen | -25.6 [-32.1, -19.5] | -23.3 [-29.8, -16.7] | -18.6 [-25.6, -12.1] | -17.7 [-24.2, -11.2] | -20.5 [-27.4, -14.0] | -14.4 [-20.5, -7.9] |
| VDB-B - SP | -13.5 [-19.5, -7.4] | -13.5 [-19.5, -7.4] | -12.1 [-19.1, -5.1] | -6.0 [-12.1, +0.5] | -15.3 [-21.9, -8.8] | -11.2 [-17.2, -5.1] |
| VDB-B - VDB-default | +5.1 [+0.0, +10.7] | +3.3 [-2.8, +8.8] | +6.0 [-0.5, +12.6] | +9.8 [+4.7, +14.9] | +2.8 [-3.3, +8.4] | +4.2 [-1.4, +9.8] |
| RRF(VDB-default,SP) - SP | -7.4 [-12.6, -3.3] | -1.4 [-6.5, +3.3] | -8.4 [-12.6, -4.2] | -1.4 [-5.6, +2.8] | -5.6 [-9.8, -0.9] | -2.8 [-7.0, +1.4] |
| RRF(VDB-B,SP) - SP | -4.2 [-8.4, +0.5] | +1.9 [-2.3, +6.0] | -3.7 [-8.8, +1.4] | +2.3 [-2.3, +7.4] | -4.2 [-8.8, +0.5] | -2.3 [-6.5, +1.9] |
| VDB-default - RANDOM | +11.3 [+6.9, +16.0] | +17.9 [+12.2, +23.7] | +22.8 [+16.3, +29.0] | +18.0 [+11.7, +24.4] | +18.6 [+13.0, +24.4] | +18.8 [+12.8, +24.8] |



### Per repo, change-level recall (filtered set)

### next.js, filtered set, N = 35 cases: change-level recall

| budget | SP | Qwen | granite | VDB-default | VDB-B | RRF(VDB-default,SP) | RRF(VDB-B,SP) | RRF(Qwen,SP) | RRF(granite,SP) | RANDOM |
|---|---|---|---|---|---|---|---|---|---|---|
| 1% | 28.6% | 22.9% | 20.0% | 8.6% | 20.0% | 17.1% | 25.7% | 28.6% | 22.9% | 1.6% |
| 5% | 37.1% | 40.0% | 40.0% | 17.1% | 22.9% | 37.1% | 37.1% | 42.9% | 48.6% | 6.4% |
| 10% | 48.6% | 57.1% | 48.6% | 28.6% | 34.3% | 37.1% | 45.7% | 57.1% | 54.3% | 13.0% |
| 25% | 74.3% | 74.3% | 60.0% | 42.9% | 60.0% | 62.9% | 71.4% | 80.0% | 74.3% | 34.3% |
| @25 | 28.6% | 22.9% | 20.0% | 8.6% | 20.0% | 17.1% | 25.7% | 28.6% | 25.7% | 2.0% |
| @100 | 37.1% | 40.0% | 40.0% | 14.3% | 20.0% | 37.1% | 37.1% | 42.9% | 45.7% | 6.1% |

### grafana, filtered set, N = 98 cases: change-level recall

| budget | SP | Qwen | granite | VDB-default | VDB-B | RRF(VDB-default,SP) | RRF(VDB-B,SP) | RRF(Qwen,SP) | RRF(granite,SP) | RANDOM |
|---|---|---|---|---|---|---|---|---|---|---|
| 1% | 31.6% | 36.7% | 31.6% | 12.2% | 17.3% | 23.5% | 28.6% | 32.7% | 31.6% | 3.4% |
| 5% | 41.8% | 44.9% | 41.8% | 26.5% | 30.6% | 39.8% | 44.9% | 44.9% | 44.9% | 10.9% |
| 10% | 56.1% | 52.0% | 45.9% | 37.8% | 41.8% | 48.0% | 49.0% | 53.1% | 53.1% | 18.6% |
| 25% | 67.3% | 66.3% | 58.2% | 51.0% | 54.1% | 62.2% | 67.3% | 74.5% | 67.3% | 35.6% |
| @25 | 56.1% | 53.1% | 46.9% | 39.8% | 42.9% | 49.0% | 49.0% | 58.2% | 56.1% | 19.0% |
| @100 | 82.7% | 76.5% | 74.5% | 67.3% | 63.3% | 77.6% | 73.5% | 81.6% | 81.6% | 55.7% |

### discourse, filtered set, N = 82 cases: change-level recall

| budget | SP | Qwen | granite | VDB-default | VDB-B | RRF(VDB-default,SP) | RRF(VDB-B,SP) | RRF(Qwen,SP) | RRF(granite,SP) | RANDOM |
|---|---|---|---|---|---|---|---|---|---|---|
| 1% | 35.4% | 50.0% | 43.9% | 18.3% | 20.7% | 30.5% | 29.3% | 43.9% | 42.7% | 2.3% |
| 5% | 51.2% | 63.4% | 64.6% | 34.1% | 35.4% | 50.0% | 52.4% | 63.4% | 65.9% | 10.6% |
| 10% | 67.1% | 69.5% | 69.5% | 50.0% | 58.5% | 59.8% | 67.1% | 72.0% | 72.0% | 19.7% |
| 25% | 73.2% | 79.3% | 78.0% | 64.6% | 79.3% | 80.5% | 80.5% | 75.6% | 76.8% | 39.5% |
| @25 | 48.8% | 61.0% | 63.4% | 29.3% | 28.0% | 47.6% | 47.6% | 61.0% | 63.4% | 8.2% |
| @100 | 70.7% | 74.4% | 73.2% | 58.5% | 72.0% | 69.5% | 75.6% | 74.4% | 74.4% | 26.5% |



### Confirmed subset, pooled

### Pooled change-level recall

| budget | SP | Qwen | granite | VDB-default | VDB-B | RRF(VDB-default,SP) | RRF(VDB-B,SP) | RRF(Qwen,SP) | RRF(granite,SP) | RANDOM |
|---|---|---|---|---|---|---|---|---|---|---|
| 1% | 33.1% | 42.8% | 36.7% | 15.1% | 19.9% | 25.9% | 28.3% | 39.2% | 36.1% | 2.7% |
| 5% | 47.6% | 55.4% | 54.2% | 28.3% | 31.9% | 45.2% | 47.6% | 54.8% | 57.2% | 10.0% |
| 10% | 60.8% | 63.3% | 58.4% | 41.0% | 47.6% | 51.8% | 56.6% | 62.7% | 62.7% | 17.8% |
| 25% | 72.3% | 76.5% | 69.3% | 57.2% | 68.1% | 73.5% | 76.5% | 78.3% | 75.3% | 36.2% |
| @25 | 50.0% | 55.4% | 51.8% | 30.1% | 33.1% | 44.6% | 44.6% | 57.2% | 57.2% | 12.3% |
| @100 | 70.5% | 72.9% | 72.3% | 56.6% | 61.4% | 69.3% | 70.5% | 75.3% | 74.7% | 35.4% |

### Pooled test-level recall

| budget | SP | Qwen | granite | VDB-default | VDB-B | RRF(VDB-default,SP) | RRF(VDB-B,SP) | RRF(Qwen,SP) | RRF(granite,SP) | RANDOM |
|---|---|---|---|---|---|---|---|---|---|---|
| 1% | 16.7% | 20.5% | 18.2% | 8.2% | 10.3% | 13.3% | 14.9% | 19.2% | 17.7% | 1.2% |
| 5% | 29.5% | 34.6% | 33.6% | 19.2% | 21.5% | 30.3% | 31.3% | 35.4% | 35.6% | 5.2% |
| 10% | 41.8% | 44.1% | 40.0% | 28.2% | 35.1% | 36.9% | 41.0% | 46.2% | 46.2% | 10.3% |
| 25% | 56.4% | 60.3% | 55.1% | 47.9% | 56.9% | 59.7% | 62.8% | 62.1% | 60.8% | 24.8% |
| @25 | 31.5% | 37.2% | 35.4% | 22.8% | 27.2% | 31.3% | 32.6% | 38.5% | 39.0% | 7.7% |
| @100 | 61.0% | 64.4% | 63.6% | 53.8% | 59.0% | 62.6% | 64.6% | 64.6% | 62.8% | 30.0% |

### Paired differences in change-level recall, percentage points, 95% case-bootstrap interval

| A - B | 1% | 5% | 10% | 25% | @25 | @100 |
|---|---|---|---|---|---|---|
| VDB-default - SP | -18.1 [-25.3, -10.8] | -19.3 [-27.1, -11.4] | -19.9 [-27.7, -12.0] | -15.1 [-23.5, -7.2] | -19.9 [-27.7, -12.7] | -13.9 [-21.7, -6.0] |
| VDB-default - granite | -21.7 [-28.9, -15.1] | -25.9 [-33.7, -18.1] | -17.5 [-24.7, -10.8] | -12.0 [-19.3, -4.8] | -21.7 [-30.1, -13.9] | -15.7 [-23.5, -8.4] |
| VDB-default - Qwen | -27.7 [-34.9, -21.1] | -27.1 [-34.9, -19.3] | -22.3 [-30.1, -14.5] | -19.3 [-27.1, -11.4] | -25.3 [-33.7, -17.5] | -16.3 [-24.7, -8.4] |
| VDB-B - SP | -13.3 [-20.5, -6.0] | -15.7 [-22.9, -8.4] | -13.3 [-21.7, -4.8] | -4.2 [-11.4, +3.6] | -16.9 [-24.7, -9.0] | -9.0 [-16.3, -1.8] |
| VDB-B - VDB-default | +4.8 [-1.2, +11.4] | +3.6 [-3.0, +10.2] | +6.6 [-1.2, +14.5] | +10.8 [+4.8, +16.9] | +3.0 [-4.2, +10.2] | +4.8 [-1.8, +11.4] |
| RRF(VDB-default,SP) - SP | -7.2 [-12.7, -1.8] | -2.4 [-8.4, +3.0] | -9.0 [-14.5, -4.2] | +1.2 [-3.6, +6.0] | -5.4 [-10.8, +0.0] | -1.2 [-6.6, +3.6] |
| RRF(VDB-B,SP) - SP | -4.8 [-9.6, +0.0] | +0.0 [-4.8, +4.8] | -4.2 [-10.8, +1.8] | +4.2 [-1.2, +10.2] | -5.4 [-11.4, +0.0] | +0.0 [-4.8, +4.8] |
| VDB-default - RANDOM | +12.3 [+7.3, +17.8] | +18.3 [+11.8, +25.5] | +23.2 [+16.5, +30.8] | +21.0 [+13.8, +28.1] | +17.8 [+11.2, +24.5] | +21.3 [+14.3, +28.1] |


## Results: replay set (co-change proxy)

Pair recall (a test the commit edited together with code), per repo and as an unweighted mean over the six repos. SP, E0 Qwen (Qwen3-Embedding-0.6B, variant B), E0 granite (variant B), RRF(.,SP) and RANDOM are the rung's numbers recomputed from its stored scores.


### Recall of link pairs at 5% of the suite

| repo | commits | pairs | SP | E0 Qwen | E0 granite | VDB-default | VDB-B | RRF(VDB-default,SP) | RRF(VDB-B,SP) | RRF(Qwen,SP) | RRF(granite,SP) | RANDOM |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| the-one | 99 | 700 | 26.0% | 25.1% | 22.6% | 8.7% | 13.9% | 18.7% | 23.4% | 28.9% | 26.3% | 5.6% |
| cal.com | 109 | 248 | 41.1% | 44.4% | 44.4% | 15.7% | 21.0% | 33.9% | 33.1% | 47.2% | 46.4% | 5.3% |
| grafana | 130 | 325 | 42.2% | 44.9% | 42.8% | 27.4% | 28.0% | 38.8% | 40.9% | 45.8% | 47.1% | 5.2% |
| discourse | 400 | 1050 | 58.4% | 60.6% | 59.0% | 37.0% | 44.6% | 54.7% | 58.2% | 62.2% | 61.3% | 5.2% |
| next.js | 307 | 777 | 54.8% | 60.2% | 57.0% | 25.4% | 35.3% | 51.4% | 54.1% | 61.6% | 60.0% | 4.9% |
| rust | 100 | 1695 | 32.2% | 35.3% | 28.3% | 8.1% | 10.7% | 26.4% | 27.4% | 40.0% | 35.2% | 5.1% |
| **mean of 6 repos** | | | 42.5% | 45.1% | 42.3% | 20.4% | 25.6% | 37.3% | 39.5% | 47.6% | 46.0% | 5.2% |

### Recall of link pairs at 10% of the suite

| repo | commits | pairs | SP | E0 Qwen | E0 granite | VDB-default | VDB-B | RRF(VDB-default,SP) | RRF(VDB-B,SP) | RRF(Qwen,SP) | RRF(granite,SP) | RANDOM |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| the-one | 99 | 700 | 37.3% | 36.6% | 32.3% | 15.7% | 22.1% | 30.3% | 33.9% | 39.9% | 38.7% | 10.6% |
| cal.com | 109 | 248 | 50.4% | 56.0% | 54.8% | 26.2% | 29.8% | 46.8% | 48.0% | 56.0% | 58.1% | 10.8% |
| grafana | 130 | 325 | 52.6% | 52.9% | 52.9% | 34.8% | 39.1% | 49.5% | 51.1% | 58.2% | 55.7% | 10.3% |
| discourse | 400 | 1050 | 65.0% | 68.7% | 67.2% | 46.5% | 53.9% | 64.3% | 64.8% | 68.7% | 68.4% | 10.3% |
| next.js | 307 | 777 | 63.7% | 69.4% | 63.8% | 36.9% | 46.1% | 60.6% | 62.8% | 70.8% | 68.3% | 10.0% |
| rust | 100 | 1695 | 44.4% | 46.1% | 36.7% | 13.0% | 17.9% | 36.9% | 38.3% | 51.2% | 46.3% | 9.8% |
| **mean of 6 repos** | | | 52.2% | 54.9% | 51.3% | 28.8% | 34.8% | 48.1% | 49.8% | 57.5% | 55.9% | 10.3% |

### Recall of link pairs at @25 tests

| repo | commits | pairs | SP | E0 Qwen | E0 granite | VDB-default | VDB-B | RRF(VDB-default,SP) | RRF(VDB-B,SP) | RRF(Qwen,SP) | RRF(granite,SP) | RANDOM |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| the-one | 99 | 700 | 59.4% | 57.9% | 53.1% | 34.0% | 40.7% | 52.7% | 55.1% | 61.3% | 60.0% | 29.1% |
| cal.com | 109 | 248 | 73.0% | 70.6% | 75.0% | 48.4% | 52.0% | 68.1% | 67.3% | 71.0% | 75.0% | 27.9% |
| grafana | 130 | 325 | 53.8% | 54.2% | 53.8% | 36.0% | 40.3% | 51.7% | 52.6% | 58.5% | 57.2% | 11.2% |
| discourse | 400 | 1050 | 55.1% | 57.7% | 56.5% | 34.2% | 41.2% | 51.1% | 55.0% | 59.3% | 58.2% | 4.0% |
| next.js | 307 | 777 | 41.6% | 45.8% | 42.7% | 14.3% | 19.3% | 36.3% | 38.4% | 49.2% | 47.6% | 1.2% |
| rust | 100 | 1695 | 5.4% | 9.4% | 5.3% | 0.8% | 1.6% | 4.4% | 4.7% | 10.9% | 7.8% | 0.1% |
| **mean of 6 repos** | | | 48.1% | 49.2% | 47.8% | 27.9% | 32.5% | 44.1% | 45.5% | 51.7% | 51.0% | 12.3% |

### Recall of link pairs at @100 tests

| repo | commits | pairs | SP | E0 Qwen | E0 granite | VDB-default | VDB-B | RRF(VDB-default,SP) | RRF(VDB-B,SP) | RRF(Qwen,SP) | RRF(granite,SP) | RANDOM |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| the-one | 99 | 700 | 94.6% | 93.3% | 93.6% | 83.3% | 85.6% | 93.7% | 94.1% | 96.7% | 96.0% | 76.3% |
| cal.com | 109 | 248 | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| grafana | 130 | 325 | 82.5% | 79.1% | 79.7% | 72.6% | 75.4% | 82.2% | 83.4% | 81.2% | 83.1% | 44.5% |
| discourse | 400 | 1050 | 69.2% | 73.0% | 72.1% | 51.7% | 59.9% | 69.0% | 69.5% | 73.9% | 73.5% | 16.0% |
| next.js | 307 | 777 | 54.7% | 59.7% | 57.1% | 25.4% | 34.7% | 51.0% | 53.7% | 61.4% | 59.6% | 4.8% |
| rust | 100 | 1695 | 11.2% | 16.1% | 9.0% | 1.8% | 2.5% | 8.1% | 9.1% | 17.3% | 12.9% | 0.5% |
| **mean of 6 repos** | | | 68.7% | 70.2% | 68.6% | 55.8% | 59.7% | 67.3% | 68.3% | 71.8% | 70.9% | 40.3% |

### Paired differences in pair recall at 5% of suite, percentage points, 95% commit-level bootstrap interval

| A - B | the-one | cal.com | grafana | discourse | next.js | rust |
|---|---|---|---|---|---|---|
| VDB-default - SP | -17.3 [-23.1, -12.7] | -25.4 [-34.5, -17.5] | -14.8 [-26.7, -5.9] | -21.4 [-29.0, -16.7] | -29.5 [-45.4, -19.5] | -24.1 [-29.9, -19.6] |
| VDB-default - E0 granite | -13.9 [-18.9, -9.9] | -28.6 [-38.0, -21.1] | -15.4 [-25.9, -7.5] | -22.0 [-29.9, -17.2] | -31.7 [-45.6, -19.4] | -20.2 [-27.2, -14.5] |
| VDB-B - VDB-default | +5.1 [+2.6, +8.4] | +5.2 [+0.5, +9.5] | +0.6 [-3.9, +5.5] | +7.6 [+4.3, +12.6] | +9.9 [+5.9, +16.5] | +2.6 [+0.4, +4.9] |
| RRF(VDB-default,SP) - SP | -7.3 [-11.7, -3.9] | -7.3 [-13.4, -1.4] | -3.4 [-10.6, +3.1] | -3.7 [-5.7, -2.0] | -3.5 [-5.6, -1.5] | -5.8 [-8.0, -3.5] |
| RRF(VDB-B,SP) - SP | -2.6 [-5.6, +0.0] | -8.1 [-15.0, -2.1] | -1.2 [-8.6, +5.1] | -0.2 [-1.9, +2.0] | -0.8 [-2.5, +1.0] | -4.8 [-6.7, -2.7] |
| RRF(Qwen,SP) - SP | +2.9 [+1.0, +4.9] | +6.0 [+2.5, +10.4] | +3.7 [-0.4, +8.4] | +3.8 [+2.1, +6.1] | +6.8 [+4.0, +10.3] | +7.8 [+3.4, +12.8] |

### Index build and query time (CPU, Chroma default model, onnxruntime)

| repo | tests (first commit) | corpus build | incremental sync per commit (mean, docs) | query A (median, mean) | query B (median, mean; pieces) | tests not returned by Chroma (A / B, all queries) |
|---|---|---|---|---|---|---|
| the-one | 22 | 0.8 s (22 docs) | 1.01 s (11.8) | 193 ms, 193 ms | 474 ms, 428 ms (13.5) | 0 / 0 |
| cal.com | 77 | 2.3 s (77 docs) | 0.36 s (3.1) | 154 ms, 167 ms | 396 ms, 333 ms (9.7) | 0 / 0 |
| grafana | 200 | 6.1 s (200 docs) | 0.55 s (5.2) | 159 ms, 169 ms | 295 ms, 326 ms (9.2) | 0 / 0 |
| discourse | 563 | 14.1 s (536 docs) | 0.94 s (3.4) | 139 ms, 148 ms | 365 ms, 332 ms (10.0) | 2 / 2 |
| next.js | 1841 | 47.1 s (1815 docs) | 2.79 s (8.0) | 130 ms, 134 ms | 262 ms, 305 ms (8.2) | 69 / 68 |
| rust | 20556 | 509.7 s (20537 docs) | 18.13 s (19.9) | 247 ms, 253 ms | 1267 ms, 1235 ms (15.3) | 162 / 162 |


## Cost

Replay "corpus build" above is the first evaluation commit's universe, measured during the full sequential run; "incremental" is a full fresh collection per commit with cached vectors (embedding only the new tests, rebuilding the index). Idle-machine figures from `bench.py` (the first evaluation commit's universe; 30 queries per repo from replay commits 2 to 31, diff text rebuilt from the stored +/- lines since only its length matters for the time):

| repo | tests | embedding | index build | docs/s | naive query, median (max) | piece query, median (max) |
|---|---|---|---|---|---|---|
| the-one | 22 | 0.8 s | 0.03 s | 28 | 154 ms (696) | 503 ms (532) |
| cal.com | 77 | 2.3 s | 0.09 s | 33 | 136 ms (219) | 465 ms (571) |
| grafana | 200 | 5.1 s | 0.16 s | 38 | 144 ms (331) | 383 ms (521) |
| discourse | 563 | 15.0 s | 0.57 s | 34 | 145 ms (220) | 396 ms (536) |
| next.js | 1841 | 48.7 s | 1.58 s | 36 | 145 ms (205) | 254 ms (618) |
| rust | 20556 | 548.4 s | 15.28 s | 36 | 236 ms (423) | 1449 ms (1576) |

Everything ran on CPU through onnxruntime (no GPU), 20 logical cores, fp32. A query is one embedding per piece plus an all-results search; the naive query is one 256-token embedding. For the real-failure cases the median naive query was 139 to 165 ms and the median piece query 478 to 488 ms.

## What the 256-token cut does

Share of an expensive test's text that Chroma's default model actually reads (tokens of its own tokenizer, tests at the last replay commit, a sample of up to about 400 tests per repo): the-one median test 4,819 tokens, 99% of tests longer than 254 tokens, the model sees about 5% of the median test; cal.com 1,419 tokens, 89% longer, 18% seen; grafana 1,184, 91%, 21%; discourse 807, 89%, 31%; next.js 498, 70%, 51%; rust 283, 56%, 90%. The query side is cut the same way: the first 256 tokens of a raw `git diff` are the headers (`diff --git`, `index`, `---`, `+++`, `@@`) and the first lines of the first file only. The order of the VDB-default results by repo follows how much of the tests it reads: weakest in the-one (8.7% at 5%) and rust (8.1%), best in grafana and discourse. I did not test this explanation by varying the cut.

## Interpretation

A default vector database is a real but weak selector for this task: roughly half of SP's recall at small budgets and about 17 to 20 points below it at 5% to 25% on real failures, with intervals that exclude zero. A better-built query (per-file pieces) recovers 3 to 10 points, but the default model plus a first-256-tokens view of each test still leaves it clearly under word matching, and fusing it with SP does not help. The gain that embeddings gave in the rung and the real-failure study came with a larger or code-aware model, chunked documents, per-file query pieces and fusion with SP; a dropped-in default does not have those. So "why not just a vector database?" has a measured answer: with defaults it loses to a path-token plus BM25 ranking that needs no model, and it should not be used on its own or fused in place of a stronger embedder.

## Limits

- The baseline is one default setup (Chroma 1.5.9, all-MiniLM-L6-v2). Other databases with the same default model should behave the same; databases or settings with larger models, longer windows or document chunking are a different baseline (the rung's E0 numbers are that case).
- VDB-B changes only the query, as specified; it still reads each document's first 256 tokens only, so it is not a "tuned vector database". How much of the VDB-default to SP gap would close with chunked documents and the same model was not measured.
- Model and document handling are confounded in the comparison with granite and Qwen (different model, chunking, path prefix on chunks, pooling). The query-only effect (VDB-B vs VDB-default) is the one clean contrast.
- The replay label (co-change) and the real-failure label differ; real failures are 215 cases from three repos with a small next.js set. Per-repo real-failure tables are descriptive only.
- The paired real-failure intervals treat cases as independent; several cases come from the same repo and period.
- Raw-diff query: the `git diff` default context (3 lines) was used; no attempt was made to strip headers, since the point is the naive paste. The 200,000-character cut has no effect on a 256-token reader.
- Approximate search returned fewer than N results on larger collections (counts above); their ranks are the tie-broken tail. The effect on the pooled numbers is negligible for the real-failure cases (at most one test per query) and small for the replay, but it is part of "default".
- Timing is one laptop CPU, one process, fp32 onnxruntime with its default threading; the replay-run timings and the idle `bench.py` timings were taken in separate sequential runs and agree within ordinary variation.
