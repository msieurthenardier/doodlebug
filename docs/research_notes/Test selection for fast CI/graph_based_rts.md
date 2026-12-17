# Graph-based regression test selection (RTS) and test impact analysis (TIA)

Scope note: research done 2026-12-10. "Peer-reviewed" marks papers at refereed venues, or arXiv preprints of them. "Vendor" marks product documentation and papers written by a product's own authors. Unless a line says otherwise, numbers were read from the full text of the primary PDF. Lines marked "(search summary)" come from search-engine summaries of abstracts and were not checked against the full text.

## Dynamic RTS: per-test dependency recording (Ekstazi, granularity, HyRTS)

### Takeaway
Dynamic RTS records, for each test, which files, classes or methods it touches. When it selects at file or class level, it averages roughly 14-27% of tests on Java unit-test suites and cuts end-to-end time to about 50-70% of running everything. Finer method-level selection picks slightly fewer tests but usually costs more overall, because collection and change analysis are more expensive. The hybrid approach (HyRTS) recovers some of that precision. The headline savings are much smaller than the selection ratio suggests, and on short suites the overhead can make RTS slower than running all tests.

### Cited Findings
- **Ekstazi (Gligoric, Eloussi, Marinov; ISSTA 2015; peer-reviewed).**
  - Mechanism: for each test entity (test method or test class), Ekstazi records the files it depends on. These can be executable code (.class files) or external resources such as configuration files. It needs no VCS integration; changes are detected by file checksum. — [Gligoric et al. 2015](https://users.ece.utexas.edu/~gligoric/papers/GligoricETAL15Ekstazi.pdf)
  - Evaluated on 615 revisions of 32 open-source Java projects (almost 5M LOC). End-to-end time fell 32% on average and 54% for longer-running suites, compared with RetestAll. When dependency collection runs in a separate offline run, the reductions are 47% and 66%. — [Gligoric et al. 2015](https://users.ece.utexas.edu/~gligoric/papers/GligoricETAL15Ekstazi.pdf)
  - Selection ratio (Fig. 4): on average 14% of test entities selected (14% for short-running and 15% for long-running suites), with a per-project range of 5%-38%. Time including collection (AEC) averages 68% of RetestAll (90% short, 46% long). Time without collection (AE) averages 53% (72% short, 34% long). AEC per project ranged from 9% to 138%, so some projects were slower than RetestAll. Example: on Cucumber, Ekstazi selected 12% of tests but took 99% of RetestAll time. — [Gligoric et al. 2015](https://users.ece.utexas.edu/~gligoric/papers/GligoricETAL15Ekstazi.pdf)
  - Method versus class granularity (Fig. 8, 18 projects):
    - Method level selected 13% of tests, with AEC 87% and AE 61% of RetestAll.
    - Class level selected 14%, with AEC 77% and AE 59%.
    - Selection was nearly identical, but class level was faster end-to-end.
  - The authors argue that safe method-level RTS has to collect more than the methods a test uses (fields, dynamic-dispatch receivers) and needs an expensive comparison of the old and new revisions. — [Gligoric et al. 2015](https://users.ece.utexas.edu/~gligoric/papers/GligoricETAL15Ekstazi.pdf)
  - Comparison with FaultTracer, a fine-grained method/edge-level tool (Fig. 9, 6 projects): FaultTracer selected 5% of tests versus Ekstazi's 14%, but its AEC time was 279% of RetestAll versus Ekstazi's 76%. Finer selection lost on total time. — [Gligoric et al. 2015](https://users.ece.utexas.edu/~gligoric/papers/GligoricETAL15Ekstazi.pdf)
  - Adoption: Apache Camel, Apache Commons Math and Apache CXF adopted Ekstazi. No formal safety proof was given; the authors argue safety from class-dependency RTS and file-dependency partial builds. — [Gligoric et al. 2015](https://users.ece.utexas.edu/~gligoric/papers/GligoricETAL15Ekstazi.pdf)
- **HyRTS (Lingming Zhang; ICSE 2018; peer-reviewed).**
  - Evaluated on 2,707 revisions of 32 projects (over 124M LoC). HyRTS selects 18.35% of tests versus 27.18% for file-level RTS (FRTS), which is 8.83 percentage points more precise. Offline testing time is 31.60s versus 40.06s (21.1% faster). — [Zhang 2018](https://lingming.cs.illinois.edu/publications/icse2018.pdf)
  - FRTS and HyRTS cost 54.35% and 42.87% of the original test execution time. Average end-to-end time with collection (AEC) is 58.67% for FRTS and 53.66% for HyRTS. — [Zhang 2018](https://lingming.cs.illinois.edu/publications/icse2018.pdf)
  - Why file-level RTS often beats method-level on total time:
    - collecting dependencies at file level is faster;
    - changes can be computed by binary checksums;
    - no dynamic-dispatch change tracking is needed.
  - HyRTS applies method-level analysis only to files with method-level changes, and treats instance-method additions and deletions as file-level changes. — [Zhang 2018](https://lingming.cs.illinois.edu/publications/icse2018.pdf)
- **Later hybrid work.** A 2024 hybrid technique combining file and method-call dependencies exists (ASE 2024). — [Chen et al. ASE 2024 PDF](https://zbchen.github.io/files/ase2024.pdf) (search summary; numbers not read)

### Inferences
- In this literature, "% of tests selected" is a weak proxy for savings. End-to-end time, including recording overhead, is consistently much higher than the selection ratio: 14% selected corresponded to 68% of the time. For doodlebug, browser tests are long, so per-test overhead is relatively small. That puts doodlebug closer to the "long-running suite" rows (AEC 46%, AE 34%) than to the averages.
- Coarse granularity (file level) is the established sweet spot for dynamic RTS. Finer granularity pays off only when it is applied selectively (HyRTS).

### Gaps
- No study above measures dynamic RTS on browser or end-to-end suites; all are Java unit and integration suites. See the failure-modes section for the little end-to-end evidence that exists.
- I could not retrieve the full text of the ASE 2024 hybrid paper or of a recent RTS survey (e.g., Yoo & Harman, STVR 2012) for consolidated numbers.

## Static RTS: dependency and call graphs (STARTS, static vs dynamic, Python/JS)

### Takeaway
On Java, class-level static RTS (STARTS / ClassSRTS, the "class firewall" over a class dependency graph) roughly matches Ekstazi's end-to-end time while selecting more tests. It was rarely unsafe in that study, and only because of reflection. Method-level static RTS built on call graphs performs poorly: it is often slower than RetestAll and unsafe in about 10% of revisions. In Python, call-graph construction is too incomplete to be safe. Eager imports make file-level graphs select nearly everything. A 2026 name-based approach (NameRTS) is the best published Python result: 69.90% of test files skipped and 99.6% of commits safe, on 500 commits from 10 projects.

### Cited Findings
- **Legunsen et al., "An Extensive Study of Static Regression Test Selection in Modern Software Evolution" (FSE 2016; peer-reviewed).**
  - Setup: 985 revisions of 22 open-source Java projects. On average Ekstazi, ClassSRTS and MethSRTS select 20.6%, 29.4% and 43.8% of tests. — [Legunsen et al. 2016](https://www.cs.cornell.edu/~legunsen/pubs/LegunsenETAL16StaticRTSStudy.pdf)
  - End-to-end time as a percentage of RetestAll (Table 2):
    - Ekstazi: 64.0% offline, 68.2% online.
    - ClassSRTS: 62.5% offline, 65.3% online.
    - MethSRTS: 695.3% on average, with one project at 9,305% (about 7x slower than running everything).
  - The average time was over 100% (worse than RetestAll) in 2 projects for ClassSRTS and in 5 projects for Ekstazi. — [Legunsen et al. 2016](https://www.cs.cornell.edu/~legunsen/pubs/LegunsenETAL16StaticRTSStudy.pdf)
  - Safety measured against Ekstazi (Table 3):
    - ClassSRTS missed tests in 0.2% of revisions (2 projects), and the cause was reflection.
    - MethSRTS was unsafe in 10.6% of revisions; when unsafe, it missed 15.6% of the union of selected tests on average.
    - Precision violations (extra tests selected) occurred in 33.0% of revisions for ClassSRTS and 55.7% for MethSRTS. — [Legunsen et al. 2016](https://www.cs.cornell.edu/~legunsen/pubs/LegunsenETAL16StaticRTSStudy.pdf)
  - Call-graph choice and library inclusion dominate the cost of method-level static RTS. Across call-graph variants (Table 4), CHA, RTA, 0-CFA and 0-1-CFA select 48.8%, 47.8%, 43.8% and 43.4% of tests, with times of 353%, 274%, 695% and 5,681% of RetestAll. On one project, RTA took 370.8% of RetestAll time with third-party libraries excluded and 81,304.2% with them included. Excluding libraries in turn caused safety violations. — [Legunsen et al. 2016](https://www.cs.cornell.edu/~legunsen/pubs/LegunsenETAL16StaticRTSStudy.pdf)
  - STARTS is the released Maven tool implementing class-level static RTS (ASE 2017 tool paper). — [STARTS tool paper](https://www.cs.cornell.edu/~legunsen/pubs/LegunsenETAL17STARTS.pdf)
  - A follow-up on reflection-aware static RTS (OOPSLA 2019) is reported to find that Ekstazi and STARTS have similar end-to-end times and that reflection rarely makes STARTS unsafe in practice. — [Shi et al. 2019, reflection-aware SRTS](https://mir.cs.illinois.edu/marinov/publications/ShiETAL19ReflectionAwareRTS.pdf) (search summary; not verified in full text)
- **Dependency-injection blind spot (DIRTS, ICST 2023; peer-reviewed).** Static RTS misses edges created by dependency-injection frameworks. A DI-aware technique was evaluated on 228 commits of 9 projects and selected 19.6% of tests. — [Hundsdorfer, Elsner, Pretschner 2023 preprint](https://mediatum.ub.tum.de/doc/1700051) (search summary)
- **Python: NameRTS (Wang, Pradel, Liu; arXiv 2605.25356, May 2026; preprint, not yet confirmed peer-reviewed).**
  - Why Python RTS is hard:
    - Dynamic typing makes call graphs imprecise and unsafe. A cited study finds PyCG fails on 11 of 50 real projects, and on the other 39 detects only 49% of the call edges seen at runtime by DynaPyt.
    - Eager importing executes all parent `__init__.py` files and global-scope code. This makes file-level dependency analysis overly conservative and gives tests broad coverage even without semantic dependence. That second effect also hurts coverage-based RTS. — [Wang et al. 2026](https://arxiv.org/abs/2605.25356)
  - Method: a bipartite graph of code elements and the names that reference them, with selection by reachability from the names a test uses. Pruning uses prior test executions. — [Wang et al. 2026](https://arxiv.org/abs/2605.25356)
  - Results on 500 commits from 10 Python projects (12k-426k LOC; including sympy, scikit-learn, matplotlib, dask, xarray, sphinx, pylint):
    - NameRTS skips 69.90% of test files and cuts end-to-end time by 45.59%. Ground truth allows at most 80.69% skipped. It is safe on 99.6% of commits, with precision of 66.65%.
    - BabelRTS (file-level static RTS) skips 28.36% and saves 21.95% of time, but is safe on only 76.6% of commits. On matplotlib it skipped 97.63% of tests but was safe on only 14% of commits.
    - EkstaP (a safe Ekstazi-style file-level baseline the authors built for Python) skips only 7.42% of tests and saves 3.10% of time. — [Wang et al. 2026](https://arxiv.org/abs/2605.25356)
- **pytest-testmon (open-source tool; not peer-reviewed).** It records with Coverage.py which code each test executes, stores this in `.testmondata` (SQLite), and deselects tests whose recorded code has not changed. It compares file contents rather than commits, so it works without git. Previously failing tests always rerun. — [testmon.org](https://testmon.org/)
  - Accuracy depends on coverage.py. Dependencies outside traced Python code are not tracked, and poorly covered code leads to missed selections. — [testmon via PyPI](https://pypi.org/project/pytest-testmon/); [Instawork engineering blog](https://engineering.instawork.com/test-impact-analysis-the-secret-to-faster-pytest-runs-e44021306603) (search summary)
  - No published, peer-reviewed effectiveness numbers for testmon were found.
- **Jest (JavaScript test runner docs).**
  - `--findRelatedTests <files>` runs tests that depend on the given source files.
  - `--changedSince <ref>` runs tests related to changes since a branch or commit.
  - Both use Jest's module dependency map (haste map), a static import graph. — [Jest CLI docs](https://jestjs.io/docs/cli)
  - One practitioner article says `--changedSince` resolves related tests only within each project config, so it misses cross-project effects in monorepos. — [Medium: Test Impact Analysis for Monorepos](https://emilyxiong.medium.com/test-impact-analysis-for-monorepos-537d48aafbae) (search summary; unverified)
- **NodeSRT (arXiv 2104.00142).** A selective regression testing tool for Node.js exists. — [NodeSRT](https://arxiv.org/pdf/2104.00142) (not read; listed for completeness)

### Inferences
- For Python, the evidence argues against file or module import graphs (they select almost everything, as EkstaP's 7.42% skip shows). It also argues against call graphs (unsafe). Name- or element-level reachability, or recorded coverage with startup noise removed, is the workable middle ground.
- Static RTS is safe only to the extent its graph captures dynamic edges: reflection in Java, DI containers, dynamic imports and `getattr` in Python. Browser tests add HTTP routes, templates and JS bundles that no language-level graph sees.

### Gaps
- No peer-reviewed evaluation of pytest-testmon, Jest `--findRelatedTests`, Nx affected or Turborepo affected (precision, safety or savings) was found.
- A 2023 paper titled "Regression test selection using Python module dependency graphs: Execution cost and missed failures" exists on ResearchGate ([listing](https://www.researchgate.net/publication/418606898_Regression_test_selection_using_Python_module_dependency_graphs_Execution_cost_and_missed_failures)), but its content was not retrievable.
- No JavaScript-specific RTS study with numbers was read.

## Build-graph selection (Bazel/Buck/Pants/Nx, Google TAP, Meta)

### Takeaway
Selecting every test target that transitively depends on changed files is easy and effectively safe when builds are hermetic. At monorepo scale, though, it selects far too much: on the order of 10^4 targets per change at Meta, and up to 4.2 million tests per milestone at Google. Over 99% of the selected tests pass. Both companies therefore added learned or ranked selection on top of the build graph. Graph distance turned out to be a useful feature: at Google, targets more than 10 edges from the change hardly ever break.

### Cited Findings
- **Google TAP (Memon et al., "Taming Google-Scale Continuous Testing", ICSE-SEIP 2017; peer-reviewed industry paper).**
  - Scale: TAP handles most of a 2-billion-LOC monorepo, and on an average day tests more than 13K projects with 800K builds and 150 million test runs.
  - Selection: milestone sizes reach "4.2 million tests as selected using reverse dependencies on changed source files".
  - Of 5.5 million affected tests in the studied period, only 63K ever failed. Only 1.23% of test executions found a breakage or fix. The ratio of passing to failing test targets per change is 99:1.
  - Modelling the code as a dependency graph showed that test targets more than a distance of 10 dependency edges from the changed code hardly ever break. — [Memon et al. 2017](https://research.google.com/pubs/archive/45861.pdf)
- **Google (Leong et al., "Assessing Transition-based Test Selection Algorithms at Google", ICSE-SEIP 2019; peer-reviewed).**
  - On about one commit per second, more than 150 million test executions run per day.
  - 84% of transitions are caused by flaky tests, and 16% of tests show some flakiness. In their dataset only 9.8% of transitions were genuine after filtering.
  - Algorithms based on transition history underperformed expectations. The best heuristics used the number of times a test was triggered and the number of distinct authors. — [Leong et al. 2019](https://mpapad.github.io/publications/pdfs/ICSE-SEIP2019.pdf)
- **Google ("Regression Test Selection at Scale", 2026; Google Research publication, venue not stated).**
  - Problem: core libraries have many reverse dependencies, and testing all global dependencies before submit is too resource-intensive.
  - Method: a hybrid call graph plus a learned ranker. Evaluated on 10 core libraries with an average suite size of 220,000 tests, "a fixed budget of 2,000 tests per commit, representing just 0.9% of the total execution cost … catches regressions for 40% of failing commits". — [Parker et al. 2026](https://research.google/pubs/regression-test-selection-at-scale-3/)
- **Meta (Machalica et al., "Predictive Test Selection", arXiv 1810.05286, camera-ready May 2019; peer-reviewed industry paper).**
  - Build-dependency selection was used because build metadata makes transitive dependents easy to find, and strict build isolation guarantees all possibly impacted tests are found. But it selects "in the order of 10^4" tests per change, although most changes touch a few files. The average number of dependent test targets per change is ≫1000.
  - "Almost 99.9% of test targets selected by build-dependency-based selection strategy pass."
  - The learned model's features include minimal build-graph distance, file extensions, change history, historical failure rates and number of tests.
  - In production it halved total test infrastructure cost while reporting over 95% of individual test failures and over 99.9% of faulty changes, at a selection rate below 0.33. It catches at least one failure on 70% of faulty changes by selecting only the 2 highest-scoring targets. — [Machalica et al. 2019](https://arxiv.org/abs/1810.05286)
- **Module-level RTS in open-source CI (Shi, Zhao, Marinov, ISSRE 2019; peer-reviewed).**
  - The module-level tool (GIB, Gitflow Incremental Builder for Maven) selected all modules in 65% of commits and over 70% of all modules across commits, in the projects analysed.
  - Replay of 935 Travis jobs on 22 projects: GIB, Ekstazi and the hybrid GIBstazi took 79.7%, 76.0% and 77.4% of total RetestAll build time. On passing jobs they selected 59.1%, 35.2% and 42.8% of tests.
  - Savings were lower than in earlier lab studies because of cloud CI overhead (compilation, setup). — [Shi et al. 2019](https://par.nsf.gov/servlets/purl/10175678)
- **Module-graph imprecision at Microsoft (Shi et al., TestOptimizer, ICSE 2017; peer-reviewed).** Tests placed in modules with more dependencies than they use run unnecessarily. Re-placing tests cut 21.66 million test executions (17.09%) across five proprietary projects. — [Shi et al. 2017](https://mir.cs.illinois.edu/awshi2/publications/ICSE2017.pdf) (search summary)
- **bazel-diff (open-source tool, Tinder).**
  - Method: it computes a SHA256 per target over its rule implementation, attributes and inputs, recursively through its dependencies, at two revisions, and reports targets whose hashes differ. It can also report `targetDistance` and `packageDistance` for each impacted target.
  - Limitations from the README:
    - Inputs outside the graph, such as workspace-status artifacts, must be handled by the caller.
    - Toolchain dependencies are reported as incomplete ("absence … cannot exclude a job").
    - A `go.mod` bump "impacts most of the workspace".
    - Changes to BUILD, .bzl or MODULE.bazel files force full regeneration. — [bazel-diff README](https://github.com/Tinder/bazel-diff)
- **Nx affected (vendor docs).**
  - Method: changed files are mapped to projects, then dependents are followed in the project graph. Graph edges are inferred from source imports, installed packages and TS config. Relationships that analysis cannot see must be declared as implicit dependencies or `inputs`.
  - Modifying `nx.json` affected all projects by default; global implicit dependencies are deprecated as of v16. — [Nx affected docs](https://nx.dev/docs/features/ci-features/affected); [Nx global implicit dependencies (deprecated)](https://nx.dev/docs/reference/deprecated/global-implicit-dependencies)
  - A user issue reports a shared `.env` file marking many projects affected. — [nx issue #9426](https://github.com/nrwl/nx/issues/9426)

### Inferences
- A build or module graph is cheap and gives a safe upper bound, but in a single-application repository (one web app, one browser suite) almost every change reaches almost every end-to-end test through the shared app server. The graph alone will often select the whole suite; GIB selected all modules in 65% of commits even in modular Maven projects.
- The useful part of the graph at Google and Meta was not the reachable set itself. It was graph-derived features (distance, fan-in) used for ranking within a budget.

### Gaps
- No primary source on target-determinator, Pants `--changed-dependents`, Buck, Turborepo or Uber's selection was retrieved; their mechanisms and numbers are not covered here.
- Google's and Meta's absolute selection rates come from monorepos with millions of targets and may not transfer to a single-app repository.

## Microsoft TIA and commercial TIA products (Teamscale, SeaLights)

### Takeaway
Commercial TIA works like dynamic RTS: per-test coverage at file or method level, plus rules for falling back to everything. Microsoft's Azure DevOps TIA covers only managed .NET code on a single machine. It falls back to running all tests on unknown file types such as HTML or CSS, and does not support tests against apps on another machine. The only vendor study with numbers (Teamscale, 12 Java systems, mutation faults) reports that impacted tests find 99.29% of the faults the full suite finds, and that ordering the impacted tests finds 90% of faulty builds within 2% of runtime. That is a vendor-authored result on unit tests.

### Cited Findings
- **Azure DevOps Test Impact Analysis (Microsoft docs, page updated 2026-05-07; vendor).**
  - Evidence: a per-test dependency map from a data collector, at file level. It watches `.cs` and `.vb` files and selects impacted tests, previously failing tests and newly added tests.
  - Scope: supported only for managed code in a single-machine topology (tests and system under test on the same machine). It can instrument IIS-hosted services.
  - Not supported: multi-machine topology, data-driven tests, test-adapter parallel execution, .NET Core and UWP.
  - Fallback: "if the code commit contains changes to HTML or CSS files, it can't reason about them and falls back to running all tests". Unknown file types trigger a full run unless they are excluded by path filters.
  - Users can supply a custom XML dependency map, for example for JavaScript or multi-machine setups. A periodic full run is recommended.
  - No effectiveness numbers are published on the page. — [Microsoft Learn: Test Impact Analysis](https://learn.microsoft.com/en-us/azure/devops/pipelines/test/test-impact-analysis)
- **Teamscale / CQSE (Jürgens, Pagano, Göb, "Test Impact Analysis: Detecting Errors Early Despite Large, Long-Running Test Suites", 2018; vendor-authored paper).**
  - Setup: 12 Java systems (11 open source; 7k to >300k LOC) with mutation-inserted errors.
  - Fault detection: of 4,102 mutants detected by the full suite, impacted tests alone detected 4,073 (99.29%). Detection was 100% on 7 of 12 systems and 90.6% in the worst case.
  - Time saved by running only impacted tests ranged from 0% to 97.6%, with an average of 52% and a median of 64%.
  - With impacted tests prioritised and cut to a budget:
    - 1% of suite time found 60.8%-98.1% of errors (median 89.6%, average 85.7%).
    - 2% of suite time found 77.1%-98.6% (median 92.7%, average 91.4%).
    - The headline claim is "90% of failed builds in 2% of the test execution time".
  - Stated limitations: configuration-only changes are invisible; coverage stability is assumed, so recorded coverage goes stale; indirect calls are a weak spot. — [Jürgens et al. 2018](https://teamscale.com/hubfs/Publications/2018-test-impact-analysis-detecting-errors-early-despite-large-long-running-test-suites.pdf)
  - A thesis comparing TIA with predictive test selection (hosted by Teamscale) reports that TIA often could not detect bugs because testwise coverage could not be collected for some files. Where coverage existed, TIA's recall was 100%. — [Teamscale publication 277](https://teamscale.com/publication-detail/277) (search summary)
- **SeaLights (Tricentis; vendor docs).**
  - Method: maps methods in the code to the tests that cover them, and compares each new build's content with the build a test stage last ran against. By default it only recommends tests; with "Selection On" it sends the test runner a skip list.
  - An ABAP "Day Zero" structural mode works without execution history but may recommend more tests than needed.
  - The vendor claims 50%-90% shorter test cycles; no independent measurement was found. — [SeaLights test optimization mechanism](https://docs.sealights.io/knowledgebase/test-optimization/test-optimization-mechanism); [SeaLights Selection On](https://docs.sealights.co/sup/test-impact-analysis-with-selection-on); [SeaLights for ABAP](https://docs.sealights.io/knowledgebase/knowledge-base/sealights-for-abap/how-it-works/how-sealights-for-abap-works) (search summaries)

### Inferences
- Industrial TIA products all fall back to running everything, or need hand-written maps, for exactly the cases doodlebug faces: HTML/CSS/template changes, cross-process tests, and the system under test running in a separate process.
- Teamscale's strongest numbers come from prioritising impacted tests within a time budget, not from the impacted set alone, whose average saving was 52%. This is close to doodlebug's budgeted framing.

### Gaps
- No published effectiveness numbers were found for Azure DevOps TIA, Parasoft or SeaLights.
- Teamscale's numbers are vendor-authored, on mutants and Java unit tests; no independent replication was found.

## Failure modes: non-code changes, cross-process/language, stale coverage, broad changes, end-to-end tests

### Takeaway
Graph and coverage RTS is safe only for dependencies it can observe. Configuration, data, CSS, templates and migrations, and anything executed in another process or language, are blind spots, and every tool handles them by falling back to all tests. OS-level file tracing (RTSLinux, IVU's build-system-aware multi-language RTS) closes the cross-process gap at some cost. Evidence on end-to-end tests is thin. It suggests per-test traces there are noisy because of startup and shared code, and that method-level traces with noise filtering are needed. Broad changes routinely select most or all of the suite.

### Cited Findings
- **Non-code files.**
  - Ekstazi tracks all files a test reads, including configuration, precisely because "when tests depend not only on the code under test but also on external files … collecting only the classes is not safe". — [Gligoric et al. 2015](https://users.ece.utexas.edu/~gligoric/papers/GligoricETAL15Ekstazi.pdf)
  - Class-level RTS can miss tests "due to changes to non-source code files like configuration files", whereas module-level RTS selects whole modules. — [Shi et al. 2019](https://par.nsf.gov/servlets/purl/10175678)
  - Azure TIA falls back to running all tests on HTML/CSS changes. — [Microsoft Learn](https://learn.microsoft.com/en-us/azure/devops/pipelines/test/test-impact-analysis)
  - Teamscale lists configuration-only changes as invisible. — [Jürgens et al. 2018](https://teamscale.com/hubfs/Publications/2018-test-impact-analysis-detecting-errors-early-despite-large-long-running-test-suites.pdf)
- **Cross-process and cross-language.**
  - RTSLinux (Celik et al., ESEC/FSE 2017; peer-reviewed) is a Linux kernel module that tracks file accesses across spawned processes and native code. On 21 Java projects that escape the JVM, it skips 74.17% of tests and saves 52.83% of test time on average. — [Celik et al. 2017](https://dl.acm.org/doi/10.1145/3106237.3106297) (search summary)
  - Build-system-aware multi-language RTS (Elsner et al., ICSE-SEIP 2022, IVU Traffic Technologies; peer-reviewed industry paper) detects at OS level all file artifacts a test depends on, because language-specific safe RTS was unsuitable. It was evaluated on 397 pull requests (about 2,700 commits). A citing paper reports up to 63% average reduction in end-to-end CI pipeline time. — [Elsner et al. 2022](https://dl.acm.org/doi/10.1145/3510457.3513078) (search summary; the 63% figure is secondary)
  - Azure TIA requires the system under test on the same machine, with IIS instrumentation configured separately. — [Microsoft Learn](https://learn.microsoft.com/en-us/azure/devops/pipelines/test/test-impact-analysis)
- **End-to-end tests (Elsner, Bertagnolli, Pretschner, Klaus, AST 2022; peer-reviewed short paper).**
  - microRTS, a distributed RTS for manual and automated end-to-end tests of microservices, was applied to 20 manual end-to-end tests over 12 versions of the German COVID-19 contact-tracing app.
  - Contrary to unit-test findings, method-level per-test traces were more suitable than class-level for end-to-end tests.
  - After semi-automatic filtering of irrelevant trace parts, 10-50% of tests could be excluded. — [Elsner et al. AST 2022](https://dl.acm.org/doi/abs/10.1145/3524481.3527217) (search summary; full text was bot-blocked)
- **Startup and shared-code noise.** In Python, eager imports execute global code during test initialisation, so "many tests exhibit broad coverage even without semantic dependence". That weakens coverage-based RTS. — [Wang et al. 2026](https://arxiv.org/abs/2605.25356)
- **Broad changes select most of the suite.**
  - GIB selected all modules in 65% of commits. — [Shi et al. 2019](https://par.nsf.gov/servlets/purl/10175678)
  - Meta saw ~10^4 targets per change. — [Machalica et al. 2019](https://arxiv.org/abs/1810.05286)
  - A `go.mod` bump impacts most of a Bazel workspace. — [bazel-diff README](https://github.com/Tinder/bazel-diff)
  - Changing `nx.json` affected all projects by default. — [Nx docs](https://nx.dev/docs/reference/deprecated/global-implicit-dependencies)
  - Ekstazi's per-project selection reached 38%. — [Gligoric et al. 2015](https://users.ece.utexas.edu/~gligoric/papers/GligoricETAL15Ekstazi.pdf)
- **Stale coverage and nondeterministic builds.**
  - Teamscale notes that TIA assumes coverage stability: after code or test changes, a test may no longer run through its recorded methods. — [Jürgens et al. 2018](https://teamscale.com/hubfs/Publications/2018-test-impact-analysis-detecting-errors-early-despite-large-long-running-test-suites.pdf)
  - In two Travis projects, compiling the same commit twice produced different `.class` files, which defeats checksum-based change detection. — [Shi et al. 2019](https://par.nsf.gov/servlets/purl/10175678)
- **Missed failures are mostly flaky.**
  - In the Travis replay, RTS missed 39 RetestAll failures; 38 of them were flaky. — [Shi et al. 2019](https://par.nsf.gov/servlets/purl/10175678)
  - At Google, 84% of transitions come from flaky tests. — [Leong et al. 2019](https://mpapad.github.io/publications/pdfs/ICSE-SEIP2019.pdf)
- **Unsafe selection is a deliberate trade-off.** Elsner et al. (ISSTA 2021) report that unsafe RTS saves about 84% of test execution time while still catching 90% of failures, and that simple heuristics often beat complex ML models. — [Elsner et al. 2021](https://dl.acm.org/doi/10.1145/3460319.3464834) (search summary)

### Inferences
- For a browser suite, the code under test runs in a server process and in browser JS, not in the test process. Per-test coverage therefore has to be collected from the server, and possibly the browser, and attributed to each test. Tests must run serially per server, or requests must be tagged per test. This is the Azure TIA / IIS and microRTS problem.
- Template, CSS, static-asset and migration changes need explicit file-to-test rules (an Ekstazi-style file-access record, or a hand-written map like Azure's XML) or a fallback. A pure code graph will miss them.
- Safe RTS cannot promise a fixed budget. On broad changes it degenerates to running everything, so a budgeted tool needs a ranking step on top of any graph.

### Gaps
- No peer-reviewed study of dependency- or coverage-based RTS for browser end-to-end suites of web apps (Playwright or Selenium against a Python or JS server) was found, apart from the microservice end-to-end short paper above.
- No numbers were found on how often each non-code change category (CSS, templates, migrations) occurs or causes failures.

## Cost of recording per-test coverage and refresh frequency

### Takeaway
Overhead is measured mostly for Java. Ekstazi's file-level collection adds about 15 percentage points of RetestAll time on average (AEC 68% versus AE 53%). Method or edge-level collection can make RTS slower than running everything (FaultTracer 279%; some MethSRTS variants above 5,000%). Dynamic tools refresh dependencies on every run they execute. Commercial TIA recommends periodic full runs to keep the map fresh. No overhead figures were found for Python (coverage.py / testmon) or for browser suites.

### Cited Findings
- **Ekstazi.**
  - Average time with collection is 68% of RetestAll versus 53% without. For long-running suites it is 46% versus 34%.
  - Per project, collection made the run exceed RetestAll for some short suites (up to 138%). — [Gligoric et al. 2015](https://users.ece.utexas.edu/~gligoric/papers/GligoricETAL15Ekstazi.pdf)
  - Ekstazi refreshes the dependencies of every test it runs, in each run (the C phase). Unselected tests keep their old dependencies. — [Gligoric et al. 2015](https://users.ece.utexas.edu/~gligoric/papers/GligoricETAL15Ekstazi.pdf)
- **HyRTS / FRTS.** AEC averages 53.66% and 58.67% of the original testing time. — [Zhang 2018](https://lingming.cs.illinois.edu/publications/icse2018.pdf)
- **Fine-grained collection.**
  - FaultTracer (edge-level) took 279% of RetestAll time on average. — [Gligoric et al. 2015](https://users.ece.utexas.edu/~gligoric/papers/GligoricETAL15Ekstazi.pdf)
  - MethSRTS with a 0-1-CFA call graph averaged 5,680.7% of RetestAll time. — [Legunsen et al. 2016](https://www.cs.cornell.edu/~legunsen/pubs/LegunsenETAL16StaticRTSStudy.pdf)
- **Lab versus CI.** In cloud CI the end-to-end advantage shrinks: about 76-80% of RetestAll build time for all techniques, because of compile and setup overhead. — [Shi et al. 2019](https://par.nsf.gov/servlets/purl/10175678)
- **Refresh in commercial TIA.**
  - Azure TIA recommends running all tests at a configured periodicity. — [Microsoft Learn](https://learn.microsoft.com/en-us/azure/devops/pipelines/test/test-impact-analysis)
  - Teamscale flags stale coverage as a limitation. — [Jürgens et al. 2018](https://teamscale.com/hubfs/Publications/2018-test-impact-analysis-detecting-errors-early-despite-large-long-running-test-suites.pdf)
  - Teamscale has a separate paper on obtaining coverage per test case. — [Teamscale 2017, Obtaining Coverage per Test Case](https://teamscale.com/hubfs/Publications/2017-obtaining-coverage-per-test-case.pdf) (not read)
- **Storage.** No source with per-test coverage storage sizes was found.

### Inferences
- For a 2-hour browser suite, the cost of coverage recording is probably small relative to test time, since browser and network wait dominates. That is the "long-running suite" regime in Ekstazi. However, it requires instrumenting the server process. It also requires refreshing coverage for every test that runs, plus periodic full runs, or the map goes stale as the app changes.

### Gaps
- No measured overhead was found for coverage.py, sys.monitoring-based tracing, server-side per-request coverage, or browser JS coverage in end-to-end tests.
- No published guidance quantifies how quickly coverage maps go stale (for example, the accuracy decay per N commits without a full run).
