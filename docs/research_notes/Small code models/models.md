# Small open-weight models for code retrieval / understanding (research notes, 2026-12-11)

Method: HF model cards and arXiv pages fetched 2026-12-11. Many cards do not state a release date; where so, the paper date is given and marked "(paper date)". Tags: [CARD] = vendor model card, [PAPER] = the model's own paper (still the vendor), [INDEP] = independent paper/leaderboard (none confirmed in this pass), [BLOG] = vendor blog, [SEC] = secondary blog (unverified).
IMPORTANT: "CoIR" and "MTEB(Code)" numbers are not comparable across rows. CoIR 10-task average, the MTEB(Code) suite, and CoIR subtasks all appear below, and several vendors train on CoIR train splits. I did NOT open the MTEB or CoIR leaderboard tables directly (only search snippets), so no leaderboard numbers are included. Verify there before committing.

## 1. Embedding models (bi-encoders)

| Model | Released | Params | Ctx | License (commercial?) | Code-retrieval numbers (source) | CPU formats / notes |
|---|---|---|---|---|---|---|
| nomic-ai/CodeRankEmbed | paper Dec 1 2024 (arXiv 2412.01007) | 137M | 8192 | MIT (yes) | CoIR NDCG@10 60.1; CSN MRR 77.9 [CARD]. Potion cards cite 59.14 CoIR avg and CosQA 35.92 [CARD, third party-ish: Minish]. | trust_remote_code required (nomic_bert). Query prefix "Represent this query for searching relevant code". InfoNCE on CoRNStack (21M), init from Arctic-Embed-M-Long. No ONNX/GGUF on card; 17 quantized derivatives, 10 finetunes. |
| jinaai/jina-code-embeddings-0.5b | paper Aug 29 2025 (arXiv 2508.21290) | ~494M (Qwen2.5-Coder-0.5B backbone) | 32768 | CC-BY-NC-4.0 (NO commercial) [CARD] | MTEB-Code avg 78.72, "overall" 78.41 [PAPER]; paper table does not list CoIR separately | last-token pooling, MRL to 64-512 dims, 5 task prefixes; no remote code flagged; 3 quantized variants. Trained 1500 steps, bs 512, 4xA100 8.3h [PAPER] -> shows recipe is cheap. |
| jina-code-embeddings-1.5b | same | ~1.54B | 32768 | CC-BY-NC-4.0 (search snippet says NC; not fetched card) | MTEB-Code avg 78.94 [PAPER] | above 1B cap; reference only |
| Qwen/Qwen3-Embedding-0.6B | paper Jun 5 2025 (arXiv 2506.05176) | 0.6B (28 layers) | 32K | Apache-2.0 (yes) | MTEB(Code) mean 75.41; COIR-CodeSearchNet 84.69 [PAPER]; jina paper reports 74.69 MTEB-Code for it [PAPER, third-party run] | MRL 32-1024 dims; instruction-aware; sentence-transformers + TEI; 291 community quants (GGUF exists via community); 381 finetunes; Qwen3-0.6B-Base init |
| google/embeddinggemma-300m | paper Sep 24 2025 | ~300M | 2048 | Gemma license, GATED (commercial allowed under terms) | MTEB(Code, v1) mean 68.76 @768d; 68.48@512; 66.74@256; 62.96@128; QAT Q4_0 67.99, Q8_0 68.70 [CARD] | QAT quantized checkpoints, 328 quantized derivatives; no fp16 (use fp32/bf16); MRL |
| ibm-granite/granite-embedding-small-english-r2 | Aug 15 2025 | 47M | 8192 | Apache-2.0 (yes) | CoIR avg 53.8 [CARD] (53.4 in another table) | 199 docs/s on H100 [CARD]; no ONNX mentioned; general text model with code in training; smallest credible transformer option |
| codesage/codesage-small-v2 | v1 paper Feb 2024 (v2 date not on card) | ~130M | not stated | Apache-2.0 | NL2Code avg 64.41, Code2Code avg 38.13 [CARD] (different benchmark from CoIR) | trust_remote_code required; must append EOS to inputs; MRL |
| jinaai/jina-embeddings-v2-base-code | paper Oct 30 2023 | 161M | 8192 (ALiBi) | Apache-2.0 | none on card | trust_remote_code; tagged ONNX-compatible. Older; superseded by above |
| BAAI/bge-small-en-v1.5 (general) | 2023 | 33.4M | 512 | MIT | no code benchmark on card; MTEB avg 62.17 [CARD] | ONNX file in repo; FlagEmbedding fine-tune recipes + hard-negative advice. Good tiny general baseline, untested on code here |
| BAAI/bge-code-v1 | paper May 19 2025 | ~2B | 4096 seen in example | Apache-2.0 | CoIR avg 81.77 [CARD] | too big for CPU-in-seconds; reference point |
| codefuse-ai/F2LLM-v2 family (80M, 160M, 330M, 0.6B ... 14B) | paper Mar 2026 (arXiv 2603.19223) | 80M-14B; smallest three pruned from 0.6B | n/a | Apache-2.0 | card only has chart; papr blog cites F2LLM-v2-0.6B CoIR 77.66 [BLOG, taken from MTEB results repo submission] | Training data (60M), code and checkpoints released; ONNX community conversions exist (onnx-community/F2LLM-v2-0.6B-ONNX; 80M ONNX by a third party). Not code-specialised but strong on MTEB Code per third-party card claims; worth a look at 80M/160M |
| papr-ai/papr-embed-code-1-0.6b (and 4b) | Oct 28 2026 | 0.6B | n/a | Apache-2.0 | CoIR 77.16 nDCG@10 (4B claimed 80.13) [BLOG, self-run]. Blog admits 0.6B was trained on train splits of all 10 CoIR tasks, so not zero-shot | vendor claim only, no independent confirmation found; treat with caution (contamination of CoIR) |
| Voyage / OpenAI (reference only, not open-weight) | | | | | voyage-code-3 MTEB-Code 79.84, gemini-embedding-001 76.48 [jina PAPER table] | |

Not verified in this pass: nomic-embed-code (7B, too large), SFR-Embedding-Code-400M_R (CodeXEmbed paper arXiv 2411.12644; 400M, license not checked, likely non-commercial), BGE-M3, GTE, E5 small code numbers, Granite embedding R2 "english-r2 base/ small ONNX".

## 2. Rerankers (cross-encoders / LLM rerankers)

| Model | Released | Params | Ctx | License | Numbers | Notes |
|---|---|---|---|---|---|---|
| Qwen/Qwen3-Reranker-0.6B | paper Jun 5 2025 | 0.6B | 32K | Apache-2.0 | MTEB-Code 73.42 (reranking top-100 from Qwen3-Embedding-0.6B); CoIR-CodeSearchNet 85.09 [CARD/PAPER] (note embedding alone gets 75.41, so reranker slightly LOWER on MTEB-Code in this setup) | sentence-transformers CrossEncoder supported; yes/no logit scoring; transformers>=4.51; 97 community quants; instruction recommended (+1-5%). Cost: 0.6B decoder per (query,doc) pair; ~100 pairs of diff+test text on CPU is likely tens of seconds (no published CPU latency found) |
| BAAI/bge-reranker-v2-m3 | papers Dec 2023/Feb 2024 | 0.6B (XLM-R-large-ish) | 512 used in examples | Apache-2.0 | no numbers in text (charts only); no code benchmark | FlagEmbedding fine-tune format (query,pos,neg); fp16 option |
| mixedbread-ai/mxbai-rerank-base-v2 | paper Jun 4 2025 (ProRank) | 0.5B (Qwen2.5-based) | long (unspecified) | Apache-2.0 | BEIR 55.57; "Code Search" 31.73 (large 32.05); A100 latency 0.67s (base) [CARD] | RL-trained (GRPO); fine-tuning via custom code |
| jinaai/jina-reranker-v3 | paper Sep 29 2025 | 0.6B | 131K | CC-BY-NC-4.0 (NO commercial) | BEIR 61.94; CoIR 70.64 [CARD] | listwise (up to 64 docs per pass); GGUF and MLX exist |
| jinaai/jina-reranker-v3.5 | paper Jul 20 2026 (arXiv 2607.18152) | 0.6B | 131K | CC-BY-NC-4.0 | BEIR 63.20; RTEB 70.95; no CoIR on card | GGUF available; 1.22-1.56x faster than v3 on A100 |
| bge-reranker-base/small, ms-marco MiniLM cross-encoders | not fetched | 22-278M | 512 | mostly Apache/MIT | not checked | cheapest cross-encoders, general text, easiest to fine-tune with sentence-transformers CrossEncoder; no code numbers gathered |

No code-specific reranker was found in this pass.

## 3. Static / distilled embeddings

| Model | Params | License | Numbers | Notes |
|---|---|---|---|---|
| minishlab/potion-code-16M | 16M, 256d, ~62.5k vocab | MIT | CoIR avg 37.05 vs CodeRankEmbed 59.14 vs BM25 42.31; CosQA 21.37; CSN 42.99; StackOverflow 57.47; Text2SQL 43.34; AppsRetrieval 3.97 [CARD, Minish] | distilled from CodeRankEmbed via Model2Vec, + Tokenlearn + MNRL; 6 languages |
| minishlab/potion-code-16M-v2 | 16.2M, 256d, ~63.5k vocab | MIT | CoIR avg 39.08; +BM25 hybrid (RRF) 43.36; BM25 42.31; CosQA 24.36 (CodeRankEmbed 35.92, BM25 18.75) [CARD] | successor; ~43k code tokens added; pipeline `train.py` published (distill -> tokenlearn -> contrastive). No throughput numbers on card ("orders of magnitude faster") |

Takeaway: static code embeddings BELOW BM25 alone on CoIR avg (39.08 vs 42.31); useful as a very cheap hybrid component (43.36) or as a trainable static model; the model2vec/sentence-transformers StaticEmbedding path supports per-repo training on CPU. Other static models (potion-base, static-retrieval-mrl) not checked.

## 4. Small generative code LLMs (<=3B)

| Model | Released | Params | Ctx | License | Published numbers | Notes |
|---|---|---|---|---|---|---|
| Qwen2.5-Coder-0.5B | Nov 12 2024 (blog) | 0.49B | 32K | Apache-2.0 | base: HumanEval 28.0, HE+ 23.8, MBPP 52.9, MBPP+ 47.1, MBPP-3shot 40.4 [PAPER arXiv 2409.12186 Table 5, extractor flagged column order inferred] | 65+ community quants; the backbone of jina-code-embeddings-0.5b |
| Qwen2.5-Coder-1.5B | same | 1.54B | 32K | Apache-2.0 | HE 43.9, HE+ 36.6, MBPP 69.2, MBPP+ 58.6, MBPP-3shot 59.2 [PAPER] | 65 quantized variants listed on card |
| Qwen2.5-Coder-3B | same | 3.09B | 32K | Qwen Research license (NOT Apache; check commercial terms) | HE 52.4, HE+ 42.7, MBPP 72.2, MBPP+ 61.4, 3-shot 65.2 [PAPER] | |
| DeepSeek-Coder-1.3B-base | 2023 | 1.3B | 16K | DeepSeek Model License (commercial use permitted) | HE 34.8, HE+ 26.8, MBPP 55.6, MBPP+ 46.9 [as tabulated in Qwen2.5-Coder paper] | older |
| StarCoder2-3B | 2024 | 3B | | BigCode OpenRAIL-M | HE 31.7, HE+ 27.4, MBPP 60.2, MBPP+ 49.1 [Qwen2.5-Coder paper] | older |
| Granite-4.0-H-Micro | Oct 2 2025 | 3B | 128K | Apache-2.0 | HumanEval 81 (HE+ 75), MBPP 73 (MBPP+ 64) pass@1 [CARD, instruct model] | hybrid Mamba/transformer; ~30 quants; HF Jobs/TRL fine-tune example |
| SmolLM3-3B | 2025 (collection updated Oct 9 2025) | 3B | 64K (128K YaRN) | Apache-2.0 | LiveCodeBench v4 15.2 no-think / 30.0 think; base HumanEval+ 30.48, MBPP+ 52.91 [CARD] | ONNX/llama.cpp/MLX listed |
| Qwen3-1.7B | paper May 14 2025 | 1.7B | 32K | Apache-2.0 | no code numbers on card; SmolLM3 card lists LCB v4 15.0 (no think) / 34.4 (think) [CARD of SmolLM3] | general model, 634 quants |
| Gemma-3-270M | Gemma 3 report Mar 25 2025 | 270M | 32K | Gemma license, GATED | no code numbers (1B IT: HumanEval 41.5, MBPP 35.2 [CARD of 270M page]) | too weak for code; fine-tuning-for-task model |

Not found in this pass: any Qwen3-Coder variant at <=3B (only large MoE known to me; not verified), Phi small (Phi-4-mini 3.8B > cap), any 2026 sub-3B code-specific model with an official card. Search snippets mention Granite 4.1 3B, Ministral 3 3B, Jamba Reasoning 3B (July 2026, [SEC], no code numbers) - not verified.

## Recommendations

Uncertainty: no latency was measured; no independent leaderboard table was read; the test-selection task (diff -> test) is unlike NL->code retrieval, so benchmark ranks are weak evidence. Plan an in-house dev-set bake-off.

### (a) Zero-shot, CPU, seconds over 2k-20k test documents
- Embeddings: (1) CodeRankEmbed 137M (MIT, best-documented small code-specific model; remote code needed; 8k ctx); (2) Qwen3-Embedding-0.6B (Apache, MTEB-Code 75.41 [PAPER], 32K ctx, MRL for small indexes; ~4x params so slower to index but indexing is offline); (3) granite-embedding-small-english-r2 47M (Apache, 8k, fastest transformer; CoIR 53.8 [CARD]). jina-code-embeddings-0.5b has the best self-reported code scores (78.72) but is non-commercial. Query-side encoding is only one diff per run, so even 0.6B models are fine; the corpus is embedded ahead of time.
- Cheap baseline/hybrid: BM25 plus potion-code-16M-v2 (hybrid 43.36 vs BM25 42.31 on CoIR [CARD]); BM25 is a strong baseline that static embeddings barely beat.
- Rerankers: Qwen3-Reranker-0.6B (Apache) is the only permissively licensed 0.6B with code-relevant evidence; its reranking numbers on MTEB-Code were not above the embedder alone, so expect modest gains; budget ~100 pairs on CPU as unmeasured. jina-reranker-v3/3.5 stronger on CoIR (70.64) but non-commercial.
- Generative rung: Qwen2.5-Coder-1.5B (Apache, 32K) or Granite-4.0-H-Micro (Apache, 128K); Qwen2.5-Coder-3B is under a research license.

### (b) Per-repo fine-tuning on a few thousand (diff, test) pairs, 8 GB GPU
- CodeRankEmbed 137M: full fine-tune or LoRA fits easily; sentence-transformers with MNRL + hard negatives; remote-code model is a friction point.
- Qwen3-Embedding-0.6B: LoRA in bf16 fits 8 GB at short sequence length (~512); Apache; jina's recipe (1500 steps, seq 512) shows small contrastive runs suffice. Qwen2.5-Coder-0.5B-based jina model uses the same recipe but is NC.
- granite-embedding-small-english-r2 (47M) or bge-small-en-v1.5 (33M, documented FlagEmbedding fine-tune with hard-negative guidance): cheapest, full fine-tune possible on CPU-ish budgets. Static potion/StaticEmbedding models can be trained on CPU in minutes.
- Reranker fine-tune: Qwen3-Reranker-0.6B via LoRA or a small cross-encoder (bge-reranker) via sentence-transformers CrossEncoder.
- Unverified: actual fine-tuning gains on diff->test pairs, VRAM numbers, license of SFR-Embedding-Code-400M_R, papr and F2LLM-v2 independent scores.

## Sources
- https://huggingface.co/nomic-ai/CodeRankEmbed ; https://arxiv.org/abs/2412.01007
- https://huggingface.co/jinaai/jina-code-embeddings-0.5b ; https://arxiv.org/html/2508.21290
- https://huggingface.co/Qwen/Qwen3-Embedding-0.6B ; https://huggingface.co/Qwen/Qwen3-Reranker-0.6B ; https://arxiv.org/html/2506.05176
- https://huggingface.co/google/embeddinggemma-300m
- https://huggingface.co/ibm-granite/granite-embedding-small-english-r2
- https://huggingface.co/codesage/codesage-small-v2 ; https://huggingface.co/jinaai/jina-embeddings-v2-base-code
- https://huggingface.co/BAAI/bge-code-v1 ; https://huggingface.co/BAAI/bge-small-en-v1.5 ; https://huggingface.co/BAAI/bge-reranker-v2-m3
- https://huggingface.co/minishlab/potion-code-16M ; https://huggingface.co/minishlab/potion-code-16M-v2
- https://huggingface.co/jinaai/jina-reranker-v3 ; https://huggingface.co/jinaai/jina-reranker-v3.5 ; https://huggingface.co/mixedbread-ai/mxbai-rerank-base-v2
- https://huggingface.co/codefuse-ai/F2LLM-v2-160M ; https://arxiv.org/abs/2603.19223
- https://www.papr.ai/blog/introducing-papr-embed-schema-native
- https://arxiv.org/html/2409.12186v3 ; https://qwenlm.github.io/blog/qwen2.5-coder-family/
- https://huggingface.co/ibm-granite/granite-4.0-h-micro ; https://huggingface.co/HuggingFaceTB/SmolLM3-3B ; https://huggingface.co/Qwen/Qwen3-1.7B ; https://huggingface.co/google/gemma-3-270m ; https://huggingface.co/deepseek-ai/deepseek-coder-1.3b-base
- CoIR: https://arxiv.org/abs/2407.02883 ; https://archersama.github.io/coir
