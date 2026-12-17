# Flaky tests: can history or test code predict them, and does flake-awareness help ranking?

Date: 2026-12-12. Side experiment on the data cached for `docs/research_notes/Real CI failures/` (next.js, grafana, discourse; public GitHub Actions history, 2026-09-12 to 2026-12-10, next.js 2026-11-19 on). No new GitHub calls, no tests run, no GPU. Scripts: `prep.py` (test-file features from the local blobless clones, lazy fetch disabled, read-only) and `flaky.py` (everything else). The full output of `flaky.py` is appended below.

## Method

**Events.** One event is a (commit, test) pair from `<repo>.cases.json` field `pairs`: a test that failed in an expensive-test job of a PR commit, after the job's own in-job retries, in a run that was not a "mass failure". 4,469 events: next.js 1,143 (266 tests), grafana 2,245 (202), discourse 1,081 (330). The time of an event is when the test first failed on that commit.

**Two flake labels, both heuristic.**
- *rerun*: the same job on the same commit ran again later and the test did not fail. Clean but sparse, and it exists only where someone re-ran the job: 18.7% (next.js), 17.2% (grafana), 9.8% (discourse) of events.
- *broad*: rerun, or the test also failed on the default branch within plus or minus 1 day, or in another PR within plus or minus 1 day, or passed on a later push of the PR with no relevant change. 87.1%, 70.9% and 60.4% of events. This label means "probably not caused by this change" and mixes real flakes with base breakage and widespread breakage; it is not proof of flakiness.

**Q1 (history).** Per repo the window is split at the 60% quantile of event time. Train: events before the cut. Rate for a test = (decayed flakes + 2 x prior) / (decayed events + 2), half-life 14 days, prior = the training base rate. Test: events after the cut, AUC of the rate against the label, with a bootstrap over distinct test files. "split" uses only the first 60% (static). "online" uses, for each later event, all events at least 1 day older, which is how a gate would use it. A failure-count-only score is the comparison.

**Q2 (code).** 13 features from the test file text at the earliest merge base whose blob is local: log(1 + count) of regex hits for sleep/waitForTimeout/setTimeout/delay, timeout, retry/eventually/poll/waitFor, animation/scroll/hover/drag/viewport, network, clock/Date/Time, random, shared state/global/cookie/env, ordering (serial, .only, order), skip/fixme/flaky, browser/page vocabulary, plus log lines and log test count. L2 logistic regression (C=0.3) on standardized features; a keyword score (sleep+timeout+retry+animation) as the simple comparison. 4,231 events in 717 test files have content (the rest are files absent at every available merge base). Evaluated: first-60% to last-40% (pooled), the same restricted to tests never seen in the first 60%, leave-one-repo-out, and 5-fold CV grouped by test file.

**Q3 (ranking).** Cases and rankings are the real-failure cases (215 cases, 166 confirmed) with SP and F-ALL full rankings from the cached `.full.pkl` files. New score = 1/(60 + rank) x (1 - P(flaky))^gamma, with gamma 0.5, 1 and 3 all reported (not selected). P(flaky) uses only events at least 1 day before the case's merge-base date, with the broad label: `history` (the Q1 rate), `one-sided` (history, but only tests above the base rate are penalized), `history + code prior` (unseen tests get the leave-one-repo-out code-model probability), `code only`. RRF(granite, SP) was not re-ranked: the cached files hold embedding ranks only for the failing tests, not the full ranking, and regenerating it needs the GPU. Recall is change-level (a case hits if any failing test is in the top k), as in the real-failure study. Known-flaky pairs are the case commit's own (commit, test) pairs removed by the flake filters, restricted to the case's test universe.

## Results

### Q1: history predicts flakes, moderately

Pooled, last 40% of the window (N = 1,795 events, 494 tests):

| label | base rate | AUC, static split [95% CI] | AUC, online [95% CI] | AUC, online, tests with history only (N) | precision in top 10% by rate (static) |
|---|---|---|---|---|---|
| rerun | 14.8% | 0.633 [0.568, 0.694] | 0.667 [0.613, 0.717] | 0.695 (1,303) | 32.2% (base 14.8%) |
| broad | 71.8% | 0.655 [0.603, 0.708] | 0.703 [0.645, 0.754] | 0.733 (1,303) | 91.1% (base 71.8%) |

Per repo, rerun AUC static/online is 0.63/0.49 (next.js, 459 events), 0.63/0.68 (grafana, 902) and 0.61/0.68 (discourse, 434), with intervals about 0.2 wide; the broad label gives 0.44 to 0.75 (next.js static 0.44 is below chance). next.js has only 3 weeks of data. Restricted to tests that have history, online rerun AUC is 0.69 to 0.77 per repo. The comparison score, the decayed failure count alone, gives top-10% rerun precision of 16.7% static and 20.0% online pooled, against 32.2% and 31.7% for the rate and a base of 14.8%, so the flake rate adds to plain failure frequency. So: history carries real signal about which failures are flaky (AUC about 0.65 to 0.70 pooled, precision about 2x the base rate at the top for the rerun label), but it is modest, and most tests have little history.

### Q2: code does not predict flakes in a way that transfers

| evaluation | rerun AUC | broad AUC |
|---|---|---|
| time split, pooled (test N=1,684 events, 438 files) | 0.577 [0.477, 0.659] | 0.619 [0.540, 0.692] |
| time split, last-40% events of unseen tests (690, 258) | 0.599 [0.429, 0.731] | 0.632 [0.487, 0.743] |
| train on two repos, test on next.js / grafana / discourse | 0.323 / 0.559 / 0.480 | 0.552 / 0.608 / 0.504 |
| grouped 5-fold by test file (4,231 events, 717 files) | 0.561 [0.490, 0.645] | 0.596 [0.526, 0.657] |

The keyword score is similar (0.55 to 0.60 on the time splits). Strongest features: retry/eventually/waitFor vocabulary (+, the only one whose sign agrees in all three leave-one-repo-out fits for both labels; single-feature AUC 0.57 rerun, 0.64 broad), ordering words (serial, .only, order; +), test file length (+ for broad), and browser vocabulary (negative, all folds). Fixed sleeps and timeouts, which the prior was that they would matter, are weak (single-feature AUC 0.51 to 0.54). Cross-repo transfer is at chance or below (next.js rerun AUC 0.32, i.e. inverted), so as a cold start this is not usable. The vocabulary mostly separates test suites (browser versus not, long versus short) rather than flaky files.

### Q3: flake-awareness did not help ranking here

Confirmed cases (N = 166), SP ranking. Recall, with paired difference to "before" in points and a bootstrap 95% interval:

| variant | 1% | 5% | 10% | @25 |
|---|---|---|---|---|
| before | 33.1% | 47.6% | 60.8% | 50.0% |
| history, gamma 1 | 25.9% (-7.2 [-13.9, -1.2]) | 47.6% (+0.0) | 60.2% (-0.6) | 48.2% (-1.8) |
| history, gamma 3 | 17.5% (-15.7 [-23.5, -8.4]) | 45.8% (-1.8) | 56.6% (-4.2) | 42.8% (-7.2) |
| history one-sided, gamma 1 | 30.7% (-2.4 [-4.8, -0.6]) | 44.6% (-3.0) | 56.6% (-4.2 [-7.8, -1.2]) | 46.4% (-3.6) |
| history + code prior, gamma 1 | 21.7% (-11.4) | 43.4% (-4.2) | 56.0% (-4.8) | 41.0% (-9.0) |
| code only, gamma 1 | 21.1% (-12.0) | 37.3% (-10.2) | 54.2% (-6.6) | 38.6% (-11.4) |

F-ALL base (same cases): history gamma 1 gives +3.0 [-2.4, +7.8] at 5% and +3.0 [-2.4, +8.4] at 10% but -10.2 [-15.7, -4.2] at 1%; the other variants are mostly at or below zero. The 188-case subset with at least 100 prior events and the all-filtered view (N = 215) give the same picture; the only interval above zero in the whole set is F-ALL with history plus code prior at 10% on the 188-case subset (+6.9 [+0.0, +13.8], one cell among about 200, so not evidence). No SP variant improved on "before" with an interval above zero anywhere; most small-budget cells fell.

Known-flaky pairs in the top (150 pairs from 43 of the 215 cases; re-run-pass pairs: only 1, so that subset cannot be measured). SP before: 13 / 36 / 54 / 36 at 1% / 5% / 10% / @25. After, gamma 3: history 9 / 29 / 57 / 34; one-sided 10 / 34 / 46 / 27; history + code prior 5 / 19 / 37 / 21; code only 7 / 25 / 39 / 22. F-ALL is similar. So the penalty can remove up to about 40% of known-flaky pairs from the top, but only the code-prior variants do so clearly, and they pay for it in recall (above). History-only moves them little (57 against 54 at 10%).

Why it does not help: confirmed failing tests are often tests that fail frequently, so their history looks flaky too; the penalty hits real failures as hard as flakes, and unseen tests get the base rate. A relevance score that already puts the changed code's tests first is a strong prior that a flake rate of AUC 0.65 cannot beat.

## Limits

- Rerun data is sparse: only 15 to 19% of events have a rerun label of any kind, and only 1 known-flaky pair sits in a case universe. The strict label could not be used for Q3.
- Labels are heuristic. "Broad" includes base breakage and cross-PR breakage; a test that fails everywhere for a day is counted flaky. Its 72% base rate makes AUC the right measure, not accuracy.
- Events cluster: the same tests recur, PRs share days. Intervals bootstrap over test files (Q1, Q2) or cases (Q3) and are still optimistic. next.js has 3 weeks of data.
- Failures only: tests that passed are not recorded, so "failure rate" is not available, only "flake share among failures". Flaky blocks inside a job (pass on in-job retry) were not parsed.
- Test content is the earliest locally available version, not the version at each event (the clones are blobless). Regex features are crude.
- gamma values and the 14-day half-life were fixed up front, not tuned; the cases are the development set (the real-failure study's cases are not a sealed set).
- RRF(granite, SP) not re-ranked (see Method).

## Full output of flaky.py


### Event counts

| repo | failure events (sha,test) | distinct tests | window | rerun-flaky | broad-flaky | filter-survivors |
|---|---|---|---|---|---|---|
| nextjs | 1143 | 266 | 11-19 to 12-10 | 214 (18.7%) | 995 (87.1%) | 148 |
| grafana | 2245 | 202 | 09-13 to 12-10 | 386 (17.2%) | 1591 (70.9%) | 654 |
| discourse | 1081 | 330 | 09-14 to 12-10 | 106 (9.8%) | 653 (60.4%) | 428 |

### Label = rerun

| setting | repo | N test events (tests) | base rate | AUC rate [95% CI] | AUC rate, seen tests only (N) | prec@top10% rate | prec@top10% failure-count | base rate seen |
|---|---|---|---|---|---|---|---|---|
| split | nextjs | 459 (169) | 13.1% | 0.632 [0.509, 0.741] | 0.730 (132) | 21.7% | 2.2% | 11.4% |
| online | nextjs | 459 (169) | 13.1% | 0.489 [0.322, 0.659] | 0.735 (231) | 17.4% | 2.2% | 10.0% |
| split | grafana | 902 (158) | 18.2% | 0.633 [0.557, 0.696] | 0.645 (682) | 33.3% | 28.9% | 18.9% |
| online | grafana | 902 (158) | 18.2% | 0.679 [0.623, 0.721] | 0.687 (791) | 36.7% | 27.8% | 18.6% |
| split | discourse | 434 (167) | 9.4% | 0.606 [0.447, 0.736] | 0.532 (219) | 4.7% | 0.0% | 5.9% |
| online | discourse | 434 (167) | 9.4% | 0.683 [0.566, 0.760] | 0.770 (281) | 27.9% | 14.0% | 8.9% |
| split | pooled | 1795 (494) | 14.8% | 0.633 [0.568, 0.694] | 0.679 (1033) | 32.2% | 16.7% | 15.2% |
| online | pooled | 1795 (494) | 14.8% | 0.667 [0.613, 0.717] | 0.695 (1303) | 31.7% | 20.0% | 15.0% |

### Label = broad

| setting | repo | N test events (tests) | base rate | AUC rate [95% CI] | AUC rate, seen tests only (N) | prec@top10% rate | prec@top10% failure-count | base rate seen |
|---|---|---|---|---|---|---|---|---|
| split | nextjs | 459 (169) | 82.1% | 0.443 [0.336, 0.543] | 0.412 (132) | 82.6% | 95.7% | 88.6% |
| online | nextjs | 459 (169) | 82.1% | 0.588 [0.455, 0.723] | 0.469 (231) | 87.0% | 100.0% | 91.3% |
| split | grafana | 902 (158) | 73.7% | 0.622 [0.519, 0.700] | 0.630 (682) | 92.2% | 91.1% | 77.9% |
| online | grafana | 902 (158) | 73.7% | 0.643 [0.538, 0.714] | 0.661 (791) | 92.2% | 92.2% | 74.7% |
| split | discourse | 434 (167) | 56.9% | 0.629 [0.534, 0.714] | 0.720 (219) | 97.7% | 69.8% | 59.4% |
| online | discourse | 434 (167) | 56.9% | 0.754 [0.674, 0.815] | 0.814 (281) | 93.0% | 58.1% | 60.5% |
| split | pooled | 1795 (494) | 71.8% | 0.655 [0.603, 0.708] | 0.674 (1033) | 91.1% | 92.2% | 75.3% |
| online | pooled | 1795 (494) | 71.8% | 0.703 [0.645, 0.754] | 0.733 (1303) | 90.6% | 91.1% | 74.6% |

### Q2 code features


### Label = rerun (events with test content: N=4231, tests=717, base 16.2%)

| evaluation | train N | test N (tests) | test base rate | AUC LR [95% CI] | AUC keyword score |
|---|---|---|---|---|---|
| time split (first 60% to last 40%), all repos pooled | 2547 | 1684 (438) | 15.0% | 0.577 [0.477, 0.659] | 0.550 |
| time split, last-40% events of tests never seen in first 60% | 2547 | 690 (258) | 14.1% | 0.599 [0.429, 0.731] | 0.565 |
| leave-one-repo-out: train on others, test on nextjs | 3139 | 1092 (236) | 19.4% | 0.323 [0.241, 0.434] | 0.425 |
| leave-one-repo-out: train on others, test on grafana | 2015 | 2216 (194) | 17.4% | 0.559 [0.479, 0.650] | 0.600 |
| leave-one-repo-out: train on others, test on discourse | 3308 | 923 (287) | 9.6% | 0.480 [0.309, 0.675] | 0.562 |
| 5-fold CV grouped by test file (all events) | ~3384 | 4231 (717) | 16.2% | 0.561 [0.490, 0.645] | 0.575 |

Standardized LR coefficients (all data) and single-feature AUC:

| feature | coef | single-feature AUC |
|---|---|---|
| retry | +0.55 | 0.570 |
| net | -0.49 | 0.438 |
| order | +0.25 | 0.554 |
| browser | -0.24 | 0.461 |
| shared | -0.20 | 0.434 |
| anim | +0.15 | 0.539 |
| timeout | -0.14 | 0.502 |
| clock | +0.14 | 0.475 |
| ntests | -0.11 | 0.445 |
| sleep | -0.10 | 0.512 |
| skip | +0.08 | 0.489 |
| lines | -0.03 | 0.466 |
| random | -0.00 | 0.487 |

LOO-repo coefficient sign agreement (coef per fit):

| feature | w/o nextjs | w/o grafana | w/o discourse |
|---|---|---|---|
| retry | +0.21 | +0.86 | +0.51 |
| net | -0.02 | -0.90 | -0.45 |
| order | +0.16 | +0.25 | +0.24 |
| browser | -0.41 | -0.13 | -0.25 |
| shared | -0.21 | -0.32 | -0.04 |
| anim | +0.25 | +0.15 | +0.14 |

### Label = broad (events with test content: N=4231, tests=717, base 73.2%)

| evaluation | train N | test N (tests) | test base rate | AUC LR [95% CI] | AUC keyword score |
|---|---|---|---|---|---|
| time split (first 60% to last 40%), all repos pooled | 2547 | 1684 (438) | 72.4% | 0.619 [0.540, 0.692] | 0.596 |
| time split, last-40% events of tests never seen in first 60% | 2547 | 690 (258) | 69.4% | 0.632 [0.487, 0.743] | 0.623 |
| leave-one-repo-out: train on others, test on nextjs | 3139 | 1092 (236) | 89.5% | 0.552 [0.461, 0.646] | 0.607 |
| leave-one-repo-out: train on others, test on grafana | 2015 | 2216 (194) | 71.5% | 0.608 [0.512, 0.680] | 0.570 |
| leave-one-repo-out: train on others, test on discourse | 3308 | 923 (287) | 58.0% | 0.504 [0.401, 0.604] | 0.508 |
| 5-fold CV grouped by test file (all events) | ~3384 | 4231 (717) | 73.2% | 0.596 [0.526, 0.657] | 0.600 |

Standardized LR coefficients (all data) and single-feature AUC:

| feature | coef | single-feature AUC |
|---|---|---|
| retry | +0.57 | 0.638 |
| lines | +0.45 | 0.570 |
| order | +0.42 | 0.579 |
| browser | -0.35 | 0.455 |
| shared | -0.20 | 0.497 |
| ntests | -0.20 | 0.511 |
| timeout | -0.15 | 0.541 |
| skip | +0.09 | 0.550 |
| anim | -0.08 | 0.506 |
| clock | +0.06 | 0.507 |
| sleep | -0.04 | 0.541 |
| random | +0.01 | 0.515 |
| net | -0.01 | 0.559 |

LOO-repo coefficient sign agreement (coef per fit):

| feature | w/o nextjs | w/o grafana | w/o discourse |
|---|---|---|---|
| retry | +0.23 | +0.81 | +0.61 |
| lines | +0.58 | +0.12 | +0.46 |
| order | +0.44 | +0.47 | +0.26 |
| browser | -0.17 | -0.12 | -0.53 |
| shared | -0.15 | -0.26 | -0.04 |
| ntests | -0.48 | -0.06 | -0.10 |

### Q3 re-ranking

(sanity: recomputed SP ranks equal the stored SP ranks for 498 of 498 failing tests)

### all cases: change-level recall, confirmed cases (N=166 cases)


SP base ranking; cells: recall (paired diff vs before [95% CI])

| variant | 1% | 5% | 10% | @25 |
|---|---|---|---|---|
| before | 33.1% | 47.6% | 60.8% | 50.0% |
| history, g=0.5 | 28.9% (-4.2 [-9.0, +0.0]) | 47.6% (+0.0 [-6.0, +6.0]) | 59.6% (-1.2 [-6.0, +3.6]) | 48.2% (-1.8 [-6.6, +3.0]) |
| history, g=1 | 25.9% (-7.2 [-13.9, -1.2]) | 47.6% (+0.0 [-6.0, +6.0]) | 60.2% (-0.6 [-6.6, +4.8]) | 48.2% (-1.8 [-7.2, +3.6]) |
| history, g=3 | 17.5% (-15.7 [-23.5, -8.4]) | 45.8% (-1.8 [-9.6, +6.0]) | 56.6% (-4.2 [-11.4, +2.4]) | 42.8% (-7.2 [-14.5, +0.0]) |
| history, one-sided, g=0.5 | 30.7% (-2.4 [-4.8, -0.6]) | 44.6% (-3.0 [-6.6, +0.0]) | 56.6% (-4.2 [-7.8, -1.2]) | 47.6% (-2.4 [-6.0, +0.6]) |
| history, one-sided, g=1 | 30.7% (-2.4 [-4.8, -0.6]) | 44.6% (-3.0 [-6.0, +0.0]) | 56.6% (-4.2 [-7.8, -1.2]) | 46.4% (-3.6 [-7.2, +0.0]) |
| history, one-sided, g=3 | 30.1% (-3.0 [-5.4, -0.6]) | 44.6% (-3.0 [-6.6, +0.6]) | 56.0% (-4.8 [-9.0, -1.2]) | 45.8% (-4.2 [-7.8, -0.6]) |
| history, code prior, g=0.5 | 24.1% (-9.0 [-15.7, -2.4]) | 44.6% (-3.0 [-9.0, +3.0]) | 58.4% (-2.4 [-9.0, +3.6]) | 44.6% (-5.4 [-10.8, +0.6]) |
| history, code prior, g=1 | 21.7% (-11.4 [-18.7, -4.2]) | 43.4% (-4.2 [-12.0, +3.0]) | 56.0% (-4.8 [-12.0, +2.4]) | 41.0% (-9.0 [-16.3, -1.2]) |
| history, code prior, g=3 | 12.7% (-20.5 [-28.3, -13.2]) | 41.6% (-6.0 [-15.1, +3.0]) | 51.2% (-9.6 [-18.1, -1.2]) | 36.7% (-13.3 [-21.1, -4.8]) |
| code only, g=0.5 | 20.5% (-12.7 [-19.3, -7.2]) | 42.2% (-5.4 [-10.8, +0.0]) | 56.6% (-4.2 [-10.2, +1.2]) | 44.6% (-5.4 [-10.3, +0.0]) |
| code only, g=1 | 21.1% (-12.0 [-18.7, -4.8]) | 37.3% (-10.2 [-17.5, -2.4]) | 54.2% (-6.6 [-13.3, -0.6]) | 38.6% (-11.4 [-18.1, -5.4]) |
| code only, g=3 | 13.9% (-19.3 [-25.9, -12.6]) | 34.9% (-12.7 [-21.7, -4.2]) | 44.0% (-16.9 [-25.3, -7.8]) | 30.7% (-19.3 [-27.1, -11.4]) |

F-ALL base ranking; cells: recall (paired diff vs before [95% CI])

| variant | 1% | 5% | 10% | @25 |
|---|---|---|---|---|
| before | 31.9% | 47.6% | 55.4% | 50.0% |
| history, g=0.5 | 26.5% (-5.4 [-10.8, -0.6]) | 51.2% (+3.6 [-1.2, +7.8]) | 57.2% (+1.8 [-3.0, +6.0]) | 49.4% (-0.6 [-4.2, +3.0]) |
| history, g=1 | 21.7% (-10.2 [-15.7, -4.2]) | 50.6% (+3.0 [-1.8, +8.4]) | 58.4% (+3.0 [-2.4, +8.4]) | 49.4% (-0.6 [-5.4, +4.8]) |
| history, g=3 | 18.7% (-13.3 [-20.5, -6.0]) | 42.8% (-4.8 [-12.0, +3.0]) | 56.0% (+0.6 [-5.4, +6.6]) | 39.2% (-10.8 [-18.1, -3.0]) |
| history, one-sided, g=0.5 | 31.3% (-0.6 [-3.6, +2.4]) | 44.6% (-3.0 [-6.0, -0.6]) | 54.2% (-1.2 [-4.2, +1.8]) | 49.4% (-0.6 [-3.6, +2.4]) |
| history, one-sided, g=1 | 31.3% (-0.6 [-3.6, +2.4]) | 46.4% (-1.2 [-4.2, +2.4]) | 53.6% (-1.8 [-5.4, +1.2]) | 50.0% (+0.0 [-3.6, +3.6]) |
| history, one-sided, g=3 | 30.7% (-1.2 [-4.8, +1.8]) | 46.4% (-1.2 [-4.8, +1.8]) | 55.4% (+0.0 [-4.2, +4.2]) | 49.4% (-0.6 [-4.8, +3.6]) |
| history, code prior, g=0.5 | 22.9% (-9.0 [-16.3, -1.8]) | 49.4% (+1.8 [-2.4, +6.0]) | 58.4% (+3.0 [-2.4, +8.4]) | 47.6% (-2.4 [-7.2, +2.4]) |
| history, code prior, g=1 | 19.9% (-12.0 [-19.3, -4.8]) | 44.6% (-3.0 [-9.0, +3.0]) | 59.0% (+3.6 [-2.4, +9.6]) | 43.4% (-6.6 [-12.7, -0.6]) |
| history, code prior, g=3 | 13.9% (-18.1 [-25.3, -10.8]) | 39.8% (-7.8 [-15.7, +0.6]) | 51.8% (-3.6 [-11.4, +4.8]) | 36.7% (-13.3 [-20.5, -6.6]) |
| code only, g=0.5 | 19.3% (-12.7 [-19.3, -6.0]) | 44.0% (-3.6 [-7.8, +0.0]) | 54.8% (-0.6 [-4.8, +4.2]) | 45.8% (-4.2 [-9.0, +0.0]) |
| code only, g=1 | 19.3% (-12.7 [-19.9, -4.8]) | 38.6% (-9.0 [-15.1, -3.0]) | 55.4% (+0.0 [-6.6, +5.4]) | 38.6% (-11.4 [-18.1, -4.8]) |
| code only, g=3 | 13.3% (-18.7 [-26.5, -11.4]) | 32.5% (-15.1 [-22.9, -7.8]) | 45.2% (-10.2 [-19.3, -1.8]) | 29.5% (-20.5 [-28.3, -12.7]) |

### all cases: change-level recall, all filtered cases (N=215 cases)


SP base ranking; cells: recall (paired diff vs before [95% CI])

| variant | 1% | 5% | 10% | @25 |
|---|---|---|---|---|
| before | 32.6% | 44.7% | 59.1% | 48.8% |
| history, g=0.5 | 27.0% (-5.6 [-10.2, -0.9]) | 46.0% (+1.4 [-3.7, +7.0]) | 57.2% (-1.9 [-6.5, +2.8]) | 45.6% (-3.3 [-7.9, +1.9]) |
| history, g=1 | 24.7% (-7.9 [-13.5, -2.3]) | 44.7% (+0.0 [-6.0, +5.6]) | 57.2% (-1.9 [-7.9, +4.2]) | 45.1% (-3.7 [-8.8, +1.4]) |
| history, g=3 | 16.7% (-15.8 [-21.9, -9.3]) | 42.3% (-2.3 [-8.4, +4.7]) | 53.5% (-5.6 [-12.1, +0.9]) | 40.0% (-8.8 [-15.8, -2.3]) |
| history, one-sided, g=0.5 | 28.4% (-4.2 [-7.0, -1.9]) | 40.9% (-3.7 [-6.5, -0.9]) | 53.5% (-5.6 [-9.3, -2.3]) | 44.2% (-4.7 [-8.4, -0.9]) |
| history, one-sided, g=1 | 28.4% (-4.2 [-7.0, -1.9]) | 40.0% (-4.7 [-7.9, -1.9]) | 53.5% (-5.6 [-9.3, -2.3]) | 42.8% (-6.0 [-10.2, -2.3]) |
| history, one-sided, g=3 | 27.9% (-4.7 [-7.9, -1.9]) | 39.5% (-5.1 [-8.4, -1.9]) | 52.1% (-7.0 [-11.2, -3.3]) | 41.9% (-7.0 [-11.2, -3.3]) |
| history, code prior, g=0.5 | 23.3% (-9.3 [-15.3, -3.7]) | 42.8% (-1.9 [-7.0, +3.3]) | 59.1% (+0.0 [-6.5, +6.5]) | 43.7% (-5.1 [-10.7, +0.0]) |
| history, code prior, g=1 | 21.4% (-11.2 [-17.2, -4.7]) | 41.4% (-3.3 [-10.2, +3.7]) | 56.7% (-2.3 [-9.3, +4.7]) | 41.4% (-7.4 [-14.0, -1.4]) |
| history, code prior, g=3 | 13.5% (-19.1 [-26.0, -12.6]) | 38.6% (-6.0 [-13.0, +0.9]) | 51.6% (-7.4 [-15.3, +0.5]) | 35.3% (-13.5 [-20.9, -6.5]) |
| code only, g=0.5 | 19.5% (-13.0 [-18.1, -7.9]) | 40.9% (-3.7 [-8.8, +0.9]) | 59.5% (+0.5 [-5.1, +5.6]) | 45.1% (-3.7 [-8.4, +1.4]) |
| code only, g=1 | 20.0% (-12.6 [-18.6, -7.0]) | 37.2% (-7.4 [-14.0, -1.4]) | 56.7% (-2.3 [-9.3, +4.2]) | 39.1% (-9.8 [-15.8, -4.2]) |
| code only, g=3 | 13.5% (-19.1 [-25.1, -13.0]) | 34.4% (-10.2 [-18.1, -2.3]) | 47.4% (-11.6 [-20.0, -3.3]) | 30.7% (-18.1 [-26.0, -10.7]) |

F-ALL base ranking; cells: recall (paired diff vs before [95% CI])

| variant | 1% | 5% | 10% | @25 |
|---|---|---|---|---|
| before | 29.3% | 45.1% | 54.4% | 48.8% |
| history, g=0.5 | 24.2% (-5.1 [-10.2, -0.5]) | 48.4% (+3.3 [-1.4, +7.9]) | 55.8% (+1.4 [-3.3, +5.6]) | 47.9% (-0.9 [-5.6, +3.7]) |
| history, g=1 | 20.5% (-8.8 [-14.0, -3.3]) | 46.5% (+1.4 [-3.7, +7.0]) | 55.3% (+0.9 [-4.7, +6.5]) | 46.0% (-2.8 [-7.9, +2.3]) |
| history, g=3 | 17.7% (-11.6 [-18.1, -5.1]) | 39.1% (-6.0 [-12.6, +0.9]) | 52.1% (-2.3 [-8.4, +3.3]) | 36.7% (-12.1 [-18.6, -4.7]) |
| history, one-sided, g=0.5 | 27.4% (-1.9 [-5.1, +0.9]) | 40.5% (-4.7 [-7.4, -2.3]) | 53.0% (-1.4 [-5.1, +1.9]) | 47.0% (-1.9 [-5.6, +1.9]) |
| history, one-sided, g=1 | 27.4% (-1.9 [-5.1, +1.4]) | 40.9% (-4.2 [-7.9, -0.9]) | 51.6% (-2.8 [-6.5, +0.5]) | 46.5% (-2.3 [-6.5, +1.9]) |
| history, one-sided, g=3 | 27.0% (-2.3 [-6.0, +0.9]) | 40.0% (-5.1 [-8.8, -1.4]) | 52.1% (-2.3 [-6.5, +1.9]) | 45.1% (-3.7 [-7.9, +0.5]) |
| history, code prior, g=0.5 | 22.8% (-6.5 [-12.1, -0.5]) | 46.5% (+1.4 [-3.3, +6.1]) | 58.6% (+4.2 [-0.9, +10.2]) | 46.5% (-2.3 [-7.4, +2.8]) |
| history, code prior, g=1 | 19.5% (-9.8 [-16.3, -3.3]) | 42.3% (-2.8 [-8.8, +3.3]) | 59.1% (+4.7 [-1.9, +10.7]) | 43.3% (-5.6 [-11.6, +0.9]) |
| history, code prior, g=3 | 14.0% (-15.3 [-22.3, -8.8]) | 37.2% (-7.9 [-14.4, -0.5]) | 52.6% (-1.9 [-9.3, +6.0]) | 36.3% (-12.6 [-19.1, -6.0]) |
| code only, g=0.5 | 18.1% (-11.2 [-17.2, -5.6]) | 42.8% (-2.3 [-6.5, +1.9]) | 58.1% (+3.7 [-0.9, +8.4]) | 47.0% (-1.9 [-6.0, +2.8]) |
| code only, g=1 | 18.1% (-11.2 [-17.2, -5.1]) | 38.6% (-6.5 [-13.0, -0.5]) | 58.6% (+4.2 [-1.9, +10.2]) | 40.5% (-8.4 [-14.4, -1.9]) |
| code only, g=3 | 13.5% (-15.8 [-22.3, -9.8]) | 33.0% (-12.1 [-19.5, -5.1]) | 49.3% (-5.1 [-13.5, +2.8]) | 31.2% (-17.7 [-25.1, -10.2]) |

Cases whose history (events >=1 day before merge base) has at least 100 events: 188 of 215


### cases with history >=100 events: change-level recall, confirmed cases (N=141 cases)


SP base ranking; cells: recall (paired diff vs before [95% CI])

| variant | 1% | 5% | 10% | @25 |
|---|---|---|---|---|
| before | 30.5% | 44.7% | 57.4% | 48.2% |
| history, g=0.5 | 25.5% (-5.0 [-11.3, +0.7]) | 44.7% (+0.0 [-6.4, +6.4]) | 56.0% (-1.4 [-7.1, +5.0]) | 46.1% (-2.1 [-8.5, +3.5]) |
| history, g=1 | 21.3% (-9.2 [-16.3, -2.1]) | 44.7% (+0.0 [-7.8, +7.8]) | 56.7% (-0.7 [-7.8, +5.7]) | 46.1% (-2.1 [-9.2, +5.0]) |
| history, g=3 | 12.1% (-18.4 [-27.7, -10.6]) | 42.6% (-2.1 [-10.7, +7.1]) | 52.5% (-5.0 [-12.8, +2.1]) | 39.7% (-8.5 [-17.0, +0.0]) |
| history, one-sided, g=0.5 | 27.7% (-2.8 [-6.4, -0.7]) | 41.1% (-3.5 [-7.8, +0.0]) | 52.5% (-5.0 [-8.5, -0.7]) | 45.4% (-2.8 [-7.1, +0.7]) |
| history, one-sided, g=1 | 27.7% (-2.8 [-5.7, -0.7]) | 41.1% (-3.5 [-7.1, +0.0]) | 52.5% (-5.0 [-9.2, -1.4]) | 44.0% (-4.3 [-9.2, +0.0]) |
| history, one-sided, g=3 | 27.0% (-3.5 [-6.4, -0.7]) | 41.1% (-3.5 [-7.8, +0.0]) | 51.8% (-5.7 [-9.9, -1.4]) | 43.3% (-5.0 [-9.2, -0.7]) |
| history, code prior, g=0.5 | 25.5% (-5.0 [-11.3, +1.4]) | 44.0% (-0.7 [-7.1, +5.7]) | 58.9% (+1.4 [-5.7, +7.8]) | 46.1% (-2.1 [-8.5, +4.3]) |
| history, code prior, g=1 | 22.7% (-7.8 [-14.9, -1.4]) | 46.1% (+1.4 [-7.1, +9.9]) | 57.4% (+0.0 [-7.8, +7.8]) | 43.3% (-5.0 [-12.8, +2.8]) |
| history, code prior, g=3 | 12.1% (-18.4 [-27.0, -10.6]) | 44.7% (+0.0 [-9.9, +9.9]) | 56.0% (-1.4 [-11.3, +7.8]) | 39.0% (-9.2 [-18.4, -0.7]) |
| code only, g=0.5 | 23.4% (-7.1 [-12.8, -1.4]) | 41.8% (-2.8 [-8.5, +2.8]) | 56.7% (-0.7 [-6.4, +5.0]) | 46.8% (-1.4 [-6.4, +3.5]) |
| code only, g=1 | 24.1% (-6.4 [-12.8, +0.7]) | 40.4% (-4.3 [-11.3, +2.8]) | 55.3% (-2.1 [-9.2, +4.3]) | 41.1% (-7.1 [-13.5, -0.7]) |
| code only, g=3 | 14.9% (-15.6 [-22.7, -8.5]) | 39.0% (-5.7 [-14.9, +2.9]) | 49.6% (-7.8 [-17.7, +1.4]) | 34.0% (-14.2 [-22.0, -5.7]) |

F-ALL base ranking; cells: recall (paired diff vs before [95% CI])

| variant | 1% | 5% | 10% | @25 |
|---|---|---|---|---|
| before | 28.4% | 45.4% | 53.9% | 48.2% |
| history, g=0.5 | 22.0% (-6.4 [-12.1, -0.7]) | 49.6% (+4.3 [-0.7, +9.2]) | 56.0% (+2.1 [-3.6, +7.8]) | 47.5% (-0.7 [-5.0, +3.5]) |
| history, g=1 | 16.3% (-12.1 [-19.1, -5.0]) | 48.9% (+3.5 [-2.1, +9.9]) | 57.4% (+3.5 [-2.8, +9.9]) | 47.5% (-0.7 [-6.4, +5.0]) |
| history, g=3 | 12.8% (-15.6 [-24.1, -7.8]) | 39.7% (-5.7 [-14.2, +2.8]) | 55.3% (+1.4 [-5.0, +8.5]) | 36.2% (-12.1 [-20.6, -3.5]) |
| history, one-sided, g=0.5 | 27.7% (-0.7 [-5.0, +2.8]) | 41.8% (-3.5 [-7.1, -0.7]) | 52.5% (-1.4 [-4.3, +2.1]) | 47.5% (-0.7 [-4.3, +2.8]) |
| history, one-sided, g=1 | 27.7% (-0.7 [-4.3, +2.8]) | 44.0% (-1.4 [-5.7, +2.1]) | 51.8% (-2.1 [-5.7, +1.4]) | 48.2% (+0.0 [-4.3, +4.3]) |
| history, one-sided, g=3 | 27.0% (-1.4 [-5.7, +2.1]) | 44.0% (-1.4 [-5.7, +2.8]) | 53.9% (+0.0 [-5.0, +5.0]) | 47.5% (-0.7 [-5.0, +4.3]) |
| history, code prior, g=0.5 | 24.1% (-4.3 [-11.3, +2.8]) | 48.2% (+2.8 [-2.1, +7.8]) | 58.9% (+5.0 [-1.4, +10.6]) | 48.9% (+0.7 [-5.0, +6.4]) |
| history, code prior, g=1 | 20.6% (-7.8 [-14.9, -0.7]) | 46.1% (+0.7 [-5.7, +7.1]) | 59.6% (+5.7 [-0.7, +13.5]) | 46.1% (-2.1 [-8.5, +4.3]) |
| history, code prior, g=3 | 13.5% (-14.9 [-23.4, -7.1]) | 43.3% (-2.1 [-9.9, +6.4]) | 56.0% (+2.1 [-7.1, +10.6]) | 39.0% (-9.2 [-17.7, -1.4]) |
| code only, g=0.5 | 21.3% (-7.1 [-13.5, -0.7]) | 42.6% (-2.8 [-7.1, +1.4]) | 54.6% (+0.7 [-4.3, +5.7]) | 46.8% (-1.4 [-5.7, +2.1]) |
| code only, g=1 | 21.3% (-7.1 [-14.2, +0.0]) | 40.4% (-5.0 [-10.7, +1.4]) | 55.3% (+1.4 [-5.7, +8.5]) | 41.1% (-7.1 [-13.5, -0.7]) |
| code only, g=3 | 14.2% (-14.2 [-22.0, -6.4]) | 36.2% (-9.2 [-17.0, -0.7]) | 50.4% (-3.5 [-12.1, +5.0]) | 32.6% (-15.6 [-23.4, -7.8]) |

### cases with history >=100 events: change-level recall, all filtered cases (N=188 cases)


SP base ranking; cells: recall (paired diff vs before [95% CI])

| variant | 1% | 5% | 10% | @25 |
|---|---|---|---|---|
| before | 30.3% | 42.0% | 55.9% | 47.3% |
| history, g=0.5 | 23.9% (-6.4 [-12.2, -1.1]) | 43.6% (+1.6 [-4.3, +8.0]) | 53.7% (-2.1 [-7.4, +3.7]) | 43.6% (-3.7 [-9.0, +2.1]) |
| history, g=1 | 21.3% (-9.0 [-15.4, -2.1]) | 42.0% (+0.0 [-6.9, +6.4]) | 53.7% (-2.1 [-8.5, +3.7]) | 43.1% (-4.3 [-10.6, +2.1]) |
| history, g=3 | 12.8% (-17.6 [-24.5, -10.6]) | 39.9% (-2.1 [-9.6, +5.9]) | 49.5% (-6.4 [-13.8, +1.1]) | 37.2% (-10.1 [-18.1, -2.1]) |
| history, one-sided, g=0.5 | 25.5% (-4.8 [-8.0, -2.1]) | 37.8% (-4.3 [-7.4, -1.1]) | 49.5% (-6.4 [-10.6, -2.1]) | 42.0% (-5.3 [-9.6, -1.6]) |
| history, one-sided, g=1 | 25.5% (-4.8 [-8.0, -2.1]) | 36.7% (-5.3 [-9.0, -2.1]) | 49.5% (-6.4 [-10.6, -2.6]) | 40.4% (-6.9 [-11.7, -2.7]) |
| history, one-sided, g=3 | 25.0% (-5.3 [-8.5, -2.6]) | 36.2% (-5.9 [-10.1, -2.1]) | 47.9% (-8.0 [-12.8, -3.7]) | 39.4% (-8.0 [-12.2, -3.7]) |
| history, code prior, g=0.5 | 24.5% (-5.9 [-11.7, +0.0]) | 42.0% (+0.0 [-5.9, +5.3]) | 59.0% (+3.2 [-3.2, +9.6]) | 44.7% (-2.7 [-9.0, +2.7]) |
| history, code prior, g=1 | 22.3% (-8.0 [-14.4, -2.1]) | 43.6% (+1.6 [-5.3, +9.0]) | 58.5% (+2.7 [-4.8, +10.6]) | 43.1% (-4.3 [-11.7, +1.6]) |
| history, code prior, g=3 | 13.3% (-17.0 [-23.9, -10.1]) | 41.0% (-1.1 [-8.5, +7.4]) | 55.9% (+0.0 [-8.5, +8.0]) | 37.2% (-10.1 [-17.6, -2.1]) |
| code only, g=0.5 | 21.8% (-8.5 [-13.8, -4.2]) | 40.4% (-1.6 [-6.9, +3.2]) | 59.6% (+3.7 [-2.1, +9.6]) | 46.8% (-0.5 [-5.9, +4.8]) |
| code only, g=1 | 22.3% (-8.0 [-13.8, -2.7]) | 39.9% (-2.1 [-9.0, +4.3]) | 58.0% (+2.1 [-4.8, +9.0]) | 41.0% (-6.4 [-12.8, +0.0]) |
| code only, g=3 | 14.4% (-16.0 [-22.3, -9.6]) | 37.8% (-4.3 [-12.8, +4.3]) | 52.7% (-3.2 [-11.7, +5.3]) | 33.5% (-13.8 [-21.3, -6.4]) |

F-ALL base ranking; cells: recall (paired diff vs before [95% CI])

| variant | 1% | 5% | 10% | @25 |
|---|---|---|---|---|
| before | 26.6% | 43.6% | 53.2% | 47.3% |
| history, g=0.5 | 20.7% (-5.9 [-11.2, -0.5]) | 47.3% (+3.7 [-2.1, +9.0]) | 54.8% (+1.6 [-3.7, +6.9]) | 46.3% (-1.1 [-6.4, +3.7]) |
| history, g=1 | 16.5% (-10.1 [-16.5, -3.7]) | 45.2% (+1.6 [-4.8, +7.4]) | 54.3% (+1.1 [-4.8, +6.9]) | 44.1% (-3.2 [-9.0, +2.1]) |
| history, g=3 | 13.3% (-13.3 [-19.7, -5.9]) | 36.7% (-6.9 [-14.9, +1.6]) | 51.6% (-1.6 [-8.0, +5.3]) | 34.6% (-12.8 [-20.2, -4.8]) |
| history, one-sided, g=0.5 | 24.5% (-2.1 [-5.9, +1.1]) | 38.3% (-5.3 [-8.5, -2.1]) | 51.6% (-1.6 [-5.3, +2.1]) | 45.2% (-2.1 [-6.4, +1.6]) |
| history, one-sided, g=1 | 24.5% (-2.1 [-5.9, +1.1]) | 38.8% (-4.8 [-9.0, -1.1]) | 50.0% (-3.2 [-7.4, +1.1]) | 44.7% (-2.7 [-7.4, +1.6]) |
| history, one-sided, g=3 | 23.9% (-2.7 [-6.4, +1.1]) | 37.8% (-5.9 [-10.1, -2.1]) | 50.5% (-2.7 [-7.4, +2.7]) | 43.1% (-4.3 [-9.1, +0.5]) |
| history, code prior, g=0.5 | 23.9% (-2.7 [-9.0, +3.7]) | 45.7% (+2.1 [-3.2, +7.4]) | 59.0% (+5.9 [-0.5, +12.2]) | 47.3% (+0.0 [-5.9, +5.3]) |
| history, code prior, g=1 | 20.2% (-6.4 [-13.3, +0.5]) | 43.6% (+0.0 [-6.9, +6.9]) | 60.1% (+6.9 [-0.5, +13.3]) | 45.7% (-1.6 [-8.0, +4.8]) |
| history, code prior, g=3 | 13.8% (-12.8 [-19.7, -5.9]) | 39.9% (-3.7 [-12.2, +4.3]) | 56.4% (+3.2 [-5.3, +11.2]) | 38.3% (-9.0 [-16.5, -1.6]) |
| code only, g=0.5 | 19.7% (-6.9 [-12.8, -1.1]) | 42.0% (-1.6 [-5.9, +2.7]) | 58.5% (+5.3 [+0.0, +10.6]) | 47.9% (+0.5 [-4.8, +5.3]) |
| code only, g=1 | 19.7% (-6.9 [-13.3, -1.1]) | 40.4% (-3.2 [-9.1, +2.7]) | 59.6% (+6.4 [-1.1, +13.8]) | 43.1% (-4.3 [-10.6, +2.1]) |
| code only, g=3 | 14.4% (-12.2 [-18.6, -5.8]) | 36.2% (-7.4 [-14.9, +0.0]) | 54.3% (+1.1 [-6.9, +9.6]) | 34.0% (-13.3 [-21.3, -5.9]) |

### Known-flaky failures inside the top of the ranking

Known-flaky pairs = this case's failing commit's (sha,test) pairs removed by the flake filters (broad) or only the re-run-pass subset (strict), restricted to tests in the case universe. Cells: total known-flaky pairs in the top k over all cases, before -> after (gamma=3).


broad filters: 150 pairs in 43 of 215 cases

| ranking | variant | 1% | 5% | 10% | @25 |
|---|---|---|---|---|---|
| SP | before | 13 | 36 | 54 | 36 |
| SP | history, g=3 | 9 | 29 | 57 | 34 |
| SP | history, one-sided, g=3 | 10 | 34 | 46 | 27 |
| SP | history, code prior, g=3 | 5 | 19 | 37 | 21 |
| SP | code only, g=3 | 7 | 25 | 39 | 22 |
| F-ALL | before | 14 | 38 | 52 | 36 |
| F-ALL | history, g=3 | 8 | 29 | 50 | 32 |
| F-ALL | history, one-sided, g=3 | 11 | 33 | 42 | 27 |
| F-ALL | history, code prior, g=3 | 6 | 17 | 37 | 19 |
| F-ALL | code only, g=3 | 8 | 23 | 34 | 22 |

re-run pass only: 1 pairs in 1 of 215 cases

| ranking | variant | 1% | 5% | 10% | @25 |
|---|---|---|---|---|---|
| SP | before | 0 | 0 | 0 | 0 |
| SP | history, g=3 | 0 | 0 | 0 | 0 |
| SP | history, one-sided, g=3 | 0 | 0 | 0 | 0 |
| SP | history, code prior, g=3 | 0 | 0 | 0 | 0 |
| SP | code only, g=3 | 0 | 0 | 0 | 0 |
| F-ALL | before | 0 | 0 | 0 | 0 |
| F-ALL | history, g=3 | 0 | 0 | 0 | 0 |
| F-ALL | history, one-sided, g=3 | 0 | 0 | 0 | 0 |
| F-ALL | history, code prior, g=3 | 0 | 0 | 0 | 0 |
| F-ALL | code only, g=3 | 0 | 0 | 0 | 0 |
