# Embedding rung: does meaning-based search find the expensive tests that word matching misses?

Date run: 2026-12-11. Extends the time-split replay (`../Time split co-change/`): same six repos, same evaluation commits and link pairs, same budgets, and the replay's SP (path + BM25 fusion), C2, F-ALL and RANDOM as reference columns (recomputed by importing `replay.py` unchanged; every pair rank was asserted equal to the replay's, and the reference columns below reproduce its tables). Read-only on git; nothing from any clone was run, installed, built or imported; no test was run. Models were downloaded from Hugging Face ahead of time (index building) and then used offline.

Scripts next to this file (run from one directory; `pyproject.toml` is the uv environment, torch 2.11 with CUDA 12.8 wheels, transformers 5.27, sentence-transformers 6.3, peft): `stage1_replay.py` (replay + full reference rankings + query diffs + test texts), `stage2_train_pairs.py` (pre-window training pairs, blob fetch into the blobless replay clones), `stage2b_hardneg.py` (BM25 hard negatives), `stage3_embed.py` (incremental index, E0/E1 scoring), `stage4_train.py` (fine-tuning), `common.py` (queries, chunking, encoder), `aggregate.py` (all tables), `lat_cpu.py`, `artifact_sizes.py`, `dl_models.py`, `run_e0.sh`, `run_e1.sh`. Paths inside the shell scripts point to the scratch directory used for the run; intermediate data (pickles, embeddings, fine-tuned models) stayed outside the repository.

## Answers, as measured

All numbers are pooled recall of link pairs (a test the commit edited together with code), the replay's label. N: the-one 99 commits / 700 pairs, cal.com 109 / 248, grafana 130 / 325, discourse 400 / 1,050, next.js 307 / 777, rust 100 / 1,695. the-one, cal.com, grafana and rust (by commit count) are small sets. "Best" model and query variant were picked on the evaluation set (Qwen3-Embedding-0.6B with per-file query pieces, variant B, for both E0 and E1); that choice is optimistic, all variants are in the per-repo tables.

1. **Off the shelf, meaning-based search alone is about as good as word matching, slightly better with the 0.6B model.** At 5% of the suite Qwen3-Embedding-0.6B (E0) vs SP: the-one 25.1% vs 26.0%, cal.com 44.4 vs 41.1, grafana 44.9 vs 42.2, discourse 60.6 vs 58.4, next.js 60.2 vs 54.8, rust 35.3 vs 32.2 (unweighted mean over six repos 45.1% vs 42.5%). Paired intervals exclude zero only in discourse (+2.2 [+0.2, +4.5]); next.js is +5.4 [-0.1, +12.4]. The 47M granite-small (mean 42.3%) and CodeRankEmbed (43.8%) are level with SP, and below it in rust (-4.0 and -3.3 points). Per-file query pieces (B) beat one truncated query (A) mostly in rust (Qwen 35.3% vs 25.5%) and for CodeRankEmbed everywhere; elsewhere A and B are within about 3 points either way.
2. **Fused with word matching it is a consistent gain.** RRF of E0-Qwen with SP beats SP in all six repos at 5%: +2.9 (the-one), +6.0 (cal.com), +3.7 (grafana), +3.8 (discourse), +6.8 (next.js), +7.8 (rust) points, intervals above zero in five of six (grafana [-0.4, +8.4]); mean 47.6% vs 42.5%. At 10% of the suite: mean 57.5% vs 52.2%. Fusing E0 with F-ALL (history + search) instead: mean 47.9% at 5% (52.3% over the five repos with history, against F-ALL's 46.6%); against SP it is +0.0 (the-one, where history is weak) to +9.6 (rust) points, intervals above zero in cal.com, discourse, next.js and rust.
3. **What meaning adds.** Of the link pairs SP missed at 5% of the suite (518, 146, 188, 437, 351, 1,149 pairs), E0-Qwen alone ranks 14.9%, 17.1%, 18.1%, 18.5%, 29.3% and 24.3% within 5% of the suite: about 3 to 6 times random (about 5%), and more than co-change history C2 recovers on the same pairs in five of six repos (not cal.com) (C2: 9.1, 28.1, 13.8, 16.9, 13.1, 14.5%). The two signals overlap heavily; per repo, 7.7 to 16.5% of all pairs are found at 5% by E0-Qwen and not by SP, and 5.5 to 13.3% the reverse. Under the co-change label this complementarity, not a replacement of word matching, is what meaning buys.
4. **Fine-tuning on the repo's own history helps a little, mostly the small model.** the-one: no pre-window training pairs at all (80 pre-window commits, none modifying an expensive test together with code), so no E1. Elsewhere 271 (grafana, flagged small) to 2,871 training pairs. E1 minus E0, same model, at 5%: granite-small +4.0 (cal.com), +3.7 (grafana), +1.7 (discourse), -1.2 (next.js), +4.4 (rust) points, intervals off zero in grafana and rust; Qwen3 LoRA +2.8, +2.5, +0.5, -0.1, +1.2, none clearly above zero (cal.com [+0.0, +5.7]). After fusion the fine-tuning gain shrinks (E1 minus E0, both fused with SP: granite +0.6 to +2.5 except next.js -0.6; Qwen -1.2 to +3.4 points). The fine-tuned 47M granite (mean 48.8% over five repos) reaches about the off-the-shelf 0.6B model (49.1%) but not beyond. Best measured combination: E1-Qwen fused with F-ALL, mean 53.5% at 5% over the five repos (E0-Qwen + F-ALL 52.3%, F-ALL 46.6%, SP 45.7%); against SP +5.1 to +11.4 points, interval lower bounds at or above zero in all five (grafana's is +0.0).
5. **Cost.** Off the critical path the corpus costs seconds to minutes on the laptop GPU: granite 1 to 89 s, Qwen3 5 s to 13.4 min (rust: 20,556 tests, 32,551 chunks); per evaluation commit the incremental re-embedding averaged 0.1 to 0.3 s (granite) and 0.7 to 2.1 s (Qwen3, max 50 s for a next.js commit adding many tests). A single query (encode + score) has a median of about 20 to 40 ms (granite) and 80 to 260 ms (Qwen3) on the GPU. On CPU (fp32, 10 threads, no ONNX or quantisation) one 1,000 to 2,000-token diff query takes 1.2 to 2.7 s with granite, 2.1 to 4.7 s with CodeRankEmbed and 5.7 to 11.4 s with Qwen3 (max 13.6 s); scoring against up to 36k precomputed chunk vectors adds about 20 ms. Fine-tuning: granite 1.3 to 13 min at 3.2 GB VRAM; Qwen3 LoRA 8.5 to 46 min at 2.6 GB. Artifacts: a fully fine-tuned granite is 194 MB as saved (fp32) and 95.3 MB in fp16, over GitHub's 50 MB warning and just under its 100 MB per-file limit; a Qwen3 LoRA adapter is 20.2 MB (bf16), committable, but needs the 1.2 GB base model downloaded at index-build time. The chunk-vector index itself is 0.3 to 68 MB in fp16 (rust with Qwen3 is the largest).

Read the limits section before using any of this: the label rewards lexical overlap, fine-tuning trains on the same kind of event it is scored on, and several sets are small.

## Cross-repo summary

Columns: SP = RRF(P2, S1); F-ALL = RRF(C2, SP); C2 = co-change with directory back-off (H=1000, alpha=0.5); E0 <model> = off-the-shelf model at its chosen query variant; E0best = E0-Qwen3-Emb-0.6B-B; E1 <model> = fine-tuned; E1best = E1-Qwen3-Emb-0.6B-B; "+SP" and "+F-ALL" = RRF (k=60) with that ranking. Unweighted means over repos are in the answers above.

Variant chosen per model (higher mean recall at 5% of suite over the repos it ran on; chosen on the evaluation set): e0_granite -> B, e0_coderank -> B, e0_qwen -> B, e1_granite -> B, e1_qwen -> B. Best E0: E0-Qwen3-Emb-0.6B-B; best E1: E1-Qwen3-Emb-0.6B-B.

### Recall at 5% of suite

| repo | commits | pairs | SP | F-ALL | C2 | RANDOM | E0 granite-small-r2 | E0 CodeRankEmbed | E0 Qwen3-Emb-0.6B | E0best+SP | E0best+F-ALL | E1 granite-small-r2 | E1 Qwen3-Emb-0.6B | E1best+SP | E1best+F-ALL |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| the-one | 99 | 700 | 26.0% | 14.4% | 10.6% | 5.6% | 22.6% | 25.0% | 25.1% | 28.9% | 26.0% | n/a | n/a | n/a | n/a |
| cal.com | 109 | 248 | 41.1% | 46.4% | 39.5% | 5.3% | 44.4% | 47.2% | 44.4% | 47.2% | 49.2% | 48.4% | 47.2% | 46.8% | 50.8% |
| grafana | 130 | 325 | 42.2% | 37.8% | 30.5% | 5.2% | 42.8% | 45.8% | 44.9% | 45.8% | 44.9% | 46.5% | 47.4% | 49.2% | 47.7% |
| discourse | 400 | 1050 | 58.4% | 58.0% | 44.7% | 5.2% | 59.0% | 59.4% | 60.6% | 62.2% | 62.9% | 60.7% | 61.0% | 62.3% | 63.5% |
| next.js | 307 | 777 | 54.8% | 57.3% | 43.5% | 4.9% | 57.0% | 56.5% | 60.2% | 61.6% | 62.8% | 55.9% | 60.1% | 60.5% | 61.8% |
| rust | 100 | 1695 | 32.2% | 33.5% | 20.4% | 5.1% | 28.3% | 28.9% | 35.3% | 40.0% | 41.8% | 32.7% | 36.5% | 41.6% | 43.7% |

### Recall at 10% of suite

| repo | commits | pairs | SP | F-ALL | C2 | RANDOM | E0 granite-small-r2 | E0 CodeRankEmbed | E0 Qwen3-Emb-0.6B | E0best+SP | E0best+F-ALL | E1 granite-small-r2 | E1 Qwen3-Emb-0.6B | E1best+SP | E1best+F-ALL |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| the-one | 99 | 700 | 37.3% | 27.3% | 15.6% | 10.6% | 32.3% | 34.6% | 36.6% | 39.9% | 38.7% | n/a | n/a | n/a | n/a |
| cal.com | 109 | 248 | 50.4% | 56.5% | 50.8% | 10.8% | 54.8% | 59.7% | 56.0% | 56.0% | 59.3% | 57.3% | 56.0% | 56.5% | 60.9% |
| grafana | 130 | 325 | 52.6% | 47.1% | 36.0% | 10.3% | 52.9% | 55.4% | 52.9% | 58.2% | 57.2% | 56.0% | 56.3% | 60.0% | 60.0% |
| discourse | 400 | 1050 | 65.0% | 67.3% | 52.4% | 10.3% | 67.2% | 66.3% | 68.7% | 68.7% | 70.2% | 68.0% | 69.0% | 69.0% | 70.2% |
| next.js | 307 | 777 | 63.7% | 64.5% | 48.5% | 10.0% | 63.8% | 66.8% | 69.4% | 70.8% | 71.9% | 64.4% | 68.0% | 70.5% | 71.2% |
| rust | 100 | 1695 | 44.4% | 43.7% | 28.4% | 9.8% | 36.7% | 37.0% | 46.1% | 51.2% | 51.7% | 40.4% | 45.5% | 52.3% | 53.7% |

### Query variant A (one query, first 2,048 tokens) vs B (per-file pieces, max over up to 16), recall at 5%

| repo | E0 granite-small-r2 A / B | E0 CodeRankEmbed A / B | E0 Qwen3-Emb-0.6B A / B | E1 granite-small-r2 A / B | E1 Qwen3-Emb-0.6B A / B |
|---|---|---|---|---|---|
| the-one | 22.0% / 22.6% | 14.3% / 25.0% | 23.9% / 25.1% | n/a / n/a | n/a / n/a |
| cal.com | 45.6% / 44.4% | 35.9% / 47.2% | 47.2% / 44.4% | 48.0% / 48.4% | 48.8% / 47.2% |
| grafana | 40.0% / 42.8% | 40.6% / 45.8% | 43.4% / 44.9% | 43.4% / 46.5% | 48.0% / 47.4% |
| discourse | 61.8% / 59.0% | 52.1% / 59.4% | 61.8% / 60.6% | 61.7% / 60.7% | 62.9% / 61.0% |
| next.js | 53.3% / 57.0% | 52.0% / 56.5% | 59.5% / 60.2% | 57.3% / 55.9% | 61.3% / 60.1% |
| rust | 21.5% / 28.3% | 14.9% / 28.9% | 25.5% / 35.3% | 25.0% / 32.7% | 29.3% / 36.5% |

### What meaning adds: pairs SP missed at 5% of suite

Recall at 5% of suite restricted to link pairs that SP did NOT rank within 5% of the suite (RANDOM would get about 5%). 'Found only by E' share = of all pairs, those E recalls at 5% and SP does not; 'found only by SP' the reverse.

| repo | SP-missed pairs | F-ALL | C2 | RANDOM | E0 granite-small-r2 | E0 CodeRankEmbed | E0 Qwen3-Emb-0.6B | E0best+SP | E0best+F-ALL | E1 granite-small-r2 | E1 Qwen3-Emb-0.6B | E1best+SP | E1best+F-ALL |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| the-one | 518 | 7.5% | 9.1% | 5.6% | 13.1% | 13.1% | 14.9% | 10.8% | 11.2% | n/a | n/a | n/a | n/a |
| cal.com | 146 | 26.0% | 28.1% | 4.8% | 17.8% | 24.0% | 17.1% | 15.1% | 25.3% | 24.7% | 21.2% | 13.7% | 26.7% |
| grafana | 188 | 12.2% | 13.8% | 4.7% | 17.0% | 19.7% | 18.1% | 13.3% | 14.9% | 20.2% | 20.2% | 16.0% | 19.1% |
| discourse | 437 | 14.4% | 16.9% | 5.2% | 18.1% | 16.9% | 18.5% | 12.8% | 19.0% | 19.0% | 18.1% | 12.6% | 18.8% |
| next.js | 351 | 11.7% | 13.1% | 4.7% | 22.2% | 23.4% | 29.3% | 20.2% | 24.8% | 21.7% | 28.5% | 17.9% | 22.8% |
| rust | 1149 | 11.5% | 14.5% | 5.1% | 17.5% | 18.6% | 24.3% | 18.4% | 23.8% | 22.1% | 26.5% | 21.3% | 27.0% |

Complementarity at 5% of suite (share of all pairs): found by E only / by SP only / by both

| repo | E0 granite-small-r2 | E0 CodeRankEmbed | E0 Qwen3-Emb-0.6B | E1 granite-small-r2 | E1 Qwen3-Emb-0.6B |
|---|---|---|---|---|---|
| the-one | 9.7 / 13.1 / 12.9 | 9.7 / 10.7 / 15.3 | 11.0 / 11.9 / 14.1 | n/a | n/a |
| cal.com | 10.5 / 7.3 / 33.9 | 14.1 / 8.1 / 33.1 | 10.1 / 6.9 / 34.3 | 14.5 / 7.3 / 33.9 | 12.5 / 6.5 / 34.7 |
| grafana | 9.8 / 9.2 / 32.9 | 11.4 / 7.7 / 34.5 | 10.5 / 7.7 / 34.5 | 11.7 / 7.4 / 34.8 | 11.7 / 6.5 / 35.7 |
| discourse | 7.5 / 7.0 / 51.4 | 7.0 / 6.0 / 52.4 | 7.7 / 5.5 / 52.9 | 7.9 / 5.6 / 52.8 | 7.5 / 4.9 / 53.5 |
| next.js | 10.0 / 7.9 / 47.0 | 10.6 / 8.9 / 45.9 | 13.3 / 7.9 / 47.0 | 9.8 / 8.8 / 46.1 | 12.9 / 7.6 / 47.2 |
| rust | 11.9 / 15.8 / 16.4 | 12.6 / 15.9 / 16.3 | 16.5 / 13.3 / 18.9 | 15.0 / 14.5 / 17.7 | 18.0 / 13.7 / 18.5 |

### Paired difference against SP at 5% of suite, percentage points, 95% interval from 2000 commit-level bootstrap resamples

| repo | F-ALL - SP | E0 granite-small-r2 - SP | E0 CodeRankEmbed - SP | E0 Qwen3-Emb-0.6B - SP | E0best+SP - SP | E0best+F-ALL - SP | E1 granite-small-r2 - SP | E1 Qwen3-Emb-0.6B - SP | E1best+SP - SP | E1best+F-ALL - SP |
|---|---|---|---|---|---|---|---|---|---|---|
| the-one | -11.6 [-16.4, -7.7] | -3.4 [-7.0, -0.3] | -1.0 [-3.9, +1.8] | -0.9 [-4.2, +2.1] | +2.9 [+1.0, +4.9] | +0.0 [-2.8, +2.5] | n/a | n/a | n/a | n/a |
| cal.com | +5.2 [-2.3, +12.2] | +3.2 [-2.1, +8.9] | +6.0 [+0.4, +12.0] | +3.2 [-1.2, +8.0] | +6.0 [+2.5, +10.4] | +8.1 [+2.6, +13.6] | +7.3 [+1.7, +13.2] | +6.0 [+1.5, +10.9] | +5.6 [+2.7, +9.3] | +9.7 [+4.5, +15.0] |
| grafana | -4.3 [-11.0, +1.5] | +0.6 [-5.2, +5.8] | +3.7 [-3.4, +10.8] | +2.8 [-3.0, +8.2] | +3.7 [-0.4, +8.4] | +2.8 [-1.6, +7.4] | +4.3 [-0.7, +9.3] | +5.2 [-0.3, +10.9] | +7.1 [+2.7, +12.3] | +5.5 [+0.0, +11.0] |
| discourse | -0.4 [-2.7, +1.7] | +0.6 [-1.8, +2.9] | +1.0 [-1.1, +3.2] | +2.2 [+0.2, +4.5] | +3.8 [+2.1, +6.1] | +4.5 [+2.5, +6.9] | +2.3 [-0.2, +5.0] | +2.7 [+0.6, +5.1] | +3.9 [+2.2, +6.1] | +5.1 [+3.0, +7.9] |
| next.js | +2.4 [+0.3, +5.6] | +2.2 [-4.7, +12.2] | +1.7 [-2.6, +4.7] | +5.4 [-0.1, +12.4] | +6.8 [+4.0, +10.3] | +8.0 [+4.2, +12.6] | +1.0 [-2.5, +4.6] | +5.3 [+0.5, +11.2] | +5.7 [+3.8, +8.3] | +6.9 [+4.1, +11.4] |
| rust | +1.3 [-1.2, +4.2] | -4.0 [-8.4, +1.0] | -3.3 [-8.8, +3.2] | +3.1 [-2.3, +9.2] | +7.8 [+3.4, +12.8] | +9.6 [+4.6, +15.5] | +0.5 [-6.4, +8.2] | +4.3 [-3.5, +13.4] | +9.4 [+3.8, +16.2] | +11.4 [+4.9, +19.2] |

### Fine-tuning effect: E1 minus E0 of the same model (variant chosen for E1), recall at 5% of suite, percentage points, 95% commit-level bootstrap interval

| repo | granite-small-r2-B | granite-small-r2-B +SP | granite-small-r2-B +F-ALL | Qwen3-Emb-0.6B-B | Qwen3-Emb-0.6B-B +SP | Qwen3-Emb-0.6B-B +F-ALL |
|---|---|---|---|---|---|---|
| the-one | n/a | n/a | n/a | n/a | n/a | n/a |
| cal.com | +4.0 [-0.4, +8.4] | +2.0 [-1.1, +5.8] | +2.8 [-1.7, +7.7] | +2.8 [+0.0, +5.7] | -0.4 [-2.6, +1.7] | +1.6 [-0.9, +4.1] |
| grafana | +3.7 [+1.7, +6.2] | +1.2 [+0.3, +2.5] | +0.6 [-1.9, +3.1] | +2.5 [-0.3, +5.6] | +3.4 [+0.5, +6.6] | +2.8 [+0.3, +5.4] |
| discourse | +1.7 [-0.5, +3.8] | +0.6 [-0.7, +1.8] | +0.5 [-0.6, +1.8] | +0.5 [-1.0, +2.1] | +0.1 [-1.0, +1.0] | +0.7 [-0.3, +1.7] |
| next.js | -1.2 [-9.9, +4.6] | -0.6 [-8.1, +3.8] | -0.6 [-7.6, +3.5] | -0.1 [-2.3, +3.2] | -1.2 [-4.4, +1.1] | -1.0 [-4.3, +1.6] |
| rust | +4.4 [+1.0, +8.7] | +2.5 [+0.1, +5.8] | +2.7 [-0.2, +6.3] | +1.2 [-2.7, +6.1] | +1.6 [-1.3, +5.4] | +1.8 [-1.1, +5.9] |

## Method as implemented

**Same evaluation as the replay.** `stage1_replay.py` imports `replay.py` (unchanged, from `../Time split co-change/`, which in turn imports `histcheck.py`), runs its whole online replay, and keeps for every evaluation commit the full rankings of P2, S1, SP (RRF of P2 and S1), C2 (H=1000, alpha=0.5) and F-ALL (RRF of C2 and SP), the universe (every expensive test at the parent, with its content), the link pairs with the replay's own pair ranks (including RANDOM, 20 draws), the per-commit random tie-break key, and the code diff. Every pair rank recomputed for SP, C2 and F-ALL was asserted equal to the replay's. Commits and pairs: the-one 99/700, cal.com 109/248, grafana 130/325, discourse 400/1050, next.js 307/777, rust 100/1695; the reference columns below reproduce the replay's tables exactly. Budgets, pooled pair recall, tie-breaking (per-commit seeded key) and RRF (k=60, tied scores share their mean rank) are the replay's.

**Documents.** A document is an expensive test file at the parent commit (rust: the `.rs` with its `.stderr`/`.stdout` siblings, as in the replay). Each test is cut into chunks of 480 tokens of the model's own tokenizer with a 64-token overlap, each chunk prefixed with the test's path; at most 32 chunks per test (cap: about the first 13,000 tokens of a test; it touches the-one and next.js files over that length, and a handful in rust). A test's score is the maximum cosine similarity over its chunks.

**Incremental index.** The tests at the first evaluation commit's parent are embedded once ("corpus" cost). At each later evaluation commit, only (path, content) pairs not yet in the index are embedded ("incremental" cost) and the universe matrix is assembled from the index. No cap was needed for rust: all ~20.6k tests (about 35k to 41k chunks over the window) were embedded with every model.

**Queries.** Only the commit's code files (the replay's `is_code`; tests are never in the query): a header listing the changed code paths, then per file `file: <path>` and its added and removed lines (`-U0`, prefixed `+`/`-`, each line cut at 300 characters). Two variants: **A** = that text as one query, truncated to the first 2,048 tokens; **B** = the same text cut into per-file pieces of at most 480 tokens (at most 16 pieces), test score = max over pieces and chunks. Qwen3 uses its instruction format with the task "Given a code change (changed file paths and added/removed lines), retrieve the end-to-end test files that exercise the changed code"; CodeRankEmbed uses its documented query prefix "Represent this query for searching relevant code: "; granite uses no prefix (none documented). Documents get no prefix.

**Models.** All loaded with `trust_remote_code=False`, from pinned revisions, bf16 on GPU, own pooling code checked against sentence-transformers (cosine 0.997 to 1.004 in bf16):

| model | revision (HF commit) | download (weights + tokenizer) | dim | pooling |
|---|---|---|---|---|
| Qwen/Qwen3-Embedding-0.6B (Apache-2.0) | 97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3 | 1,207 MB | 1024 | last token |
| ibm-granite/granite-embedding-small-english-r2 (Apache-2.0, 47M) | 2ab6fa8ea2d674564defd37171ae19079b864b33 | 99 MB (safetensors only; repo 194 MB with ONNX etc.) | 384 | CLS |
| nomic-ai/CodeRankEmbed (MIT, 137M) | 3c4b60807d71f79b43f3c4363786d9493691f8b1 | 548 MB | 768 | CLS |

CodeRankEmbed: its repository declares a custom architecture (`nomic_bert` with `auto_map` to remote modeling files), but transformers 5.27 ships a native `nomic_bert` implementation, so it loads with `trust_remote_code=False`: all 112 weight tensors loaded with no missing or unexpected keys, and no remote module was ever imported (no `transformers_modules` cache exists). It is therefore included. (sentence-transformers 6.3 itself fails to wrap it, so the plain transformers path with CLS pooling from the repo's `1_Pooling` config was used for all three models.) transformers' Hub "kernels" download was disabled (`USE_HUB_KERNELS=NO`) and `HF_HUB_OFFLINE=1` was set after the downloads, so no kernel code was fetched.

**Rankers added.**
- E0-<model>-<A|B>: off-the-shelf cosine ranking.
- E0+SP, E0+F-ALL: RRF (k=60) of the E0 ranking with SP, or with F-ALL (the replay's default C2 fused with SP), for every model at its chosen variant.
- E1-<model>-<A|B>: the same with the fine-tuned model; E1+SP, E1+F-ALL likewise.
- "Variant chosen" and "best E0/E1" pick, per model, the variant with the higher mean (over repos) recall at 5% of suite, and the best model the same way. **That choice is made on the evaluation set**; it picks one of two (or three) near-equal options, but it is optimistic by construction. All variants are in the per-repo tables.

**Fine-tuning (E1).** `stage2_train_pairs.py` reads the replay clone's first-parent log (the same `read_log` and the same <=50-path bulk filter as the replay's training) and keeps every commit strictly before the first evaluation commit that changed code files and modified (status M) expensive tests (rust: a modified `.rs` or `.stderr`/`.stdout` sibling, as for evaluation pairs); at most 20 tests per commit (random, seeded). For each pair: the query text built exactly as at evaluation, and the test's text at the commit's parent. Blobs were fetched once into the blobless replay clones (ids listed with `diff-tree`/`ls-tree`, fetched in batches from the clone's origin: 1,770 to 21,858 blobs, 1 s to 121 s per repo). Hard negatives (`stage2b_hardneg.py`): the replay's BM25 (R-S1) ranks the tests of the window-start snapshot (the first evaluation commit's parent, the newest tree available before the window) for the training commit's diff; one of the top 20 that the commit did not modify is drawn at random per pair. The positive and negative texts are the single chunk of each test that the base model scores highest for that query (tests are multi-chunk; the max-over-chunks scorer means the best chunk is what matters). Loss: CachedMultipleNegativesRankingLoss (in-batch negatives plus the hard negative), batch 32 with no duplicate texts per batch, queries trained at up to 1,024 tokens, bf16 autocast, linear schedule with 10% warm-up. granite: full fine-tune, 4 epochs, lr 3e-5, mini-batch 8. Qwen3: LoRA (r=16, alpha=32, dropout 0.05, on q/k/v/o/gate/up/down projections; 10.1M trainable parameters), 2 epochs, lr 1e-4, mini-batch 8 with gradient checkpointing, capped at the 1,200 most recent training pairs (runtime cap; it binds for discourse, next.js and rust). A first Qwen3 attempt with mini-batch 4 and no checkpointing filled the 8 GB card and spilled into shared memory (no progress after 10 minutes on the smallest repo); it was stopped and nothing from it is used. Validation: the latest 10% of the pre-window training commits (never evaluation commits). Each validation pair's positive is its test at the commit's parent; it competes against up to 600 window-start snapshot tests (all validation tests present there plus random others; cal.com's snapshot has only 77, grafana's 200, discourse's 563). Selection metric: recall at 5% of that corpus, ties broken by MRR, measured before training (epoch 0) and after each epoch; the best epoch (>=1) is kept as E1. (A first granite pass validated against snapshot versions of the positives, which already contain the edit; that leaks the answer, so it was discarded and all granite models were retrained with the parent-version validation above.) One checkpoint per repo, at the window start; it is not updated inside the window.

## Costs

Embedding (GPU, RTX 4060 Laptop 8 GB, bf16). Corpus = the tests at the first evaluation commit's parent; incremental = new (path, content) pairs embedded at each later evaluation commit; query = one variant-A query encoded + scored against the precomputed universe matrix (GPU); query times exclude the first commit (GPU warm-up).

| repo | model | corpus tests / chunks | corpus time | incremental per commit: mean new tests, mean / max time | chunks embedded over window | query A GPU median / p95 | query B GPU median | VRAM peak |
|---|---|---|---|---|---|---|---|---|
| the-one | e0_granite | 22 / 133 | 0.9s | 11.8, 0.72s / 4.8s | 16688 | 69 / 488 ms | 60 ms | 1.28 GB |
| the-one | e0_coderank | 22 / 141 | 1.9s | 11.8, 1.44s / 9.9s | 17396 | 92 / 565 ms | 126 ms | 1.16 GB |
| the-one | e0_qwen | 22 / 103 | 5.5s | 11.8, 5.62s / 35.9s | 13909 | 257 / 626 ms | 681 ms | 3.56 GB |
| cal.com | e0_granite | 77 / 518 | 2.4s | 3.1, 0.14s / 0.7s | 4314 | 27 / 101 ms | 29 ms | 1.28 GB |
| cal.com | e0_coderank | 77 / 555 | 4.7s | 3.1, 0.30s / 1.5s | 4611 | 51 / 206 ms | 69 ms | 1.16 GB |
| cal.com | e0_qwen | 77 / 403 | 16.4s | 3.1, 1.14s / 5.7s | 3328 | 166 / 326 ms | 230 ms | 3.56 GB |
| cal.com | e1_granite | 77 / 518 | 2.3s | 3.1, 0.13s / 0.7s | 4314 | 23 / 77 ms | 22 ms | 1.28 GB |
| cal.com | e1_qwen | 77 / 403 | 15.0s | 3.1, 1.08s / 5.4s | 3328 | 104 / 186 ms | 177 ms | 3.56 GB |
| grafana | e0_granite | 200 / 803 | 4.1s | 5.2, 0.13s / 0.8s | 4710 | 44 / 101 ms | 48 ms | 1.28 GB |
| grafana | e0_coderank | 200 / 851 | 7.2s | 5.2, 0.26s / 1.5s | 5010 | 46 / 113 ms | 54 ms | 1.17 GB |
| grafana | e0_qwen | 200 / 646 | 23.9s | 5.2, 1.00s / 5.7s | 3719 | 177 / 275 ms | 229 ms | 3.56 GB |
| grafana | e1_granite | 200 / 803 | 3.2s | 5.2, 0.11s / 0.7s | 4710 | 21 / 45 ms | 20 ms | 1.28 GB |
| grafana | e1_qwen | 200 / 646 | 22.2s | 5.2, 0.95s / 5.5s | 3719 | 87 / 164 ms | 144 ms | 3.56 GB |
| discourse | e0_granite | 563 / 2036 | 13.5s | 3.4, 0.13s / 3.3s | 11091 | 34 / 89 ms | 45 ms | 1.28 GB |
| discourse | e0_coderank | 563 / 1957 | 14.2s | 3.4, 0.18s / 5.7s | 10672 | 57 / 131 ms | 76 ms | 1.17 GB |
| discourse | e0_qwen | 563 / 1618 | 55.4s | 3.4, 0.74s / 21.7s | 8745 | 170 / 331 ms | 307 ms | 3.55 GB |
| discourse | e1_granite | 563 / 2036 | 7.6s | 3.4, 0.09s / 2.9s | 11091 | 22 / 47 ms | 28 ms | 1.28 GB |
| discourse | e1_qwen | 563 / 1618 | 51.6s | 3.4, 0.68s / 20.6s | 8745 | 99 / 162 ms | 253 ms | 3.55 GB |
| next.js | e0_granite | 1841 / 6244 | 50.0s | 8.0, 0.21s / 6.9s | 21038 | 35 / 82 ms | 38 ms | 1.28 GB |
| next.js | e0_coderank | 1841 / 6473 | 46.2s | 8.0, 0.40s / 13.2s | 21619 | 54 / 108 ms | 63 ms | 1.17 GB |
| next.js | e0_qwen | 1841 / 5302 | 172.9s | 8.0, 1.60s / 50.1s | 18010 | 89 / 163 ms | 140 ms | 3.56 GB |
| next.js | e1_granite | 1841 / 6244 | 20.8s | 8.0, 0.18s / 6.2s | 21038 | 18 / 42 ms | 19 ms | 1.28 GB |
| next.js | e1_qwen | 1841 / 5302 | 168.0s | 8.0, 1.59s / 48.8s | 18010 | 76 / 159 ms | 139 ms | 3.56 GB |
| rust | e0_granite | 20556 / 34918 | 102.1s | 20.0, 0.29s / 2.5s | 40880 | 107 / 544 ms | 80 ms | 1.28 GB |
| rust | e0_coderank | 20556 / 35576 | 204.4s | 20.0, 0.47s / 4.0s | 41621 | 93 / 379 ms | 123 ms | 1.17 GB |
| rust | e0_qwen | 20556 / 32551 | 803.7s | 20.0, 2.09s / 16.2s | 37954 | 159 / 306 ms | 668 ms | 3.56 GB |
| rust | e1_granite | 20556 / 34918 | 89.3s | 20.0, 0.23s / 1.9s | 40880 | 36 / 145 ms | 53 ms | 1.28 GB |
| rust | e1_qwen | 20556 / 32551 | 802.7s | 20.0, 2.03s / 15.8s | 37954 | 150 / 267 ms | 640 ms | 3.56 GB |

CPU query latency (one variant-A query, fp32, 10 sampled commits per repo; scoring against a matrix of the last universe's size):

| model | threads | the-one | cal.com | grafana | discourse | next.js | rust |
|---|---|---|---|---|---|---|---|
| granite-small-r2 | 10 | 2.7s (max 3.5s) + 22 ms | 1.5s (max 3.0s) + 0 ms | 1.7s (max 3.4s) + 0 ms | 1.8s (max 3.0s) + 19 ms | 1.2s (max 2.4s) + 30 ms | 2.3s (max 2.8s) + 19 ms |
| CodeRankEmbed | 10 | 4.7s (max 5.7s) + 17 ms | 2.9s (max 5.0s) + 0 ms | 2.6s (max 5.0s) + 18 ms | 2.9s (max 4.5s) + 19 ms | 2.1s (max 4.4s) + 16 ms | 4.7s (max 5.6s) + 23 ms |
| Qwen3-Emb-0.6B | 10 | 11.0s (max 13.0s) + 20 ms | 7.5s (max 13.0s) + 0 ms | 6.4s (max 12.1s) + 18 ms | 7.8s (max 12.6s) + 17 ms | 5.7s (max 12.4s) + 17 ms | 11.4s (max 13.6s) + 13 ms |

Fine-tuning (E1):

| repo | model | train commits / pairs used | val commits / pairs | val recall@5% by epoch (0 = base) | best epoch | trainable params | train time | prep time | VRAM peak | artifact as saved | fp16 weights |
|---|---|---|---|---|---|---|---|---|---|---|---|
| cal.com | granite | 286 / 477 | 32 / 50 | 0.42, 0.50, 0.50, 0.50, 0.50 | 3 | 47.7M | 2.4 min | 25s | 3.2 GB | 194.3 MB | 95.3 MB |
| cal.com | qwen | 286 / 477 | 32 / 50 | 0.56, 0.58, 0.54 | 1 | 10.1M | 15.6 min | 137s | 2.6 GB | 20.2 MB | 20.2 MB |
| grafana | granite | 119 / 271 | 14 / 28 | 0.36, 0.32, 0.32, 0.32, 0.32 | 1 | 47.7M | 1.3 min | 10s | 3.2 GB | 194.3 MB | 95.3 MB |
| grafana | qwen | 119 / 271 | 14 / 28 | 0.36, 0.36, 0.39 | 2 | 10.1M | 8.5 min | 57s | 2.6 GB | 20.2 MB | 20.2 MB |
| discourse | granite | 1103 / 1398 | 123 / 176 | 0.94, 0.96, 0.97, 0.97, 0.97 | 3 | 47.7M | 6.9 min | 45s | 3.3 GB | 194.3 MB | 95.3 MB |
| discourse | qwen | 1103 / 1200 | 123 / 176 | 0.97, 0.99, 0.98 | 1 | 10.1M | 40.5 min | 273s | 2.6 GB | 20.2 MB | 20.2 MB |
| next.js | granite | 1326 / 2573 | 148 / 262 | 0.66, 0.74, 0.76, 0.74, 0.74 | 2 | 47.7M | 13.0 min | 148s | 3.2 GB | 194.3 MB | 95.3 MB |
| next.js | qwen | 1326 / 1200 | 148 / 262 | 0.73, 0.78, 0.77 | 1 | 10.1M | 45.9 min | 474s | 2.6 GB | 20.2 MB | 20.2 MB |
| rust | granite | 708 / 2871 | 79 / 299 | 0.28, 0.38, 0.41, 0.40, 0.41 | 2 | 47.7M | 13.0 min | 47s | 3.2 GB | 194.3 MB | 95.3 MB |
| rust | qwen | 708 / 1200 | 79 / 299 | 0.40, 0.46, 0.46 | 1 | 10.1M | 40.8 min | 165s | 2.6 GB | 20.2 MB | 20.2 MB |

Notes on the cost tables. E0 and E1 rows of the same architecture are the same computation with different weights; where they differ (granite discourse/next.js corpus 13.5 s vs 7.6 s and 50.0 s vs 20.8 s, and most query medians), the E0 run overlapped other GPU or CPU work (a short fine-tuning smoke test, the CPU-latency runs), so the lower figure is the cleaner one. Query B (up to 16 pieces) costs about the same as A for granite and up to 4 times A for Qwen3 on rust. The first query of each run (CUDA warm-up) took up to 19 s and is excluded. CPU latency is the query encode (dominant) plus scoring; it grows with diff length (1,000 to 2,000 tokens here), and would shrink with a shorter query cap, ONNX/int8 or fewer threads contended; none of that was tried.

Sizes on disk:

| artifact | size |
|---|---|
| Qwen3-Embedding-0.6B download (safetensors + tokenizer) | 1,207 MB |
| granite-embedding-small-english-r2 download | 99 MB (HF repo 194 MB including ONNX etc.) |
| CodeRankEmbed download | 548 MB |
| fine-tuned granite (full model), as saved by sentence-transformers (fp32) | 194.3 MB per repo |
| fine-tuned granite weights converted to fp16 | 95.3 MB per repo |
| Qwen3 LoRA adapter (r=16, 10.1M params, bf16, `adapter_model.safetensors` + config) | 20.2 MB per repo |
| chunk-vector index of the last evaluation universe, fp16 | granite 0.3 MB (cal.com) to 27.4 MB (rust); CodeRankEmbed 0.6 to 55.8 MB; Qwen3 0.6 to 68.0 MB |

For a repository that keeps what it learns in git: a LoRA adapter (20 MB) fits comfortably; a fully fine-tuned small model is 95 MB even in fp16 (over the 50 MB warning, under the 100 MB limit, with no headroom) and would need Git LFS, int8 storage or an adapter instead; the Qwen3 rust-sized index (68 MB) is over the warning and is better rebuilt locally than committed.

Training-data preparation: blobs for the pre-window commits were fetched once into the blobless replay clones (cal.com 4,329 blobs in 3 s, grafana 1,770 in 1 s, discourse 11,753 in 9 s, next.js 13,799, rust 21,858 in 121 s); listing and reading them took 8 to 70 s per repo; BM25 hard-negative mining took seconds.

## Limits (read before using any number)

- **The label is the replay's co-change proxy.** A link pair is a test the author edited together with code, not a test that would have failed. Edited tests tend to share names, strings and identifiers with the change, which rewards lexical overlap and so favours BM25 (S1/SP). Embedding models also match surface tokens (a test that quotes the changed identifier is close in embedding space too), so "meaning" here is measured on a label that word matching already explains well; the gains over SP are an upper-bound-ish signal of complementarity, not a measure of bugs caught. Recorded failures per change remain the stronger label.
- **Fine-tuning on co-change trains on the same kind of event it is scored on.** E1 learns "which test did authors edit with diffs like this", then is scored on exactly that. On a failure label the E1 gain could be smaller (or larger); it is not measured here. The same caveat applies to C2 in the replay.
- **Small sets.** the-one (99 commits), cal.com (109 commits, 248 pairs), grafana (130 commits, 325 pairs) and rust (100 commits, though 1,695 pairs from rollups) are small; pairs inside a commit are correlated, and the only interval is the commit-level bootstrap (it ignores that commits share files and tests). Fine-tuning sets are small too: 271 to 2,871 training pairs per repo, validation slices of 28 to 299 pairs; the-one had none.
- **Choices made on the evaluation set.** The query variant per model and the "best" model per stage were picked by mean recall at 5% on the evaluation commits themselves (2 to 3 options each). Everything else (chunking, prompts, learning rates, epochs, LoRA rank, caps) was fixed in advance and not tuned; the epoch kept for E1 was chosen on the pre-window validation slice only.
- **Validation used a mixed corpus.** Validation positives are the test at the training commit's parent, but the competing tests are the window-start snapshot versions (the true tree at each validation commit was not reconstructed); discourse's validation was near its ceiling (94% at epoch 0) and so said little about epochs.
- **Hard negatives come from one snapshot** (the window start) rather than from each training commit's own tree, and may contain tests that were related but not edited (false negatives) — the usual risk of BM25-mined negatives on a co-change label.
- **One checkpoint per repo.** E1 is trained once at the window start and not updated inside the window (the replay's co-change model is updated after every commit); within-window drift is not exploited by E1.
- **Truncation and caps.** Queries: first 2,048 tokens (A) or 16 pieces of 480 tokens (B); long diffs lose their tail. Documents: at most 32 chunks (about 13.8k tokens) per test; 146 of 1,176 test versions in the-one, 165 of 4,299 in next.js, 47 of 22,536 in rust, 6 in cal.com, 4 in discourse hit the cap. Qwen3 fine-tuning used the 1,200 most recent training pairs (runtime cap), all granite fine-tuning used all pairs. Training queries were cut at 1,024 tokens.
- **Timing hygiene.** GPU timings are from a laptop RTX 4060 (8 GB, ~24 bf16 TFLOPS measured on a large matmul). The E0 granite runs for discourse and next.js overlapped a short training job on the same GPU, and the CodeRankEmbed and Qwen3 CPU-latency runs overlapped GPU jobs that use one CPU core; the E1 granite rows (same architecture) are the clean granite embedding times. CPU latency is fp32 PyTorch with 10 threads on an i9-13900H, no ONNX or quantisation; it is an upper bound on what a tuned CPU runtime would need.
- **Only Rust/TS/Ruby/Python repos with Playwright/system/e2e/UI tests**, the same six as the replay; equal-weight RRF at k=60, untuned.

# Per-repo tables

### the-one

N commits = 99, link pairs = 700; tests per commit mean 129 (min 22, max 253).

| ranker | @10 | @25 | @50 | @100 | 1% | 5% | 10% | 25% |
|---|---|---|---|---|---|---|---|---|
| SP (P2+S1) | 35.6% | 59.4% | 79.9% | 94.6% | 11.4% | 26.0% | 37.3% | 60.3% |
| S1 (BM25) | 33.0% | 57.0% | 77.1% | 94.1% | 10.1% | 25.1% | 36.0% | 57.3% |
| C2 | 17.3% | 34.0% | 51.0% | 77.1% | 4.4% | 10.6% | 15.6% | 28.7% |
| F-ALL (C2+SP) | 23.3% | 51.1% | 75.7% | 93.9% | 5.4% | 14.4% | 27.3% | 54.6% |
| RANDOM (20 draws) | 11.5% | 29.1% | 49.6% | 76.3% | 1.7% | 5.6% | 10.6% | 25.4% |
| E0-granite-small-r2-A | 29.6% | 52.4% | 73.0% | 91.6% | 8.9% | 22.0% | 30.1% | 52.9% |
| E0-granite-small-r2-B | 31.3% | 53.1% | 74.4% | 93.6% | 9.9% | 22.6% | 32.3% | 52.7% |
| E0-granite-small-r2-B + SP | 36.4% | 60.0% | 79.7% | 96.0% | 13.0% | 26.3% | 38.7% | 60.4% |
| E0-granite-small-r2-B + F-ALL | 33.0% | 57.4% | 77.3% | 94.1% | 10.3% | 24.7% | 34.9% | 58.0% |
| E0-CodeRankEmbed-A | 22.4% | 43.6% | 64.1% | 88.9% | 5.4% | 14.3% | 24.4% | 42.3% |
| E0-CodeRankEmbed-B | 33.7% | 57.0% | 76.6% | 94.7% | 11.1% | 25.0% | 34.6% | 57.0% |
| E0-CodeRankEmbed-B + SP | 38.7% | 62.6% | 83.9% | 96.4% | 12.9% | 27.6% | 39.6% | 63.3% |
| E0-CodeRankEmbed-B + F-ALL | 35.4% | 60.0% | 81.1% | 95.9% | 9.9% | 25.7% | 37.7% | 61.4% |
| E0-Qwen3-Emb-0.6B-A | 32.4% | 53.6% | 73.9% | 91.0% | 11.1% | 23.9% | 34.4% | 52.4% |
| E0-Qwen3-Emb-0.6B-B | 34.3% | 57.9% | 76.6% | 93.3% | 11.1% | 25.1% | 36.6% | 55.9% |
| E0-Qwen3-Emb-0.6B-B + SP | 38.9% | 61.3% | 81.7% | 96.7% | 13.7% | 28.9% | 39.9% | 63.0% |
| E0-Qwen3-Emb-0.6B-B + F-ALL | 35.4% | 60.0% | 77.7% | 95.4% | 9.7% | 26.0% | 38.7% | 58.9% |

### cal.com

N commits = 109, link pairs = 248; tests per commit mean 91 (min 66, max 100).

| ranker | @10 | @25 | @50 | @100 | 1% | 5% | 10% | 25% |
|---|---|---|---|---|---|---|---|---|
| SP (P2+S1) | 52.4% | 73.0% | 89.1% | 100.0% | 17.3% | 41.1% | 50.4% | 70.2% |
| S1 (BM25) | 47.6% | 72.6% | 89.5% | 100.0% | 14.9% | 34.3% | 46.0% | 70.6% |
| C2 | 52.4% | 69.8% | 82.7% | 100.0% | 14.5% | 39.5% | 50.8% | 68.5% |
| F-ALL (C2+SP) | 58.5% | 77.4% | 90.7% | 100.0% | 19.4% | 46.4% | 56.5% | 75.8% |
| RANDOM (20 draws) | 11.5% | 27.9% | 55.4% | 100.0% | 1.0% | 5.3% | 10.8% | 26.2% |
| E0-granite-small-r2-A | 58.9% | 74.6% | 86.3% | 100.0% | 23.4% | 45.6% | 58.9% | 73.4% |
| E0-granite-small-r2-B | 55.6% | 75.0% | 90.7% | 100.0% | 21.4% | 44.4% | 54.8% | 73.8% |
| E0-granite-small-r2-B + SP | 60.5% | 75.0% | 90.3% | 100.0% | 23.8% | 46.4% | 58.1% | 73.0% |
| E0-granite-small-r2-B + F-ALL | 65.7% | 79.0% | 91.1% | 100.0% | 20.2% | 47.6% | 64.1% | 77.8% |
| E0-CodeRankEmbed-A | 49.6% | 69.4% | 84.7% | 100.0% | 18.5% | 35.9% | 48.0% | 64.9% |
| E0-CodeRankEmbed-B | 60.9% | 72.6% | 87.5% | 100.0% | 22.6% | 47.2% | 59.7% | 71.0% |
| E0-CodeRankEmbed-B + SP | 60.5% | 74.2% | 87.9% | 100.0% | 23.0% | 48.0% | 58.5% | 73.4% |
| E0-CodeRankEmbed-B + F-ALL | 66.1% | 77.8% | 90.7% | 100.0% | 20.2% | 49.2% | 63.3% | 77.4% |
| E0-Qwen3-Emb-0.6B-A | 58.1% | 72.2% | 81.5% | 100.0% | 24.2% | 47.2% | 56.9% | 70.6% |
| E0-Qwen3-Emb-0.6B-B | 56.9% | 70.6% | 83.1% | 100.0% | 21.4% | 44.4% | 56.0% | 69.4% |
| E0-Qwen3-Emb-0.6B-B + SP | 57.7% | 71.0% | 86.3% | 100.0% | 22.2% | 47.2% | 56.0% | 69.4% |
| E0-Qwen3-Emb-0.6B-B + F-ALL | 61.7% | 73.8% | 89.5% | 100.0% | 23.8% | 49.2% | 59.3% | 73.0% |
| E1-granite-small-r2-A | 58.9% | 73.8% | 87.1% | 100.0% | 25.4% | 48.0% | 58.5% | 73.4% |
| E1-granite-small-r2-B | 59.3% | 77.0% | 87.1% | 100.0% | 23.0% | 48.4% | 57.3% | 75.4% |
| E1-granite-small-r2-B + SP | 62.5% | 75.4% | 88.7% | 100.0% | 21.8% | 48.4% | 61.3% | 73.8% |
| E1-granite-small-r2-B + F-ALL | 65.3% | 80.2% | 89.5% | 100.0% | 21.4% | 50.4% | 64.5% | 80.2% |
| E1-Qwen3-Emb-0.6B-A | 62.1% | 71.8% | 83.9% | 100.0% | 23.4% | 48.8% | 59.7% | 70.6% |
| E1-Qwen3-Emb-0.6B-B | 57.3% | 71.4% | 84.7% | 100.0% | 21.8% | 47.2% | 56.0% | 71.0% |
| E1-Qwen3-Emb-0.6B-B + SP | 58.1% | 75.0% | 85.9% | 100.0% | 24.2% | 46.8% | 56.5% | 74.2% |
| E1-Qwen3-Emb-0.6B-B + F-ALL | 61.3% | 77.4% | 89.1% | 100.0% | 23.0% | 50.8% | 60.9% | 76.6% |

### grafana

N commits = 130, link pairs = 325; tests per commit mean 223 (min 200, max 253).

| ranker | @10 | @25 | @50 | @100 | 1% | 5% | 10% | 25% |
|---|---|---|---|---|---|---|---|---|
| SP (P2+S1) | 39.1% | 53.8% | 64.3% | 82.5% | 22.5% | 42.2% | 52.6% | 67.7% |
| S1 (BM25) | 34.5% | 50.8% | 67.1% | 82.2% | 20.0% | 36.9% | 48.9% | 71.1% |
| C2 | 30.2% | 36.6% | 53.5% | 71.4% | 21.5% | 30.5% | 36.0% | 57.2% |
| F-ALL (C2+SP) | 35.1% | 48.3% | 67.1% | 86.8% | 24.3% | 37.8% | 47.1% | 70.8% |
| RANDOM (20 draws) | 4.3% | 11.2% | 22.3% | 44.5% | 1.5% | 5.2% | 10.3% | 25.1% |
| E0-granite-small-r2-A | 38.8% | 51.7% | 62.5% | 82.5% | 24.3% | 40.0% | 51.1% | 66.2% |
| E0-granite-small-r2-B | 40.9% | 53.8% | 62.5% | 79.7% | 29.2% | 42.8% | 52.9% | 64.9% |
| E0-granite-small-r2-B + SP | 45.8% | 57.2% | 68.3% | 83.1% | 29.5% | 47.1% | 55.7% | 70.8% |
| E0-granite-small-r2-B + F-ALL | 42.5% | 55.7% | 71.7% | 84.3% | 29.5% | 44.9% | 53.8% | 74.5% |
| E0-CodeRankEmbed-A | 38.8% | 50.5% | 62.8% | 79.7% | 26.8% | 40.6% | 50.2% | 65.5% |
| E0-CodeRankEmbed-B | 44.0% | 56.6% | 67.7% | 83.1% | 29.8% | 45.8% | 55.4% | 70.2% |
| E0-CodeRankEmbed-B + SP | 46.2% | 61.5% | 69.5% | 82.2% | 28.6% | 48.6% | 60.9% | 72.3% |
| E0-CodeRankEmbed-B + F-ALL | 44.3% | 59.7% | 73.5% | 85.2% | 28.9% | 45.5% | 57.8% | 76.0% |
| E0-Qwen3-Emb-0.6B-A | 42.2% | 52.3% | 64.3% | 81.5% | 30.2% | 43.4% | 51.4% | 67.1% |
| E0-Qwen3-Emb-0.6B-B | 42.8% | 54.2% | 66.2% | 79.1% | 29.2% | 44.9% | 52.9% | 68.6% |
| E0-Qwen3-Emb-0.6B-B + SP | 43.4% | 58.5% | 69.2% | 81.2% | 29.8% | 45.8% | 58.2% | 72.6% |
| E0-Qwen3-Emb-0.6B-B + F-ALL | 42.8% | 60.6% | 71.1% | 84.0% | 28.9% | 44.9% | 57.2% | 73.5% |
| E1-granite-small-r2-A | 41.5% | 55.4% | 66.8% | 84.3% | 28.6% | 43.4% | 53.5% | 69.2% |
| E1-granite-small-r2-B | 44.0% | 57.8% | 66.2% | 83.1% | 29.5% | 46.5% | 56.0% | 68.0% |
| E1-granite-small-r2-B + SP | 46.2% | 58.8% | 70.2% | 84.3% | 30.8% | 48.3% | 57.8% | 71.7% |
| E1-granite-small-r2-B + F-ALL | 43.4% | 57.5% | 73.8% | 85.8% | 29.5% | 45.5% | 55.7% | 76.9% |
| E1-Qwen3-Emb-0.6B-A | 45.8% | 56.3% | 69.8% | 84.9% | 31.4% | 48.0% | 55.7% | 72.6% |
| E1-Qwen3-Emb-0.6B-B | 45.2% | 56.9% | 68.9% | 81.8% | 32.3% | 47.4% | 56.3% | 70.8% |
| E1-Qwen3-Emb-0.6B-B + SP | 45.8% | 60.9% | 71.1% | 83.7% | 31.4% | 49.2% | 60.0% | 73.2% |
| E1-Qwen3-Emb-0.6B-B + F-ALL | 44.0% | 61.8% | 74.8% | 84.0% | 30.2% | 47.7% | 60.0% | 75.7% |

### discourse

N commits = 400, link pairs = 1050; tests per commit mean 627 (min 563, max 704).

| ranker | @10 | @25 | @50 | @100 | 1% | 5% | 10% | 25% |
|---|---|---|---|---|---|---|---|---|
| SP (P2+S1) | 43.3% | 55.1% | 61.8% | 69.2% | 38.4% | 58.4% | 65.0% | 76.4% |
| S1 (BM25) | 36.9% | 45.9% | 53.2% | 62.1% | 33.4% | 49.5% | 56.7% | 71.3% |
| C2 | 35.6% | 42.7% | 48.7% | 56.8% | 32.0% | 44.7% | 52.4% | 65.3% |
| F-ALL (C2+SP) | 41.5% | 53.6% | 63.9% | 71.9% | 38.6% | 58.0% | 67.3% | 77.8% |
| RANDOM (20 draws) | 1.7% | 4.0% | 7.8% | 16.0% | 1.1% | 5.2% | 10.3% | 25.5% |
| E0-granite-small-r2-A | 47.9% | 57.9% | 66.1% | 74.9% | 43.1% | 61.8% | 70.0% | 81.8% |
| E0-granite-small-r2-B | 46.8% | 56.5% | 63.1% | 72.1% | 42.8% | 59.0% | 67.2% | 80.8% |
| E0-granite-small-r2-B + SP | 49.5% | 58.2% | 65.6% | 73.5% | 44.4% | 61.3% | 68.4% | 81.0% |
| E0-granite-small-r2-B + F-ALL | 49.5% | 59.4% | 65.8% | 75.4% | 45.0% | 62.4% | 69.4% | 81.9% |
| E0-CodeRankEmbed-A | 38.4% | 48.3% | 56.9% | 67.3% | 34.4% | 52.1% | 60.6% | 77.1% |
| E0-CodeRankEmbed-B | 46.9% | 56.5% | 62.9% | 72.2% | 43.5% | 59.4% | 66.3% | 79.7% |
| E0-CodeRankEmbed-B + SP | 48.8% | 58.4% | 65.0% | 72.8% | 44.2% | 61.2% | 68.2% | 80.4% |
| E0-CodeRankEmbed-B + F-ALL | 49.9% | 59.4% | 66.2% | 74.4% | 44.8% | 62.1% | 69.8% | 80.7% |
| E0-Qwen3-Emb-0.6B-A | 49.1% | 58.1% | 65.8% | 74.4% | 44.5% | 61.8% | 69.4% | 80.9% |
| E0-Qwen3-Emb-0.6B-B | 48.4% | 57.7% | 65.3% | 73.0% | 44.6% | 60.6% | 68.7% | 80.7% |
| E0-Qwen3-Emb-0.6B-B + SP | 49.9% | 59.3% | 66.0% | 73.9% | 45.8% | 62.2% | 68.7% | 80.4% |
| E0-Qwen3-Emb-0.6B-B + F-ALL | 49.6% | 60.5% | 66.6% | 75.8% | 45.0% | 62.9% | 70.2% | 81.0% |
| E1-granite-small-r2-A | 49.0% | 58.6% | 65.7% | 72.8% | 44.8% | 61.7% | 68.6% | 78.0% |
| E1-granite-small-r2-B | 47.6% | 57.5% | 64.1% | 73.2% | 43.9% | 60.7% | 68.0% | 79.0% |
| E1-granite-small-r2-B + SP | 49.6% | 58.9% | 65.8% | 73.5% | 44.9% | 61.9% | 69.0% | 80.5% |
| E1-granite-small-r2-B + F-ALL | 50.3% | 60.6% | 66.7% | 74.9% | 45.3% | 62.9% | 70.3% | 80.9% |
| E1-Qwen3-Emb-0.6B-A | 51.2% | 59.9% | 66.2% | 74.2% | 46.7% | 62.9% | 69.7% | 79.6% |
| E1-Qwen3-Emb-0.6B-B | 49.6% | 59.2% | 65.6% | 73.3% | 45.4% | 61.0% | 69.0% | 79.2% |
| E1-Qwen3-Emb-0.6B-B + SP | 51.0% | 59.8% | 66.4% | 73.3% | 46.0% | 62.3% | 69.0% | 79.5% |
| E1-Qwen3-Emb-0.6B-B + F-ALL | 50.3% | 60.9% | 67.0% | 75.6% | 45.7% | 63.5% | 70.2% | 80.8% |

### next.js

N commits = 307, link pairs = 777; tests per commit mean 1984 (min 1841, max 2690).

| ranker | @10 | @25 | @50 | @100 | 1% | 5% | 10% | 25% |
|---|---|---|---|---|---|---|---|---|
| SP (P2+S1) | 32.8% | 41.6% | 47.6% | 54.7% | 38.7% | 54.8% | 63.7% | 76.1% |
| S1 (BM25) | 33.5% | 41.7% | 49.0% | 54.8% | 40.0% | 55.2% | 62.7% | 75.2% |
| C2 | 29.9% | 34.6% | 39.0% | 43.6% | 33.8% | 43.5% | 48.5% | 58.8% |
| F-ALL (C2+SP) | 35.5% | 42.7% | 51.6% | 57.3% | 40.8% | 57.3% | 64.5% | 76.4% |
| RANDOM (20 draws) | 0.5% | 1.2% | 2.4% | 4.8% | 1.0% | 4.9% | 10.0% | 25.3% |
| E0-granite-small-r2-A | 32.9% | 38.7% | 44.8% | 53.5% | 37.2% | 53.3% | 63.2% | 76.8% |
| E0-granite-small-r2-B | 34.7% | 42.7% | 50.7% | 57.1% | 41.2% | 57.0% | 63.8% | 76.3% |
| E0-granite-small-r2-B + SP | 39.8% | 47.6% | 52.5% | 59.6% | 45.7% | 60.0% | 68.3% | 80.7% |
| E0-granite-small-r2-B + F-ALL | 41.3% | 48.1% | 55.0% | 60.9% | 46.8% | 60.9% | 68.9% | 80.4% |
| E0-CodeRankEmbed-A | 27.4% | 35.5% | 41.8% | 51.6% | 33.2% | 52.0% | 62.4% | 77.5% |
| E0-CodeRankEmbed-B | 35.3% | 42.6% | 49.0% | 56.2% | 41.1% | 56.5% | 66.8% | 81.7% |
| E0-CodeRankEmbed-B + SP | 39.0% | 47.6% | 53.0% | 59.6% | 45.6% | 59.5% | 68.6% | 83.7% |
| E0-CodeRankEmbed-B + F-ALL | 40.9% | 48.4% | 54.4% | 60.2% | 46.8% | 60.7% | 68.6% | 83.7% |
| E0-Qwen3-Emb-0.6B-A | 36.2% | 44.4% | 51.7% | 59.2% | 43.0% | 59.5% | 68.2% | 80.3% |
| E0-Qwen3-Emb-0.6B-B | 35.8% | 45.8% | 51.6% | 59.7% | 43.6% | 60.2% | 69.4% | 81.7% |
| E0-Qwen3-Emb-0.6B-B + SP | 40.0% | 49.2% | 54.6% | 61.4% | 47.0% | 61.6% | 70.8% | 84.4% |
| E0-Qwen3-Emb-0.6B-B + F-ALL | 42.1% | 50.8% | 56.8% | 62.8% | 49.4% | 62.8% | 71.9% | 84.3% |
| E1-granite-small-r2-A | 36.3% | 42.7% | 49.0% | 57.3% | 41.1% | 57.3% | 64.9% | 78.8% |
| E1-granite-small-r2-B | 34.4% | 42.3% | 48.4% | 55.7% | 41.2% | 55.9% | 64.4% | 78.0% |
| E1-granite-small-r2-B + SP | 39.9% | 47.5% | 52.9% | 59.1% | 45.3% | 59.3% | 67.1% | 79.8% |
| E1-granite-small-r2-B + F-ALL | 41.2% | 49.5% | 55.5% | 60.2% | 48.5% | 60.2% | 68.1% | 80.2% |
| E1-Qwen3-Emb-0.6B-A | 40.2% | 46.6% | 54.1% | 60.9% | 45.4% | 61.3% | 68.0% | 79.4% |
| E1-Qwen3-Emb-0.6B-B | 37.2% | 44.5% | 51.2% | 59.8% | 42.7% | 60.1% | 68.0% | 80.3% |
| E1-Qwen3-Emb-0.6B-B + SP | 39.9% | 48.5% | 54.3% | 60.5% | 46.8% | 60.5% | 70.5% | 83.5% |
| E1-Qwen3-Emb-0.6B-B + F-ALL | 42.6% | 50.8% | 56.9% | 61.4% | 49.4% | 61.8% | 71.2% | 83.5% |

### rust

N commits = 100, link pairs = 1695; tests per commit mean 20776 (min 20556, max 20949).

| ranker | @10 | @25 | @50 | @100 | 1% | 5% | 10% | 25% |
|---|---|---|---|---|---|---|---|---|
| SP (P2+S1) | 3.1% | 5.4% | 7.8% | 11.2% | 15.6% | 32.2% | 44.4% | 67.4% |
| S1 (BM25) | 4.2% | 6.7% | 9.1% | 12.5% | 17.0% | 34.2% | 44.8% | 66.0% |
| C2 | 1.7% | 2.4% | 4.0% | 5.5% | 9.4% | 20.4% | 28.4% | 42.7% |
| F-ALL (C2+SP) | 4.3% | 6.0% | 8.4% | 11.4% | 16.3% | 33.5% | 43.7% | 64.8% |
| RANDOM (20 draws) | 0.1% | 0.1% | 0.2% | 0.5% | 1.0% | 5.1% | 9.8% | 24.7% |
| E0-granite-small-r2-A | 1.2% | 2.1% | 3.0% | 5.0% | 7.5% | 21.5% | 31.3% | 51.9% |
| E0-granite-small-r2-B | 3.4% | 5.3% | 6.7% | 9.0% | 13.3% | 28.3% | 36.7% | 53.6% |
| E0-granite-small-r2-B + SP | 5.3% | 7.8% | 9.7% | 12.9% | 18.1% | 35.2% | 46.3% | 65.2% |
| E0-granite-small-r2-B + F-ALL | 6.0% | 8.6% | 10.6% | 13.7% | 18.1% | 37.2% | 47.8% | 66.3% |
| E0-CodeRankEmbed-A | 0.9% | 1.7% | 2.2% | 3.2% | 4.9% | 14.9% | 23.2% | 41.9% |
| E0-CodeRankEmbed-B | 4.1% | 6.7% | 9.1% | 12.5% | 17.1% | 28.9% | 37.0% | 52.5% |
| E0-CodeRankEmbed-B + SP | 5.7% | 8.7% | 12.0% | 15.2% | 19.6% | 36.5% | 47.2% | 64.8% |
| E0-CodeRankEmbed-B + F-ALL | 5.3% | 9.5% | 12.4% | 16.7% | 21.0% | 38.6% | 48.4% | 66.2% |
| E0-Qwen3-Emb-0.6B-A | 3.9% | 5.3% | 7.4% | 9.4% | 13.1% | 25.5% | 35.0% | 54.3% |
| E0-Qwen3-Emb-0.6B-B | 6.0% | 9.4% | 12.2% | 16.1% | 21.5% | 35.3% | 46.1% | 62.7% |
| E0-Qwen3-Emb-0.6B-B + SP | 6.3% | 10.9% | 13.9% | 17.3% | 22.7% | 40.0% | 51.2% | 71.2% |
| E0-Qwen3-Emb-0.6B-B + F-ALL | 6.5% | 11.2% | 14.5% | 18.1% | 23.7% | 41.8% | 51.7% | 70.3% |
| E1-granite-small-r2-A | 2.8% | 4.8% | 6.3% | 8.0% | 10.9% | 25.0% | 35.1% | 53.1% |
| E1-granite-small-r2-B | 6.0% | 8.7% | 11.2% | 13.5% | 17.2% | 32.7% | 40.4% | 54.3% |
| E1-granite-small-r2-B + SP | 6.9% | 9.9% | 13.0% | 16.9% | 21.1% | 37.8% | 48.8% | 66.8% |
| E1-granite-small-r2-B + F-ALL | 6.8% | 10.7% | 14.0% | 17.6% | 21.9% | 39.9% | 49.6% | 67.6% |
| E1-Qwen3-Emb-0.6B-A | 4.2% | 5.9% | 8.2% | 11.4% | 15.6% | 29.3% | 40.6% | 57.3% |
| E1-Qwen3-Emb-0.6B-B | 7.3% | 11.2% | 15.1% | 19.6% | 24.5% | 36.5% | 45.5% | 60.2% |
| E1-Qwen3-Emb-0.6B-B + SP | 7.6% | 12.2% | 16.0% | 19.9% | 26.0% | 41.6% | 52.3% | 70.6% |
| E1-Qwen3-Emb-0.6B-B + F-ALL | 6.8% | 12.8% | 16.5% | 21.7% | 27.2% | 43.7% | 53.7% | 71.2% |
