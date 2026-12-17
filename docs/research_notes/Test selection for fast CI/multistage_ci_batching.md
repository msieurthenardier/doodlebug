# Multi-stage CI pipeline design for high PR velocity: running the right tests at the right time

Scope note (researched 2026-12-10). Peer-reviewed sources are marked **[PR]**. Industry papers in ICST, ICSE-SEIP or EuroSys industry tracks are peer-reviewed but written by the company about its own system: **[PR-industry]**. Preprints are **[preprint]**. Vendor, company-blog and practitioner posts are **[blog/vendor]**. Numbers are as published, with their setting. Several primary PDFs were read in full: FACF, SafeRevert, Speculative Cycles, Taming the Variants, Taming Google-Scale CT, SubmitQueue, Uber CI 2025, Parallel Batch Testing and Risk-Aware Batch Testing. Others were read only through abstracts, docs or secondary summaries, and those are flagged.

## 1. Google TAP presubmit vs postsubmit, culprit finding and bisection: how batching plus culprit finding lets the full suite run less often

### Takeaway
Google does not run its comprehensive suite on every change. Presubmit runs a limited, fast and increasingly ML-selected set. Postsubmit batches many commits into periodic "milestone" or "comprehensive" cycles: in 2017 a cycle ran about every 45 minutes at peak, and by 2025 at most once per hour. Flake-aware culprit finding and automatic reverts make that batching workable. Since 2025 a cheap ML-selected "speculative" cycle runs about every 20 minutes between comprehensive cycles to find breakages sooner. This is the "small presubmit selection + batched full runs + culprit finding" staging, in production at very large scale.

### Cited Findings
- **Why batching exists (2017).** TAP "tried to test each code change, but found that the compute resources were growing quadratically". Two linear factors multiplied: submission rate and test-pool size. TAP therefore splits the day into "milestones" that "bundle a number of consecutive code commits together", run "as frequently as possible given the available compute resources". **[PR-industry]** — [Memon et al., "Taming Google-Scale Continuous Testing", ICSE-SEIP 2017](https://huang.isis.vanderbilt.edu/cs8395-f23/paper/google-testing-icse-seip-17.pdf)
- **Milestone cadence and latency (2017).** "A milestone is typically cut every 45 minutes during peak development time." Milestones held up to 4.2 million tests selected by reverse dependencies. The authors "observed unacceptably large delays of up to 9 hours". Scale was 13K+ projects, 800K builds and 150 million test runs per average day, with "a code commit every second on the average". **[PR-industry]** — [Memon et al. 2017](https://huang.isis.vanderbilt.edu/cs8395-f23/paper/google-testing-icse-seip-17.pdf)
- **How rarely tests fail (2017).** Of 5.5 million affected tests in the study window, only 63K ever failed. Only 1.23% of test executions "actually found a test breakage (or a code fix)". In simulation, running only targets within a dependency distance (MinDist ≤10 or ≤6) of the change would save 42% or 55% of resources, and "we did not miss a single breakage or fix" in that simulation. **[PR-industry]** — [Memon et al. 2017](https://huang.isis.vanderbilt.edu/cs8395-f23/paper/google-testing-icse-seip-17.pdf)
- **Presubmit is deliberately limited (2025).** "Due to high submission rates, Presubmit testing is limited to avoid excessive resource consumption and delays." TAP Presubmit "has several different modes, adapts to resource availability, uses machine learning driven test selection, and has 'advisors' which can ignore or rerun tests on failure". **[PR-industry]** — [Kondareddy et al., "Speculative Testing at Google with Transition Prediction", ICST 2025](https://hackthology.com/pdfs/icst-2025.pdf)
- **Postsubmit "Comprehensive Cycle" (2025).** TAP "periodically (subject to compute resource availability…) schedules all tests that have been affected… since the last run". "TAP Postsubmit no longer runs on every change." It takes "∼1-2 hours for a test broken by a developer's change to start failing in TAP Postsubmit". Automatic rollback takes "as little as 30 minutes or as long as several hours", so "it could be 4 hours or more before our developer learns". **[PR-industry]** — [Kondareddy et al., ICST 2025](https://hackthology.com/pdfs/icst-2025.pdf)
- **Dependency selection alone was not enough.** "The testing model had naively assumed that the build dependence based test selection would be enough to control demand; It was not." By 2012 Google was "running low on machine capacity to run TAP". **[PR-industry]** — [Kondareddy et al., ICST 2025](https://hackthology.com/pdfs/icst-2025.pdf)
- **Speculative Cycles (2025).** A smaller ML-selected subset (Transition Prediction) runs at one change "approximately every 20 minutes", on top of comprehensive cycles. At a budget of 25% of the targets a comprehensive cycle would run, it reaches 85% recall of novel breakages, against 56% for a random baseline. Median time to detect novel breaking targets fell about 65%, from 107 to 37 minutes. Data: 3 months of production, 120 billion test×cycle pairs, 7.7 million breaking targets and ∼20K unique breakages. Newly broken targets are 0.0001% of rows. **[PR-industry]** — [Kondareddy et al., ICST 2025](https://hackthology.com/pdfs/icst-2025.pdf)
- **Comprehensive cycle frequency (2026).** "FC cycles currently run at a maximum rate of once per hour". "Target Comprehensive" scheduling saved about 25% of machine expenses on multi-architecture testing, at a cost of "approximately 4 additional breakages per day that take more than 12 hours to detect". Median detection latency was unchanged; the mean and p90 got worse. Skipped configurations are run later through "Late-Stage Testing" before user release. Release candidates default to once every 2 hours, with production pushes once per business day. Data: 44k projects. **[PR-industry]** — [Henderson et al., "Taming the Variants", ICST 2026](https://hackthology.com/pdfs/icst-2026.pdf)
- **Flake Aware Culprit Finding (FACF).** Tests run only at milestones, so a failure has a range of suspect commits. FACF is a Bayesian noisy binary search that uses each test's prior flake rate and priors on which commit is likely the culprit. It needs "only logarithmic builds in the best case". Plain bisection with k reruns has a problem: "accuracy plateaus while build cost continues to increase linearly". The study covered 13,000+ test breakages at Google. **[PR-industry]** — [Henderson et al., "Flake Aware Culprit Finding", ICST 2023](https://hackthology.com/pdfs/icst-2023.pdf)
  - All FACF variants were more accurate than all Bisect variants (p < 10⁻¹²). The production variant, FACF(all), was the most accurate and the most efficient after Bisect(1), which does no deflaking.
  - On ranges that contain a real culprit, accuracy was about 96.1% for Bisect(1) and about 97.5% for FACF(all).
  - On ranges with no culprit (the failure was a flake), FACF(all) "clearly dominates Bisect in accuracy and even has a small advantage in cost over Bisect(1)".
  - About 60% of items had a culprit and 40% were flaky. By unique search range, flaky ranges outnumbered real ones about 2:1. Flaky ranges average 8 failing tests and real ones 224. 99% of real-culprit ranges contain a target whose flake rate is below 75%.
  - Deflaking cost to establish a flake is ⌈log(p)/log(f̂)⌉ runs. For p = 10⁻⁴ and f̂ = 0.2 that is 6 extra runs.
  - FACF variants have heavy-tailed cost outliers. The authors suggest not culprit-finding tests that are more than about 50% flaky.
  - The algorithm was also implemented for a non-TAP CI system for multi-machine, long-running integration tests, but it was not evaluated there. "Culprit Finding is much more difficult in such environments."
- **FACF vs deflaked bisect.** FACF is ">10% more accurate at identifying flaky breakages than Bisect with 8 additional deflaking runs" (summarising the ICST 2023 results). **[PR-industry]** — [Kondareddy et al., ICST 2025](https://hackthology.com/pdfs/icst-2025.pdf)
- **SafeRevert (2024): when to auto-revert.** FACF's per-test accuracy was 99.54%, but aggregated per blamed change it was only 77.37% in a 28-day window. Reverting everything it blamed would wrongly revert about 20–130 changes per day, out of 300–500 reverted per day. The target is fewer than 1 incorrect revert per day. SafeRevert, an ML gate on culprit-finder output, reached 55.7% recall, about 2.1× the baseline, while meeting that safety criterion. Data: ∼25,137 candidate culprits over ∼3 months. **[PR-industry]** — [Henderson et al., "SafeRevert", ICST 2024](https://hackthology.com/pdfs/icst-2024.pdf)
- **Presubmit/postsubmit split as Google describes it to outsiders.** Presubmit runs "only fast, reliable" tests, mostly unit tests, scoped to the project. A change that passes presubmit has a "95%+" chance of passing the rest. Postsubmit (TAP) runs all affected tests, including larger and slower ones. TAP splits failing batches into single changes for culprit finding and can auto-roll back changes it is highly confident about. Scale cited: >50,000 changes and >4 billion test cases per day; average wait to submit about 11 minutes. **[book, Google-authored]** — [Software Engineering at Google, ch. 23 "Continuous Integration" (2020)](https://abseil.io/resources/swe-book/html/ch23.html)

### Inferences
- Google's design is the "small presubmit + batched comprehensive postsubmit + automated culprit finding/revert" model, not "small quick gate + full run per change before merge". The full suite runs per time window (about hourly), not per change. That is economical only because culprit finding is automated and flake-robust.
- The 2025–2026 papers add a third tier between presubmit and comprehensive: a cheap, frequent, risk-ranked subset cycle. A local tool's "quick gate" maps closely onto this risk-ranked tier, whether it runs per change or every N minutes over a batch.
- FACF's data suggests that for flaky suites (browser/E2E), the culprit finder must model flake rates, or batch failures will mostly trigger wasted bisections. Two-thirds of unique failing ranges at Google were flake-only.

### Gaps
- Google's TAP Presubmit ML selection system is "out of scope" in the 2025 paper; no published recall/budget numbers for presubmit were found here.
- FACF was not evaluated on multi-machine or E2E-style suites (stated in the paper).
- Google's 2023 article on build latency and predictability (Jaspan & Green, IEEE Software) was reachable only as an abstract.

## 2. Speculative merge queues: SubmitQueue, GitHub merge queue, Bors/Mergify/Aviator, Shopify, Chromium CQ

### Takeaway
Merge queues test the actual merged state ("not rocket science" rule) so main stays green. A naive serial queue does not scale. Uber's numbers: 1,000 changes/day × 30 min gives over 20 days of turnaround for the last change. Batching and speculation are the standard fixes. Speculation that is probabilistic and conflict-aware (SubmitQueue) far outperforms "speculate-all" and single-queue. Production systems (GitHub, Chromium) combine a bounded-latency presubmit or queue run with post-merge CI for slow tests. Chromium explicitly defers too-slow or expensive tests to post-submit CI and keeps a "Mega CQ" opt-in for risky changes.

### Cited Findings
- **SubmitQueue (Uber, EuroSys 2019) motivation.** With two concurrent, potentially conflicting changes there is a 5% chance of a real conflict; with 16 it is 40% (Android/iOS monorepos, 9 months). Changes 1–10 hours stale had a 10–20% chance of turning mainline red. Before SubmitQueue the iOS mainline was green only 52% of the time (per Uber blog summary). **[PR-industry]** — [Ananthanarayanan et al., "Keeping Master Green at Scale", EuroSys 2019](https://lethain.com/static/blog/2019/eurosys19uber.pdf); 52% figure via [Uber Engineering page](https://www.uber.com/blog/research/keeping-master-green-at-scale)
- **Serial queue arithmetic.** "With a thousand changes per day, where each change takes 30 minutes to pass all build steps, the turnaround time of the last enqueued change will be over 20 days." **[PR-industry]** — [EuroSys 2019](https://lethain.com/static/blog/2019/eurosys19uber.pdf)
- **Batch-and-divide criticism.** As batches grow, failure probability rises, "batches getting divided and retried frequently", and "SLAs cannot be guaranteed". **[PR-industry]** — [EuroSys 2019](https://lethain.com/static/blog/2019/eurosys19uber.pdf)
- **Chromium's (then) two-stage CQ, as described by Uber in 2019.** A pre-commit step compiles. Every few hours a second step runs "a large suite of tests which typically take around four hours". If it breaks, "the entire batch gets rejected" and sheriffs attribute failures manually. Uber called this unscalable because "batches often fail" and it yields "shippable batches, and not shippable commits". This is a 2019 third-party description; current Chromium CQ docs are below. **[PR-industry]** — [EuroSys 2019](https://lethain.com/static/blog/2019/eurosys19uber.pdf)
- **SubmitQueue mechanism.** It builds a speculation tree over pending changes. A conflict analyzer uses build-graph target intersection; only 7.9% of iOS changes altered the build graph. A logistic-regression success predictor (97% accuracy on a 30% validation split) decides which speculative builds to run. **[PR-industry]** — [EuroSys 2019](https://lethain.com/static/blog/2019/eurosys19uber.pdf)
- **SubmitQueue results, simulated against an Oracle.**
  - P50 turnaround is at most 2.98× the Oracle, and P95 up to 4× under high contention. With 500 changes/hour and 500 workers, P50/P95/P99 fall to about 1.2× the Oracle.
  - Speculate-all: P50 up to 15× and P99 up to 24×.
  - Optimistic (Zuul-like) beats Speculate-all: "speculating deep instead of going wide helps".
  - Single-Queue (Bors-like) at 500 changes/hour: P50/P95/P99 are 80×, 129× and 132× the Oracle.
  - SubmitQueue throughput: up to 60% slowdown vs the Oracle under high contention, about 20% with 500 workers, and matching the Oracle at 100 changes/hour.

  **[PR-industry]** — [EuroSys 2019](https://lethain.com/static/blog/2019/eurosys19uber.pdf)
- **SubmitQueue follow-up (Uber, 2025).** The update added ML build-time prediction so small changes are not blocked behind large conflicting ones, plus a "speculation threshold" so only likely builds run. Across the Go, iOS and Android monorepos it reports about 53% lower CI resource usage, 44% lower CPU and 37% lower P95 wait. Examples: Go P95 wait −44.67%, iOS −33.32% (14.86 → 9.91 min), Android −31.66%. The paper says GitHub Merge Queue, GitLab Merge Trains, LinkedIn and Airbnb Evergreen "lack either speculative execution or conflict resolution". **[preprint, industry]** — [Juloori et al., "CI at Scale: Lean, Green, and Fast", arXiv 2501.03440](https://arxiv.org/pdf/2501.03440v2)
- **GitHub merge queue mechanics (docs).**
  - FIFO. Each queued PR gets a temporary `merge_group` branch: latest base plus all PRs ahead of it. This is optimistic speculation in the Zuul style.
  - Settings: build concurrency 1–100; max and min PRs per merge (1–100); a wait time; a status-check timeout.
  - "Only merge non-failing pull requests" can be disabled. Then a failing PR can merge if a later group containing it passes, which tolerates intermittent failures.
  - On failure the PR is removed and later groups are rebuilt without it.
  - Queue-jumping rebuilds all in-flight groups.

  **[vendor docs]** — [GitHub Docs, "Managing a merge queue"](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue)
- **GitHub's own use (March 2024).** Over 500 engineers merge 2,500 PRs/month to the monorepo, about 1,000/month in 2016. The old "trains" could grow to 15 PRs and "large trains often derailed"; developers sometimes waited 8+ hours. Merge queue "can safely deploy 30 or more changes at once", and average wait to ship dropped 33%. Pre-GA testing covered 30,000+ PRs and 4.5 million CI runs. **[blog/vendor]** — [GitHub Blog, "How GitHub uses merge queue to ship hundreds of changes every day" (2024-03-06)](https://blog.github.com/engineering/engineering-principles/how-github-uses-merge-queue-to-ship-hundreds-of-changes-every-day/)
- **Chromium CQ today (docs, read 2026-12-10).**
  - Dry-run vs full-run. Tests are selected by `gn analyze` on the build graph, plus `location_filters` regexps.
  - Flow: run affected suites "with patch", retry failing shards, then rerun failing suites "without patch". A test that fails with and without the patch is treated as broken/flaky on tip of tree, not blamed on the CL.
  - Passing builds are reused within a 1,300-commit window on main (24h elsewhere).
  - Targets: "Median cycle time needs to be under 40 minutes for trybots", and "90th percentile should be around an hour".
  - "Since the CQ has roughly ~20,000 unique flaky tests, without retries, pretty much no CL would ever pass the CQ."
  - "Some builder configurations may be configured to run some tests only after submission (on CI)". "CI builders and Mega CQ runs always run these tests, so regressions are still caught after submission."
  - Mega CQ "aims to catch nearly _all_ regressions regardless of cycle time" and "should only be used for particularly risky CLs".
  - Volume: "Throughout 2025, a typical weekday saw roughly 2,400 CQ attempts"; "By November 2026, that had more than doubled to roughly 5,500"; "early December 2026 saw days with over 7,000". The page gives no cause for the growth.

  **[official project docs]** — [Chromium docs, "CQ" (infra/cq.md)](https://chromium.googlesource.com/chromium/src/+/HEAD/docs/infra/cq.md)
- **Shopify.** Shopify built a merge queue inside Shipit (2018), then "Merge Queue v2" to maximise throughput by reducing queue idle time. A secondhand summary of a Shopify talk says a fixed batch size of 8 balances throughput against fault isolation (unverified). A Graphite case study reports Shopify P90 merge times of 693 minutes by September 2025, addressed with "virtual queues" partitioned by repository zones (vendor claim). **[blog/vendor]** — [Shopify Engineering, "Introducing the Merge Queue"](https://shopify.engineering/introducing-the-merge-queue); [Shopify Engineering, "Successfully merging the work of 1000+ developers"](https://shopify.engineering/successfully-merging-work-1000-developers); [Graphite customer story](https://graphite.com/customer/shopify-merge-queu)
- **Mergify, Trunk, Graphite and Aviator** document batching (and Mergify dynamic batch size) in their merge queues. I did not extract specific published throughput numbers from them; their docs are vendor material. — [Mergify batches docs](https://docs.mergify.com/merge-queue/batches); [Mergify dynamic batch size](https://mergify.com/blog/dynamic-merge-queue-batch-size); [Trunk batching docs](https://docs.trunk.io/merge-queue/concepts/batching); [Graphite merge queue batching](https://graphite.com/blog/merge-queue-batching)

### Inferences
- Every large merge-queue system bounds queue latency. Chromium targets a 40-minute median and about an hour at P90. None of them puts a multi-hour suite in the per-change merge path; multi-hour suites go to batched postsubmit/CI or opt-in tiers like Mega CQ. A 2-hour full browser suite as the per-PR pre-merge gate would fall outside every pattern documented here, unless it runs once per batch.
- Running the full suite once per merge group (batch) is the documented way to keep "full run before merge" semantics at high PR volume. GitHub's merge groups, Chromium's old four-hour batched CQ and the agent-run 6-PR train below all do this. Its weakness is that failures, real or flaky, eject or split batches; hence Chromium's with/without-patch retries and GitHub's option to disable "only merge non-failing PRs".
- Optimistic, "deep" speculation is what GitHub provides out of the box, and the SubmitQueue evaluation found it beats speculate-all. Probabilistic speculation and conflict analysis matter most under high contention.

### Gaps
- No primary Shopify numbers (batch size, throughput) were verified. No Aviator primary numbers were found.
- Chromium's newer RTS / "quick run" test selection was not found on the CQ page section read; the full page is 527K characters and only the first 100K were read.

## 3. Batch testing theory and practice: bisection cost models, optimal batch sizes, flakiness

### Takeaway
Across Ericsson, Travis CI projects, Chrome and Mozilla, batching cuts test executions by roughly 40–50% with small constant batches (size 2–4). Adaptive whole-queue batching cuts them by much more, with feedback time maintained or improved, as long as the failure rate is below about 40%. For batches of 4 or fewer, testing each change individually after a batch failure (BatchStop4) beats bisection. Risk-aware batching (2026) adds about 30% more savings and improves worst-case time-to-culprit. Flakiness raises culprit-finding cost and is the main practical threat.

### Cited Findings
- **Beheshtian, Bavand & Rigby, IEEE TSE.** "Software Batch Testing to Save Build Test Resources and to Reduce Feedback Time", presented as an ICSE 2022 journal-first paper. Numbers as summarised in later papers by the same group:
  - "when fewer than 40% of builds fail, batching and bisection effectively reduce overall feedback time".
  - BatchStop4 "can reduce build test executions on average by 50%".
  - "For batches of 4 or fewer, bisection increases executions", so BatchStop4 tests each change individually in batches of 4 or fewer.
  - "For 85% of projects, a simple batch size of 2 ('Batch2') or 4 ('Batch4') achieved reductions in test executions ranging from 44% to 50%… Feedback time also decreased by up to 37%".
  - Among 9 Travis CI projects, 85.5% could benefit from batching.

  A search snippet of the TSE paper itself gives BatchStop4 = 50% and Batch4 (no bisection) = 48%. **[PR]** — [ICSE 2022 JF listing](https://conf.researchr.org/details/icse-2022/icse-2022-journal-first-papers/61/Software-Batch-Testing-to-Save-Build-Test-Resources-and-to-Reduce-Feedback-Time); numbers via [Fallahzadeh, Bavand & Rigby, ESEC/FSE 2023](https://arxiv.org/pdf/2308.13129) and [Sayedsalehi et al. 2026](https://arxiv.org/pdf/2604.00222)
- **Najafi, Shang & Rigby (Ericsson, ESEC/FSE 2019 industry).** "Constant batch sizes can reduce the resource usage… by up to 42%". Their divide-and-conquer bisection finds all culprits, with total executions ranging from 2log(n) to 2n+1 when every change in the batch is a culprit; git bisect finds only the first. **[PR-industry]** — summarised in [Fallahzadeh et al. 2023](https://arxiv.org/pdf/2308.13129); original [Najafi et al. FSE 2019 PDF](https://ece.uwaterloo.ca/~wshang/pubs/Armin_FSE_2019.pdf)
- **Bavand & Rigby (2021), dynamic batch size from historical failure rate.** About 47% reduction against their baseline, but only "a modest 5.17% reduction in test execution time compared to Batch4" on one machine. Simple constant batching captures most of the gain. **[PR]** — via [Fallahzadeh et al. 2023](https://arxiv.org/pdf/2308.13129)
- **Parallel batch testing (Fallahzadeh, Bavand & Rigby, ESEC/FSE 2023).** Data: Ericsson integration tests (11,000+ changes in 6 weeks, 2021) and Chrome try-bot data (276 million test outcomes, 9,524 changes, 49,932 suites, Jan 2021).
  - Parallelism has a "non-linear impact… on feedback time, as each test delay compounds across the entire test queue".
  - ConstantBatching (size 4) uses up to 72% fewer machines at the actual average feedback time, with up to 75% execution reduction.
  - BatchAll (batch everything in the queue) uses up to 91% fewer machines, with variable execution reduction up to 99%.
  - TestCaseBatching (new builds join a batch mid-run) uses up to 81% fewer machines, with up to 67% execution reduction.
  - Over Batch4: BatchAll gained 11.87% at Ericsson and 23.88% at Chrome. TestCaseBatching gained 13.92% at Ericsson but was negative at Chrome with fewer than 42 machines.
  - The Chrome build failure rate was 8.5%, "well below the 40% threshold".
  - After a batch fails, only the failing tests need bisecting, not the whole suite.
  - Batching was restricted to tests known to be independent, to avoid order-dependent flakiness.

  **[PR]** — [arXiv 2308.13129 / ESEC/FSE 2023](https://arxiv.org/pdf/2308.13129)
- **Chromium batching, secondhand.** "In another large-scale study analyzing 285 million test results from the Chromium project, batching achieved up to 98% reduction in test execution time while preserving failure detection accuracy." **[PR, secondhand]** — cited in [Sayedsalehi et al. 2026](https://arxiv.org/pdf/2604.00222)
- **Risk-aware batch testing (Mozilla Firefox performance tests, 2026).**
  - Mozilla batches pushes for perf jobs. Batch sizes "can commonly range from a handful of commits to several dozen during peak activity".
  - Fine-tuned CodeBERT reaches 0.694 ROC-AUC for commit regression risk; positive rate is about 0.5–1%.
  - The best policy, Risk-Aged Priority Batching (RAPB-la), is a Pareto improvement over Mozilla's production-inspired baseline: −32.4% test executions, −3.8% mean feedback time, mean time-to-culprit about the same, −26.2% max time-to-culprit. That is an estimated $491K/year saving on about $1.56M/year.
  - Paper's critique: fixed-size or fixed-interval batching ignores commit risk, so "high-risk commits may be delayed within large batches, increasing time-to-culprit".

  **[preprint]** — [Sayedsalehi, Rigby & Mierzwinski, arXiv 2604.00222 (2026-03-31)](https://arxiv.org/pdf/2604.00222)
- **Batching combined with risk prediction in Google's postsubmit.** Speculative Cycles are described as "a system for frequent / cost-aware batch testing" (see Q1). **[PR-industry]** — [ICST 2025](https://hackthology.com/pdfs/icst-2025.pdf)
- **Flakiness and culprit cost.** "The higher the failure rate is, the higher the cost of culprit finding would become which in turn, can make the batching algorithms ineffective." **[PR]** — [Fallahzadeh et al. 2023](https://arxiv.org/pdf/2308.13129). At Google about 40% of culprit-finding items, and about two-thirds of unique ranges, were flake-only (Q1). **[PR-industry]** — [FACF, ICST 2023](https://hackthology.com/pdfs/icst-2023.pdf)
- **Bisection hotswapping for E2E.** Google Assistant used hotswapping in postsubmit failure isolation to cut cost from O(N²) to O(N) (no further detail on that page). **[book, Google-authored]** — [SWE at Google ch. 23](https://abseil.io/resources/swe-book/html/ch23.html)

### Inferences
- A simple cost model consistent with these sources, assuming independent failures with per-change failure probability p:
  - A batch of B passes with probability (1−p)^B.
  - Expected suite runs per change for BatchStop-style batching ≈ 1/B + (1−(1−p)^B).
  - For p = 0.1 and B = 4: 0.25 + 0.34 ≈ 0.59 runs/change, about 41% savings.
  - For p = 0.25 and B = 4: 0.25 + 0.68 ≈ 0.93, almost no savings.

  This is my arithmetic, consistent with the published "<40% failure rate" threshold and the 44–50% savings at low failure rates. Savings depend heavily on the failure rate of changes *entering the batched stage*. A presubmit quick gate that filters out obviously broken changes before batching raises the benefit of batching downstream.
- After a batch fails, only the failing tests need re-running during bisection (Fallahzadeh et al.). For a 2-hour browser suite, culprit finding on a failed batch can cost a few minutes per bisection step rather than 2 hours, provided individual tests can be run in isolation at a chosen commit.
- Flaky tests are the key risk for batching browser suites. The fixes used in practice are with/without-patch reruns (Chromium), flake-rate-aware culprit finding (FACF), and not culprit-finding tests above a flake threshold.

### Gaps
- I could not open the TSE paper itself (403). Its numbers come from the same group's later papers and a search snippet.
- I found no published closed-form "optimal batch size vs. failure rate" curve with numbers beyond the 40% threshold and the BatchStop4 result. Mergify's "dynamic batch size" is a vendor feature without published evaluation.

## 4. Test prioritization (fail-fast ordering) vs selection; time-to-first-failure

### Takeaway
Selection cuts cost but can miss failures; prioritization runs everything but surfaces failures sooner; batching runs everything at lower cost. Production systems use selection in presubmit and ordering/subset selection in postsubmit. Facebook's predictive selection catches over 99.9% of faulty changes running about a third of transitively dependent tests. Google's postsubmit selection gets 85% recall at a 25% budget. "Time-to-first-failure" as a headline metric is rare; papers use APFD, recall-at-budget, mean time to detection or time-to-culprit.

### Cited Findings
- **The three-way trade-off.** "Test selection's inherent trade-off is that not all tests are run, and some test failures may be missed. On the other hand, test prioritization guarantees that all tests will be run, but those that are more likely to reveal faults will be run first, reducing feedback time on test failures, but not reducing the resource usage". The authors argue batch testing "is conceptually better than both". **[PR]** — [Fallahzadeh et al., ESEC/FSE 2023](https://arxiv.org/pdf/2308.13129)
- **Facebook/Meta Predictive Test Selection (ICSE-SEIP 2019).** The paper reports catching ">95% of individual test failures and >99.9% of faulty code changes". Facebook's blog says ">99.9 percent of all regressions before they are visible to other engineers in the trunk code, while running just a third of all tests that transitively depend on modified code", halving total testing infrastructure cost. It explicitly accounts for flakiness. **[PR-industry]** + **[blog]** — [Machalica et al., arXiv 1810.05286](https://arxiv.org/pdf/1810.05286.pdf); [Meta Engineering blog (2018-11-21)](https://engineering.fb.com/2018/11/21/developer-tools/predictive-test-selection/)
- **Google Transition Prediction.** 85% recall at a 25% target budget vs 56% random, and a 65% reduction in median detection time (107 → 37 min). This is a time-to-detection metric for a selected subset run between full cycles. **[PR-industry]** — [ICST 2025](https://hackthology.com/pdfs/icst-2025.pdf)
- **Simple history heuristics.** Several industrial and OSS prioritization studies report simple history- or failure-recency heuristics as competitive. Haghighatkhah et al. (six OSS projects) found prior failure history strongly predictive. Marijan (three industrial datasets) found that ML-based prioritization needs careful configuration of time budget and history length. **[PR/preprint]** — [Haghighatkhah et al., arXiv 1809.00143](https://export.arxiv.org/pdf/1809.00143); [Marijan, arXiv 2204.10899](https://www.arxiv.org/pdf/2204.10899); [Yaraghi et al., arXiv 2109.13168](https://www.arxiv.org/pdf/2109.13168)
- **Dynamic in-run prioritization.** Re-ordering mid-run using conditional failure probabilities between correlated tests "can improve a static algorithm when test cases have failure correlations". It can hurt only when the static schedule is already near optimal. Metric: APFD. **[PR]** — [Torbunova, Strandberg & Porres, arXiv 2402.02925 (2024)](https://arxiv.org/abs/2402.02925)
- **Uber SubmitQueue features.** The strongest predictors of build success included "number of initial tests that succeeded before submitting a change". Presubmit results feed queue speculation. **[PR-industry]** — [EuroSys 2019](https://lethain.com/static/blog/2019/eurosys19uber.pdf)

### Inferences
- For a 2-hour browser suite, ordering tests by predicted failure probability within a full run gives a fail-fast signal without losing completeness. This can be combined with batching: a batched full run ordered by risk surfaces a failing test early and can trigger culprit finding before the run finishes.
- A local tool's ranking can serve three tiers with one model: the quick-gate subset (selection), the order of the batched full run (prioritization), and the culprit-finding prior (FACF-style priors over which change in a batch is most likely at fault).

### Gaps
- I found no study that reports time-to-first-failure for browser/E2E suites specifically. APFD-based studies mostly use unit or integration suites.

## 5. Evidence that feedback latency matters, and CI under AI-agent PR volume (2024–2026)

### Takeaway
There is solid evidence that delayed breakage detection costs productivity: Google invests heavily to cut detection latency from hours to minutes. Direct controlled evidence on CI wait time is thin in the public record. On agents: 2026 data show PR volume rising sharply while merge latency rises. The best-sourced study is a firm-level working paper (+23% PRs, +49% submission-to-merge time); it attributes the bottleneck to review, not specifically CI. Chromium's own CQ volume more than doubled from 2025 to late 2026; the docs do not attribute this to agents. Practitioner reports describe moving slow E2E suites out of the per-PR path and batching agent PRs in queues. Most agent-and-CI material is blog/vendor quality.

### Cited Findings
- **Google on breakage latency.** Speculative Cycles exist because longer postsubmit cycles delay detection, "which increases developer friction and lowers productivity". Delay "can lead to a loss of context for the original developer, potentially requiring teammates to resolve the issue". A developer may learn of a breakage "4 hours or more" later. **[PR-industry]** — [ICST 2025](https://hackthology.com/pdfs/icst-2025.pdf). Google also accepted "4 additional breakages per day that take more than 12 hours to detect" as an explicit, measured cost of saving about 25% of machines. **[PR-industry]** — [ICST 2026](https://hackthology.com/pdfs/icst-2026.pdf)
- **Wrong reverts are costly too.** "The cost of incorrectly reverting a change is extremely high in terms of developer toil and frustration". Target: fewer than 1 incorrect revert per day. **[PR-industry]** — [SafeRevert ICST 2024](https://hackthology.com/pdfs/icst-2024.pdf)
- **Build latency and predictability.** Jaspan & Green (IEEE Software, 2023) study "how developers react to build latency, both in terms of the absolute speed and in terms of the predictability of their builds". A secondary summary says developers decide whether to switch tasks based on expected build time, and that an experiment group with faster builds reported slightly higher productivity and velocity. **[PR magazine; findings via secondary summary]** — [Google Research page](https://research.google/pubs/developer-productivity-for-humans-part-4-build-latency-predictability-and-developer-productivity/); [DX newsletter summary](https://newsletter.getdx.com/p/build-times-and-developer-productivity)
- **Chromium CQ volume growth.** About 2,400 CQ attempts per typical weekday through 2025, about 5,500 by November 2026, and days over 7,000 in early December 2026. No cause is stated. Trybot targets stay at a 40-minute median and about 1 hour P90. **[official docs]** — [Chromium CQ docs](https://chromium.googlesource.com/chromium/src/+/HEAD/docs/infra/cq.md)
- **Firm-level agent adoption study (2026).** Chen & Stratton, "Artificial Intelligence in the Firm: Bottlenecks in Software Production" (Harvard working paper on Jellyfish data). Reported across 718 firms and 2021–2026 data:
  - About +30% code per worker, about +20% commits, +23% PRs.
  - No significant change in finished Jira issues or epics.
  - Average PR submission-to-merge time +49%, comments per PR +35%, and the share of PRs with requested changes nearly doubled.

  **[working paper; read only via secondary coverage — primary not retrieved, NBER page unavailable]** — [letsdatascience summary](https://letsdatascience.com/news/harvard-study-finds-ai-coding-agents-raise-code-volume-not-o-ea78729b); [aiweekly summary](https://aiweekly.co/alerts/harvardjellyfish-study-of-700-firms-ai-coding-agents-add-30-more-code-but-no)
- **CI outcomes of agentic PRs (MSR-style studies on the AIDev dataset, 2026).** These outcome rates come from studies of public GitHub repos and differ in method.
  - 8,031 agentic PRs: build success rates of 75.59% for PRs with CI/CD changes vs 74.87% without. **[preprint]** — [arXiv 2601.17413](https://arxiv.org/html/2601.17413v1)
  - 61,837 workflow executions from 3,067 agent PRs: success rates differ by agent, with Copilot about 93% and Codex about 94%. **[preprint]** — [arXiv 2604.18334](https://arxiv.org/pdf/2604.18334)
  - Over 33k agent PRs: among reviewed-but-rejected PRs, build failures are among the main rejection reasons along with duplicates and unwanted features. **[preprint]** — [arXiv 2601.15195](https://arxiv.org/html/2601.15195)
  - Fix-related agent PRs: build/deploy failures are "comparatively rare" as a cause of non-merge. **[preprint, MSR '26]** — [arXiv 2602.00164](https://arxiv.org/html/2602.00164)
- **Practitioner report: merge queue for agent PRs (2026-11-20).** One monorepo with a lead agent dispatching to other agents.
  - Volume: 900+ PRs merged in 16 days (about 57/day, six days ≥80). CI main job median 20.3 min plus a 28.5-min median wait.
  - Custom train: up to 6 PRs per batch, one full check per batch, recursive halving on failure, at most one retry and only for environment errors.
  - Findings: "Batching does little when PRs arrive one at a time on a quiet line". Over about 40 hours, 60 of 99 trains carried one PR. After gating to take all ready PRs (up to 6), unnecessary waits fell from 31 to 0. Running the heavy check once in the queue rather than again in builder agents was the main structural gain. The author distrusts their own speed comparison.

  **[blog/vendor, single team]** — [INNOMIZE blog](https://innomizetech.com/blog/merge-queue-for-ai-coding-agents)
- **Commentary on serial queues and agent volume (2026).** One analysis: a strictly ordered queue with 30-minute CI "lands at most two PRs per hour — 48 per day if nothing ever fails". Others report agent PRs growing from about 4M to 17M/month on GitHub (Sep 2025–Mar 2026) and 27.67% of agent PRs hitting merge conflicts in a 107,000-PR simulation. LinearB 2026 benchmarks report AI PRs merged within 30 days 32.7% of the time vs 84.4% for manual PRs. **[blog, unverified secondary figures]** — [TianPan.co (2026-07-02)](https://tianpan.co/blog/2026/07/02/the-merge-queue-is-the-new-bottleneck); [stepto.net](https://stepto.net/blog/parallel-coding-agent-fleets-merge-bottleneck-2026); [DEV post on review queue](https://dev.to/seanjhkwon/ai-coding-agents-raised-code-output-30-and-slowed-pr-reviews-49-how-to-fix-the-queue-4db9)

### Inferences
- With a 2-hour full suite and a serial "full run per PR before merge" gate, the ceiling is about 12 merges/day per serial lane with zero failures. That is far below agent-scale volumes like 57–80 PRs/day in one repo. Either batching (one full run per group of B PRs), parallel speculative lanes, or moving the full run to postsubmit is arithmetically required. This is my arithmetic from the sourced serial-queue reasoning (Uber 2019; TianPan 2026).
- Agentic PRs show roughly 75% build success in public repos, so about 25% fail. That is below the roughly 40% threshold where batching stops paying (Q3), but not by much. A cheap presubmit gate that removes obviously failing agent PRs before they reach a batched expensive stage makes batching much more efficient. Caveat: these are different measures in different populations.
- The evidence on agents points to review and merge latency as the main bottleneck. CI is a contributor, not shown as the dominant one. No peer-reviewed study yet isolates CI-to-staging time under agent load.

### Gaps
- I found no peer-reviewed study on CI queueing or cost specifically under agent PR volume. I found no published "tiered gates for agent PRs" practice from a large company with numbers.
- The Harvard/Jellyfish paper's primary text was not retrieved; figures are from secondary coverage.
- I found no public controlled study with quantified productivity loss per minute of CI wait.

## 6. How these strategies treat expensive E2E/browser tests differently from unit tests

### Takeaway
At Google, Chromium, Uber and Mozilla, expensive E2E or integration tests are consistently kept out of the latency-bounded per-change gate or narrowed sharply. They run in batched postsubmit cycles, release-candidate or late-stage verification, opt-in heavy presubmit modes, or periodic runs (e.g., every two hours). Making them hermetic is the main route to letting some of them into presubmit. Flake handling (retries, with/without-patch comparison, quarantine, flake-aware culprit finding) is a precondition for any automated use of them.

### Cited Findings
- **Google TAP scope.** TAP runs tests that fit on one machine, use little network and finish "in under 15 minutes". "Other CI platforms exist for integration tests that span multiple machines, use large amounts of RAM, or take a very long time to run." Culprit finding "is much more difficult in such environments". **[PR-industry]** — [FACF ICST 2023](https://hackthology.com/pdfs/icst-2023.pdf)
- **Google large tests.** Presubmit "only fast, reliable" tests. Large tests are typically pushed to post-submit or made hermetic. Google Assistant moved to hermetic presubmit tests, cutting runtime 14× with "virtually no flakiness". Larger suites run against release candidates built from green head. Canarying and production "probers" re-run RC tests. Large E2E suites with failing tests are often disabled or tagged with bugs so releases continue.
  - Google Takeout case: sandboxed presubmit mini-environments "prevented 95% of broken servers from bad configuration" and cut nightly deployment failures 50%.
  - Takeout also ran post-submit E2E "every two hours", which "cut the 'culprit set' by 12 times".

  **[book, Google-authored]** — [SWE at Google ch. 23](https://abseil.io/resources/swe-book/html/ch23.html)
- **Google Late-Stage Testing (2026).** Test configurations skipped in frequent CI cycles run before user release in "Late-Stage Testing". Release candidates are created every 2 hours by default, with production pushes daily. **[PR-industry]** — [ICST 2026](https://hackthology.com/pdfs/icst-2026.pdf)
- **Chromium.** Too-slow or too-expensive tests run "only after submission (on CI)". Developers opt in pre-submit via `Include-Ci-Only-Tests: true` or Mega CQ. Location filters restrict some suites to matching file changes. About 20,000 known flaky tests make shard retries and with/without-patch comparison mandatory. **[official docs]** — [Chromium CQ docs](https://chromium.googlesource.com/chromium/src/+/HEAD/docs/infra/cq.md)
- **Uber.** SubmitQueue does gate UI tests per commit point ("compilation, unit tests, UI tests"), but makes it affordable with speculation, conflict analysis and later build-time-aware prioritisation. **[PR-industry]** — [EuroSys 2019](https://lethain.com/static/blog/2019/eurosys19uber.pdf); [arXiv 2501.03440](https://arxiv.org/pdf/2501.03440v2)
- **Ericsson.** Integration tests at "confidence levels 2 and 3" dominate cost; machines are "extremely expensive and limited". Batching is the response, and managers weigh buying machines vs slower feedback vs "removing more tests through selection and risking failures slipping through". **[PR]** — [Fallahzadeh et al. 2023](https://arxiv.org/pdf/2308.13129)
- **Mozilla performance suites.** Full performance suites are not run per commit. Autoland pushes are batched, from a handful to several dozen commits at peak, with culprit isolation afterwards. **[preprint]** — [arXiv 2604.00222](https://arxiv.org/pdf/2604.00222)
- **Practitioner tiering.** Common blog guidance is a small "must pass" E2E set per PR, with the rest nightly or post-merge, plus flaky-test quarantine. **[blog/vendor, low evidentiary weight]** — [Docker blog on E2E reliability](https://www.docker.com/blog/native-e2e-test-reliability/); [Island E2E service](https://www.island.io/blog/engineering-reliability-at-scale---a-deep-dive-into-our-custom-automated-e2e-testing-service)

### Inferences
- The sources consistently support staging a 2-hour browser suite like this:
  - **Presubmit:** a small risk-selected browser subset, i.e. the quick gate, plus unit tests.
  - **Merge queue or postsubmit:** the full browser suite run once per batch, ordered by risk.
  - **Culprit finding:** automated and flake-aware, re-running only the failing tests at suspect commits, with a revert or auto-eject policy gated for safety.
  - **Pre-release:** a full run on the release or staging candidate as the final net.

  This is closer to Google's and Chromium's staging than "quick gate + full run per change before merge".
- Whether the batched full run sits before merge (merge-group semantics, main stays green, as at GitHub and Uber) or after merge (postsubmit with revert, as at Google and Chromium's CI-only tests) is a policy choice. The research shows both work. Pre-merge batches keep main green but stall on flaky failures. Postsubmit maximises throughput but needs reliable culprit finding and revert.
- The per-change quick-gate budget's job is to raise the pass rate of what enters the expensive batched stage and to give fast agent-facing feedback. It is not the safety net. The evidence supports judging it by recall-at-budget (Google: 85% at 25%; Meta: >99.9% of faulty changes at about 1/3 of tests) and by time-to-detection.

### Gaps
- I found no published quantitative study specifically on batching or culprit-finding for browser/E2E suites. The Takeout "12× culprit set" figure and the Ericsson integration-test data are the closest.
- No large-company public numbers were found on nightly vs per-merge cadence for browser suites.
