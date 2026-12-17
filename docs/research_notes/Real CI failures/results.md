# Real CI failures: re-scoring the rankers on "this change broke these tests"

Date: 2026-12-11. Data: public GitHub Actions history of next.js, grafana and discourse, plus an attempt on cal.com that produced no cases. Case data are in `eval/cases/real-ci/` (gitignored). The scripts are next to this file.

Every earlier result here used a co-change proxy: a test counts as relevant if it was edited in the same commit as the code. This experiment replaces that label with real failures. A case is a pull request whose expensive tests failed in CI on a head commit, after flake filtering. The PR's code diff from its merge base is the query, and the rankers order the expensive tests at the merge base. Nothing was tuned on these cases. The rankers are the replay's code, unchanged.

**Embedding rankers.** These columns were added after `docs/research_notes/Embedding rung/results.md` was published. The main one is the embedding rung's best off-the-shelf model, Qwen3-Embedding-0.6B with query variant B (per-file query pieces). That choice was made on the rung's proxy evaluation, not on these cases. As requested, two more columns were added. One is granite-embedding-small-english-r2 off the shelf (47M parameters, the CPU-friendly one), also variant B. The other is the rung's fine-tuned granite (E1), labelled **granite-FT**.

granite-FT is allowed here because its training data predates every case. Training and validation used only default-branch commits before the rung's window start. Its validation windows end on 2026-05-27 for grafana, 2026-07-24 for discourse and 2026-09-14 for next.js. The earliest case merge bases are 2026-09-11 for grafana and discourse and 2026-11-19 for next.js. Its training label is co-change, not failure. The fine-tuned Qwen (LoRA) was not used.

Each test is embedded as it was at the case's merge base, with the rung's own `common.py` (encoder, chunking, query builder, pinned revisions, offline). A test's score is its best cosine over query pieces and test chunks. Each model is also fused with SP and with F-ALL by RRF (k=60), exactly as in the rung. A PR with no code file gets no query, so its ranking falls back to the random tie key, as for the other rankers.

Cost: one pass of each model over all of a repo's cases on the laptop GPU took 129 to 335 s per repo for Qwen and 19 to 57 s for granite. That time includes embedding every distinct test version.

## Answers

- **Cases.** next.js has 35 cases (54 failing tests, 24 cases confirmed). grafana has 98 (256 tests, 74 confirmed). discourse has 82 (188 tests, 68 confirmed). cal.com has 0. Pooled: 215 cases and 498 failing tests. These are small sets, next.js especially. Most raw failures did not survive the flake filters: 87% of (commit, test) pairs in next.js, 71% in grafana and 60% in discourse were dropped as re-run passes, default-branch breakage, same-day failures in other PRs, or passes on a later push without a relevant change.
- **SP is the best of the non-embedding methods.** SP is RRF of path tokens and BM25. Qwen alone is level with it at 10%: 59.5% against 59.1%. Pooled change-level recall at 10% of the suite:

  | SP | F-ALL | S1 | C2 | P2 | RANDOM |
  |---|---|---|---|---|---|
  | 59.1% | 54.4% | 54.4% | 43.7% | 41.9% | 18.1% |

  At 25 tests the figures are 48.8% for SP and 48.8% for F-ALL, against 12.1% for RANDOM. SP beats P2 by +17.2 points, interval [+12.1, +22.3], and beats C2 by +15.3, interval [+8.4, +22.8]. The confirmed subset (166 cases) shows the same order.
- **Co-change adds nothing measurable on top of SP.** F-ALL minus SP is -4.7 points at 10%, interval [-10.2, +0.5], and +3.7 at 25%, interval [-0.5, +7.9]. On the proxy F-ALL was level with or slightly above SP. C2 alone stays well below the text methods. Fusing it into F-ALL rescues it: F-ALL minus C2 is +10.7 at 10%.
- **The proxy's ordering mostly holds, but its levels are too high.** Bottom to top it is the same in all three repos: RANDOM, then P2 or C2, then S1, then the fusions. SP replaces F-ALL at the top. Absolute recall at 10% of the suite is 10 to 24 points lower than the proxy suggested. The largest drop is for word overlap alone (S1) in next.js.
- **Per repo, change-level recall at 10% of the suite.**

  | repo | SP | F-ALL | S1 | C2 | P2 | RANDOM |
  |---|---|---|---|---|---|---|
  | grafana | 56.1% | 50.0% | 50.0% | 40.8% | 39.8% | 18.6% |
  | discourse | 67.1% | 62.2% | 61.0% | 48.8% | 51.2% | 19.7% |
  | next.js | 48.6% | 48.6% | 51.4% | 40.0% | 25.7% | 13.0% |

  In next.js S1 beats SP by one case, and P2 is weak: its paths are long and generic.
- **Embeddings help on real failures, mostly at small budgets, and fusing them with SP or F-ALL is the most consistent gain.** Pooled change-level recall at 5% of the suite:

  | method | recall |
  |---|---|
  | SP | 44.7% |
  | Qwen alone | 51.2% |
  | RRF(Qwen, SP) | 51.6% |
  | RRF(Qwen, F-ALL) | 52.1% |
  | granite alone | 50.2% |
  | RRF(granite, SP) | 53.5% |
  | granite-FT + SP | 53.0% |

  Paired against SP at 5%, every fusion gains +7.0 to +8.8 points, with intervals above zero. Examples: RRF(Qwen, F-ALL) +7.4 [+2.3, +12.6]; RRF(granite, SP) +8.8 [+4.2, +13.5].

  At 10% and 25% the gains shrink and most intervals include zero. At 10%, RRF(Qwen, F-ALL) minus SP is +4.2 [-1.4, +10.2]. At 25%, RRF(Qwen, SP) minus SP is +5.1 [+0.9, +8.8]. At 100 tests none clears zero.

  Qwen alone is strongest at the very top: +7.0 [+1.4, +13.0] over SP at 1%, and 44.2% against 35.8% at 10 tests. granite alone trails SP at 10% and 25%, by -3.7 and -4.7 points (intervals include zero). Fine-tuning granite adds +1.4 to +3.3 points over the off-the-shelf granite at 5%, 10% and 25%. That is small, and it was not paired-tested.

  The gains come mostly from discourse (SP 51.2% to 63 to 67% at 5%) and next.js (granite-FT + SP 51.4% against SP 37.1% at 5%; 35 cases). In grafana they are small. Fusing an embedding into F-ALL also makes F-ALL useful again: RRF(Qwen, F-ALL) minus F-ALL is +8.8 [+4.2, +13.5] at 10%.

  This matches the rung's proxy result in direction: fusion is a consistent gain at 5%. Unlike on the proxy, the gain over SP fades at larger budgets.
- **Still far from "catch it every time".** Even the best method selects at least one failing test in only about 3 of 5 cases at 10% of the suite, and about 7 of 10 at 25%. The worst misses are failures in tests that share neither paths nor words with the change. Examples: a test-runner change (`run-tests.js`) followed by a CSS-order e2e failure (next.js #103073); a vendored `react-dom` update followed by an app-dir test failure (next.js #103178); a feature-flag registry change followed by a dashboard side-pane spec failure (grafana #134366); a stylesheet change followed by an AI-plugin homepage spec failure (discourse #47467). SP ranked the failing test in the bottom half of the suite in 2 of 32 next.js, 13 of 90 grafana and 4 of 66 discourse cases with a code change.

## Data: what was collected and what the filters removed

| step | next.js | grafana | discourse |
|---|---|---|---|
| window (PR runs created on or after) | 2026-11-20 | all listed | all listed |
| PR runs of the workflow listed | 4985 | 24352 | 10273 |
|   of which latest attempt failed | 997 | 2521 | 1526 |
| runs whose jobs were read (failed or re-run) | 1417 | 3526 | 2069 |
| failed expensive-test jobs (all attempts) | 2674 | 2015 | 1518 |
|   log parsed, failing tests found | 2253 | 1726 | 738 |
|   log parsed, no failing test (setup, build, runner loss) | 217 | 283 | 735 |
|   more than 50 failing tests in the job | 5 | 0 | 38 |
|   not read: run already over 50 failing tests | 199 | 0 | 0 |
|   log expired or missing | 0 | 6 | 7 |
| failed expensive-test jobs on the default branch (push runs) | 860 | 263 | 139 |
| PR head commits with failing expensive tests | 607 | 1258 | 559 |
|   dropped: more than 50 failing tests (infrastructure / wholesale) | 8 | 2 | 22 |
| (head commit, failing test) pairs in the rest | 1143 | 2245 | 1081 |
|   dropped: passed on a re-run of the same commit | 214 | 386 | 106 |
|   dropped: also failed on the default branch within 1 day | 339 | 557 | 115 |
|   dropped: also failed in another PR within 1 day | 388 | 510 | 333 |
|   dropped: passed on a later push that changed no code and not the test | 54 | 138 | 99 |
| pairs kept (filtered) | 148 | 654 | 428 |
|   of which confirmed | 100 | 516 | 282 |
|     failed on 2+ attempts/runs of the same commit | 3 | 19 | 19 |
|     passed after a later push that changed code or the test | 99 | 514 | 277 |
| PRs with kept pairs | 68 | 118 | 109 |
|   dropped: PR not against the default branch | 22 | 12 | 13 |
|   dropped: no failing test exists at the merge base | 11 | 8 | 14 |
| failing tests added by the PR itself (dropped) | 18 | 13 | 13 |
| failing tests from other repositories (dropped) | 0 | 3 | 9 |
| **cases (one per PR)** | 35 | 98 | 82 |
| **  of which with a confirmed failing test** | 24 | 74 | 68 |
| failing tests in cases | 54 | 256 | 188 |
|   confirmed | 41 | 207 | 142 |
|   modified by the PR itself | 5 | 11 | 8 |
| cases whose PR changed no code file (config, lockfiles, assets, tests only) | 3 | 8 | 16 |

Windows: grafana and discourse use every pull-request run listed from 2026-09-12 to 2026-12-10 (90 days, the log-retention limit). next.js uses PR runs created on or after 2026-11-20 (21 days) only (shorter on purpose: see Limits); its default-branch check uses `canary` push runs from one day earlier. The default-branch runs give the "broken on main" filter; only their failed expensive-test jobs were read.

Pairs are (PR head commit, failing test); one test can appear in several pairs if it failed on several commits of the same PR. The filters run in the order of the table and each pair is counted at the first filter that drops it. A case keeps the surviving failing tests of one head commit per PR.

How often each repo's real failures look like flakes or base breakage is itself a result: of the pairs that survived the mass filter, 87% (next.js), 71% (grafana) and 60% (discourse) were dropped as re-run passes, default-branch failures, same-day failures in another PR or passes on a later push without a relevant change (computed from the table: 1 - kept / pairs). In next.js the default-branch and other-PR filters alone remove 64% of pairs: in that window the same tests were failing on `canary` and across many PRs at once. The in-job retries (two in next.js, one in grafana and discourse) had already removed failures that passed on retry before any of this.

## Pooled results
### Pooled (next.js, grafana, discourse): filtered set, N = 215 cases, 498 failing tests

Change-level recall:

| budget | P2 | S1 | SP | C2 | F-ALL | Qwen | RRF(Qwen,SP) | RRF(Qwen,F-ALL) | granite | RRF(granite,SP) | RRF(granite,F-ALL) | granite-FT | RRF(granite-FT,SP) | RRF(granite-FT,F-ALL) | RANDOM |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1% | 20.9% | 27.9% | 32.6% | 21.9% | 29.3% | 39.5% | 36.3% | 36.7% | 34.4% | 34.4% | 34.4% | 36.7% | 35.3% | 35.8% | 2.7% |
| 5% | 35.8% | 42.3% | 44.7% | 36.7% | 45.1% | 51.2% | 51.6% | 52.1% | 50.2% | 53.5% | 52.1% | 51.6% | 53.0% | 51.6% | 10.0% |
| 10% | 41.9% | 54.4% | 59.1% | 43.7% | 54.4% | 59.5% | 60.9% | 63.3% | 55.3% | 60.5% | 60.9% | 58.6% | 60.9% | 60.0% | 18.1% |
| 25% | 59.1% | 71.6% | 70.7% | 57.7% | 74.4% | 72.6% | 75.8% | 74.4% | 66.0% | 72.1% | 72.6% | 68.4% | 72.1% | 73.5% | 36.9% |
| @10 | 27.4% | 32.1% | 35.8% | 28.8% | 33.0% | 44.2% | 40.9% | 42.8% | 38.1% | 40.0% | 40.5% | 40.0% | 41.9% | 41.4% | 5.7% |
| @25 | 38.1% | 45.6% | 48.8% | 36.3% | 48.8% | 51.2% | 54.4% | 55.8% | 48.8% | 54.0% | 53.0% | 50.7% | 55.3% | 54.4% | 12.1% |
| @50 | 46.5% | 56.7% | 58.6% | 46.5% | 60.5% | 60.5% | 65.1% | 64.2% | 56.7% | 61.4% | 63.7% | 59.5% | 61.9% | 61.9% | 20.8% |
| @100 | 57.7% | 68.8% | 70.7% | 57.2% | 70.7% | 69.8% | 72.6% | 73.0% | 68.4% | 73.0% | 73.5% | 68.4% | 72.6% | 74.4% | 36.5% |

Test-level recall:

| budget | P2 | S1 | SP | C2 | F-ALL | Qwen | RRF(Qwen,SP) | RRF(Qwen,F-ALL) | granite | RRF(granite,SP) | RRF(granite,F-ALL) | granite-FT | RRF(granite-FT,SP) | RRF(granite-FT,F-ALL) | RANDOM |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1% | 10.0% | 13.9% | 16.3% | 11.0% | 14.7% | 19.1% | 17.9% | 19.7% | 17.1% | 16.9% | 17.5% | 18.3% | 17.7% | 17.5% | 1.2% |
| 5% | 22.3% | 23.1% | 26.9% | 20.5% | 27.3% | 30.9% | 31.9% | 31.1% | 30.3% | 32.3% | 31.5% | 32.1% | 33.9% | 32.7% | 5.1% |
| 10% | 29.1% | 32.7% | 39.2% | 27.7% | 35.7% | 40.2% | 42.8% | 43.2% | 36.9% | 42.6% | 42.2% | 40.0% | 44.2% | 43.2% | 10.3% |
| 25% | 44.0% | 51.6% | 52.6% | 41.8% | 54.0% | 55.2% | 57.4% | 57.0% | 50.6% | 55.8% | 55.6% | 52.8% | 55.0% | 55.8% | 24.7% |
| @10 | 14.7% | 17.5% | 19.3% | 15.3% | 18.7% | 24.9% | 23.3% | 23.7% | 22.3% | 22.5% | 22.5% | 22.3% | 23.5% | 22.9% | 3.0% |
| @25 | 23.1% | 27.3% | 29.7% | 22.9% | 29.5% | 33.3% | 35.1% | 36.3% | 32.1% | 35.3% | 34.9% | 32.9% | 36.9% | 35.9% | 7.4% |
| @50 | 33.9% | 38.0% | 40.2% | 30.9% | 40.2% | 43.6% | 47.2% | 46.6% | 40.4% | 44.6% | 45.6% | 43.0% | 46.2% | 45.6% | 14.2% |
| @100 | 47.8% | 54.0% | 57.2% | 44.2% | 55.6% | 58.6% | 59.2% | 58.8% | 57.8% | 58.4% | 58.8% | 57.8% | 59.4% | 60.4% | 29.3% |

Paired differences in change-level recall, percentage points, 95% case-bootstrap interval:

| A - B | 1% | 5% | 10% | 25% | @25 | @100 |
|---|---|---|---|---|---|---|
| SP - P2 | +11.6 [+7.0, +16.7] | +8.8 [+4.2, +13.5] | +17.2 [+12.1, +22.3] | +11.6 [+6.0, +17.2] | +10.7 [+5.6, +15.8] | +13.0 [+8.4, +18.1] |
| S1 - P2 | +7.0 [+0.9, +13.0] | +6.5 [+0.0, +13.5] | +12.6 [+5.6, +19.1] | +12.6 [+6.0, +19.1] | +7.4 [+0.5, +14.4] | +11.2 [+5.6, +17.2] |
| F-ALL - SP | -3.3 [-8.8, +2.3] | +0.5 [-4.2, +5.1] | -4.7 [-10.2, +0.5] | +3.7 [-0.5, +7.9] | +0.0 [-5.1, +5.1] | +0.0 [-3.7, +3.7] |
| C2 - SP | -10.7 [-16.3, -5.1] | -7.9 [-14.9, -1.9] | -15.3 [-22.8, -8.4] | -13.0 [-20.0, -5.6] | -12.6 [-19.5, -6.0] | -13.5 [-20.0, -7.0] |
| F-ALL - C2 | +7.4 [+3.7, +11.6] | +8.4 [+3.3, +13.5] | +10.7 [+5.1, +16.3] | +16.7 [+11.6, +22.3] | +12.6 [+7.9, +17.7] | +13.5 [+7.9, +19.5] |
| SP - RANDOM | +29.9 [+23.7, +36.3] | +34.6 [+28.0, +41.3] | +41.0 [+34.8, +47.7] | +33.8 [+27.6, +40.4] | +36.7 [+30.3, +43.1] | +34.2 [+28.2, +40.3] |
| Qwen - SP | +7.0 [+1.4, +13.0] | +6.5 [+0.5, +12.6] | +0.5 [-5.6, +7.0] | +1.9 [-3.3, +7.4] | +2.3 [-4.2, +9.3] | -0.9 [-6.0, +4.7] |
| RRF(Qwen,SP) - SP | +3.7 [-0.5, +8.4] | +7.0 [+2.3, +12.1] | +1.9 [-3.3, +7.0] | +5.1 [+0.9, +8.8] | +5.6 [+0.5, +10.7] | +1.9 [-1.9, +5.6] |
| RRF(Qwen,F-ALL) - SP | +4.2 [-0.9, +9.3] | +7.4 [+2.3, +12.6] | +4.2 [-1.4, +10.2] | +3.7 [-1.4, +8.4] | +7.0 [+0.9, +13.0] | +2.3 [-1.9, +6.5] |
| RRF(Qwen,F-ALL) - F-ALL | +7.4 [+3.3, +11.6] | +7.0 [+2.8, +11.6] | +8.8 [+4.2, +13.5] | +0.0 [-4.2, +4.2] | +7.0 [+2.8, +11.6] | +2.3 [-0.9, +6.0] |
| granite - SP | +1.9 [-3.7, +7.9] | +5.6 [-0.5, +12.1] | -3.7 [-9.8, +2.3] | -4.7 [-10.2, +0.9] | +0.0 [-6.5, +6.5] | -2.3 [-7.9, +3.3] |
| RRF(granite,SP) - SP | +1.9 [-1.9, +6.0] | +8.8 [+4.2, +13.5] | +1.4 [-3.7, +6.5] | +1.4 [-2.8, +6.0] | +5.1 [+0.0, +10.2] | +2.3 [-1.4, +6.0] |
| RRF(granite,F-ALL) - SP | +1.9 [-3.3, +7.0] | +7.4 [+2.3, +13.0] | +1.9 [-3.3, +7.4] | +1.9 [-2.8, +6.5] | +4.2 [-1.4, +9.8] | +2.8 [-1.4, +7.0] |
| RRF(granite,F-ALL) - F-ALL | +5.1 [+0.9, +9.3] | +7.0 [+2.3, +12.1] | +6.5 [+2.3, +11.2] | -1.9 [-6.0, +1.9] | +4.2 [+0.0, +8.4] | +2.8 [-0.9, +6.5] |
| granite-FT - SP | +4.2 [-1.9, +10.2] | +7.0 [+1.4, +12.6] | -0.5 [-6.0, +4.7] | -2.3 [-7.9, +3.3] | +1.9 [-4.2, +8.4] | -2.3 [-7.4, +3.3] |
| RRF(granite-FT,SP) - SP | +2.8 [-1.4, +7.0] | +8.4 [+3.7, +13.5] | +1.9 [-2.8, +7.0] | +1.4 [-2.3, +5.1] | +6.5 [+1.4, +11.6] | +1.9 [-1.9, +6.0] |
| RRF(granite-FT,F-ALL) - SP | +3.3 [-1.9, +8.4] | +7.0 [+1.9, +12.6] | +0.9 [-4.2, +6.5] | +2.8 [-1.9, +7.4] | +5.6 [+0.0, +11.6] | +3.7 [-0.5, +8.4] |
| RRF(granite-FT,F-ALL) - F-ALL | +6.5 [+2.3, +11.2] | +6.5 [+1.9, +11.6] | +5.6 [+0.9, +10.2] | -0.9 [-4.7, +2.8] | +5.6 [+1.4, +10.2] | +3.7 [+0.0, +7.9] |

### Pooled (next.js, grafana, discourse): confirmed set, N = 166 cases, 390 failing tests

Change-level recall:

| budget | P2 | S1 | SP | C2 | F-ALL | Qwen | RRF(Qwen,SP) | RRF(Qwen,F-ALL) | granite | RRF(granite,SP) | RRF(granite,F-ALL) | granite-FT | RRF(granite-FT,SP) | RRF(granite-FT,F-ALL) | RANDOM |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1% | 24.1% | 29.5% | 33.1% | 23.5% | 31.9% | 42.8% | 39.2% | 39.8% | 36.7% | 36.1% | 36.1% | 38.6% | 36.7% | 38.6% | 2.7% |
| 5% | 40.4% | 44.0% | 47.6% | 39.2% | 47.6% | 55.4% | 54.8% | 55.4% | 54.2% | 57.2% | 54.8% | 54.8% | 55.4% | 53.6% | 10.0% |
| 10% | 44.6% | 56.0% | 60.8% | 45.8% | 55.4% | 63.3% | 62.7% | 65.1% | 58.4% | 62.7% | 62.7% | 60.8% | 63.3% | 61.4% | 17.8% |
| 25% | 60.2% | 72.9% | 72.3% | 59.0% | 75.3% | 76.5% | 78.3% | 76.5% | 69.3% | 75.3% | 74.1% | 72.3% | 74.7% | 75.3% | 36.2% |
| @10 | 31.3% | 32.5% | 38.0% | 31.3% | 34.3% | 48.2% | 43.4% | 44.6% | 39.8% | 41.6% | 41.6% | 41.0% | 44.0% | 42.8% | 5.8% |
| @25 | 41.6% | 45.8% | 50.0% | 38.6% | 50.0% | 55.4% | 57.2% | 58.4% | 51.8% | 57.2% | 54.8% | 51.8% | 57.8% | 55.4% | 12.3% |
| @50 | 47.6% | 55.4% | 59.0% | 47.0% | 60.8% | 63.9% | 68.1% | 66.9% | 58.4% | 64.5% | 65.1% | 62.0% | 62.7% | 62.0% | 20.7% |
| @100 | 57.8% | 68.1% | 70.5% | 56.6% | 70.5% | 72.9% | 75.3% | 75.3% | 72.3% | 74.7% | 75.3% | 71.1% | 73.5% | 75.9% | 35.4% |

Test-level recall:

| budget | P2 | S1 | SP | C2 | F-ALL | Qwen | RRF(Qwen,SP) | RRF(Qwen,F-ALL) | granite | RRF(granite,SP) | RRF(granite,F-ALL) | granite-FT | RRF(granite-FT,SP) | RRF(granite-FT,F-ALL) | RANDOM |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1% | 11.5% | 14.9% | 16.7% | 12.1% | 15.9% | 20.5% | 19.2% | 21.5% | 18.2% | 17.7% | 18.5% | 19.2% | 18.5% | 18.7% | 1.2% |
| 5% | 25.4% | 24.6% | 29.5% | 22.1% | 29.7% | 34.6% | 35.4% | 34.4% | 33.6% | 35.6% | 34.1% | 35.6% | 37.4% | 35.9% | 5.2% |
| 10% | 31.5% | 34.1% | 41.8% | 29.0% | 37.4% | 44.1% | 46.2% | 46.2% | 40.0% | 46.2% | 45.1% | 43.3% | 47.9% | 46.4% | 10.3% |
| 25% | 46.9% | 54.9% | 56.4% | 43.8% | 57.2% | 60.3% | 62.1% | 61.5% | 55.1% | 60.8% | 60.0% | 57.7% | 59.7% | 60.3% | 24.8% |
| @10 | 16.7% | 18.2% | 20.8% | 16.9% | 20.0% | 27.7% | 25.4% | 25.4% | 24.1% | 24.1% | 23.8% | 23.6% | 25.4% | 24.4% | 3.1% |
| @25 | 25.4% | 28.2% | 31.5% | 24.6% | 31.0% | 37.2% | 38.5% | 39.5% | 35.4% | 39.0% | 37.7% | 35.4% | 40.3% | 38.5% | 7.7% |
| @50 | 36.7% | 39.5% | 42.8% | 32.3% | 42.6% | 47.9% | 51.8% | 51.0% | 43.8% | 49.2% | 49.5% | 47.2% | 50.3% | 49.2% | 14.8% |
| @100 | 51.0% | 56.9% | 61.0% | 45.9% | 58.7% | 64.4% | 64.6% | 63.6% | 63.6% | 62.8% | 63.3% | 63.3% | 64.1% | 65.4% | 30.0% |

Paired differences in change-level recall, percentage points, 95% case-bootstrap interval:

| A - B | 1% | 5% | 10% | 25% | @25 | @100 |
|---|---|---|---|---|---|---|
| SP - P2 | +9.0 [+3.6, +14.5] | +7.2 [+1.8, +13.3] | +16.3 [+10.2, +22.3] | +12.0 [+6.0, +18.7] | +8.4 [+3.0, +14.5] | +12.7 [+7.2, +18.7] |
| S1 - P2 | +5.4 [-2.4, +12.7] | +3.6 [-4.8, +11.4] | +11.4 [+3.6, +19.3] | +12.7 [+5.4, +19.9] | +4.2 [-3.6, +12.0] | +10.2 [+3.0, +17.5] |
| F-ALL - SP | -1.2 [-7.2, +4.8] | +0.0 [-5.4, +5.4] | -5.4 [-10.8, +0.0] | +3.0 [-1.8, +7.8] | +0.0 [-6.0, +6.0] | +0.0 [-4.8, +4.8] |
| C2 - SP | -9.6 [-16.3, -3.0] | -8.4 [-15.7, -0.6] | -15.1 [-23.5, -6.6] | -13.3 [-21.1, -4.8] | -11.4 [-19.3, -3.0] | -13.9 [-21.7, -6.0] |
| F-ALL - C2 | +8.4 [+4.2, +13.3] | +8.4 [+2.4, +14.5] | +9.6 [+3.0, +16.3] | +16.3 [+10.2, +22.3] | +11.4 [+6.0, +16.9] | +13.9 [+7.8, +19.9] |
| SP - RANDOM | +30.4 [+23.3, +37.4] | +37.6 [+30.1, +45.3] | +43.1 [+35.6, +50.7] | +36.1 [+28.9, +43.4] | +37.7 [+30.1, +45.1] | +35.1 [+27.4, +42.7] |
| Qwen - SP | +9.6 [+2.4, +16.9] | +7.8 [+0.6, +15.7] | +2.4 [-4.8, +9.6] | +4.2 [-1.8, +10.2] | +5.4 [-2.4, +13.3] | +2.4 [-3.0, +8.4] |
| RRF(Qwen,SP) - SP | +6.0 [+1.2, +11.4] | +7.2 [+1.2, +13.3] | +1.8 [-3.6, +7.2] | +6.0 [+1.2, +10.8] | +7.2 [+0.6, +13.9] | +4.8 [+0.6, +9.6] |
| RRF(Qwen,F-ALL) - SP | +6.6 [+0.6, +12.7] | +7.8 [+1.8, +13.9] | +4.2 [-2.4, +10.8] | +4.2 [-1.8, +10.2] | +8.4 [+0.6, +15.7] | +4.8 [+0.0, +10.2] |
| RRF(Qwen,F-ALL) - F-ALL | +7.8 [+3.0, +12.7] | +7.8 [+3.0, +13.3] | +9.6 [+4.8, +15.1] | +1.2 [-3.6, +6.0] | +8.4 [+3.0, +13.9] | +4.8 [+0.6, +9.0] |
| granite - SP | +3.6 [-3.0, +10.8] | +6.6 [-0.6, +13.9] | -2.4 [-9.0, +4.8] | -3.0 [-9.6, +3.6] | +1.8 [-6.0, +9.6] | +1.8 [-4.2, +7.8] |
| RRF(granite,SP) - SP | +3.0 [-1.8, +8.4] | +9.6 [+3.6, +15.7] | +1.8 [-4.2, +7.2] | +3.0 [-1.8, +7.8] | +7.2 [+1.8, +13.3] | +4.2 [+0.0, +8.4] |
| RRF(granite,F-ALL) - SP | +3.0 [-3.0, +9.0] | +7.2 [+1.2, +13.9] | +1.8 [-4.2, +7.8] | +1.8 [-3.6, +7.8] | +4.8 [-1.8, +11.4] | +4.8 [+0.0, +9.6] |
| RRF(granite,F-ALL) - F-ALL | +4.2 [+0.0, +9.0] | +7.2 [+2.4, +12.7] | +7.2 [+2.4, +12.0] | -1.2 [-6.0, +3.6] | +4.8 [+0.0, +9.6] | +4.8 [+0.6, +9.0] |
| granite-FT - SP | +5.4 [-1.2, +12.7] | +7.2 [+0.6, +13.9] | +0.0 [-6.0, +6.0] | +0.0 [-6.6, +6.6] | +1.8 [-5.4, +9.0] | +0.6 [-5.4, +6.6] |
| RRF(granite-FT,SP) - SP | +3.6 [-1.2, +8.4] | +7.8 [+2.4, +13.9] | +2.4 [-3.0, +7.8] | +2.4 [-1.8, +6.6] | +7.8 [+1.8, +13.9] | +3.0 [-1.2, +7.2] |
| RRF(granite-FT,F-ALL) - SP | +5.4 [-0.6, +11.4] | +6.0 [+0.0, +12.0] | +0.6 [-6.0, +6.6] | +3.0 [-2.4, +8.4] | +5.4 [-1.2, +12.0] | +5.4 [+0.6, +10.2] |
| RRF(granite-FT,F-ALL) - F-ALL | +6.6 [+1.8, +11.4] | +6.0 [+1.2, +11.4] | +6.0 [+1.8, +10.8] | +0.0 [-4.2, +4.2] | +5.4 [+0.6, +10.2] | +5.4 [+1.2, +10.2] |

Pooled filtered set, cases with at least one changed code file: N = 188 cases, 412 tests. Change-level recall:

| budget | P2 | S1 | SP | C2 | F-ALL | Qwen | RRF(Qwen,SP) | RRF(Qwen,F-ALL) | granite | RRF(granite,SP) | RRF(granite,F-ALL) | granite-FT | RRF(granite-FT,SP) | RRF(granite-FT,F-ALL) | RANDOM |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 5% | 39.4% | 46.8% | 49.5% | 40.4% | 50.0% | 56.9% | 57.4% | 58.0% | 55.9% | 59.6% | 58.0% | 57.4% | 59.0% | 57.4% | 9.4% |
| 10% | 44.7% | 59.0% | 64.4% | 46.8% | 59.0% | 64.9% | 66.5% | 69.1% | 60.1% | 66.0% | 66.5% | 63.8% | 66.5% | 65.4% | 16.9% |
| 25% | 62.8% | 77.1% | 76.1% | 61.2% | 80.3% | 78.2% | 81.9% | 80.3% | 70.7% | 77.7% | 78.2% | 73.4% | 77.7% | 79.3% | 35.1% |
| @25 | 41.5% | 50.0% | 53.7% | 39.4% | 53.7% | 56.4% | 60.1% | 61.7% | 53.7% | 59.6% | 58.5% | 55.9% | 61.2% | 60.1% | 11.7% |
| @100 | 60.6% | 73.4% | 75.5% | 60.1% | 75.5% | 74.5% | 77.7% | 78.2% | 72.9% | 78.2% | 78.7% | 72.9% | 77.7% | 79.8% | 35.5% |

Pooled filtered set, failing tests the PR did not modify: N = 198 cases, 474 tests. Change-level recall:

| budget | P2 | S1 | SP | C2 | F-ALL | Qwen | RRF(Qwen,SP) | RRF(Qwen,F-ALL) | granite | RRF(granite,SP) | RRF(granite,F-ALL) | granite-FT | RRF(granite-FT,SP) | RRF(granite-FT,F-ALL) | RANDOM |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 5% | 34.8% | 40.9% | 42.9% | 35.4% | 43.9% | 48.5% | 49.5% | 50.0% | 47.0% | 50.5% | 49.0% | 49.0% | 50.5% | 49.0% | 10.2% |
| 10% | 41.4% | 52.5% | 58.1% | 42.4% | 54.0% | 57.6% | 59.1% | 61.6% | 52.5% | 58.6% | 59.1% | 56.6% | 59.1% | 58.1% | 18.6% |
| 25% | 57.6% | 71.2% | 69.7% | 57.1% | 73.7% | 71.7% | 75.3% | 73.7% | 64.6% | 71.2% | 71.7% | 67.2% | 71.2% | 72.7% | 37.3% |
| @25 | 37.9% | 43.4% | 47.0% | 34.8% | 47.0% | 48.5% | 52.0% | 53.5% | 46.0% | 51.5% | 50.5% | 48.5% | 53.5% | 52.0% | 12.3% |
| @100 | 57.6% | 68.2% | 70.2% | 56.1% | 70.2% | 68.7% | 72.2% | 72.7% | 66.7% | 71.7% | 72.2% | 67.2% | 71.7% | 73.7% | 37.0% |

Pooled filtered set, cases whose commit is not cold for co-change: N = 161 cases, 365 tests. Change-level recall:

| budget | P2 | S1 | SP | C2 | F-ALL | Qwen | RRF(Qwen,SP) | RRF(Qwen,F-ALL) | granite | RRF(granite,SP) | RRF(granite,F-ALL) | granite-FT | RRF(granite-FT,SP) | RRF(granite-FT,F-ALL) | RANDOM |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 5% | 39.1% | 49.1% | 50.3% | 44.1% | 51.6% | 60.9% | 59.6% | 60.9% | 57.8% | 61.5% | 60.9% | 60.2% | 62.1% | 60.9% | 9.7% |
| 10% | 45.3% | 59.6% | 64.6% | 50.9% | 59.6% | 67.1% | 67.7% | 71.4% | 61.5% | 67.7% | 68.3% | 65.8% | 67.7% | 66.5% | 16.9% |
| 25% | 62.7% | 77.0% | 75.2% | 64.0% | 79.5% | 80.1% | 80.7% | 80.7% | 71.4% | 76.4% | 77.0% | 73.9% | 76.4% | 78.3% | 35.1% |
| @25 | 40.4% | 49.7% | 52.8% | 42.2% | 54.0% | 57.8% | 60.2% | 62.1% | 54.0% | 59.6% | 59.0% | 56.5% | 60.9% | 60.9% | 11.3% |
| @100 | 58.4% | 70.8% | 72.7% | 61.5% | 73.9% | 73.9% | 75.2% | 76.4% | 71.4% | 75.2% | 76.4% | 71.4% | 74.5% | 77.6% | 33.5% |


## Per-repo results

### next.js: filtered set, N = 35 cases, 54 failing tests, suite size at merge base 2034 to 2690 (median 2072)

Change-level recall (share of cases with at least one failing test selected):

| budget | P2 | S1 | SP | C2 | F-ALL | Qwen | RRF(Qwen,SP) | RRF(Qwen,F-ALL) | granite | RRF(granite,SP) | RRF(granite,F-ALL) | granite-FT | RRF(granite-FT,SP) | RRF(granite-FT,F-ALL) | RANDOM |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1% | 11.4% | 28.6% | 28.6% | 17.1% | 22.9% | 22.9% | 28.6% | 28.6% | 20.0% | 22.9% | 22.9% | 28.6% | 31.4% | 25.7% | 1.6% |
| 5% | 22.9% | 40.0% | 37.1% | 34.3% | 37.1% | 40.0% | 42.9% | 40.0% | 40.0% | 48.6% | 45.7% | 48.6% | 51.4% | 51.4% | 6.4% |
| 10% | 25.7% | 51.4% | 48.6% | 40.0% | 48.6% | 57.1% | 57.1% | 57.1% | 48.6% | 54.3% | 51.4% | 57.1% | 54.3% | 54.3% | 13.0% |
| 25% | 37.1% | 80.0% | 74.3% | 54.3% | 74.3% | 74.3% | 80.0% | 74.3% | 60.0% | 74.3% | 68.6% | 62.9% | 74.3% | 71.4% | 34.3% |
| @10 | 8.6% | 22.9% | 20.0% | 14.3% | 17.1% | 20.0% | 22.9% | 20.0% | 14.3% | 17.1% | 20.0% | 22.9% | 22.9% | 22.9% | 0.9% |
| @25 | 11.4% | 31.4% | 28.6% | 17.1% | 28.6% | 22.9% | 28.6% | 28.6% | 20.0% | 25.7% | 22.9% | 31.4% | 34.3% | 37.1% | 2.0% |
| @50 | 14.3% | 34.3% | 34.3% | 20.0% | 37.1% | 28.6% | 34.3% | 40.0% | 28.6% | 34.3% | 34.3% | 40.0% | 45.7% | 42.9% | 3.3% |
| @100 | 22.9% | 40.0% | 37.1% | 31.4% | 37.1% | 40.0% | 42.9% | 40.0% | 40.0% | 45.7% | 45.7% | 45.7% | 48.6% | 48.6% | 6.1% |

Test-level recall (share of failing tests selected):

| budget | P2 | S1 | SP | C2 | F-ALL | Qwen | RRF(Qwen,SP) | RRF(Qwen,F-ALL) | granite | RRF(granite,SP) | RRF(granite,F-ALL) | granite-FT | RRF(granite-FT,SP) | RRF(granite-FT,F-ALL) | RANDOM |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1% | 7.4% | 20.4% | 18.5% | 13.0% | 16.7% | 14.8% | 20.4% | 22.2% | 13.0% | 14.8% | 16.7% | 22.2% | 24.1% | 16.7% | 1.0% |
| 5% | 31.5% | 31.5% | 37.0% | 27.8% | 35.2% | 33.3% | 35.2% | 33.3% | 29.6% | 37.0% | 37.0% | 44.4% | 51.9% | 51.9% | 4.3% |
| 10% | 35.2% | 38.9% | 53.7% | 37.0% | 46.3% | 44.4% | 51.9% | 50.0% | 38.9% | 53.7% | 46.3% | 55.6% | 55.6% | 57.4% | 9.4% |
| 25% | 44.4% | 61.1% | 72.2% | 51.9% | 72.2% | 63.0% | 75.9% | 74.1% | 55.6% | 72.2% | 70.4% | 68.5% | 74.1% | 72.2% | 26.2% |
| @10 | 5.6% | 16.7% | 13.0% | 11.1% | 11.1% | 13.0% | 16.7% | 13.0% | 9.3% | 11.1% | 13.0% | 14.8% | 14.8% | 14.8% | 0.6% |
| @25 | 7.4% | 22.2% | 18.5% | 13.0% | 20.4% | 14.8% | 20.4% | 22.2% | 13.0% | 16.7% | 16.7% | 24.1% | 27.8% | 24.1% | 1.3% |
| @50 | 24.1% | 24.1% | 24.1% | 14.8% | 25.9% | 20.4% | 25.9% | 29.6% | 20.4% | 25.9% | 24.1% | 37.0% | 42.6% | 37.0% | 2.1% |
| @100 | 31.5% | 31.5% | 35.2% | 24.1% | 35.2% | 33.3% | 35.2% | 33.3% | 29.6% | 35.2% | 35.2% | 42.6% | 50.0% | 50.0% | 4.0% |

Median rank of the best-ranked failing test as a share of the suite: P2 45.7%, S1 9.5%, SP 12.9%, C2 13.5%, F-ALL 11.1%, Qwen 7.8%, RRF(Qwen,SP) 7.3%, RRF(Qwen,F-ALL) 7.6%, granite 10.3%, RRF(granite,SP) 8.2%, RRF(granite,F-ALL) 6.9%, granite-FT 6.4%, RRF(granite-FT,SP) 3.9%, RRF(granite-FT,F-ALL) 4.2%, RANDOM 44.6%

### next.js: confirmed set, N = 24 cases, 41 failing tests, suite size at merge base 2034 to 2689 (median 2065)

Change-level recall (share of cases with at least one failing test selected):

| budget | P2 | S1 | SP | C2 | F-ALL | Qwen | RRF(Qwen,SP) | RRF(Qwen,F-ALL) | granite | RRF(granite,SP) | RRF(granite,F-ALL) | granite-FT | RRF(granite-FT,SP) | RRF(granite-FT,F-ALL) | RANDOM |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1% | 12.5% | 33.3% | 33.3% | 20.8% | 29.2% | 29.2% | 37.5% | 37.5% | 25.0% | 29.2% | 29.2% | 29.2% | 37.5% | 33.3% | 1.5% |
| 5% | 29.2% | 45.8% | 45.8% | 37.5% | 45.8% | 45.8% | 50.0% | 50.0% | 50.0% | 58.3% | 54.2% | 54.2% | 58.3% | 58.3% | 6.2% |
| 10% | 29.2% | 62.5% | 54.2% | 45.8% | 54.2% | 66.7% | 62.5% | 62.5% | 62.5% | 62.5% | 62.5% | 66.7% | 62.5% | 62.5% | 13.5% |
| 25% | 37.5% | 87.5% | 83.3% | 62.5% | 79.2% | 83.3% | 83.3% | 75.0% | 70.8% | 83.3% | 75.0% | 75.0% | 83.3% | 79.2% | 36.2% |
| @10 | 12.5% | 25.0% | 25.0% | 16.7% | 20.8% | 25.0% | 29.2% | 25.0% | 16.7% | 20.8% | 25.0% | 20.8% | 29.2% | 29.2% | 1.0% |
| @25 | 12.5% | 37.5% | 33.3% | 20.8% | 33.3% | 29.2% | 37.5% | 37.5% | 25.0% | 33.3% | 29.2% | 33.3% | 37.5% | 37.5% | 1.9% |
| @50 | 16.7% | 37.5% | 41.7% | 25.0% | 45.8% | 37.5% | 41.7% | 50.0% | 33.3% | 45.8% | 41.7% | 45.8% | 50.0% | 45.8% | 2.9% |
| @100 | 29.2% | 45.8% | 45.8% | 37.5% | 45.8% | 45.8% | 50.0% | 50.0% | 50.0% | 54.2% | 54.2% | 50.0% | 54.2% | 54.2% | 6.0% |

Test-level recall (share of failing tests selected):

| budget | P2 | S1 | SP | C2 | F-ALL | Qwen | RRF(Qwen,SP) | RRF(Qwen,F-ALL) | granite | RRF(granite,SP) | RRF(granite,F-ALL) | granite-FT | RRF(granite-FT,SP) | RRF(granite-FT,F-ALL) | RANDOM |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1% | 7.3% | 22.0% | 19.5% | 14.6% | 19.5% | 17.1% | 24.4% | 26.8% | 14.6% | 17.1% | 19.5% | 22.0% | 26.8% | 19.5% | 0.9% |
| 5% | 36.6% | 34.1% | 41.5% | 26.8% | 39.0% | 36.6% | 39.0% | 39.0% | 31.7% | 39.0% | 39.0% | 48.8% | 58.5% | 58.5% | 3.8% |
| 10% | 39.0% | 43.9% | 58.5% | 39.0% | 48.8% | 48.8% | 53.7% | 51.2% | 43.9% | 58.5% | 51.2% | 63.4% | 61.0% | 63.4% | 9.1% |
| 25% | 46.3% | 63.4% | 78.0% | 56.1% | 75.6% | 65.9% | 78.0% | 75.6% | 61.0% | 78.0% | 75.6% | 78.0% | 80.5% | 78.0% | 26.2% |
| @10 | 7.3% | 17.1% | 14.6% | 12.2% | 12.2% | 14.6% | 19.5% | 14.6% | 9.8% | 12.2% | 14.6% | 12.2% | 17.1% | 17.1% | 0.6% |
| @25 | 7.3% | 24.4% | 19.5% | 14.6% | 22.0% | 17.1% | 24.4% | 26.8% | 14.6% | 19.5% | 19.5% | 24.4% | 29.3% | 22.0% | 1.1% |
| @50 | 26.8% | 24.4% | 26.8% | 17.1% | 29.3% | 24.4% | 29.3% | 34.1% | 22.0% | 31.7% | 26.8% | 41.5% | 46.3% | 39.0% | 1.7% |
| @100 | 36.6% | 34.1% | 39.0% | 26.8% | 39.0% | 36.6% | 39.0% | 39.0% | 31.7% | 36.6% | 36.6% | 46.3% | 56.1% | 56.1% | 3.5% |

Median rank of the best-ranked failing test as a share of the suite: P2 38.2%, S1 6.9%, SP 8.4%, C2 11.9%, F-ALL 7.0%, Qwen 6.0%, RRF(Qwen,SP) 4.3%, RRF(Qwen,F-ALL) 4.0%, granite 5.1%, RRF(granite,SP) 4.4%, RRF(granite,F-ALL) 3.8%, granite-FT 4.9%, RRF(granite-FT,SP) 2.9%, RRF(granite-FT,F-ALL) 3.1%, RANDOM 44.3%

### grafana: filtered set, N = 98 cases, 256 failing tests, suite size at merge base 212 to 254 (median 225)

Change-level recall (share of cases with at least one failing test selected):

| budget | P2 | S1 | SP | C2 | F-ALL | Qwen | RRF(Qwen,SP) | RRF(Qwen,F-ALL) | granite | RRF(granite,SP) | RRF(granite,F-ALL) | granite-FT | RRF(granite-FT,SP) | RRF(granite-FT,F-ALL) | RANDOM |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1% | 19.4% | 26.5% | 31.6% | 21.4% | 27.6% | 36.7% | 32.7% | 32.7% | 31.6% | 31.6% | 30.6% | 33.7% | 32.7% | 30.6% | 3.4% |
| 5% | 31.6% | 37.8% | 41.8% | 35.7% | 38.8% | 44.9% | 44.9% | 46.9% | 41.8% | 44.9% | 41.8% | 42.9% | 44.9% | 42.9% | 10.9% |
| 10% | 39.8% | 50.0% | 56.1% | 40.8% | 50.0% | 52.0% | 53.1% | 60.2% | 45.9% | 53.1% | 55.1% | 50.0% | 54.1% | 54.1% | 18.6% |
| 25% | 58.2% | 67.3% | 67.3% | 56.1% | 72.4% | 66.3% | 74.5% | 71.4% | 58.2% | 67.3% | 70.4% | 63.3% | 67.3% | 70.4% | 35.6% |
| @10 | 31.6% | 34.7% | 37.8% | 34.7% | 34.7% | 44.9% | 41.8% | 44.9% | 40.8% | 42.9% | 40.8% | 41.8% | 42.9% | 40.8% | 9.5% |
| @25 | 41.8% | 51.0% | 56.1% | 42.9% | 53.1% | 53.1% | 58.2% | 61.2% | 46.9% | 56.1% | 56.1% | 50.0% | 56.1% | 54.1% | 19.0% |
| @50 | 55.1% | 64.3% | 66.3% | 56.1% | 69.4% | 65.3% | 72.4% | 69.4% | 57.1% | 63.3% | 67.3% | 59.2% | 63.3% | 65.3% | 31.9% |
| @100 | 70.4% | 80.6% | 82.7% | 71.4% | 81.6% | 76.5% | 81.6% | 83.7% | 74.5% | 81.6% | 83.7% | 73.5% | 80.6% | 84.7% | 55.7% |

Test-level recall (share of failing tests selected):

| budget | P2 | S1 | SP | C2 | F-ALL | Qwen | RRF(Qwen,SP) | RRF(Qwen,F-ALL) | granite | RRF(granite,SP) | RRF(granite,F-ALL) | granite-FT | RRF(granite-FT,SP) | RRF(granite-FT,F-ALL) | RANDOM |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1% | 8.6% | 11.7% | 14.5% | 9.4% | 11.7% | 15.6% | 14.5% | 16.0% | 14.5% | 14.1% | 13.7% | 14.8% | 14.5% | 13.7% | 1.3% |
| 5% | 15.2% | 19.1% | 21.1% | 17.2% | 20.7% | 25.8% | 25.8% | 24.6% | 25.0% | 25.0% | 23.0% | 25.4% | 26.2% | 23.4% | 5.4% |
| 10% | 21.5% | 28.5% | 31.6% | 24.6% | 28.9% | 35.2% | 35.2% | 37.9% | 32.0% | 35.9% | 37.1% | 33.2% | 36.7% | 35.5% | 10.5% |
| 25% | 39.1% | 50.0% | 46.5% | 38.3% | 47.3% | 52.0% | 53.9% | 52.7% | 46.1% | 51.6% | 52.3% | 47.7% | 50.0% | 51.6% | 24.4% |
| @10 | 15.2% | 17.6% | 19.1% | 16.4% | 18.8% | 25.0% | 23.4% | 23.8% | 24.2% | 23.0% | 21.9% | 23.0% | 23.4% | 21.5% | 4.6% |
| @25 | 23.4% | 30.5% | 32.8% | 26.2% | 30.9% | 36.3% | 37.9% | 39.5% | 32.8% | 37.9% | 37.5% | 33.6% | 37.9% | 36.7% | 11.2% |
| @50 | 36.3% | 44.9% | 44.5% | 37.5% | 44.5% | 49.6% | 52.3% | 51.6% | 44.1% | 48.0% | 49.6% | 44.9% | 47.7% | 48.0% | 21.7% |
| @100 | 54.3% | 66.8% | 66.4% | 55.9% | 64.1% | 69.9% | 68.0% | 68.4% | 69.9% | 67.2% | 68.8% | 66.8% | 65.6% | 68.4% | 45.0% |

Median rank of the best-ranked failing test as a share of the suite: P2 16.1%, S1 10.9%, SP 7.2%, C2 14.6%, F-ALL 10.3%, Qwen 7.1%, RRF(Qwen,SP) 6.2%, RRF(Qwen,F-ALL) 5.9%, granite 12.8%, RRF(granite,SP) 8.6%, RRF(granite,F-ALL) 7.3%, granite-FT 10.6%, RRF(granite-FT,SP) 7.9%, RRF(granite-FT,F-ALL) 7.4%, RANDOM 45.4%

### grafana: confirmed set, N = 74 cases, 207 failing tests, suite size at merge base 212 to 253 (median 222)

Change-level recall (share of cases with at least one failing test selected):

| budget | P2 | S1 | SP | C2 | F-ALL | Qwen | RRF(Qwen,SP) | RRF(Qwen,F-ALL) | granite | RRF(granite,SP) | RRF(granite,F-ALL) | granite-FT | RRF(granite-FT,SP) | RRF(granite-FT,F-ALL) | RANDOM |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1% | 24.3% | 31.1% | 31.1% | 23.0% | 29.7% | 39.2% | 35.1% | 35.1% | 33.8% | 32.4% | 31.1% | 35.1% | 33.8% | 32.4% | 3.6% |
| 5% | 37.8% | 39.2% | 44.6% | 39.2% | 39.2% | 48.6% | 45.9% | 47.3% | 43.2% | 45.9% | 40.5% | 44.6% | 44.6% | 41.9% | 11.4% |
| 10% | 44.6% | 50.0% | 56.8% | 43.2% | 50.0% | 55.4% | 52.7% | 60.8% | 45.9% | 52.7% | 52.7% | 50.0% | 54.1% | 52.7% | 19.6% |
| 25% | 56.8% | 66.2% | 66.2% | 55.4% | 70.3% | 68.9% | 77.0% | 73.0% | 58.1% | 68.9% | 68.9% | 64.9% | 67.6% | 68.9% | 35.9% |
| @10 | 37.8% | 36.5% | 39.2% | 37.8% | 35.1% | 48.6% | 43.2% | 44.6% | 41.9% | 43.2% | 39.2% | 43.2% | 43.2% | 39.2% | 10.0% |
| @25 | 47.3% | 50.0% | 56.8% | 45.9% | 52.7% | 56.8% | 58.1% | 60.8% | 47.3% | 56.8% | 54.1% | 48.6% | 56.8% | 52.7% | 20.1% |
| @50 | 56.8% | 60.8% | 64.9% | 55.4% | 67.6% | 67.6% | 74.3% | 70.3% | 56.8% | 63.5% | 64.9% | 60.8% | 62.2% | 63.5% | 32.8% |
| @100 | 67.6% | 75.7% | 77.0% | 68.9% | 75.7% | 78.4% | 82.4% | 82.4% | 77.0% | 79.7% | 82.4% | 75.7% | 78.4% | 83.8% | 55.3% |

Test-level recall (share of failing tests selected):

| budget | P2 | S1 | SP | C2 | F-ALL | Qwen | RRF(Qwen,SP) | RRF(Qwen,F-ALL) | granite | RRF(granite,SP) | RRF(granite,F-ALL) | granite-FT | RRF(granite-FT,SP) | RRF(granite-FT,F-ALL) | RANDOM |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1% | 10.1% | 13.0% | 14.0% | 9.7% | 12.1% | 15.9% | 15.0% | 16.9% | 15.0% | 14.0% | 13.5% | 15.0% | 14.5% | 14.0% | 1.3% |
| 5% | 17.4% | 19.8% | 22.2% | 18.4% | 21.3% | 28.0% | 27.1% | 25.1% | 26.6% | 26.1% | 22.7% | 27.1% | 27.1% | 23.7% | 5.5% |
| 10% | 22.7% | 28.0% | 31.9% | 25.1% | 28.5% | 37.7% | 36.2% | 38.6% | 33.3% | 37.2% | 37.2% | 34.3% | 37.7% | 35.7% | 10.8% |
| 25% | 39.6% | 51.2% | 47.3% | 38.2% | 46.9% | 55.1% | 56.5% | 55.1% | 48.3% | 54.1% | 54.1% | 49.8% | 52.2% | 53.1% | 24.8% |
| @10 | 17.4% | 18.4% | 19.8% | 17.4% | 19.3% | 27.1% | 24.6% | 24.2% | 25.6% | 23.7% | 21.7% | 24.2% | 24.2% | 21.3% | 4.7% |
| @25 | 25.1% | 30.0% | 33.3% | 27.1% | 30.4% | 39.1% | 39.1% | 40.1% | 34.3% | 39.6% | 37.7% | 34.3% | 39.1% | 37.2% | 11.7% |
| @50 | 37.7% | 44.9% | 44.9% | 37.2% | 44.4% | 52.2% | 54.6% | 53.6% | 45.9% | 50.2% | 50.7% | 47.3% | 49.3% | 49.3% | 22.4% |
| @100 | 55.1% | 67.6% | 67.1% | 56.0% | 63.8% | 74.4% | 71.0% | 70.0% | 74.9% | 69.1% | 71.0% | 71.0% | 67.1% | 70.5% | 45.6% |

Median rank of the best-ranked failing test as a share of the suite: P2 13.7%, S1 11.1%, SP 7.3%, C2 12.7%, F-ALL 10.4%, Qwen 5.7%, RRF(Qwen,SP) 6.8%, RRF(Qwen,F-ALL) 5.8%, granite 12.8%, RRF(granite,SP) 8.9%, RRF(granite,F-ALL) 8.7%, granite-FT 12.3%, RRF(granite-FT,SP) 8.0%, RRF(granite-FT,F-ALL) 8.1%, RANDOM 45.1%

### discourse: filtered set, N = 82 cases, 188 failing tests, suite size at merge base 613 to 704 (median 650)

Change-level recall (share of cases with at least one failing test selected):

| budget | P2 | S1 | SP | C2 | F-ALL | Qwen | RRF(Qwen,SP) | RRF(Qwen,F-ALL) | granite | RRF(granite,SP) | RRF(granite,F-ALL) | granite-FT | RRF(granite-FT,SP) | RRF(granite-FT,F-ALL) | RANDOM |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1% | 26.8% | 29.3% | 35.4% | 24.4% | 34.1% | 50.0% | 43.9% | 45.1% | 43.9% | 42.7% | 43.9% | 43.9% | 40.2% | 46.3% | 2.3% |
| 5% | 46.3% | 48.8% | 51.2% | 39.0% | 56.1% | 63.4% | 63.4% | 63.4% | 64.6% | 65.9% | 67.1% | 63.4% | 63.4% | 62.2% | 10.6% |
| 10% | 51.2% | 61.0% | 67.1% | 48.8% | 62.2% | 69.5% | 72.0% | 69.5% | 69.5% | 72.0% | 72.0% | 69.5% | 72.0% | 69.5% | 19.7% |
| 25% | 69.5% | 73.2% | 73.2% | 61.0% | 76.8% | 79.3% | 75.6% | 78.0% | 78.0% | 76.8% | 76.8% | 76.8% | 76.8% | 78.0% | 39.5% |
| @10 | 30.5% | 32.9% | 40.2% | 28.0% | 37.8% | 53.7% | 47.6% | 50.0% | 45.1% | 46.3% | 48.8% | 45.1% | 48.8% | 50.0% | 3.2% |
| @25 | 45.1% | 45.1% | 48.8% | 36.6% | 52.4% | 61.0% | 61.0% | 61.0% | 63.4% | 63.4% | 62.2% | 59.8% | 63.4% | 62.2% | 8.2% |
| @50 | 50.0% | 57.3% | 59.8% | 46.3% | 59.8% | 68.3% | 69.5% | 68.3% | 68.3% | 70.7% | 72.0% | 68.3% | 67.1% | 65.9% | 15.1% |
| @100 | 57.3% | 67.1% | 70.7% | 51.2% | 72.0% | 74.4% | 74.4% | 74.4% | 73.2% | 74.4% | 73.2% | 72.0% | 73.2% | 73.2% | 26.5% |

Test-level recall (share of failing tests selected):

| budget | P2 | S1 | SP | C2 | F-ALL | Qwen | RRF(Qwen,SP) | RRF(Qwen,F-ALL) | granite | RRF(granite,SP) | RRF(granite,F-ALL) | granite-FT | RRF(granite-FT,SP) | RRF(granite-FT,F-ALL) | RANDOM |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1% | 12.8% | 14.9% | 18.1% | 12.8% | 18.1% | 25.0% | 21.8% | 23.9% | 21.8% | 21.3% | 22.9% | 21.8% | 20.2% | 22.9% | 1.0% |
| 5% | 29.3% | 26.1% | 31.9% | 22.9% | 34.0% | 37.2% | 39.4% | 39.4% | 37.8% | 41.0% | 41.5% | 37.8% | 39.4% | 39.9% | 5.1% |
| 10% | 37.8% | 36.7% | 45.2% | 29.3% | 42.0% | 45.7% | 50.5% | 48.4% | 43.1% | 48.4% | 47.9% | 44.7% | 51.1% | 49.5% | 10.3% |
| 25% | 50.5% | 51.1% | 55.3% | 43.6% | 58.0% | 57.4% | 56.9% | 58.0% | 55.3% | 56.9% | 55.9% | 55.3% | 56.4% | 56.9% | 24.7% |
| @10 | 16.5% | 17.6% | 21.3% | 14.9% | 20.7% | 28.2% | 25.0% | 26.6% | 23.4% | 25.0% | 26.1% | 23.4% | 26.1% | 27.1% | 1.4% |
| @25 | 27.1% | 24.5% | 28.7% | 21.3% | 30.3% | 34.6% | 35.6% | 36.2% | 36.7% | 37.2% | 36.7% | 34.6% | 38.3% | 38.3% | 3.9% |
| @50 | 33.5% | 32.4% | 38.8% | 26.6% | 38.3% | 42.0% | 46.3% | 44.7% | 41.0% | 45.2% | 46.3% | 42.0% | 45.2% | 44.7% | 7.4% |
| @100 | 43.6% | 43.1% | 51.1% | 34.0% | 50.0% | 50.5% | 54.3% | 53.2% | 49.5% | 53.2% | 52.1% | 50.0% | 53.7% | 52.7% | 15.1% |

Median rank of the best-ranked failing test as a share of the suite: P2 8.0%, S1 5.3%, SP 5.1%, C2 11.7%, F-ALL 3.3%, Qwen 1.2%, RRF(Qwen,SP) 2.1%, RRF(Qwen,F-ALL) 1.7%, granite 2.0%, RRF(granite,SP) 2.2%, RRF(granite,F-ALL) 1.7%, granite-FT 2.2%, RRF(granite-FT,SP) 1.9%, RRF(granite-FT,F-ALL) 1.5%, RANDOM 45.2%

### discourse: confirmed set, N = 68 cases, 142 failing tests, suite size at merge base 613 to 704 (median 650)

Change-level recall (share of cases with at least one failing test selected):

| budget | P2 | S1 | SP | C2 | F-ALL | Qwen | RRF(Qwen,SP) | RRF(Qwen,F-ALL) | granite | RRF(granite,SP) | RRF(granite,F-ALL) | granite-FT | RRF(granite-FT,SP) | RRF(granite-FT,F-ALL) | RANDOM |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1% | 27.9% | 26.5% | 35.3% | 25.0% | 35.3% | 51.5% | 44.1% | 45.6% | 44.1% | 42.6% | 44.1% | 45.6% | 39.7% | 47.1% | 2.2% |
| 5% | 47.1% | 48.5% | 51.5% | 39.7% | 57.4% | 66.2% | 66.2% | 66.2% | 67.6% | 69.1% | 70.6% | 66.2% | 66.2% | 64.7% | 9.8% |
| 10% | 50.0% | 60.3% | 67.6% | 48.5% | 61.8% | 70.6% | 73.5% | 70.6% | 70.6% | 73.5% | 73.5% | 70.6% | 73.5% | 70.6% | 17.3% |
| 25% | 72.1% | 75.0% | 75.0% | 61.8% | 79.4% | 82.4% | 77.9% | 80.9% | 80.9% | 79.4% | 79.4% | 79.4% | 79.4% | 80.9% | 36.5% |
| @10 | 30.9% | 30.9% | 41.2% | 29.4% | 38.2% | 55.9% | 48.5% | 51.5% | 45.6% | 47.1% | 50.0% | 45.6% | 50.0% | 51.5% | 3.0% |
| @25 | 45.6% | 44.1% | 48.5% | 36.8% | 52.9% | 63.2% | 63.2% | 63.2% | 66.2% | 66.2% | 64.7% | 61.8% | 66.2% | 64.7% | 7.6% |
| @50 | 48.5% | 55.9% | 58.8% | 45.6% | 58.8% | 69.1% | 70.6% | 69.1% | 69.1% | 72.1% | 73.5% | 69.1% | 67.6% | 66.2% | 13.8% |
| @100 | 57.4% | 67.6% | 72.1% | 50.0% | 73.5% | 76.5% | 76.5% | 76.5% | 75.0% | 76.5% | 75.0% | 73.5% | 75.0% | 75.0% | 24.0% |

Test-level recall (share of failing tests selected):

| budget | P2 | S1 | SP | C2 | F-ALL | Qwen | RRF(Qwen,SP) | RRF(Qwen,F-ALL) | granite | RRF(granite,SP) | RRF(granite,F-ALL) | granite-FT | RRF(granite-FT,SP) | RRF(granite-FT,F-ALL) | RANDOM |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1% | 14.8% | 15.5% | 19.7% | 14.8% | 20.4% | 28.2% | 23.9% | 26.8% | 23.9% | 23.2% | 25.4% | 24.6% | 21.8% | 25.4% | 1.1% |
| 5% | 33.8% | 28.9% | 36.6% | 26.1% | 39.4% | 43.7% | 46.5% | 46.5% | 44.4% | 48.6% | 49.3% | 44.4% | 46.5% | 47.2% | 5.1% |
| 10% | 42.3% | 40.1% | 51.4% | 31.7% | 47.2% | 52.1% | 58.5% | 55.6% | 48.6% | 55.6% | 54.9% | 50.7% | 59.2% | 57.0% | 9.9% |
| 25% | 57.7% | 57.7% | 63.4% | 48.6% | 66.9% | 66.2% | 65.5% | 66.9% | 63.4% | 65.5% | 64.1% | 63.4% | 64.8% | 65.5% | 24.5% |
| @10 | 18.3% | 18.3% | 23.9% | 17.6% | 23.2% | 32.4% | 28.2% | 30.3% | 26.1% | 28.2% | 29.6% | 26.1% | 29.6% | 31.0% | 1.5% |
| @25 | 31.0% | 26.8% | 32.4% | 23.9% | 34.5% | 40.1% | 41.5% | 42.3% | 43.0% | 43.7% | 43.0% | 40.1% | 45.1% | 45.1% | 3.9% |
| @50 | 38.0% | 35.9% | 44.4% | 29.6% | 43.7% | 48.6% | 54.2% | 52.1% | 47.2% | 52.8% | 54.2% | 48.6% | 52.8% | 52.1% | 7.4% |
| @100 | 49.3% | 47.9% | 58.5% | 36.6% | 57.0% | 57.7% | 62.7% | 61.3% | 56.3% | 61.3% | 59.9% | 57.0% | 62.0% | 60.6% | 15.0% |

Median rank of the best-ranked failing test as a share of the suite: P2 10.0%, S1 5.3%, SP 5.1%, C2 14.3%, F-ALL 3.3%, Qwen 1.1%, RRF(Qwen,SP) 1.9%, RRF(Qwen,F-ALL) 1.5%, granite 2.0%, RRF(granite,SP) 1.9%, RRF(granite,F-ALL) 1.5%, granite-FT 2.0%, RRF(granite-FT,SP) 1.7%, RRF(granite-FT,F-ALL) 1.4%, RANDOM 45.6%


## Real failures vs the co-change proxy (test-level recall here, link-pair recall in the replay)

next.js (proxy: link pairs from the replay; real: failing tests, filtered set, N = 35 cases / 54 tests)

| method | 5% proxy | 5% real | 10% proxy | 10% real | 25% proxy | 25% real | @25 proxy | @25 real | @100 proxy | @100 real |
|---|---|---|---|---|---|---|---|---|---|---|
| P2 | 31.4% | 31.5% | 38.1% | 35.2% | 50.6% | 44.4% | 20.6% | 7.4% | 31.4% | 31.5% |
| S1 | 55.2% | 31.5% | 62.7% | 38.9% | 75.2% | 61.1% | 41.7% | 22.2% | 54.8% | 31.5% |
| SP | 54.8% | 37.0% | 63.7% | 53.7% | 76.1% | 72.2% | 41.6% | 18.5% | 54.7% | 35.2% |
| C2 | 43.5% | 27.8% | 48.5% | 37.0% | 58.8% | 51.9% | 34.6% | 13.0% | 43.6% | 24.1% |
| F-ALL | 57.3% | 35.2% | 64.5% | 46.3% | 76.4% | 72.2% | 42.7% | 20.4% | 57.3% | 35.2% |
| RANDOM | 4.9% | 4.3% | 10.0% | 9.4% | 25.3% | 26.2% | 1.2% | 1.3% | 4.8% | 4.0% |

Order at 10% of suite: proxy F-ALL > SP > S1 > C2 > P2 > RANDOM; real SP > F-ALL > S1 > C2 > P2 > RANDOM.

grafana (proxy: link pairs from the replay; real: failing tests, filtered set, N = 98 cases / 256 tests)

| method | 5% proxy | 5% real | 10% proxy | 10% real | 25% proxy | 25% real | @25 proxy | @25 real | @100 proxy | @100 real |
|---|---|---|---|---|---|---|---|---|---|---|
| P2 | 28.3% | 15.2% | 34.8% | 21.5% | 51.1% | 39.1% | 37.2% | 23.4% | 63.4% | 54.3% |
| S1 | 36.9% | 19.1% | 48.9% | 28.5% | 71.1% | 50.0% | 50.8% | 30.5% | 82.2% | 66.8% |
| SP | 42.2% | 21.1% | 52.6% | 31.6% | 67.7% | 46.5% | 53.8% | 32.8% | 82.5% | 66.4% |
| C2 | 30.5% | 17.2% | 36.0% | 24.6% | 57.2% | 38.3% | 36.6% | 26.2% | 71.4% | 55.9% |
| F-ALL | 37.8% | 20.7% | 47.1% | 28.9% | 70.8% | 47.3% | 48.3% | 30.9% | 86.8% | 64.1% |
| RANDOM | 5.2% | 5.4% | 10.3% | 10.5% | 25.1% | 24.4% | 11.2% | 11.2% | 44.5% | 45.0% |

Order at 10% of suite: proxy SP > S1 > F-ALL > C2 > P2 > RANDOM; real SP > F-ALL > S1 > C2 > P2 > RANDOM.

discourse (proxy: link pairs from the replay; real: failing tests, filtered set, N = 82 cases / 188 tests)

| method | 5% proxy | 5% real | 10% proxy | 10% real | 25% proxy | 25% real | @25 proxy | @25 real | @100 proxy | @100 real |
|---|---|---|---|---|---|---|---|---|---|---|
| P2 | 45.8% | 29.3% | 55.1% | 37.8% | 69.7% | 50.5% | 43.0% | 27.1% | 60.8% | 43.6% |
| S1 | 49.5% | 26.1% | 56.7% | 36.7% | 71.3% | 51.1% | 45.9% | 24.5% | 62.1% | 43.1% |
| SP | 58.4% | 31.9% | 65.0% | 45.2% | 76.4% | 55.3% | 55.1% | 28.7% | 69.2% | 51.1% |
| C2 | 44.7% | 22.9% | 52.4% | 29.3% | 65.3% | 43.6% | 42.7% | 21.3% | 56.8% | 34.0% |
| F-ALL | 58.0% | 34.0% | 67.3% | 42.0% | 77.8% | 58.0% | 53.6% | 30.3% | 71.9% | 50.0% |
| RANDOM | 5.2% | 5.1% | 10.3% | 10.3% | 25.5% | 24.7% | 4.0% | 3.9% | 16.0% | 15.1% |

Order at 10% of suite: proxy F-ALL > SP > S1 > P2 > C2 > RANDOM; real SP > F-ALL > P2 > S1 > C2 > RANDOM.

**Does the order of methods hold?** Mostly yes. The structure holds in all three repos: every text method beats RANDOM by a wide margin; C2 alone is the weakest method after P2 (below P2 in discourse); F-ALL is far above C2. The top changes. On the proxy, F-ALL was first or tied with SP in next.js and discourse. On real failures, SP is first at 10% of the suite in all three repos, at test level. At change level next.js has S1 ahead, by one case. Pooled over 215 cases, F-ALL minus SP at 10% is -4.7 points, interval [-10.2, +0.5]. At 25% it is +3.7, interval [-0.5, +7.9]. So the two are not separable. Co-change adds nothing measurable to SP on real failures, where on the proxy it added a little.

**Absolute levels are lower on real failures.** Test-level recall at 10% is 31.6% (grafana), 45.2% (discourse) and 53.7% (next.js) for SP. The proxy gave 52.6%, 65.0% and 63.7%. In grafana and discourse every method drops by roughly 15 to 21 points. In next.js the drop is largest for the word-overlap method S1 (-24 points) and smaller for SP (-10). That fits the concern behind this experiment: tests edited with code share its words more than tests that break because of it. Part of the gap may come from the measures, though, not from the label. The proxy counts link pairs (a test edited in the same commit). Here the unit is failing tests, and one PR's 9 failing tests count 9 times.

**C2 shifts in rank, P2 and S1 swap.**
- **C2:** on the proxy it was roughly level with P2 in grafana and discourse and above it in next.js. On real failures (test level, 10%) it stays slightly above P2 in grafana (24.6% against 21.5%) and next.js (37.0% against 35.2%) but falls well below it in discourse (29.3% against 37.8%).
- **P2 and S1:** in discourse they swap at test level: P2 37.8% against S1 36.7% at 10%. At change level S1 stays ahead, 61.0% against 51.2%.

## Examples


next.js (5 random cases with a code change, seed 42):

| PR | failing test (rank under each method; N = suite size) | conf. | P2 | S1 | SP | C2 | F-ALL | Qwen | RRF(Qwen,SP) | RRF(Qwen,F-ALL) | granite | RRF(granite,SP) | RRF(granite,F-ALL) | granite-FT | RRF(granite-FT,SP) | RRF(granite-FT,F-ALL) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| https://github.com/vercel/next.js/pull/101254 | `test/production/app-dir/route-scoped-cache-standalone/route-scoped-cache-standalone.test.ts`, N=2034 | yes | 2029 | 89 | 199 | 2031 | 431 | 1531 | 394 | 790 | 768 | 350 | 612 | 1217 | 367 | 729 |
| https://github.com/vercel/next.js/pull/101551 | `test/e2e/app-dir/explicit-parallel-route-children-known-limitations/explicit-parallel-route-children-known-limitations.test.ts`, N=2042 | yes | 334 | 337 | 357 | 1640 | 679 | 368 | 406 | 539 | 856 | 577 | 873 | 740 | 554 | 824 |
| https://github.com/vercel/next.js/pull/102707 | `test/e2e/image-optimizer/image-optimizer.test.ts`, N=2073 | yes | 1212 | 73 | 144 | 1105 | 182 | 257 | 173 | 202 | 804 | 284 | 332 | 523 | 231 | 272 |
| https://github.com/vercel/next.js/pull/102711 | `test/e2e/app-dir/server-source-maps/server-source-maps.test.ts`, N=2069 | yes | 1391 | 192 | 397 | 190 | 260 | 362 | 421 | 325 | 98 | 169 | 143 | 216 | 291 | 241 |
| https://github.com/vercel/next.js/pull/102877 | `test/production/eslint-config-next/eslint-config-next.test.ts` (+1 more), N=2087 | no | 1752 | 4 | 18 | 1747 | 24 | 223 | 38 | 47 | 243 | 52 | 60 | 51 | 24 | 22 |

grafana (5 random cases with a code change, seed 42):

| PR | failing test (rank under each method; N = suite size) | conf. | P2 | S1 | SP | C2 | F-ALL | Qwen | RRF(Qwen,SP) | RRF(Qwen,F-ALL) | granite | RRF(granite,SP) | RRF(granite,F-ALL) | granite-FT | RRF(granite-FT,SP) | RRF(granite-FT,F-ALL) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| https://github.com/grafana/grafana/pull/133347 | `e2e-playwright/dashboards-suite/dashboard-restore-v1.spec.ts` (+8 more), N=213 | yes | 84 | 3 | 18 | 9 | 6 | 33 | 14 | 10 | 7 | 3 | 2 | 6 | 3 | 1 |
| https://github.com/grafana/grafana/pull/133534 | `e2e-playwright/notebooks-suite/notebook-add-panel.spec.ts` (+1 more), N=219 | yes | 1 | 1 | 1 | 1 | 1 | 1 | 1 | 1 | 1 | 1 | 1 | 1 | 1 | 1 |
| https://github.com/grafana/grafana/pull/133589 | `e2e-playwright/dashboards-suite/new-query-variable.spec.ts`, N=220 | yes | 120 | 86 | 99 | 6 | 13 | 75 | 91 | 22 | 72 | 87 | 25 | 53 | 77 | 18 |
| https://github.com/grafana/grafana/pull/137449 | `e2e-playwright/plugin-e2e/plugin-e2e-api-tests/as-admin-user/variableEditPage.spec.ts`, N=213 | yes | 131 | 38 | 67 | 173 | 126 | 174 | 125 | 173 | 146 | 106 | 151 | 167 | 116 | 163 |
| https://github.com/grafana/grafana/pull/138998 | `e2e-playwright/dashboard-new-layouts/dashboard-panel-actions-popover.spec.ts`, N=252 | yes | 2 | 5 | 1 | 1 | 1 | 1 | 1 | 1 | 1 | 1 | 1 | 1 | 1 | 1 |

discourse (5 random cases with a code change, seed 42):

| PR | failing test (rank under each method; N = suite size) | conf. | P2 | S1 | SP | C2 | F-ALL | Qwen | RRF(Qwen,SP) | RRF(Qwen,F-ALL) | granite | RRF(granite,SP) | RRF(granite,F-ALL) | granite-FT | RRF(granite-FT,SP) | RRF(granite-FT,F-ALL) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| https://github.com/discourse/discourse/pull/43680 | `spec/system/nested_activity_log_spec.rb`, N=613 | yes | 171 | 12 | 58 | 150 | 85 | 95 | 75 | 96 | 133 | 87 | 107 | 57 | 52 | 70 |
| https://github.com/discourse/discourse/pull/44743 | `plugins/chat/spec/system/list_channels/drawer_spec.rb`, N=636 | yes | 3 | 346 | 3 | 1 | 1 | 4 | 4 | 1 | 2 | 1 | 1 | 2 | 2 | 1 |
| https://github.com/discourse/discourse/pull/45412 | `spec/system/topic_timeline_drag_spec.rb`, N=648 | yes | 2 | 3 | 2 | 8 | 1 | 1 | 1 | 1 | 1 | 1 | 1 | 3 | 2 | 1 |
| https://github.com/discourse/discourse/pull/45600 | `spec/system/composer/template_validation_spec.rb`, N=651 | yes | 442 | 35 | 73 | 183 | 101 | 39 | 35 | 45 | 3 | 8 | 11 | 81 | 56 | 81 |
| https://github.com/discourse/discourse/pull/47171 | `spec/system/code_signup_spec.rb`, N=649 | yes | 1 | 2 | 1 | 1 | 1 | 1 | 1 | 1 | 2 | 2 | 2 | 2 | 2 | 2 |

## Method as implemented

**Sources.** Public GitHub Actions history, read with `gh api` (GET only; no reruns, comments or other writes). Per repo, the workflow that runs the expensive tests on pull requests:

| repo | workflow | expensive-test jobs | in-job retry before a test counts as failed |
|---|---|---|---|
| next.js | `build-and-test` (`build_and_test.yml`) | every `test ...` job except unit, cargo, wasm/wasi, bench, devlow, NFT, integration, types | `run-tests.js` retries a failing file twice; a failure is the line `<file> failed to pass within 2 retries` |
| grafana | `End-to-end tests` (`pr-e2e-tests.yml`) | `Playwright E2E tests (k/8)` | Playwright `retries: 1` in CI; a failure is a test in the final `N failed` block (the `flaky` block is ignored) |
| discourse | `Tests` (`tests.yml`) | the five `* system` jobs | turbo_rspec retries failed examples once (`Retrying failed examples and logging flaky tests`); a failure is a `rspec ./...` line in the final pass |
| cal.com | `PR Update` (`pr.yml`, `pull_request_target`) | `E2E ...` jobs | not reached (see losses) |

So every failure counted here already failed at least twice inside one job (three times in next.js); the flake filters below come on top of that.

Failing test names are mapped to repo paths and kept only if they match the history check's expensive-test glob (`histcheck.py` `is_expensive_base`): next.js `test/(e2e|production|development)/**.test.{ts,js,tsx,jsx}`, grafana `e2e-playwright/**.spec.ts`, discourse `(plugins/<p>/)?spec/system/**_spec.rb`.

**Pipeline** (scripts next to this file):
1. `list_runs.py`: every run of the workflow per day (pull request event, and push to the default branch), split into 6-hour slices when a day exceeds the API's 1000-result cap.
2. `list_jobs.py`: jobs of every attempt (`filter=all`) for each run whose latest attempt failed or that had more than one attempt.
3. `fetch_logs.py`: streams the log of every failed expensive-test job and extracts the failing test files by regex (logs are untrusted text: matched, never executed or followed). A job is "mass" when it has more than 50 failing tests (next.js logs are streamed and cut off at 51; they are 2 to 10 MB each).
4. `build_cases.py`: flake filters, confirmation, cases (below). PR commits are fetched (`git fetch origin <sha>`) into the doodlebug-owned blobless clone in `workspaces/replay/<repo>/`; merge base = `git merge-base <failing sha> <default branch>`, i.e. the newest default-branch commit the PR head contains. Diffs are the PR's own diff from that merge base.
5. `score.py`: ranks every expensive test that exists at the merge base, with test content at the merge base, using the time-split replay's rankers imported unchanged from `replay.py` / `histcheck.py`.
6. `emb_score.py` (run by `emb_run.sh` with the embedding rung's own environment): adds an embedding ranker and its RRF fusions with SP and F-ALL. It reuses the rung's `common.py` unchanged and writes `eval/cases/real-ci/scored_emb/`. Models: Qwen3-Embedding-0.6B and granite-small-r2, both variant B and off the shelf, plus the rung's fine-tuned granite. See the note at the top.
7. `aggregate.py`: tables.

**Filters, in order, per (PR head commit, failing test) pair:**
- *mass*: a head commit whose failed expensive jobs list more than 50 distinct failing tests (or any job cut off as mass) is dropped whole (infrastructure or wholesale breakage).
- *flaky on re-run*: a later execution of the same job name on the same commit (a later attempt, or another run on the same SHA) that succeeded, or failed without this test, drops the pair.
- *default branch broken*: the test also failed in a default-branch push run of the same workflow within plus or minus 1 day of the PR failure.
- *other PR*: the test also failed in a different PR (different head branch) within plus or minus 1 day. Not in the brief; added because a test failing in two unrelated PRs on the same day is far more likely to be flaky or broken on the base than broken by either PR. Counted separately.
- *passed later without a relevant change*: the first later run of the same PR (new head commit) in which all expensive-test jobs completed and this test did not fail, where the PR's own changes (diff from its merge base, excluding files the default branch also changed between the two merge bases) did not change any code file or this test. Likely flaky; dropped and counted. (Jobs the workflow itself skipped, for example next.js test groups it decided not to run, do not count as incomplete.)

**Confirmed** pairs (a subset of what survives): the test failed on two or more attempts or runs of the same head commit ("repeat"), or a later push of the same PR made it pass and that push changed the PR's own code or the test ("fixed later").

**Cases.** One case per PR: the earliest failing head commit with at least one confirmed pair, else the earliest with any surviving pair. Case = (PR, failing head SHA, merge base, failing tests). Failing tests that the PR itself added are dropped (they do not exist at the merge base; a selector would run a new test anyway); tests that do not exist in the repository at all (discourse "official plugins" and themes live in other repositories) are dropped. Tests the PR modified are kept and flagged. PRs whose base branch is not the default branch are dropped. The "confirmed" set is the confirmed tests of cases that have at least one.

**Rankers** (identical code to the replay; defaults, nothing tuned on these cases): P2 (path tokens), S1 (BM25 over test contents, query = identifiers and string literals from the PR's code diff), SP = RRF(P2, S1), C2 (co-change with directory back-off, H=1000, alpha=0.5, trained online on the default branch's first-parent history in the replay clone up to and including the merge base, bulk commits over 50 paths skipped), F-ALL = RRF(C2, SP), RANDOM (20 permutations). Code files = the history check's `is_code` rules applied to the PR's diff; a PR with no code file gets no query (P2 and S1 then order by the random tie key, C2 by nothing).

**Measures.** Budget k = ceil(p x N) for p = 1, 5, 10, 25% (N = expensive tests at the merge base) or k = 10, 25, 50, 100 tests. Change-level recall = share of cases where at least one failing test ranks within k. Test-level recall = share of all failing tests (pooled) ranking within k. RANDOM is the mean over its 20 draws. Paired differences use 2000 case-level bootstrap resamples.

## Limits (read before using any number)

- **Small sets.** next.js has 35 cases (54 failing tests) from a 21-day window and is a small set; grafana and discourse are under 100 cases each. Cases within a repo are not independent (the same flaky-looking test recurs across PRs, the same subsystem breaks repeatedly). Intervals are case-bootstrap only.
- **The label is still noisy.** Every failure here already failed again inside its own job (Playwright retry, turbo_rspec retry pass, next.js 2 retries), and the filters remove re-run passes, default-branch breakage and same-day failures in other PRs. What remains is "failed in this PR's CI, consistently within the job, not explained by the base or by other PRs", which is a much better label than co-change but not proof that the PR caused it. The strongest subset, "failed on two attempts of the same commit", is tiny (3, 19 and 19 pairs in next.js, grafana and discourse). Most confirmations are "fixed later": a later push of the same PR changed code and the test then passed. A PR author usually pushes code changes anyway, so this confirms little beyond the filters; the confirmed set scores almost the same as the filtered set, which is consistent with that.
- **Filters can also remove real breakages.** The "other PR within 1 day" filter drops a real regression that two PRs share (for example two stacked PRs from the same author with different branch names). The "default branch within 1 day" filter drops a PR failure if the same test happened to be broken on the base at the time. Both were applied as defined, without manual review.
- **Selection of the case's commit.** One case per PR, preferring the earliest commit with a confirmed failure. Cases are therefore biased toward PRs that went on to fix the failure (merged or still active), and toward early commits of a PR.
- **Merge base and diff.** The diff is the PR head against `git merge-base(head, default branch)` from today's default branch, i.e. against the newest base commit the head contains. GitHub's `pull_request` runs test a merge of the head into the base tip of the moment, which can include base changes the head did not have; those are not in the query.
- **Universe.** All expensive tests at the merge base per the history check's glob. next.js CI runs only some of them in some modes (for example turbopack manifests, React-version matrix), and grafana's Playwright projects include a few tests outside the glob (`*.ts` without `.spec`); failures there were ignored. Tests the PR added are not ranked (dropped and counted); tests the PR modified are ranked with their merge-base content and flagged (a selector that always runs modified tests would catch those).
- **No code change.** 3 to 16 cases per repo changed no code file under the history check's rules (lockfiles, configs, fixtures, assets, CI files). All rankers return nothing for them (ranks are the random tie order), which pulls every ranker toward RANDOM equally; the sensitivity table shows the subset with code changes.
- **Windows and caps.** Logs expire after 90 days; the run listing started 2026-09-12. next.js was capped at PR runs from 2026-11-20 (21 of the 90 days) because its job listings are slow (frequent HTTP 502 on `filter=all`, about 4 API calls per run) and its logs are 2 to 10 MB per job; an attempt to read back to 2026-11-12 was stopped part-way when the API rate limit made it too slow, and the window was set to the period fully covered; within a run, next.js job logs stop being read once the run has more than 50 distinct failing tests (counted as mass). The GitHub API rate limit (5000 requests per hour) was the binding constraint and was hit three times.
- **cal.com** produced no case: in this window nearly all `PR Update` runs come from forks and end at a trust check (811 of 907 failed runs ran no test job), the default branch stopped receiving commits on 2026-11-13, and the only E2E failures were `E2E API v2` jobs (not in the expensive glob) in CI-maintenance PRs. Older cal.com logs had expired.
- **Different measures from the proxy.** The proxy reports link-pair recall over 400 newest qualifying commits with test edits; here the test-level recall is over failing tests and the change-level recall over PRs. They are put side by side for the order of methods, not as a like-for-like difference.
- **Embedding columns.** The Qwen model and query variant were the winners on the rung's proxy evaluation, which covers the same repositories at an earlier window, so the choice is not independent of these repositories. It was made without seeing these cases. Three embedding models and two fusions each add 9 columns, and many paired comparisons are reported. With that many comparisons, an interval that just excludes zero is weak evidence. granite-FT was trained on co-change pairs from before every case's merge base (dates above), so it has seen no case. It has seen the same repositories' earlier history.
