# LLM-era and code-graph approaches to change-impact analysis and test selection (2015–2026)

Scope note: research done 2026-12-10. "Peer-reviewed" means a conference/journal venue was confirmed on a page I read; otherwise the item is marked as a preprint, a model card or a vendor claim. Where I only saw a search-engine snippet and could not open the paper, the item is marked "(snippet only)". Numbers are copied as published, with dataset and setting.

## 1. Lexical IR (BM25) for change-to-test matching: what the test-prioritization studies measured

### Takeaway
In the only large real-failure study, BM25 over diff-vs-test text beat coverage-based prioritization and beat TF-IDF, LSI and LDA. It was best when combined with test duration and failure history. The query design (how much file context goes into the query) mattered as much as the choice of retrieval model. None of these studies tested embeddings or browser/end-to-end tests.

### Cited Findings
- **Peng, Shi, Zhang, "Empirically Revisiting and Enhancing IR-Based Test-Case Prioritization", ISSTA 2020 (peer-reviewed).**
  - Dataset: 2,980 Travis CI jobs from 2,042 builds across 123 open-source Maven Java projects, with 6,618 real test failures. The coverage-based baselines could only be rebuilt for 565 jobs across 49 projects. — [Peng et al. PDF](https://par.nsf.gov/servlets/purl/10175526)
  - Method: the program change is the query and the tests are the documents. Four retrieval models were compared: TF-IDF, BM25, LSI and LDA. "BM25 model has both the highest mean and median APFD, and over 60% of the projects in our evaluation have the best results when using BM25." — [Peng et al.](https://par.nsf.gov/servlets/purl/10175526)
  - Query context (BM25, Hightoken preprocessing; Table 2), mean / median APFD:
    - 0 lines of context: 0.697 / 0.788
    - 5 lines: 0.717 / 0.802
    - whole changed file: 0.752 / 0.844
    - Mean number of tied scores fell from 35.3 (0 lines) to 5.3 (whole file). "When the length of the query is small, the IR scores … tend to be identical (usually 0), so the prioritization barely changes the ordering." — [Peng et al.](https://par.nsf.gov/servlets/purl/10175526)
  - Preprocessing (Table 1), mean APFD:
    - Low (raw text): 0.696
    - Lowtoken (identifier splitting): 0.755
    - High (extracted identifiers): 0.737
    - Hightoken: 0.752
    - Identifier splitting cut the data-object vocabulary by 83.2%. — [Peng et al.](https://par.nsf.gov/servlets/purl/10175526)
  - Conclusion: "IR-based TCP is significantly better than traditional coverage-based techniques, and its effectiveness is close to that of the cost-only technique when evaluated by APFDc". Hybrids that add historical failure frequency and execution time "significantly outperform all the non-hybrid techniques". Flaky tests have "a substantial impact": IR does better on non-flaky failures only, and the hybrid CCHIR is "quite robust" to flakiness. — [Peng et al.](https://par.nsf.gov/servlets/purl/10175526)
  - Background cited in the paper: Chen et al. (FSE 2018) found that cost-cognizant additional coverage prioritization beat the cost-only technique on only 54.0% of projects, and its mean APFDc was just 3.0% higher. — [Peng et al.](https://par.nsf.gov/servlets/purl/10175526)
  - I could not extract Peng's RQ2/RQ3 tables (IR vs coverage, hybrid APFDc values) from the PDF. Only the textual conclusions above are verified.
- **Saha, Zhang, Khurshid, Perry, REPiR, ICSE 2015 (peer-reviewed).** The diff between versions is the query and tests are the documents, using the Indri toolkit with no dynamic profiling or static analysis. It "performs better than existing (dynamic or static) techniques for the majority of subject systems" on 8 Java projects. — [aminer record](https://www.aminer.org/pub/5736970f6e3b12023e608ae0/an-information-retrieval-approach-for-regression-test-prioritization-based-on-program-changes) (snippet only). Peng et al. note that REPiR was evaluated on only 24 manually constructed version pairs and with APFD only. — [Peng et al.](https://par.nsf.gov/servlets/purl/10175526)
- **Mattis & Hirschfeld, "Lightweight Lexical Test Prioritization for Immediate Feedback", The Art, Science, and Engineering of Programming 4(3), 2020 (peer-reviewed).** Python, 4 open-source projects, faults generated from version history. Reports "large improvements over untreated and random test orders" and notes that "obtaining and updating coverage data is costly". — [arXiv 2002.06213](https://arxiv.org/abs/2002.06213). As summarised by Peng et al., their predictive lexical model beat BM25 on APFD (seeded mutants and faults) but "does not outperform BM25 when time to first failure is considered". — [Peng et al.](https://par.nsf.gov/servlets/purl/10175526)
- A replication of Kwon et al.'s IR-based prioritization (Minhas et al., arXiv 2204.06325, preprint) found it replicable for small and medium programs, but "mutation tools and mutant-generation strategies affected the results". — [arXiv 2204.06325](https://arxiv.org/abs/2204.06325)

### Inferences
- The evidence that BM25 works for change-to-test matching is real, but it comes from unit and integration tests in Java and Python, whose names and identifiers mirror the production classes they exercise. Browser and end-to-end tests talk in routes, UI labels and selectors. The shared vocabulary that makes BM25 work may be thinner there. No study measured this.
- Peng's result that hybrids win (IR plus failure history plus duration) is the strongest peer-reviewed signal for a budgeted selector: the lexical score is one feature, not the whole ranker.
- Short queries (diff hunks only) cause mass ties at score 0. A design should expand the query with whole-file or symbol context, or have a fallback for zero-overlap cases.

### Gaps
- No peer-reviewed study I found compares BM25 against dense embeddings for change-to-test prioritization specifically. The direct head-to-heads (below) are for issue-to-code localization and code search, not for selecting tests.
- Exact APFDc values for IR vs coverage vs hybrid (Peng RQ2/RQ3) were not extractable from the PDF available to me.

## 2. Embeddings vs BM25 in code retrieval and issue-to-code localization (the closest available evidence)

### Takeaway
On code-search benchmarks and SWE-bench file localization, a good code-tuned embedding model clearly beats BM25. Examples: CoIR average 29.79 for BM25 vs 50.90 for E5-base; SWE-bench Lite file Acc@5 61.68 for BM25 vs 84.67 for CodeRankEmbed. But BM25 beats weak or zero-shot embedders, wins on some tasks, and adds value in fusion. The BM25 baseline number also varies with the implementation.

### Cited Findings
- **CoIR benchmark (arXiv 2407.02883 v3, venue not confirmed on page), nDCG@10 averages (Table 3):**

  | Model | Size | CoIR avg |
  |---|---|---|
  | BM25 | – | 29.79 (lowest of all) |
  | Contriever | 110M | 36.40 |
  | GTE-Base | 110M | 36.75 |
  | UniXcoder | 123M | 37.33 |
  | BGE-M3 | 567M | 39.31 |
  | BGE-Base | 110M | 42.77 |
  | OpenAI-Ada-002 | – | 45.59 |
  | E5-base | 110M | 50.90 |
  | E5-Mistral | 7B | 55.18 |
  | Voyage-Code-002 | – | 56.26 |

  BM25 is still competitive on some tasks. It scores 54.32 on CodeFeedBack-ST (above Ada-002's 47.12) and 34.73 on CodeFeedBack-MT (above Ada-002's 17.74 and BGE-Base's 31.42). — [CoIR](https://arxiv.org/html/2407.02883v3)
- **Conflicting BM25 baseline.** The potion-code-16M model card, using MTEB ≥2.10 on the same CoIR tasks, reports a BM25 average of **42.31**, not 29.79. Some per-task scores: CodeFeedbackST 68.15, StackOverflow 70.26, Text2SQL 24.94. On that card, BM25 is above potion-code-16M (37.05) and well below CodeRankEmbed (59.14). — [potion-code-16M card](https://huggingface.co/minishlab/potion-code-16M/blob/main/README.md). A search snippet of a version of this card gave BM25 39.11 and a dense+BM25 hybrid 40.41 (snippet only; the page I fetched did not show hybrid numbers). The baseline depends on the BM25 implementation and tokenization, so cross-paper comparisons of "BM25 vs X" are not reliable.
- **LocAgent (Chen et al., arXiv 2503.09089 v2, Apr 2025; venue not confirmed on the page), SWE-bench Lite, file / function localization:**

  | Retriever | File Acc@1 | File Acc@5 | Function Acc@10 |
  |---|---|---|---|
  | BM25 | 38.69 | 61.68 | 36.86 |
  | E5-base-v2 | 49.64 | 80.29 | 51.09 |
  | Jina-Code-v2 | 43.43 | 80.29 | 52.19 |
  | CodeSage-large-v2 | 47.81 | 78.10 | 44.53 |
  | CodeRankEmbed | 52.55 | 84.67 | 58.76 |

  — [LocAgent](https://arxiv.org/html/2503.09089)
- Embedding-only retrieval was close to LLM pipelines at k=5 on SWE-bench Lite file Acc@5:
  - CodeRankEmbed (no LLM): 84.67
  - Agentless with Claude-3.5: 79.56
  - SWE-agent with Claude-3.5: 90.15
  - LocAgent with Claude-3.5: 94.16

  On Loc-Bench (the authors' newer, less contamination-prone set), file Acc@5:
  - CodeRankEmbed: 74.29
  - Agentless with Claude-3.5: 67.50
  - LocAgent with Claude-3.5: 83.39

  — [LocAgent](https://arxiv.org/html/2503.09089)
- **SpIDER (arXiv 2512.16956, preprint), function-level Recall@20:**

  | Method | SWE-bench Verified | SWE-PolyBench Python |
  |---|---|---|
  | BM25 | 0.38 | 0.31 |
  | BM25 + SpIDER graph expansion | 0.45 | 0.33 |
  | CodeSAGE-Small zero-shot | 0.21 | 0.21 |
  | SweRankEmbed-Small zero-shot | 0.54 | 0.42 |
  | SweRankEmbed-Small + SpIDER | 0.61 | 0.49 |
  | LocAgent | 0.54 | 0.49 |

  BM25 beat the zero-shot CodeSAGE-Small embedder, and graph expansion helped every retriever. — [SpIDER](https://arxiv.org/html/2512.16956v1)
- **CoRNStack (arXiv 2412.01007).** A code retriever plus reranker gave consistent gains in SWE-bench Lite file and function localization over the retriever alone. The authors note that GPT-4o beat their retriever on file localization, "possibly because the models were exposed to these codebases during training" (a contamination caveat). — [CoRNStack](https://arxiv.org/pdf/2412.01007) (snippet only)
- **SWE-Tester (arXiv 2601.13713, preprint, SWT-bench Verified, issue reproduction).** BM25 top-30 reaches 87.7% recall at 3.4% precision. Reranking the BM25 candidates with Qwen3-Embedding substantially improves recall at small K, and a 0.6B reranker reached up to 73.0% recall, "almost identically" to the 8B model. — [SWE-Tester](https://arxiv.org/pdf/2601.13713) (snippet only)
- **Hybrid fusion for code search.** "Scientific Code Search at Scale" (arXiv 2607.05443, preprint) reports MRR@10 / Recall@10:
  - BM25: .367 / .500
  - Hybrid-RRF (BM25 + embedding): .487 / .715
  - Hybrid-RRF + cross-encoder rerank: .528 / .720
  - The authors say documentation quality across communities affected performance more than the choice of retrieval method. — [arXiv 2607.05443](https://arxiv.org/pdf/2607.05443) (snippet only)
- The potion-code-16M card builds its hybrid with min-max score normalization and equal weighting (alpha = 0.5) of dense and BM25 scores. — [potion-code-16M card](https://huggingface.co/minishlab/potion-code-16M/blob/main/README.md)

### Inferences
- The owner's doubt about BM25 is supported for natural-language-to-code retrieval: good embedders beat it by about 20 points of Acc@5 on SWE-bench Lite. But the gap shrinks or reverses against weak or zero-shot embedders, and BM25 still contributes in fusion and as a high-recall first stage.
- For diff-to-test, both sides are code. That is closer to CoIR's code-to-code tasks (CodeTrans, CodeSearchNet-CCR), where BM25 is mid-pack rather than last. This is an inference, not a measured diff-to-test result.
- The safe design is lexical + dense fusion with a reranking or history stage. Evaluate on doodlebug's own development cases, because published baselines vary by up to 12 nDCG points just from implementation (29.79 vs 42.31).

### Gaps
- I found no study of embedding-based retrieval where the query is a code diff and the corpus is browser/end-to-end test files.
- No study I found on code-to-code retrieval reports hybrid RRF vs BM25 vs dense with confidence intervals. The hybrid numbers above are from preprints and model cards.

## 3. Code graphs and graph-based impact analysis (call graphs, repository graphs, GNNs)

### Takeaway
Repository graphs (file, class and function nodes with import, call and inherit edges) give consistent but modest gains: +4 to +6 points file localization and +2 to +3 points resolve rate on SWE-bench Lite. Graph expansion improves both BM25 and dense retrieval. The most on-point preprint (TDAD) shows that a static code–test dependency map cut agent-caused test regressions from 6.08% to 1.82% (N=100). Peer-reviewed GNN test-selection results with usable numbers were not found.

### Cited Findings
- **RepoGraph (ICLR 2025; [ICLR page](https://iclr.cc/virtual/2025/poster/28957)).** A line-level repository graph built with tree-sitter, Python only. — [RepoGraph](https://arxiv.org/html/2410.14684v2)
  - SWE-bench Lite resolve rate, without → with RepoGraph:
    - RAG (GPT-4): 2.67 → 5.33
    - Agentless (GPT-4o): 27.33 → 29.67
    - AutoCodeRover (GPT-4): 19.00 → 21.33
    - SWE-agent (GPT-4o): 18.33 → 20.33
  - File localization accuracy improved by +4.4 to +5.6 points (for example Agentless 68.7 → 74.3).
  - Cost rose by $0.04–$0.16 per issue.
  - More graph context hurt: Agentless resolve rate was 29.67 with 1-hop flattened context and 26.00 with 2-hop flattened.
  - The average graph had about 1,419 nodes and 26,392 edges.
- **LocAgent's graph.** Node types are directory, file, class and function; edge types are contain, import, invoke and inherit. Python only. Indexing "typically takes only a few seconds per codebase" (no exact figure). — [LocAgent](https://arxiv.org/html/2503.09089)
  - Cost per issue: $0.66 with Claude-3.5, $0.09 with fine-tuned Qwen2.5-32B, $0.05 with Qwen2.5-7B.
  - The fine-tuned 7B reached SWE-bench Lite file Acc@5 of 88.32. — [LocAgent](https://arxiv.org/html/2503.09089)
- **SpIDER** (graph-informed dense retrieval, preprint). Graph expansion improved function Recall@20 for every retriever, for example BM25 0.38 → 0.45 on SWE-bench Verified. LocAgent needed more than 50 hours on SWE-bench Verified, against under 2 hours for SpIDER. — [SpIDER](https://arxiv.org/html/2512.16956v1)
- **CodexGraph** (arXiv 2408.03910). Stores the repository in a graph database with a unified schema and lets an LLM query it. Evaluated on CrossCodeEval, SWE-bench and EvoCodeBench, with "competitive performance". I found no SWE-bench ablation numbers. — [CodexGraph](https://arxiv.org/pdf/2408.03910v1) (snippet only)
- **TDAD, "Test-Driven Agentic Development – Reducing Code Regressions in AI Coding Agents via Graph-Based Impact Analysis" (Alonso, Yovine, Braberman; arXiv 2603.17973, preprint).** — [TDAD](https://arxiv.org/html/2603.17973v2)
  - Graph: an AST-derived graph with File, Function, Class and Test nodes and CONTAINS, CALLS, IMPORTS, TESTS and INHERITS edges.
  - Test linking: by naming convention, then prefix matching with progressive truncation, then directory proximity.
  - Impact weights: Direct 0.95, Transitive 0.70, Coverage 0.80, Imports 0.50. Score = 0.7 × weight + 0.3 × confidence. Tests are tiered high / medium / low, with a cap of 50.
  - Delivery: a static `test_map.txt` plus a 20-line skill file, so the agent needs only grep and pytest at runtime.
  - SWE-bench Verified, 100 instances, Qwen3-Coder 30B:

    | Config | Test-level regression | P2P failures | Resolution |
    |---|---|---|---|
    | Vanilla | 6.08% | 562 / 9,245 | 31% |
    | TDD prompt only | 9.94% | 799 / 8,040 | 31% |
    | GraphRAG + TDD | 1.82% | 155 / 8,536 | 29% |

  - Plain TDD prompting therefore increased regressions.
  - Failure modes:
    - Empty-patch (abstention) rate rose from 14% to 26%.
    - Instance-level regression was 33.3% vs 30.2%.
    - Static analysis misses dynamic dispatch, monkey-patching and generated code.
  - Limits: N=100 and N=25, no significance tests, Python only.
- **Google, "Regression Test Selection at Scale" (2026, Google Research publication, venue not stated).** — [Google Research](https://research.google/pubs/regression-test-selection-at-scale-3/)
  - Method: a hybrid call graph selects candidate global-dependency tests, and an ML model trained on cheap graph structural features predicts which will fail.
  - Setting: 10 core libraries, average suite of 220,000 tests.
  - Result: a fixed budget of 2,000 tests per commit (about 0.9% of total execution cost) catches regressions for 40% of failing commits.
- **Zhang et al., "Comparing and Combining Analysis-Based and Learning-Based Regression Test Selection", AST 2022 (peer-reviewed).** Combines the two by using ML-based selection to choose a subset of the tests that analysis-based selection keeps. The ML features come from the dependency graph. — [par.nsf.gov](https://par.nsf.gov/biblio/10326760-comparing-combining-analysis-based-learning-based-regression-test-selection) (snippet only; no numbers verified)
- **GNN prioritization.** Sowmyadevi & Alphy (MethodsX, Dec 2025, peer-reviewed journal) use a GNN over a hybrid graph of static structure, execution traces and mutation coverage for test *prioritization*. — [PMC12808596](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC12808596/) (snippet only; no numbers verified)

### Inferences
- The graph evidence favours a cheap, precomputed static map from code to tests (TDAD, Google's hybrid call graph), not a graph database queried at selection time. That fits an offline, seconds-long selection path.
- For browser/end-to-end tests, the code→test edges a static AST graph can find (imports, calls) mostly do not exist: e2e tests reach the code through HTTP routes and the DOM. A graph for that case would need route/template/selector edges, or recorded coverage. This is an inference; no study covered e2e tests.
- RepoGraph's 2-hop result suggests that wider graph expansion adds noise. Keep expansion shallow and weighted, as TDAD's decay weights do.

### Gaps
- No quantitative peer-reviewed result for a GNN used for regression test *selection* was found.
- No published evaluation of LSP-, SCIP- or stack-graphs-based indexes for test selection or impact analysis was found. I did not gather sources on those tools themselves.
- Neither TDAD nor RepoGraph reports indexing time for graph construction.

## 4. LLM- and agent-based test selection (2023–2026)

### Takeaway
I found no peer-reviewed study in which an LLM reads a diff and selects or ranks an existing test suite, with measured recall, cost or hallucination rate. The evidence is indirect:
- agent localization accuracy and cost (Section 2),
- one preprint on graph-informed agent test verification (TDAD),
- preprints suggesting agents' own testing behaviour adds little or can cause harm.

### Cited Findings
- **LLM pipelines for localization reach high accuracy, at a cost.** On SWE-bench Lite file Acc@5, LocAgent with Claude-3.5 scored 94.16 against 84.67 for CodeRankEmbed alone. Cost per issue: $0.46 for MoatlessTools, $0.56–0.67 for SWE-agent, $0.79–0.83 for OpenHands and $0.66 for LocAgent with Claude. — [LocAgent](https://arxiv.org/html/2503.09089)
- **Latency.** On SWE-bench Verified, LocAgent took more than 50 hours over the run (about 500 instances), against under 2 hours for SpIDER. — [SpIDER](https://arxiv.org/html/2512.16956v1)
- **LLM pickers plateau as k grows.** Agentless with Claude-3.5 has file Acc@1 72.63 but Acc@5 only 79.56, and its Acc@3 and Acc@5 barely differ (79.20 vs 79.56). CodeRankEmbed alone reaches 84.67 at Acc@5. The flat curve suggests the LLM returns short candidate lists; that is my reading of the table, not the authors' statement. — [LocAgent](https://arxiv.org/html/2503.09089)
- **Testing prompts can hurt.** TDD-style prompting raised test-level regressions from 6.08% to 9.94%: agents "attempt more ambitious fixes that touched more files". Supplying a graph-derived test map cut regressions to 1.82% (N=100, preprint). — [TDAD](https://arxiv.org/html/2603.17973v2)
- **Agent-written tests add little.** "Rethinking the Value of Agent-Generated Tests" (arXiv 2602.07900, preprint) studied six LLMs on SWE-bench Verified with mini-SWE-agent, where testing is optional. Test-writing volume made little difference to outcomes; GPT-5.2 wrote almost no new tests yet performed comparably to top agents. — [arXiv 2602.07900](https://arxiv.org/html/2602.07900) (snippet only)
- **Trajectory compute.** A trajectory study of 9,374 runs (19 agents, 14 LLMs, 500 SWE-bench Verified tasks) found that about 12.4% of total compute goes to the 55 tasks no agent solves. — [arXiv 2604.02547](https://arxiv.org/html/2604.02547v1) (snippet only)
- **Closest LLM "selection" papers (snippet only):**
  - An update-aware game regression-testing framework in which an LLM reads natural-language change logs and turns them into test priorities. It reports better bug detection and lower execution cost than baselines. — [arXiv 2512.00560](https://arxiv.org/pdf/2512.00560)
  - "Evaluating More with Less: Black-Box Test Selection for AI Agents" adapts black-box regression-test selection (task descriptions, metadata, embeddings) to choose which benchmark tasks to run. — [arXiv 2611.34617](https://arxiv.org/pdf/2611.34617)

### Inferences
- An LLM judge on the selection path breaks the offline, seconds-long rule unless it is a small local model. Even then, published agent localizers take minutes, not seconds. The reported pattern that fits the constraint is: the LLM or agent works ahead of time (building a map or brief); selection itself is retrieval + graph + history.
- No quantified evidence exists on failure modes such as hallucinated test names or over-selection by LLM test pickers. TDAD's rising abstention rate (14% → 26%) is the only reported behavioural side effect of giving agents impact information.

### Gaps
- No study measured an LLM ranking an existing test suite from a diff, with test-level recall at a budget.
- I found no industry engineering report with numbers on LLM-chosen test runs in CI. A vendor blog's claim that 40% of large enterprises have AI assistants in CI/CD has no clear source and is excluded.

## 5. Small offline embedding models for code retrieval on CPU

### Takeaway
CodeRankEmbed (137M, 8,192-token context) is the strongest small open code embedder with published numbers: CoIR 60.1 and CSN MRR 77.9 on its card. It beats the 1.3B CodeSage-Large and the 161M Jina-Code-v2. Static model2vec distillations (potion-code, 16M) are very fast but score below BM25 on CoIR in their own card's table.

### Cited Findings
- **CodeRankEmbed (Nomic / CoRNStack).** — [nomic-ai/CodeRankEmbed](https://huggingface.co/nomic-ai/CodeRankEmbed); [cornstack/CodeRankEmbed](https://huggingface.co/cornstack/CodeRankEmbed)
  - Model: a 137M bi-encoder initialized from Arctic-Embed-M-Long, with 8,192-token context. Fine-tuned with InfoNCE on the 21M-example CoRNStack dataset.
  - Queries need the prefix "Represent this query for searching relevant code."
  - Card results (CSN MRR / CoIR nDCG@10):

    | Model | Size | CSN MRR | CoIR nDCG@10 |
    |---|---|---|---|
    | CodeRankEmbed | 137M | 77.9 | 60.1 |
    | CodeT5+ | 110M | 74.2 | 45.9 |
    | CodeSage-Large | 1.3B | 71.2 | 59.4 |
    | Jina-Code-v2 | 161M | 67.2 | 58.4 |

  - Third-party ports exist in GGUF and ONNX formats. — [GGUF](https://huggingface.co/limcheekin/CodeRankEmbed-GGUF); [ONNX](https://huggingface.co/jamie8johnson/CodeRankEmbed-onnx/blob/main/README.md)
- **CodeRankEmbed via MTEB.** The potion-code card measures it at a CoIR average of 59.14, with Apps 23.46 and CodeTransDL 34.84. — [potion-code-16M card](https://huggingface.co/minishlab/potion-code-16M/blob/main/README.md)
- **potion-code-16M (model2vec static embeddings distilled from CodeRankEmbed).** — [potion-code-16M card](https://huggingface.co/minishlab/potion-code-16M/blob/main/README.md)
  - About 16M parameters, 256 dimensions, vocabulary of about 62.5k tokens.
  - CoIR average 37.05, against 42.31 for BM25 in the same table.
  - potion-retrieval-32M: 32.10; potion-base-32M: 31.42.
  - Successor potion-code-16M-v2: CoIR average 40.89. — [potion-code-16M-v2](https://huggingface.co/minishlab/potion-code-16M-v2) (snippet only)
- **Speed claims (vendor or project claims, not code-specific measurements).**
  - Model2Vec: up to 50x smaller and up to 500x faster CPU inference. — [model2vec GitHub](https://github.com/MinishLab/model2vec)
  - Qdrant: potion-base-8M embedded 32.9M passages on a laptop CPU in 35 minutes, against an estimated 53 days for a transformer model. — [Qdrant blog](https://qdrant.tech/articles/embedding-at-the-speed-of-light/)
- **General-purpose small models on CoIR.** E5-base (110M) scored 50.90, BGE-Base (110M) 42.77 and UniXcoder (123M) 37.33. A general text embedder beat the code-specific UniXcoder. — [CoIR](https://arxiv.org/html/2407.02883v3)
- **Same pattern on SWE-bench Lite.** E5-base-v2 tied Jina-Code-v2 at file Acc@5 (80.29 each). — [LocAgent](https://arxiv.org/html/2503.09089)

### Inferences
- A ~137M model (CodeRankEmbed) is the best-evidenced candidate for CPU use. Test files can be embedded at index time, so at selection time only the diff needs embedding (one forward pass over up to 8k tokens). That should fit a seconds budget on CPU, but I found no measured CPU latency.
- Static embeddings (potion-code) are fast enough to be negligible but, on their own card, sit below BM25. Their value would be as a cheap extra signal in fusion, not as a replacement for BM25.

### Gaps
- No benchmark numbers for nomic-embed-code (7B) or for bge-small on code retrieval were found in this pass.
- No measured CPU latency for CodeRankEmbed or Jina-Code-v2 was found.
- No model has been evaluated on diff→test retrieval.
