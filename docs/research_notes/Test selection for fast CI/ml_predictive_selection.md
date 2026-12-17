# Machine-learning predictive test selection and prioritization at industrial scale

Research date: 2026-12-10. Peer-reviewed results and vendor or blog claims are kept apart throughout. Each number is given as published, with the setting it was measured in. Abbreviations: RTS = regression test selection, TCP/RTP = test case prioritization, APFD = Average Percentage of Faults Detected, APFDc = cost-aware APFD.

## 1. Meta/Facebook "Predictive Test Selection" (Machalica, Samylkin, Porth, Chandra)

### Takeaway
Facebook uses a gradient-boosted decision tree classifier. It scores each (change, test target) pair and is trained on 3 months of outcomes, with labels de-flaked by up to 10 retries. Its land-time operating point keeps test recall above 0.95 and change recall above 0.999 while selecting under a third of the tests that build dependencies would select. Getting there needed a large paid-for data-collection effort: the full dependent test set was run on about a quarter of all changes in off-peak hours. The best single feature was historical failure rate. Lexical path-token similarity *hurt* this model.

### Cited Findings
- **Venue and date.** arXiv:1810.05286, v1 on 11 Oct 2018, camera-ready v2 on 29 May 2019. The paper appeared at ICSE-SEIP 2019. Engineering blog post: 21 Nov 2018. — [arXiv](https://arxiv.org/abs/1810.05286); [engineering.fb.com](https://engineering.fb.com/2018/11/21/developer-tools/predictive-test-selection/)
- **Headline results, in the paper's words.** The paper "reduces the total infrastructure cost of testing code changes by a factor of two, while guaranteeing that over 95% of individual test failures and over 99.9% of faulty changes are still reported back to developers." — [arXiv PDF](https://arxiv.org/pdf/1810.05286)
- **Operating point.** The calibration target is TestRecall > 0.95 and ChangeRecall > 0.999 at land time. The resulting SelectionRate is < 0.33, measured relative to build-dependency-based selection. Deployment cut total test executions by a factor of three and machine cost by a factor of two, again relative to build-dependency selection. Run "for several months" in production. — [arXiv PDF](https://arxiv.org/pdf/1810.05286)
- **The base rate.** "almost 99.9% of test targets selected by build-dependency-based selection strategy pass." The average |DependentTests(d)| is "≫ 1000" per change. A HighlyRanked cutoff of CountCutoff = 230 targets per change suffices for the change-recall target. Picking only the two highest-scoring targets catches at least one failure on 70% of faulty changes. — [arXiv PDF](https://arxiv.org/pdf/1810.05286)
- **Metric definitions.** A change is "faulty" if any test run on it fails. TestRecall is the fraction of failing (change, test) pairs that were selected. ChangeRecall is the fraction of faulty changes with at least one failing test selected. The authors state that "typically it is the recall of the faulty code changes that matters." Misses are backstopped by a later "stabilization stage" on master. — [arXiv PDF](https://arxiv.org/pdf/1810.05286)
- **Scale.** "tens of thousands of changes submitted to our mobile codebase every week," each potentially affecting "of the order of ten thousands" of tests. — [arXiv PDF](https://arxiv.org/pdf/1810.05286)
- **Model.** "Gradient boosted decision trees classifier." It was chosen because it needs no feature normalization, trains quickly, handles class imbalance of "a few orders of magnitude," and supports ordinal and categorical features. Training data is "test outcomes recorded for changes submitted over past three months." Each row is a (change d, test target t ∈ DependentTests(d)) pair, labelled positive iff t failed on all retries. — [arXiv PDF](https://arxiv.org/pdf/1810.05286)
- **Features.** There are three groups:
  - *Change-level:* number of changes to the modified files in the last 3, 14 and 56 days; file cardinality; target cardinality (number of tests triggered); a bit vector of file extensions; number of distinct authors.
  - *Target-level:* historical failure rates over 7, 14, 28 and 56 days; project name; number of tests in the target.
  - *Cross features:* minimal build-graph distance between a changed file and the target; "number of common tokens shared by paths of modified files and test."

  — [arXiv PDF](https://arxiv.org/pdf/1810.05286)
- **Feature ablation (Table I).** The paper reports relative performance as Classification / Ranking (>1 is better):

  | Feature | Classification | Ranking |
  |---|---|---|
  | File extensions | 1.04 | 1.62 |
  | Change history | 1.03 | 1.59 |
  | File cardinality | 0.95 | 0.98 |
  | Target cardinality | 1.1 | 0.2 |
  | Historical failure rates | 1.37 | 1.62 |
  | Project name | 1.15 | 0.97 |
  | Number of tests | 1.07 | 2.89 |
  | Minimal distance | 1.23 | 0.96 |
  | **Common path tokens** | **0.33** | **0.68** |
  | Distinct authors | 0.3 | 0.72 |

  The final model drops common tokens, distinct authors, and file and target cardinality. — [arXiv PDF](https://arxiv.org/pdf/1810.05286)
- **Data collection cost.** Recall can only be measured by running all of DependentTests(d). The team scheduled "learning test runs" that run all dependent tests on a sample of changes, deferred to off-peak hours, and sampled "close to a quarter of submitted code changes." — [arXiv PDF](https://arxiv.org/pdf/1810.05286)
- **Retraining and drift.** The model is evaluated on only the most recent week of data (a time-ordered split), so it is retrained weekly and automatically. An automated assertion runs first, for example "SelectionRate < 0.3 for TestRecall = 0.9"; on failure a human is notified, otherwise the new model auto-replaces the old one. — [arXiv PDF](https://arxiv.org/pdf/1810.05286)
- **Flakiness: the de-flaking procedure.** Failed tests are retried up to 10 times. "Failed" means all attempts failed. "Flaked" means mixed outcomes. — [arXiv PDF](https://arxiv.org/pdf/1810.05286)
- **Flakiness: scale.** The total of flaked tests is "about four times larger" than the total of genuinely failed tests across sampled changes. — [arXiv PDF](https://arxiv.org/pdf/1810.05286)
- **Flakiness: effect of training without de-flaking.** At SelectionRate 0.15, TestRecallWithFlakes ≈ 0.9 but true TestRecall ≈ 0.7. The authors say this means they "would fail to report three times as many test failures as expected from the evaluation." A model trained on de-flaked data has strictly higher true recall at every selection rate. — [arXiv PDF](https://arxiv.org/pdf/1810.05286)
- **Limit of retry-based de-flaking.** It "may not address all forms of flakiness," so the flake estimate is a lower bound. — [arXiv PDF](https://arxiv.org/pdf/1810.05286)

### Inferences
- The famous "99.9%" is change-level recall at Facebook's land-time stage, with a downstream stabilization net. It is measured against build-dependency selection, not against the full suite. It is not a test-level number: test-level recall is about 95%.
- The system's data appetite is high. It needs three months of de-flaked labels and a running sample of about 25% of changes with full dependent-test runs, just to *measure* recall. A repository with little failure history cannot reproduce this.
- The negative weight on path-token similarity is in the presence of build-graph distance and failure-rate features. It does not show that path similarity is weak standalone. Section 5 shows IR similarity is strong when no richer signal exists.

### Gaps
- The paper gives no absolute row counts for training (number of (change, test) pairs) and no GBDT hyperparameters.
- Robustness after "several months" is not reported, and I did not find a later Meta follow-up publication with updated numbers.

## 2. Google: TAP, Memon et al. 2017, Elbaum et al. 2014, Leong et al. 2019, Transition Prediction 2025

### Takeaway
Google's published evidence shows two things. Failures are extremely sparse (99:1 pass:fail targets per change; 1.23% of targets ever reveal a real breakage or fix). Simple history-window heuristics already give large savings. When Google evaluated transition-history heuristics on de-flaked production data in 2019, they did worse than earlier literature claimed, and the authors called selection "largely open." Google's current direction is ML-driven *prioritization* of post-submit cycles ("Speculative Cycles"), not pre-submit skipping.

### Cited Findings
- **TAP scale, Memon et al., ICSE-SEIP 2017.** TAP serves a "2 Billion LOC" monorepo. Per day it integrates "more than 13K code projects, requiring 800K builds and 150 Million test runs." The commit rate is "a code commit every second on the average." Milestones are cut about every 45 minutes at peak and can hold as many as 4.2 million tests. — [Memon et al. 2017 PDF](https://huang.isis.vanderbilt.edu/cs8395-f23/paper/google-testing-icse-seip-17.pdf); [Google Research](https://research.google/pubs/taming-google-scale-continuous-testing/)
- **Sparsity, Memon et al.** The analysis period was Feb 11 to Mar 11, 2016. Of 5,562,881 affected targets, 5,082,803 never failed. 115,160 both passed and failed; 46,694 of those were flakes, leaving 68,466 with real PASSED/FAILED transitions. "only a tiny fraction (1.23%) actually found a test breakage (or a code fix)." The PASSED:FAILED ratio per change is 99:1. Per-CL averages: PASSED 48.5%, AFFECTED-not-run 43.1%, SKIPPED 7.5%, FAILED 0.42%. — [Memon et al. 2017 PDF](https://huang.isis.vanderbilt.edu/cs8395-f23/paper/google-testing-icse-seip-17.pdf)
- **Predictive signals, Memon et al.** Memon et al. found these to be predictive:
  - Targets more than 10 dependency edges from the changed code "hardly ever break."
  - Frequently modified files cause more breakages: 77% of files modified 42 times were in edge (transition) CLs.
  - Certain file types and certain users/tools are more breakage-prone.
  - Files modified by 3 or more developers in a short span are "significantly more likely" to cause breakages than files touched by 2.

  These are statistical models used for guidelines, not a deployed selector. — [Memon et al. 2017 PDF](https://huang.isis.vanderbilt.edu/cs8395-f23/paper/google-testing-icse-seip-17.pdf)
- **Dataset, Elbaum, Rothermel and Penix, FSE 2014.** The Google Shared Dataset of Test Suite Results (GSDTSR) has "over 3.5 million test suite executions, gathered over a period of 30 days." Its test-suite failure rate is 0.5%. — [Elbaum et al. 2014 PDF](https://cs.uwaterloo.ca/~m2nagapp/courses/CS846/1171/papers/elbaum_fse14.pdf)
- **Pre-submit selection, Elbaum et al. 2014.** Run a suite if it failed within window Wf, has not run within window We, or is new. Detection "levels off at around Wf = 12" hours, at which point the share of failing suites caught is "at least three times greater" than the share of suites run. Detection reaches "between 70% and 80% when Wf = 96" hours. The maximum selection was 33% of suites, at We = 1 and Wf = 96. The missed 20–30% "were executed recently but did not have a recent failure history." Random selection of the same size "performed approximately six times worse." — [Elbaum et al. 2014 PDF](https://cs.uwaterloo.ca/~m2nagapp/courses/CS846/1171/papers/elbaum_fse14.pdf)
- **Post-submit prioritization, Elbaum et al. 2014.** Recent-failure windows Wp beat no prioritization. The median gain was 53 hours at Wp = 0.1 (with high variance) and 11 hours at Wp = 1. 5–8% of requests were marked high priority. — [Elbaum et al. 2014 PDF](https://cs.uwaterloo.ca/~m2nagapp/courses/CS846/1171/papers/elbaum_fse14.pdf)
- **Leong, Singh, Papadakis, Le Traon and Micco, ICSE-SEIP 2019.** They replayed Google TAP history in a simulator with flaky executions filtered out, and evaluated 5 heuristic RTS algorithms. "Algorithms based on recent transition execution history do not perform as well as expected (as reported in the literature)." The best were based on how often a test was triggered and the number of distinct authors whose code triggered it. The problem "remains largely open." — [Google Research](https://research.google/pubs/assessing-transition-based-test-selection-algorithms-at-google/); [ICSE 2019 program](https://2019.icse-conferences.org/event/icse-2019-software-engineering-in-practice-assessing-transition-based-test-selection-algorithms-at-google)
- **Henderson, Azad, Kondareddy and Singh, 2025, "Speculative Testing at Google with Transition Prediction."** This is an ML model ("Transition Prediction") that drives post-submit "Speculative Cycles" to find novel breakages faster. It was evaluated on 3 months of production data: about 120 billion test×cycle pairs, about 7.7 million breaking targets and about 20 thousand unique breakages. Result: a p50 reduction of about 70 minutes in time to detect novel breaking targets. — [Google Research](https://research.google/pubs/speculative-testing-at-google-with-transition-prediction/)

### Inferences
- Google's numbers support a prior that nearly all affected tests pass. A selector's value comes from catching the rare failure. Recent-failure windows recover most failures cheaply when failures recur, but miss "first-time" failures in tests with no recent failure history (Elbaum's 20–30% misses).
- Google's own 2019 replay found transition-history heuristics underperformed published claims once flakes were filtered. That is a caution about trusting history-based numbers measured on un-de-flaked data.

### Gaps
- I did not obtain the Transition Prediction paper's feature list, model type or venue; the publication page names neither. Leong et al.'s exact selection and detection numbers were not in the abstract.
- I found no recent Google publication describing ML-based *pre-submit* test skipping with recall numbers.

## 3. Other industry and vendors

### Takeaway
Peer-reviewed industrial reports with numbers:

| Source | Selection or savings | Detection |
|---|---|---|
| Microsoft (Mehta et al., FSE 2021) | 15–30% compute saved | over 99% of buggy PRs reported |
| Microsoft FastLane (ICSE-SEIP 2019) | 18.04% test time saved | 99.99% outcome accuracy |
| Microsoft THEO | 50% fewer executions in replay | not stated here |
| T-TS (ICSME 2025) | 15% of tests, 5.9× faster test execution | over 95% of failures |

Mozilla (blog, 2020) reports a 70% task reduction against its previous heuristic.

Signals recur across systems: failure history, file-to-test co-failure or co-change, path distance or name similarity, and change size/type. Vendor claims (Develocity "over 99% of non-flaky failures," Launchable) are not independently verified. Develocity publishes a hard minimum history requirement. Shopify deliberately rejected ML for lack of data and a need for determinism.

### Cited Findings
- **Mozilla bugbug: blog details.** Source: Mozilla Hacks blog, July 2020. Firefox has about 85,000 test files, over 90 configurations, nearly 300 pushes per workday, and about 10 compute-years of CI per day.
  - *Model:* a single XGBoost model over (test, patch) pairs.
  - *Features:* how often the test failed when the same files were touched; directory-tree distance between source and test files; VCS co-change frequency of source and test files; plus patch data.
  - *Labels:* FAIL / NOT FAIL from historical test status. Intermittent failures are handled by heuristics (whether a failure persists after backout) and sheriff classifications. Missing labels, caused by tests not run on every push, are filled by manual "backfilling."
  - *Training and evaluation:* time-based train/validation split (90/10), retrained every two weeks, about a dozen shadow schedulers.
  - *Result:* "70% reduction in the number of test tasks" versus the previous solution (SETA, a failure-frequency heuristic) and "almost 99%" versus no selection. No recall number is published.

  — [Mozilla Hacks](https://hacks.mozilla.org/2020/07/testing-firefox-more-efficiently-with-machine-learning/)
- **Mozilla bugbug: deployment.** The `bugbug_reduced` scheduler replaced SETA on autoland (Bug 1637343, fixed for Firefox 78), with SETA kept as fallback. The stated aim was to catch a similar percentage of regressions with fewer tasks. — [Bugzilla 1637343](https://bugzilla.mozilla.org/show_bug.cgi?id=1637343)
- **Microsoft, Mehta et al., "Data-Driven Test Selection at Scale" (ESEC/FSE 2021 Industry).** A "generic, language-agnostic and lightweight statistical model" that "does not require complex feature extraction." Measured on 22 large Microsoft repositories: it saves 15%–30% of compute time while reporting more than ≈99% of buggy pull requests. — [Microsoft Research](https://www.microsoft.com/en-us/research/publication/data-driven-test-selection-at-scale/)
- **Microsoft FastLane (Philip, Bhagwan, Kumar, Maddila, Nagappan; ICSE-SEIP 2019).** Lightweight ML models built on test and commit logs predict test outcomes. On an email and collaboration service it saved 18.04% of test time at 99.99% test-outcome accuracy. *(Figures from a search summary of the Microsoft Research page; not read in full text.)* — [Microsoft Research](https://www.microsoft.com/en-us/research/?p=547407)
- **Microsoft THEO (Herzig, Greiler, Czerwonka, Murphy).** A cost-based selection model built from historic test measurements, without coverage or dependency data. A replay on three Microsoft products showed a 50% reduction in test executions. *(Search summary; ICSE 2015 venue per the PDF filename, not verified.)* — [Microsoft PDF](https://microsoft.com/en-us/research/wp-content/uploads/2015/05/The-Art-of-Testing-Less-without-Sacrificing-Quality.pdf)
- **Salesforce Test Prioritizer (engineering blog; date shown as June 16, year not confirmed, likely 2022).** A linear regression over ranked feature scores. Signals:
  - code coverage (Jacoco/Istanbul);
  - **path text similarity** (test names and paths versus changed file paths);
  - content text similarity (AST tokens);
  - a file-to-test collaborative-filtering recommender built from historical failures.

  A "failure history recommender" was dropped because "non-deterministic tests" dominated it. A user-to-test recommender was dropped for poor results. Average recall per change was 60–80% at 2,000 recommended tests, out of about a million tests in the monolith. — [Salesforce Engineering](https://engineering.salesforce.com/test-recommendations-through-machine-learning-45c19afaa924/)
- **Shopify (engineering blog, 11 June 2020).** Shopify chose dynamic analysis (per-test file-access maps), not ML, "because we're not sure we have enough data" and wanted determinism and reproducibility. Other details:
  - Over 150,000 tests; selection rate about 60%; about 25% compute saved.
  - 99.94% recall over 2 months (8,360 commits, 5 consistently failing tests reached main).
  - For any change to an untraced file (YAML, JSON, JS) it runs every test.

  — [Shopify Engineering](https://shopify.engineering/spark-joy-by-running-fewer-tests)
- **Targeted Test Selection, T-TS (Plyusnin et al., ICSME 2025, arXiv 2509.10279).** Commits are represented as a bag-of-words of changed files plus cross-file features, with no coverage maps. On live industrial data it "selects only 15% of tests, reduces execution time by 5.9×, accelerates the pipeline by 5.6×, and detects over 95% of test failures." The company is not named on the arXiv page. — [arXiv](https://arxiv.org/abs/2509.10279)
- **Develocity (Gradle) Predictive Test Selection: vendor documentation.**
  - *Training:* learns from Build Scan code changes and test outcomes, updating with each Build Scan. The initial model was "trained on millions of test executions from dozens of JVM projects" from data partners.
  - *Minimum history:* predictions need **at least 50 executions of the target tests over 14 days**. With less than 14 days of change history, all tests run except those that already passed with identical inputs.
  - *Always selected:* new, changed, recently failed, recently flaky, and skipped-for-same-inputs tests.
  - *Profiles:* Conservative, Standard and Fast.
  - *Claim:* "calibrated to catch over 99% of non-flaky test task/goal failures."
  - *Recommended use:* "relevant tests" mode in pre-merge, with "remaining tests" run in nightly or pre-release builds.
  - *Validation:* a simulator compares actual results against what would have been selected.

  — [Develocity docs](https://docs.develocity.ai/predictive-test-selection); [Gradle product page](https://gradle.com/develocity/product/predictive-test-selection/)
- **Launchable (now CloudBees Smart Tests): vendor documentation.** Model features: "test execution history, test characteristics, historical correlation between changed files and failed tests, test name/path and file name/path similarity, change characteristics (size, file types)," and flavors. It is "regularly re-trained." It publishes no minimum-history requirement and no accuracy numbers on this page. — [Launchable docs](https://help.launchableinc.com/features/predictive-test-selection/how-launchable-selects-tests/)
- **Gradle marketing.** The product page headline is "Cut test time up to 70%." — [Gradle](https://gradle.com/gradle-enterprise-solutions/predictive-test-selection)

### Inferences
- Across independent systems (Facebook, Mozilla, Launchable, Salesforce, T-TS) the same signal family recurs:
  - per-test failure history;
  - file↔test co-failure and co-change;
  - path distance or name similarity;
  - change size and file types.

  Of these, path/name similarity and co-change need no failure labels.
- The detection claims are not comparable to each other. They differ in metric and baseline:
  - Microsoft's 99% is buggy-PR recall, against a full run.
  - Facebook's 99.9% is change recall, against build-dependency selection.
  - Develocity's 99% is task/goal failure recall, excluding flakes.
  - Salesforce's 60–80% is per-change test recall at k = 2,000.
- Savings are much smaller where the baseline is already a dependency or impact analysis (Microsoft 15–30%, Shopify about 25%) than where it is "run everything" (Mozilla "almost 99%").

### Gaps
- **Not found:** reliable public sources on ML test selection at Uber, Ericsson or JetBrains/TeamCity. A broad search returned none; I did not pursue specific Ericsson academic collaborations within budget.
- **Unverified (no independent audit found):**
  - CloudBees/Launchable's typical savings percentages (marketing figures exist but I did not verify them).
  - Develocity's "over 99%" claim.
- **No recall published** for Mozilla.

## 4. Reinforcement learning and learning-to-rank prioritization; benchmarks; heuristics vs ML

### Takeaway
On open-source CI data, independent evaluations repeatedly find that simple history heuristics are as good as or better than learned models. These include recent-failure, failure-frequency and Cisco's ROCKET heuristic. The largest such study, Elsner et al. at ISSTA 2021, found "simple and well-known heuristics often outperform complex machine-learned models," test-history features beat change-based features, and limiting training data can help. RL approaches (RETECS) need warm-up and did not significantly beat traditional methods in a replication.

### Cited Findings
- **Elsner, Hauer, Pretschner and Reimer, ISSTA 2021.** 23 projects, 37,000 CI logs, 76,000 VCS commits, using only CI and VCS metadata. Findings:
  - Approaches "significantly outperform established RTP baselines."
  - Unsafe RTS saves "on average 84% of test execution time" while "still triggering 90% of the failures."
  - "it can be beneficial to limit training data, features from test history work better than change-based features, and, somewhat surprisingly, simple and well-known heuristics often outperform complex machine-learned models."

  — [Elsner et al. 2021 (ISTQB-hosted PDF)](https://www.istqb.org/wp-content/uploads/2025/06/Empirically-evaluating-readily-available-information-for-regression-test-optimization-in-continuous-integration.pdf); [ISSTA 2021 page](https://conf.researchr.org/details/issta-2021/issta-2021-technical-papers/15/Empirically-Evaluating-Readily-Available-Information-for-Regression-Test-Optimization)
- **RTPTorrent (Mattis, Rein, Dürsch, Hirschfeld; MSR 2020).** 20 open-source Java projects, more than 100,000 Travis CI build jobs, 9 years of history, with reproducible baselines beyond random and default order. Version 0.9 is on Zenodo, about 4.2 GB. — [HPI PDF](https://www.hpi.uni-potsdam.de/swa/publications/media/MattisReinDuerschHirschfeld_2020_RTPTorrentAnOpenSourceDatasetForEvaluatingRegressionTestPrioritization_AcmDL.pdf); [Zenodo](https://zenodo.org/records/3610999)
- **Chojnacki and Madeyski (arXiv 2603.00183, March 2026).** On RTPTorrent (11 subject programs), mean rAPFDc:

  | Approach | Mean rAPFDc |
  |---|---|
  | Random | 0.516 |
  | DFE | 0.797 |
  | ROCKET heuristic | 0.823 |
  | Combinators | 0.821–0.845 |

  Combinators "can compete with ROCKET." The review cites Marijan (2023) as finding ROCKET "comparable to or better than many ML-based methods." Their combinators need no training, and they argue (without testing it) that this suits cold start. — [arXiv 2603.00183](https://arxiv.org/html/2603.00183v2)
- **RETECS (Spieker et al., ISSTA 2017).** An RL agent prioritizes and selects using test duration, last execution and failure history. It starts with no model of the environment. A later replication (Lousada and Ribeiro) found RETECS "can not perform significantly better than traditional methods" and showed slow convergence; it needed about 60 commits to match or beat traditional methods on one dataset. *(Replication details come from a search summary; the original numbers were not re-read.)* — [arXiv 1811.04122](https://arxiv.org/pdf/1811.04122)
- **Bagherzadeh, Kahani and Briand (IEEE TSE 48(8), 2021).** RL with ranking models (pointwise, pairwise, listwise). They note that MART, "reported to be the most accurate" ML technique for TCP, does not support incremental learning. — [arXiv 2011.01834](https://arxiv.org/abs/2011.01834)
- **Yaraghi, Bagherzadeh, Kahani and Briand (IEEE TSE 2023, arXiv 2109.13168).** 150 features in 9 groups from 5 data sources, 25 subjects (latest 50 builds each, with enough failures and at least 5 minutes of testing time). "Test execution history features have the greatest impact." Retrain "no less frequently than every 11 builds." — [arXiv 2109.13168](https://arxiv.org/abs/2109.13168)
- **Bertolino et al. (ICSE 2020), "Learning-to-Rank vs Ranking-to-Learn."** Compares 10 ML algorithms (supervised LTR vs RL) on Apache Commons subjects. A 2023 follow-up evaluation (JSERD) notes both families "struggle when historical test data is scarce" and when failures are spread across large test sets. — [ICSE 2020 page](https://2020.icse-conferences.org/details/icse-2020-papers/81/Learning-to-Rank-vs-Ranking-to-Learn-Strategies-for-Regression-Testing-in-Continuous); [JSERD 2023](https://journals-sol.sbc.org.br/index.php/jserd/article/view/2142)
- **Pan, Bagherzadeh, Ghaleb and Briand (EMSE 27, 2022) SLR.** 29 primary studies from 2006–2020 covering supervised ranking, clustering, RL and NLP. They recommend reporting failure rates alongside performance values. — [arXiv 2106.13891](https://arxiv.org/abs/2106.13891)

### Inferences
- For a project's own CI history, a strong heuristic baseline is a weighted mix of recency and frequency of past failures, test duration, and change-to-test similarity. Published evidence suggests a learned model often does not beat it on small and medium open-source projects. ML wins are documented mainly at very large single-organization scale (Facebook, Mozilla, Microsoft, Google).
- RL approaches need warm-up periods (tens of commits) and learn from the same sparse failure signal, so they do not escape cold start.

### Gaps
- I did not retrieve Bertolino et al.'s quantitative ranking of algorithms, Bagherzadeh's head-to-head numbers versus heuristics, or RTPTorrent's own baseline table.

## 5. Cold start: history needed, and what works with little or none

### Takeaway
History-trained selectors need substantial labelled failure data:
- Facebook: 3 months of de-flaked outcomes.
- Develocity: at least 50 executions per test over 14 days.
- Yaraghi: subjects chosen for "adequate" failures.

With little or none, the evidence points to three label-free signals:
- **IR text similarity between the change and the tests.** Peng et al. found BM25 beats coverage-based TCP on real failures, with hybrids adding history as it accrues.
- **Path-token and name similarity.** Used by Salesforce, Launchable and Mozilla.
- **Co-evolution labels from version history.** Jungwirth et al. (2026) nearly match failure-trained models with no failure history.

### Cited Findings
- **Peng, Shi and Zhang, ISSTA 2020.** 2,042 Travis builds, 2,980 jobs, 6,618 real test failures, 123 Java projects. Findings:
  - Change-aware IR (BM25 over test code versus changed code; best with whole-file change context and token preprocessing) "outperforms state-of-the-art coverage-based TCP techniques" on both APFD and APFDc.
  - BM25 had the highest mean and median APFD, and "over 60% of the projects" did best with BM25.
  - Effectiveness is "close to that of the cost-only technique" on APFDc. Hybrids combining IR with test execution time and historical failure frequency "significantly outperform all the non-hybrid techniques," including history-based ones.
  - Flaky tests "have a substantial impact." IR-based TCP does better when counting only non-flaky failures, and the hybrid CCHIR is "quite robust" to flakes.
  - Saha et al.'s original IR-TCP evaluation used only 24 version pairs from 8 projects.

  — [Peng et al. 2020 (NSF PAR)](https://par.nsf.gov/servlets/purl/10175526); [ISSTA 2020 page](https://conf.researchr.org/details/issta-2020/issta-2020-papers/29/Empirically-Revisiting-and-Enhancing-IR-Based-Test-Case-Prioritization)
- **Peng et al. on ML's data needs.** ML TCP "requires non-trivial training process involving a large number of historical bugs that are often unavailable." — [Peng et al. 2020](https://par.nsf.gov/servlets/purl/10175526)
- **A Python caveat.** Mattis and Hirschfeld's lexical-feature predictive model outperformed BM25 on APFD with seeded faults in Python, but did not beat BM25 on time-to-first-failure (as cited in Peng et al.). — [Peng et al. 2020](https://par.nsf.gov/servlets/purl/10175526)
- **Jungwirth, Nömmer, Stahlbauer, Apel and Fraser, "Predictive Test Optimization Without Historical Failure Data."** arXiv 2611.18574, July 2026, accepted to the ICSME 2026 industry track.
  - "Co-evolution labeling" derives test relevance from tests and code that change together in version history, so no test-result history is needed.
  - Evaluated on 3 large projects (industry and open source; thousands of tests; more than 1M LOC each): average APFD 0.88. It "nearly matches" failure-trained models and is more resistant to label noise.

  — [arXiv 2611.18574](https://arxiv.org/abs/2611.18574)
- **Develocity minimum.** At least 50 executions of target tests over 14 days. Below 14 days of history it falls back to running all tests except those that passed with identical inputs. — [Develocity docs](https://docs.develocity.ai/predictive-test-selection)
- **Facebook's lexical feature.** Its path-token feature ("common tokens," a lexical proxy for "human perceived relevance") regressed its GBDT when combined with failure-rate and graph-distance features (0.33 / 0.68). — [arXiv PDF](https://arxiv.org/pdf/1810.05286)
- **Salesforce's choice.** Salesforce kept path text similarity and content similarity as model features, and dropped the pure failure-history recommender due to flaky noise. — [Salesforce Engineering](https://engineering.salesforce.com/test-recommendations-through-machine-learning-45c19afaa924/)
- **Elbaum's first-time failures.** Elbaum et al.'s history-window selection misses 20–30% of failures, precisely those in tests "executed recently but did not have a recent failure history." That is the cold-start / first-failure problem. — [Elbaum et al. 2014](https://cs.uwaterloo.ca/~m2nagapp/courses/CS846/1171/papers/elbaum_fse14.pdf)
- **Shopify's reason.** Shopify chose deterministic dynamic dependency mapping over ML for lack of data. — [Shopify Engineering](https://shopify.engineering/spark-joy-by-running-fewer-tests)

### Inferences
- For a repository with little failure history and a fast stream of changes, the evidence supports a layered design:
  1. Label-free relevance: BM25/IR between the diff and test code or names, path-token overlap, directory distance, co-change of test and source files, plus coverage if available.
  2. Always-run rules for new, changed or recently failed tests (Develocity, Shopify).
  3. Failure-history features blended in as they accumulate, as in Peng's hybrids and Elbaum's windows.
- The Facebook ablation shows path similarity can become redundant once strong history and graph features exist, so its weight should decline as history grows.
- All these results measure unit/integration tests in Java/JVM or monorepo settings. None of the cold-start evidence is on browser/end-to-end suites, where test names and paths may map less directly to source files.

### Gaps
- I found no study specifically on cold-start selection for browser/E2E suites, or on change streams authored by AI agents.
- The co-evolution paper's per-project numbers and baselines (e.g., vs BM25) were not on the abstract page.

## 6. Failure modes and evaluation pitfalls

### Takeaway
The documented failure modes are:
- **Flaky labels.** Flakes outnumber real failures about 4:1 at Facebook. Training on them yields about 3× more missed failures than evaluation predicts.
- **Distribution shift.** This forces weekly or biweekly retraining with automated gates (Facebook, Mozilla), or retraining every 11 builds (Yaraghi).
- **Missing labels.** Unselected tests produce no outcome, so recall is unmeasurable without paid full runs.
- **Rare first-time failures** in tests with no history.
- **Metric choice.** Change-level vs test-level recall, APFD vs APFDc, and the baseline used can each inflate results.

### Cited Findings
- **Flakiness.** Flaked tests are about 4× genuinely failed tests at Facebook. A model trained on non-de-flaked data showed 0.9 apparent recall versus 0.7 true recall at a 15% selection rate. — [arXiv PDF](https://arxiv.org/pdf/1810.05286)
- **Flakiness elsewhere.**
  - Google: 46,694 of 115,160 pass-and-fail targets were flakes. — [Memon et al. 2017](https://huang.isis.vanderbilt.edu/cs8395-f23/paper/google-testing-icse-seip-17.pdf)
  - Salesforce dropped its failure-history recommender because non-deterministic tests dominated it. — [Salesforce Engineering](https://engineering.salesforce.com/test-recommendations-through-machine-learning-45c19afaa924/)
  - Peng et al.: flaky tests have "a substantial impact" on evaluation. — [Peng et al. 2020](https://par.nsf.gov/servlets/purl/10175526)
  - Develocity: flaky or infrastructure failures "may be counted as incorrect predictions." — [Develocity docs](https://docs.develocity.ai/predictive-test-selection)
- **Distribution shift and retraining.**
  - Facebook: weekly automated retraining gated on assertions such as SelectionRate < 0.3 at TestRecall 0.9. — [arXiv PDF](https://arxiv.org/pdf/1810.05286)
  - Mozilla: retrains every two weeks and uses a time-ordered split, because "a random split would leak future information." — [Mozilla Hacks](https://hacks.mozilla.org/2020/07/testing-firefox-more-efficiently-with-machine-learning/)
  - Yaraghi et al.: retrain at least every 11 builds. — [arXiv 2109.13168](https://arxiv.org/abs/2109.13168)
  - Elsner et al.: limiting training data can help. — [Elsner et al. 2021](https://www.istqb.org/wp-content/uploads/2025/06/Empirically-evaluating-readily-available-information-for-regression-test-optimization-in-continuous-integration.pdf)
- **Censored and missing labels.**
  - Facebook needed full "learning test runs" on about 25% of changes to measure recall. — [arXiv PDF](https://arxiv.org/pdf/1810.05286)
  - Mozilla relies on manual backfills to find the culprit push when tests were skipped. — [Mozilla Hacks](https://hacks.mozilla.org/2020/07/testing-firefox-more-efficiently-with-machine-learning/)
  - Develocity recommends running "remaining tests" in later stages. — [Develocity docs](https://docs.develocity.ai/predictive-test-selection)
- **Rare and first-time failures.**
  - Elbaum: the 20–30% of misses are tests with no recent failure history. — [Elbaum et al. 2014](https://cs.uwaterloo.ca/~m2nagapp/courses/CS846/1171/papers/elbaum_fse14.pdf)
  - Google 2019: transition-history heuristics underperform published claims once flakes are filtered. — [Google Research](https://research.google/pubs/assessing-transition-based-test-selection-algorithms-at-google/)
  - Every production system relies on a later full-run safety net: Facebook's stabilization stage, Shopify's full suite on deploy, Salesforce's periodic full runs, Develocity's "remaining tests" mode. — sources above.
- **Metric choice.**
  - Facebook reports both test and change recall and stresses change recall. Calibrating for TestRecall > 0.95 needs a score cutoff; calibrating for ChangeRecall > 0.999 needs a top-k cutoff (230). — [arXiv PDF](https://arxiv.org/pdf/1810.05286)
  - Peng et al. found "a huge bias when using a cost-unaware metric" (APFD vs APFDc). — [Peng et al. 2020](https://par.nsf.gov/servlets/purl/10175526)
  - Pan et al. recommend reporting failure rates with results. — [arXiv 2106.13891](https://arxiv.org/abs/2106.13891)
  - Salesforce notes precision is a weak metric because no ground-truth relevance exists. — [Salesforce Engineering](https://engineering.salesforce.com/test-recommendations-through-machine-learning-45c19afaa924/)
- **Non-code changes.** Shopify runs all tests when untraced files (YAML/JSON/JS) change, because the dependency map cannot see them. — [Shopify Engineering](https://shopify.engineering/spark-joy-by-running-fewer-tests)

### Inferences
- Evaluation needs to cover three things:
  1. Change-level recall (did any failing test get picked for a faulty change) and test-level recall, both against a full-run ground truth.
  2. Cost-aware ranking metrics (APFDc), or recall at a time budget.
  3. De-flaked labels, using retries as Facebook does.

  Without full-run ground truth on a sample of changes, recall claims cannot be checked.
- Most industrial selectors run alongside a later full-suite pass. With a 2-hour suite, a periodic or nightly full run as a backstop matches documented practice.

### Gaps
- I found no published industrial measurement of how ML test selectors degrade under abrupt distribution shift, such as a sudden change in who or what authors the changes (e.g., AI agents). Retraining cadence is the only documented mitigation.
