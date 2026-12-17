# Time-split experiment: does learning from a repository's own history find the expensive tests?

Date run: 2026-12-11. Plan: `plan.md` (this directory). Read-only on git; no test was run and nothing from any clone was executed, installed or imported. Scripts next to this file: `replay.py` (online replay, writes JSON per repo), `aggregate_replay.py` (JSON to the tables below), `clone.sh` (the commit-only clones). `replay.py` imports `histcheck.py` from `../History check paths vs strings/` for repo globs, code-file rules, tokenisers and the stoplists, so evaluation commits, link pairs, universes and rules are the history check's.
Run: `python3 -I replay.py <key> <hist_clone> <replay_clone> <out.json> <dir with histcheck.py> [bulk=50]` (numpy via `uv run --no-project --with numpy`), then `python3 -I aggregate_replay.py <outdir>`.

## Answers, as measured

All numbers are recall of link pairs (an expensive test the commit modified, where the commit also changed code), pooled over pairs, at default settings (H=1000, alpha=0.5, no tuning). N per repo is in the tables. No repo is large; the-one (99 commits), cal.com (109 commits, 248 pairs), grafana (130 commits, 325 pairs) and rust (100 commits, but 1695 pairs from rollups) are small sets. Pairs within a commit are correlated; the only uncertainty estimate is a commit-level bootstrap (last section).

1. **Does learning from history beat search?** Not at the default settings, on this proxy. C2 (history only) is below the search fusion R-SP at 5% of the suite in every repo (paired differences C2 minus SP: the-one -15.4 points, grafana -11.7, discourse -13.7, next.js -11.3, rust -11.9, cal.com -1.6 with an interval that spans zero). History alone is far above random everywhere (for example next.js 43.5% against 4.9%, discourse 44.7% against 5.2% at 5% of suite). Tuned on the evaluation set (flagged: optimistic), C2 gets closer (cal.com 44.0% vs R-SP 41.1%) but only cal.com crosses it. Where a pair's test had co-changed with a changed file before ("linked", about half the pairs), history is much better than search (next.js at 5%: C2 85.8% vs R-SP 80.7%; discourse 79.2% vs 83.4%; cal.com 55.1% vs 43.0%; see per-repo tables), but on the "unlinked" half it is close to random by construction.
2. **Does fusion beat both?** Partly. F-ALL (RRF of C2 and R-SP) beats C2 clearly in every repo (+3.9 to +13.8 points at 5%, intervals above zero). Against search-only R-SP at 5%: above in cal.com (+5.2, interval spans zero), next.js (+2.4, [+0.3, +5.7]) and rust (+1.3, spans zero); level in discourse (-0.4); below in grafana (-4.3, spans zero) and the-one (-11.6, interval below zero; the-one has 17 days of history before its first evaluation commit, so C2 is weak and equal-weight fusion drags the search result down). So fusion is a small gain over search in 3 of 6 repos, a tie in 1 and a loss in 2; where history is deep it is never clearly worse than search. Equal-weight RRF is untuned; a weighted fusion was not tried.
3. **How much history?** Learning curves (5% of suite, C2 alone): C2 keeps improving up to the longest history available in every repo (cal.com 25.0% at 1 month, 31.0% at 3, 34.3% at 6, 37.9% at 12, 38.3% at 24, 39.5% all; discourse 27.7, 36.3, 41.3, 43.4, 44.5, 44.7; next.js 30.4, 35.8, 39.0, 42.1, 43.1, 43.5; rust 7.2, 11.2, 14.2, 17.8, 20.4). Most of the gain is in the first 6 to 12 months, flattening after about 12. F-ALL is flat in comparison (discourse 53.0% at 1 month to 58.0% all; next.js 55.3% to 57.3%) because search already carries it. C2 alone passes search-only R-SP at no history length in any repo at the defaults.
4. **Search without history is competitive.** BM25 over test contents (R-S1) beats P2 at 5% in every repo (for example next.js 55.2% vs 31.4%, rust 34.2% vs 16.5%). Fusing P2 into S1 (R-SP) changes S1 by +0.9 (the-one), +6.8 (cal.com), +5.3 (grafana), +8.9 (discourse), -0.4 (next.js), -2.0 (rust) points at 5%. Sub-word splitting changes R-S1 by -2.8 (the-one), +2.4, +1.9, +2.6, +1.9, +0.1 (rust) points; the paired effect on R-SP is within about +-2.2 points (only the-one -1.9 and next.js +2.2 have intervals off zero). It is not a consistent gain.
5. **Cold start.** Few link pairs are fully cold at the commit level (changed code files with no prior co-change with any expensive test): the-one 2.1%, cal.com 10.1%, grafana 23.4%, discourse 3.7%, next.js 2.3%, rust 0.0% (rollups always touch some warm file). The cold groups are small (15 to 76 pairs, 0 in rust), so their recall numbers are noisy. The pair-level miss is larger: the share of pairs whose test never co-changed with any changed code file before is 36% (cal.com), 50% (discourse), 52% (next.js), 56% (grafana), 68% (the-one), 74% (rust). History cannot rank those tests above others except by back-off, which is where the ceiling of C1/C2 comes from.

## Cross-repo summary (default configs, no tuning; "best-tuned" columns are tuned on the evaluation set and optimistic)

Columns: P2 = R-P2; S1 = R-S1 (BM25, whole identifiers + whole string literals); S1+sw adds sub-word terms; SP = RRF(P2, S1); C2 = co-change with directory back-off; F-ALL = RRF(C2, SP); F-ALL+sw = RRF(C2, SP+sw); RANDOM = mean of 20 draws. Budgets "@25" and "@100" are absolute numbers of tests; when the suite is not much bigger than the budget the number is not informative (cal.com has 66 to 100 tests, so @100 is 100% for everything; the-one has 22 to 253).


Recall at 5% of suite:

| repo | commits | pairs | P2 | S1 | S1+sw | SP | C2 | F-ALL | F-ALL+sw | RANDOM | C2 best-tuned | F-ALL best-tuned |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| the-one | 99 | 700 | 19.4% | 25.1% | 22.3% | 26.0% | 10.6% | 14.4% | 14.1% | 5.6% | 11.9% | 14.7% |
| cal.com | 109 | 248 | 22.6% | 34.3% | 36.7% | 41.1% | 39.5% | 46.4% | 46.8% | 5.3% | 44.0% | 46.8% |
| grafana | 130 | 325 | 28.3% | 36.9% | 38.8% | 42.2% | 30.5% | 37.8% | 38.5% | 5.2% | 37.5% | 40.3% |
| discourse | 400 | 1050 | 45.8% | 49.5% | 52.1% | 58.4% | 44.7% | 58.0% | 59.4% | 5.2% | 50.8% | 59.4% |
| next.js | 307 | 777 | 31.4% | 55.2% | 57.1% | 54.8% | 43.5% | 57.3% | 58.0% | 4.9% | 44.9% | 57.5% |
| rust | 100 | 1695 | 16.5% | 34.2% | 34.3% | 32.2% | 20.4% | 33.5% | 33.3% | 5.1% | 20.8% | 33.7% |

Recall at 10% of suite:

| repo | commits | pairs | P2 | S1 | S1+sw | SP | C2 | F-ALL | F-ALL+sw | RANDOM | C2 best-tuned | F-ALL best-tuned |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| the-one | 99 | 700 | 28.6% | 36.0% | 33.6% | 37.3% | 15.6% | 27.3% | 26.6% | 10.6% | 17.3% | 27.9% |
| cal.com | 109 | 248 | 33.5% | 46.0% | 52.8% | 50.4% | 50.8% | 56.5% | 57.3% | 10.8% | 54.4% | 59.7% |
| grafana | 130 | 325 | 34.8% | 48.9% | 51.1% | 52.6% | 36.0% | 47.1% | 47.7% | 10.3% | 46.5% | 52.3% |
| discourse | 400 | 1050 | 55.1% | 56.7% | 61.1% | 65.0% | 52.4% | 67.3% | 67.6% | 10.3% | 57.7% | 68.8% |
| next.js | 307 | 777 | 38.1% | 62.7% | 64.2% | 63.7% | 48.5% | 64.5% | 66.3% | 10.0% | 49.3% | 64.9% |
| rust | 100 | 1695 | 28.1% | 44.8% | 45.4% | 44.4% | 28.4% | 43.7% | 43.2% | 9.8% | 28.3% | 44.1% |

Recall at 25 tests:

| repo | commits | pairs | P2 | S1 | S1+sw | SP | C2 | F-ALL | F-ALL+sw | RANDOM | C2 best-tuned | F-ALL best-tuned |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| the-one | 99 | 700 | 50.9% | 57.0% | 55.9% | 59.4% | 34.0% | 51.1% | 50.1% | 29.1% | 34.7% | 51.3% |
| cal.com | 109 | 248 | 53.2% | 72.6% | 72.6% | 73.0% | 69.8% | 77.4% | 77.8% | 27.9% | 71.4% | 78.6% |
| grafana | 130 | 325 | 37.2% | 50.8% | 52.9% | 53.8% | 36.6% | 48.3% | 48.9% | 11.2% | 49.2% | 55.7% |
| discourse | 400 | 1050 | 43.0% | 45.9% | 49.0% | 55.1% | 42.7% | 53.6% | 53.6% | 4.0% | 48.6% | 55.0% |
| next.js | 307 | 777 | 20.6% | 41.7% | 43.5% | 41.6% | 34.6% | 42.7% | 43.4% | 1.2% | 34.0% | 43.5% |
| rust | 100 | 1695 | 0.7% | 6.7% | 5.9% | 5.4% | 2.4% | 6.0% | 6.2% | 0.1% | 2.4% | 6.1% |

Recall at 100 tests:

| repo | commits | pairs | P2 | S1 | S1+sw | SP | C2 | F-ALL | F-ALL+sw | RANDOM | C2 best-tuned | F-ALL best-tuned |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| the-one | 99 | 700 | 91.1% | 94.1% | 93.9% | 94.6% | 77.1% | 93.9% | 94.1% | 76.3% | 77.1% | 93.9% |
| cal.com | 109 | 248 | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| grafana | 130 | 325 | 63.4% | 82.2% | 83.7% | 82.5% | 71.4% | 86.8% | 88.0% | 44.5% | 76.3% | 86.8% |
| discourse | 400 | 1050 | 60.8% | 62.1% | 67.3% | 69.2% | 56.8% | 71.9% | 72.0% | 16.0% | 62.5% | 72.9% |
| next.js | 307 | 777 | 31.4% | 54.8% | 57.0% | 54.7% | 43.6% | 57.3% | 57.8% | 4.8% | 45.0% | 57.5% |
| rust | 100 | 1695 | 2.8% | 12.5% | 11.2% | 11.2% | 5.5% | 11.4% | 10.6% | 0.5% | 5.9% | 11.3% |

Best C2 config per repo at 5% (tuned): the-one H=1000 a=1.0; cal.com H=inf a=0.5; grafana H=inf a=1.0; discourse H=inf a=1.0; next.js H=inf a=1.0; rust H=1000 a=1.0

## Learning-curve summary: F-ALL / C2 recall at 5% of suite (default config)

| repo | 1 mo | 3 mo | 6 mo | 12 mo | 24 mo | all available | history available before first eval commit |
|---|---|---|---|---|---|---|---|
| the-one | 16.3% / 8.0% | 14.4% / 9.7% | 14.3% / 11.0% | 14.4% / 10.6% | 14.4% / 10.6% | 14.4% / 10.6% | log from 2026-04-17, eval window from 2026-05-04 |
| cal.com | 30.2% / 25.0% | 36.7% / 31.0% | 39.1% / 34.3% | 43.1% / 37.9% | 45.6% / 38.3% | 46.4% / 39.5% | log from 2023-06-01, eval window from 2025-06-07 |
| grafana | 30.5% / 23.1% | 30.5% / 24.9% | 35.7% / 30.2% | 37.8% / 30.5% | 37.8% / 30.5% | 37.8% / 30.5% | log from 2024-06-02, eval window from 2026-06-02 |
| discourse | 53.0% / 27.7% | 54.1% / 36.3% | 55.0% / 41.3% | 57.0% / 43.4% | 57.8% / 44.5% | 58.0% / 44.7% | log from 2024-06-03, eval window from 2026-07-27 |
| next.js | 55.3% / 30.4% | 56.2% / 35.8% | 56.1% / 39.0% | 56.8% / 42.1% | 57.4% / 43.1% | 57.3% / 43.5% | log from 2024-09-01, eval window from 2026-09-15 |
| rust | 31.7% / 7.2% | 29.7% / 11.2% | 30.3% / 14.2% | 31.8% / 17.8% | 33.5% / 20.4% | 33.5% / 20.4% | log from 2024-11-17, eval window from 2026-10-25 |

Training restricted to commits in the last M months before each evaluation commit (sliding window, H=1000 inside it). "all" is everything in the replay clone. History available before each window starts: the-one 17 days, cal.com about 24 months, grafana about 24, discourse about 26, next.js about 24.5, rust about 23; the online replay keeps adding history inside the evaluation window (up to about 17 months by the last commit in cal.com, 6 in grafana, 4.5 in discourse, 3 in next.js, 1.5 in rust), so 24 mo and "all" differ only slightly and equal columns mean the extra history did not exist. For the-one the curve is not interpretable beyond a few weeks.

## Paired comparisons at 5% of suite (default configs), 95% interval from 2000 commit-level bootstrap resamples

Difference in pooled pair recall, percentage points (A minus B). Resampling is over commits, so pairs of the same commit stay together; it ignores that commits are not independent (overlapping code, rollups).

| repo | C2 - SP | F-ALL - SP | F-ALL - S1 | F-ALL - C2 | SP+sw - SP |
|---|---|---|---|---|---|
| the-one | -15.4 [-21.9, -10.6] | -11.6 [-16.6, -7.8] | -10.7 [-15.0, -7.3] | +3.9 [+1.7, +6.6] | -1.9 [-3.1, -1.0] |
| cal.com | -1.6 [-10.8, +6.5] | +5.2 [-2.0, +12.0] | +12.1 [+4.0, +20.7] | +6.9 [+2.7, +11.8] | +0.4 [-1.7, +2.4] |
| grafana | -11.7 [-21.1, -4.2] | -4.3 [-11.5, +1.9] | +0.9 [-6.5, +7.8] | +7.4 [+3.8, +12.1] | -0.9 [-3.2, +1.4] |
| discourse | -13.7 [-20.2, -8.9] | -0.4 [-2.7, +1.8] | +8.5 [+5.7, +12.1] | +13.3 [+9.4, +18.3] | +1.2 [-0.2, +2.7] |
| next.js | -11.3 [-17.4, -7.5] | +2.4 [+0.3, +5.7] | +2.1 [-0.4, +6.4] | +13.8 [+9.6, +20.7] | +2.2 [+0.2, +3.9] |
| rust | -11.9 [-17.3, -6.8] | +1.3 [-1.3, +4.0] | -0.6 [-3.7, +2.3] | +13.2 [+9.9, +17.5] | -0.2 [-2.1, +1.6] |

## Method as implemented (and deviations from plan.md)

**Evaluation commits and link pairs**: exactly the history check's (`histcheck.py` phase 1, newest 400 qualifying per repo, first-parent line; rust uses bors merge commits against the first parent; a pair is a modified (M) expensive test in a commit that also changed code). Counts reproduce the history check: the-one 99 commits / 700 pairs, cal.com 109 / 248, grafana 130 / 325, discourse 400 / 1050, next.js 307 / 777, rust 100 / 1695. The universe to rank is every expensive test at the parent commit (N per commit, mean in the per-repo sections; rust about 20.8k). Test contents and code diffs come from the history-check clones in `workspaces/hist/`; all search inputs are at the parent.

**Training history**: separate bare blobless clones in `workspaces/replay/<repo>/` (`clone.sh`; `--filter=blob:none --bare --shallow-since=<date>`), file names per commit from `git log --first-parent --reverse -M100% --name-status` (`--no-merges`; rust uses `-m` so a bors merge is diffed against its first parent). Depth: 2 years before the history check's window for cal.com (since 2023-06-01), grafana and discourse (since 2024-06-01), next.js (since 2024-09-01); rust since 2024-10-20 (first merge in the clone 2024-11-17; the clone is small enough that 2 years was practical); the-one is a plain local clone of `~/projects/the-one` (read-only, `--bare --no-local --no-hardlinks`), whose whole history starts 2026-04-17, so it has only 17 days of history before its first evaluation commit and its results are mostly "cold start". Every evaluation commit was found in its replay log (missing = 0 in all six repos). Shallow-root commits (1 per repo) are skipped.

**Online order**: one pass over the first-parent log, oldest first. At an evaluation commit all rankers use only earlier commits (the commit is added to the state after it is ranked). Training updates continue on every non-evaluation commit too.

**What is learned from a commit**: the changed code files (`is_code`, history-check rules), the expensive tests it touched (A, M or R status; rust: a `.stderr`/`.stdout` sibling counts for both candidate owning `.rs` paths), and every ancestor directory of the changed code files. Commits with no code file, or with more than 50 changed paths (any kind), are not trained on (counted per repo; the threshold is a command-line parameter). Deviation: a commit that changed only tests adds nothing (co-change needs a code file).

**Renames**: file ids persist through renames. With `-M100%` (exact renames only; the clones have no blobs, so similarity detection would fetch blobs for every commit) the id follows the file; plus a heuristic for expensive tests (a deleted and an added test with the same basename in one commit, unique on both sides, is a rename). Deviation from the plan's `-M`: renamed-and-edited files lose their history; the per-repo "renames tracked" counts show how many renames were followed. Renames are applied also in excluded bulk commits. At an evaluation commit a changed code file that the commit itself renames uses its old file's history.

**Decay**: exponential by position in the first-parent log (every commit counts one step), half-life H in {100, 1000, infinite}; implemented with growing weights and periodic rescaling, so decayed counts are exact up to float error.

**Rankers** (each a full ranking of the universe; scores tied are ordered by a per-commit seeded random key, never by path; for fusion, tied items share their mean rank so zero-score items do not inject noise):
- R-P2: sum over tokens shared between changed code paths and the test path of ln(N/df), tokens as in P2 (same tokeniser, stoplist, "not in more than 20% of test paths" rule).
- R-S1: BM25 (k1 1.2, b 0.75; IDF and average length over the tests existing at the parent; binary query terms, no cutoff) of the S1 query tokens (identifiers of 5+ characters and string literals of 4 to 200 characters from added and removed lines of the code diff, same extraction and stop-words). Deviation: a string literal is a whole-literal term matched against the test's own literals, not a substring match as in S1; words inside literals also count as identifiers. R-S1+sw adds sub-word terms (camelCase/snake_case parts of 3+ characters, minus keywords) in both query and test text. Reported both ways everywhere.
- R-SP: reciprocal-rank fusion (k=60) of R-P2 and R-S1; the +sw variant fuses R-P2 and R-S1+sw.
- C1: score(t) = sum over changed code files f of co(f,t)/ch(f)^alpha, with decayed co-change counts and decayed change counts of f (changes counted in all trained commits, with or without tests). Grid H x alpha = {100, 1000, inf} x {0, 0.5, 1}. A changed file with no id or no co-change row with any test is "cold".
- C2: C1 plus back-off for each cold changed file: for every ancestor directory d of the file (root excluded), add 0.5^level * co(d,t)/ch(d)^alpha where level 0 is the file's own directory (weight 1), 1 the parent (0.5), and so on; directory statistics count a commit once per directory it touched. Ancestors are summed, not "first with history".
- F-ALL: RRF (k=60) of C2 and R-SP (F-ALL+sw: with R-SP+sw). Defaults: H=1000, alpha=0.5 (the plan's "single fixed default"). "best-tuned" columns pick the best C2 grid cell per repo at 5% of suite on the evaluation set itself, then fuse that C2 with R-SP; that is optimistic and flagged as such wherever it appears.
- RANDOM: 20 uniform random permutations per commit; a pair's recall at a budget is the fraction of draws it falls inside.
- Not run (plan.md lists them; the task replaced them): the history check's P1, I1, S1-at-5%-cutoff as budgeted baselines and the "union of rules". The ranked variants above stand in.

**Measures**: a pair is recalled at budget k when its test ranks at or below k; k is 10, 25, 50, 100, or ceil(p x N) for p in 1, 5, 10, 25% (minimum 1). Recall is pooled over pairs (as in the history check), so commits with many pairs weigh more. Sensitivity drops commits touching more than 30 code files. Learning curve: separate states with a sliding window of 1, 3, 6, 12, 24 months (by commit date, removal when a commit ages out) at the default H=1000, alpha=0.5; "all" is the unwindowed default. Cold share: a commit is cold when none of its changed code files has co-change history with any expensive test (H=infinite state); "unlinked" is a pair-level version (no changed file ever co-changed with that very test). The linked/unlinked split conditions on the outcome of the history, so it explains the ceiling of C1/C2 rather than being a fair comparison of rankers. MRR is the mean over commits of 1/(rank of the best-ranked link); "mean first rank / N" is the mean position of the first link as a share of the suite.

**Caps**: replay clones capped by date as above; evaluation capped at the history check's 400 newest qualifying commits; no per-repo time cap was needed (whole replay of all rankers: 4 s the-one to 107 s rust on one core each, five repos in parallel).

## Cost

| repo | training commits before first eval | state build (add loop, H=1000) | update per commit (H=1000) | C2 query mean / max | BM25 query mean (both variants + git diff) | BM25 index build | whole replay (8 states) |
|---|---|---|---|---|---|---|---|
| the-one | 42 | 0.00s (+0.0s git log) | 0.004 ms | 0.38 / 2 ms | 35 ms | 5.4s (1176 texts) | 4s |
| cal.com | 4587 | 0.02s (+1.0s git log) | 0.005 ms | 2.24 / 170 ms | 26 ms | 2.0s (417 texts) | 7s |
| grafana | 12406 | 0.07s (+4.2s git log) | 0.006 ms | 1.45 / 18 ms | 23 ms | 3.7s (865 texts) | 9s |
| discourse | 8619 | 0.07s (+3.5s git log) | 0.009 ms | 1.52 / 27 ms | 26 ms | 8.9s (1892 texts) | 30s |
| next.js | 6411 | 0.06s (+1.8s git log) | 0.011 ms | 1.65 / 80 ms | 27 ms | 11.8s (4253 texts) | 41s |
| rust | 2285 | 0.08s (+2.2s git log) | 0.035 ms | 21.79 / 198 ms | 118 ms | 12.5s (22506 texts) | 107s |

"State build" is the update loop only; reading names from git (`git log` on the blobless clone) is the dominant cost, 1 to 4 s for 2 to 3 years. The BM25 query time includes `git diff` of the code files and scoring for both variants; the BM25 index build is a one-time cost over all test texts used in the window (here more than the tests at one parent, since it spans versions). Clone time (not measured separately) was seconds to a minute for each blobless clone. All of this is single-threaded Python and is nowhere near the budget for a selection step.

## Sensitivity: the bulk-commit threshold for training (rust)

In rust 1132 of 3844 merge commits (29%) touch more than 50 paths and were excluded from training, which removes most of the rollup history. Re-running rust with the threshold at 200 (183 excluded; 3324 commits trained, 1883 with an expensive test) gives C2 26.0% (was 20.4%) and F-ALL 35.9% (was 33.5%) at 5% of suite, C2 5.0% (was 2.4%) and F-ALL 7.8% (was 6.0%) at 25 tests, R-SP unchanged 32.2%. The same threshold was not re-run for the other repos (bulk exclusions there are 2 to 5% of the log, rust-specific). The tables below are the threshold-50 runs, per plan.

## Limits of the co-change proxy (read before using any number)

- A link pair is "a test the author edited with the code", not "a test that would fail". Tests edited along with code are biased toward obvious links, and a co-change model is rewarded for predicting habits (who edits which test files together), not failures. Related tests that did not need editing are invisible. Recorded failures per change would be the stronger label.
- Pairs from rollups (rust merges, large refactors) dominate: rust is 1695 pairs from 100 merges, and bulk commits are both in the evaluation set and (below 50 files) in training. The >30 code-file sensitivity tables show how much that matters; rankings are mostly stable but absolute recall rises when bulk commits are removed.
- The training signal and the evaluation label are the same kind of event (test edited with code), so C1/C2 are evaluated on the thing they learn; search rankers are evaluated on a label they were not trained for. That favours co-change relative to a real failure-based label, yet C2 still does not pass search at the defaults.
- No confidence intervals except the commit-level bootstrap in the paired table; commits are not independent (the same files and tests recur). Small sets: the-one, cal.com, grafana (and rust by commit count).
- the-one has almost no history before its window, so its co-change numbers describe cold start, not learning. Single window per repo, no held-out split; the C1/C2 grid and the "best-tuned" columns are tuned on the evaluation set, the defaults are not.
- Exact-rename tracking only; file moves with edits and test splits/merges lose history. Directory back-off is keyed by path strings and does not follow directory moves.
- Equal-weight RRF at k=60 and the BM25 parameters were not tuned; "search" here is one BM25 variant over raw text, not a tuned retriever. Only the changes in a commit's code files feed the query; config, schema, locale and style-only changes are not code files here (history-check rule).
- In rust the suite (about 20.8k tests) is huge relative to absolute budgets, so recall at 10 to 100 tests is small for every ranker; percent budgets are the meaningful ones there.
- Recall at an absolute budget close to the suite size is trivially high (cal.com @100 is 100% for all rankers; the-one @100 is above 76% even for random).


# Per-repo results

### the-one

- N commits = 99, link pairs = 700 (SMALL set, N<100 commits or <300 pairs); expensive tests at parent: mean 129 (min 22, max 253)
- Training log: first-parent commits from 2026-04-17 (334 commits to tip); evaluation window starts 2026-05-04. Trained on 167 commits with code (58 of them with an expensive test); 53 bulk commits (>50 changed files) excluded, 1 shallow-root commits skipped, 1 renames tracked by git (exact), 0 test renames by basename.

Main rankers (defaults; recall of link pairs):

| ranker | @10 | @25 | @50 | @100 | 1% | 5% | 10% | 25% |
|---|---|---|---|---|---|---|---|---|
| R-P2 | 27.3% | 50.9% | 73.3% | 91.1% | 9.3% | 19.4% | 28.6% | 50.6% |
| R-S1 | 33.0% | 57.0% | 77.1% | 94.1% | 10.1% | 25.1% | 36.0% | 57.3% |
| R-S1 +subwords | 30.7% | 55.9% | 75.4% | 93.9% | 8.9% | 22.3% | 33.6% | 55.9% |
| R-SP (P2+S1) | 35.6% | 59.4% | 79.9% | 94.6% | 11.4% | 26.0% | 37.3% | 60.3% |
| R-SP +subwords | 34.1% | 59.3% | 79.1% | 94.4% | 11.3% | 24.1% | 37.4% | 59.4% |
| C1 (H=1000,a=0.5) | 17.7% | 33.7% | 51.6% | 77.3% | 4.3% | 10.3% | 15.6% | 29.6% |
| C2 (H=1000,a=0.5) | 17.3% | 34.0% | 51.0% | 77.1% | 4.4% | 10.6% | 15.6% | 28.7% |
| F-ALL (C2+SP) | 23.3% | 51.1% | 75.7% | 93.9% | 5.4% | 14.4% | 27.3% | 54.6% |
| F-ALL +subwords | 23.0% | 50.1% | 74.9% | 94.1% | 5.0% | 14.1% | 26.6% | 54.6% |
| RANDOM (20 draws) | 11.5% | 29.1% | 49.6% | 76.3% | 1.7% | 5.6% | 10.6% | 25.4% |

Co-change grid (this is tuning on the evaluation set; recall at 5% of suite / at 25 tests; C2 / F-ALL with that C2):

| H | alpha | C1 5% | C2 5% | F-ALL 5% | C1 @25 | C2 @25 | F-ALL @25 |
|---|---|---|---|---|---|---|---|
| 100 | 0.0 | 9.7% | 9.6% | 14.0% | 33.6% | 34.4% | 51.9% |
| 100 | 0.5 | 10.6% | 11.1% | 14.1% | 34.1% | 34.7% | 52.1% |
| 100 | 1.0 | 11.6% | 11.6% | 15.3% | 34.4% | 35.3% | 52.0% |
| 1000 | 0.0 | 9.3% | 9.1% | 14.1% | 33.3% | 33.9% | 50.9% |
| 1000 | 0.5 | 10.3% | 10.6% | 14.4% | 33.7% | 34.0% | 51.1% |
| 1000 | 1.0 | 11.0% | 11.9% | 14.7% | 34.3% | 34.7% | 51.3% |
| inf | 0.0 | 9.9% | 9.4% | 14.0% | 33.0% | 33.1% | 51.6% |
| inf | 0.5 | 10.4% | 10.6% | 14.6% | 33.7% | 33.9% | 51.1% |
| inf | 1.0 | 11.1% | 11.9% | 14.9% | 34.3% | 34.7% | 51.6% |

Best C2 config at 5% on this repo (tuned on the evaluation set): H=1000, alpha=1.0 (C2 11.9%; fixed default H=1000, a=0.5 gives 10.6%).

| ranker | @10 | @25 | @50 | @100 | 1% | 5% | 10% | 25% |
|---|---|---|---|---|---|---|---|---|
| C2 best config (tuned) | 19.3% | 34.7% | 51.0% | 77.1% | 4.9% | 11.9% | 17.3% | 29.7% |
| F-ALL with best C2 (tuned) | 23.9% | 51.3% | 75.6% | 93.9% | 5.9% | 14.7% | 27.9% | 54.1% |

Sensitivity, excluding commits that touch more than 30 code files: N commits = 75, pairs = 315

| ranker | @10 | @25 | @50 | @100 | 1% | 5% | 10% | 25% |
|---|---|---|---|---|---|---|---|---|
| R-P2 | 38.4% | 64.4% | 80.0% | 93.3% | 15.6% | 25.7% | 33.3% | 53.0% |
| R-S1 | 41.3% | 68.6% | 85.7% | 96.5% | 14.9% | 31.1% | 41.9% | 59.0% |
| R-S1 +subwords | 39.7% | 67.6% | 84.1% | 96.8% | 13.3% | 27.0% | 40.0% | 58.1% |
| R-SP (P2+S1) | 47.3% | 71.4% | 87.3% | 96.8% | 16.8% | 32.7% | 43.2% | 63.5% |
| R-SP +subwords | 45.4% | 71.4% | 86.7% | 97.5% | 16.5% | 30.2% | 43.5% | 63.5% |
| C1 (H=1000,a=0.5) | 24.1% | 47.0% | 64.1% | 79.7% | 6.0% | 12.7% | 17.5% | 34.0% |
| C2 (H=1000,a=0.5) | 23.5% | 47.9% | 63.2% | 79.7% | 6.3% | 12.1% | 18.1% | 33.3% |
| F-ALL (C2+SP) | 33.7% | 65.4% | 85.4% | 96.2% | 7.9% | 19.0% | 34.0% | 60.6% |
| F-ALL +subwords | 33.7% | 64.8% | 84.8% | 97.1% | 7.3% | 18.7% | 32.7% | 61.0% |
| RANDOM (20 draws) | 15.7% | 40.0% | 60.4% | 78.6% | 2.1% | 5.7% | 10.9% | 25.8% |

Learning curve (default C2 / F-ALL with training restricted to the last M months before each commit; recall at 5% of suite / @25 tests; 'all' = full available history, H=1000):

| history | C2 5% | F-ALL 5% | C2 @25 | F-ALL @25 |
|---|---|---|---|---|
| 1 mo | 8.0% | 16.3% | 33.4% | 54.9% |
| 3 mo | 9.7% | 14.4% | 34.3% | 54.6% |
| 6 mo | 11.0% | 14.3% | 34.6% | 52.0% |
| 12 mo | 10.6% | 14.4% | 34.0% | 51.1% |
| 24 mo | 10.6% | 14.4% | 34.0% | 51.1% |
| all | 10.6% | 14.4% | 34.0% | 51.1% |

Cold share: commits whose changed code files ALL have no prior co-change with any expensive test: 4 of 99 commits, 15 of 700 pairs (2.1%). Pairs where no changed code file ever co-changed with that specific test before ('unlinked'): 474 of 700 (67.7%).

Recall at 5% of suite / @25 by group (cold = commit-cold; warm = other; unlinked = pair never linked):

| ranker | cold 5% | warm 5% | unlinked 5% | linked 5% | cold @25 | warm @25 | unlinked @25 | linked @25 |
|---|---|---|---|---|---|---|---|---|
| R-P2 | 40.0% | 19.0% | 18.8% | 20.8% | 46.7% | 50.9% | 50.0% | 52.7% |
| R-S1 | 46.7% | 24.7% | 24.3% | 27.0% | 53.3% | 57.1% | 52.7% | 65.9% |
| R-SP | 46.7% | 25.5% | 25.9% | 26.1% | 60.0% | 59.4% | 58.0% | 62.4% |
| C1 | 13.3% | 10.2% | 0.6% | 30.5% | 26.7% | 33.9% | 8.6% | 86.3% |
| C2 | 13.3% | 10.5% | 0.4% | 31.9% | 26.7% | 34.2% | 8.4% | 87.6% |
| F-ALL | 20.0% | 14.3% | 1.9% | 40.7% | 46.7% | 51.2% | 35.0% | 85.0% |
| RANDOM | 6.7% | 5.6% | 5.6% | 5.5% | 19.7% | 29.3% | 26.3% | 35.2% |

Pairs per group: cold 15, warm 685, unlinked 474, linked 226.

Secondary: first link per commit (N=99 commits). MRR of the best-ranked link, and mean position of it as a share of the suite (lower is better):

| ranker | MRR | mean first rank / N |
|---|---|---|
| R-P2 | 0.541 | 9.6% |
| R-S1 | 0.622 | 6.4% |
| R-S1 +subwords | 0.569 | 6.8% |
| R-SP (P2+S1) | 0.646 | 5.2% |
| R-SP +subwords | 0.625 | 5.4% |
| C1 (H=1000,a=0.5) | 0.339 | 19.5% |
| C2 (H=1000,a=0.5) | 0.343 | 20.4% |
| F-ALL (C2+SP) | 0.433 | 8.6% |
| F-ALL +subwords | 0.421 | 8.9% |
| RANDOM (20 draws) | 0.186 | 26.9% |

Cost: log read 0.0s; co-change state built from the pre-window history in 0.00s (H=1000, 42 training commits before the first evaluation commit) ; update 0.004 ms/commit (H=1000), 0.004 ms/commit (12-month window); one default C2 query mean 0.38 ms (max 2.4 ms); BM25 query (both variants, incl. git diff) mean 35 ms; BM25 index build 5.4s for 1176 test texts; whole online replay incl. all 8 states 4s.

### cal.com

- N commits = 109, link pairs = 248 (SMALL set, N<100 commits or <300 pairs); expensive tests at parent: mean 91 (min 66, max 100)
- Training log: first-parent commits from 2023-06-01 (9816 commits to tip); evaluation window starts 2025-06-07. Trained on 6998 commits with code (460 of them with an expensive test); 176 bulk commits (>50 changed files) excluded, 1 shallow-root commits skipped, 952 renames tracked by git (exact), 0 test renames by basename.

Main rankers (defaults; recall of link pairs):

| ranker | @10 | @25 | @50 | @100 | 1% | 5% | 10% | 25% |
|---|---|---|---|---|---|---|---|---|
| R-P2 | 33.9% | 53.2% | 74.2% | 100.0% | 13.7% | 22.6% | 33.5% | 50.4% |
| R-S1 | 47.6% | 72.6% | 89.5% | 100.0% | 14.9% | 34.3% | 46.0% | 70.6% |
| R-S1 +subwords | 54.4% | 72.6% | 91.5% | 100.0% | 15.3% | 36.7% | 52.8% | 71.0% |
| R-SP (P2+S1) | 52.4% | 73.0% | 89.1% | 100.0% | 17.3% | 41.1% | 50.4% | 70.2% |
| R-SP +subwords | 57.3% | 72.6% | 89.9% | 100.0% | 16.9% | 41.5% | 55.2% | 71.8% |
| C1 (H=1000,a=0.5) | 50.0% | 65.7% | 79.4% | 100.0% | 15.3% | 38.7% | 48.8% | 63.7% |
| C2 (H=1000,a=0.5) | 52.4% | 69.8% | 82.7% | 100.0% | 14.5% | 39.5% | 50.8% | 68.5% |
| F-ALL (C2+SP) | 58.5% | 77.4% | 90.7% | 100.0% | 19.4% | 46.4% | 56.5% | 75.8% |
| F-ALL +subwords | 59.3% | 77.8% | 89.5% | 100.0% | 16.9% | 46.8% | 57.3% | 77.0% |
| RANDOM (20 draws) | 11.5% | 27.9% | 55.4% | 100.0% | 1.0% | 5.3% | 10.8% | 26.2% |

Co-change grid (this is tuning on the evaluation set; recall at 5% of suite / at 25 tests; C2 / F-ALL with that C2):

| H | alpha | C1 5% | C2 5% | F-ALL 5% | C1 @25 | C2 @25 | F-ALL @25 |
|---|---|---|---|---|---|---|---|
| 100 | 0.0 | 34.3% | 26.6% | 37.1% | 56.5% | 54.8% | 77.0% |
| 100 | 0.5 | 33.9% | 32.3% | 38.3% | 56.9% | 55.6% | 77.0% |
| 100 | 1.0 | 34.3% | 34.3% | 40.3% | 57.7% | 58.5% | 77.0% |
| 1000 | 0.0 | 37.5% | 35.1% | 42.7% | 65.7% | 66.9% | 76.2% |
| 1000 | 0.5 | 38.7% | 39.5% | 46.4% | 65.7% | 69.8% | 77.4% |
| 1000 | 1.0 | 39.1% | 41.5% | 47.2% | 65.3% | 69.8% | 77.8% |
| inf | 0.0 | 41.9% | 35.9% | 44.4% | 65.3% | 69.4% | 77.4% |
| inf | 0.5 | 41.9% | 44.0% | 46.8% | 65.3% | 71.4% | 78.6% |
| inf | 1.0 | 40.3% | 43.1% | 48.4% | 65.7% | 71.4% | 77.4% |

Best C2 config at 5% on this repo (tuned on the evaluation set): H=inf, alpha=0.5 (C2 44.0%; fixed default H=1000, a=0.5 gives 39.5%).

| ranker | @10 | @25 | @50 | @100 | 1% | 5% | 10% | 25% |
|---|---|---|---|---|---|---|---|---|
| C2 best config (tuned) | 55.2% | 71.4% | 87.1% | 100.0% | 15.7% | 44.0% | 54.4% | 70.6% |
| F-ALL with best C2 (tuned) | 60.5% | 78.6% | 90.7% | 100.0% | 21.8% | 46.8% | 59.7% | 75.8% |

Sensitivity, excluding commits that touch more than 30 code files: N commits = 94, pairs = 177

| ranker | @10 | @25 | @50 | @100 | 1% | 5% | 10% | 25% |
|---|---|---|---|---|---|---|---|---|
| R-P2 | 42.4% | 63.3% | 79.7% | 100.0% | 16.9% | 28.2% | 41.8% | 60.5% |
| R-S1 | 52.5% | 77.4% | 89.8% | 100.0% | 16.4% | 36.7% | 50.3% | 74.6% |
| R-S1 +subwords | 59.9% | 78.5% | 93.2% | 100.0% | 17.5% | 41.2% | 58.2% | 76.8% |
| R-SP (P2+S1) | 62.7% | 78.5% | 91.5% | 100.0% | 21.5% | 50.3% | 59.9% | 75.7% |
| R-SP +subwords | 70.6% | 79.1% | 94.4% | 100.0% | 20.9% | 50.3% | 67.8% | 78.5% |
| C1 (H=1000,a=0.5) | 57.1% | 67.8% | 81.9% | 100.0% | 18.1% | 46.3% | 56.5% | 65.0% |
| C2 (H=1000,a=0.5) | 61.0% | 74.0% | 86.4% | 100.0% | 18.1% | 46.3% | 58.8% | 72.3% |
| F-ALL (C2+SP) | 66.7% | 83.6% | 93.8% | 100.0% | 24.9% | 54.2% | 64.4% | 81.9% |
| F-ALL +subwords | 68.9% | 85.3% | 93.2% | 100.0% | 22.0% | 55.4% | 66.1% | 84.7% |
| RANDOM (20 draws) | 11.9% | 28.7% | 56.9% | 100.0% | 1.0% | 5.3% | 11.1% | 26.6% |

Learning curve (default C2 / F-ALL with training restricted to the last M months before each commit; recall at 5% of suite / @25 tests; 'all' = full available history, H=1000):

| history | C2 5% | F-ALL 5% | C2 @25 | F-ALL @25 |
|---|---|---|---|---|
| 1 mo | 25.0% | 30.2% | 48.4% | 71.8% |
| 3 mo | 31.0% | 36.7% | 54.0% | 75.0% |
| 6 mo | 34.3% | 39.1% | 58.9% | 76.6% |
| 12 mo | 37.9% | 43.1% | 66.1% | 77.8% |
| 24 mo | 38.3% | 45.6% | 69.0% | 76.6% |
| all | 39.5% | 46.4% | 69.8% | 77.4% |

Cold share: commits whose changed code files ALL have no prior co-change with any expensive test: 15 of 109 commits, 25 of 248 pairs (10.1%). Pairs where no changed code file ever co-changed with that specific test before ('unlinked'): 90 of 248 (36.3%).

Recall at 5% of suite / @25 by group (cold = commit-cold; warm = other; unlinked = pair never linked):

| ranker | cold 5% | warm 5% | unlinked 5% | linked 5% | cold @25 | warm @25 | unlinked @25 | linked @25 |
|---|---|---|---|---|---|---|---|---|
| R-P2 | 32.0% | 21.5% | 23.3% | 22.2% | 44.0% | 54.3% | 50.0% | 55.1% |
| R-S1 | 44.0% | 33.2% | 27.8% | 38.0% | 60.0% | 74.0% | 63.3% | 77.8% |
| R-SP | 52.0% | 39.9% | 37.8% | 43.0% | 64.0% | 74.0% | 66.7% | 76.6% |
| C1 | 0.0% | 43.0% | 5.6% | 57.6% | 28.0% | 70.0% | 23.3% | 89.9% |
| C2 | 8.0% | 43.0% | 12.2% | 55.1% | 40.0% | 73.1% | 41.1% | 86.1% |
| F-ALL | 24.0% | 48.9% | 20.0% | 61.4% | 64.0% | 78.9% | 60.0% | 87.3% |
| RANDOM | 5.0% | 5.4% | 4.6% | 5.8% | 29.8% | 27.7% | 27.2% | 28.4% |

Pairs per group: cold 25, warm 223, unlinked 90, linked 158.

Secondary: first link per commit (N=109 commits). MRR of the best-ranked link, and mean position of it as a share of the suite (lower is better):

| ranker | MRR | mean first rank / N |
|---|---|---|
| R-P2 | 0.407 | 15.7% |
| R-S1 | 0.463 | 12.2% |
| R-S1 +subwords | 0.477 | 10.7% |
| R-SP (P2+S1) | 0.558 | 8.1% |
| R-SP +subwords | 0.544 | 7.5% |
| C1 (H=1000,a=0.5) | 0.458 | 17.1% |
| C2 (H=1000,a=0.5) | 0.451 | 17.1% |
| F-ALL (C2+SP) | 0.573 | 8.3% |
| F-ALL +subwords | 0.541 | 7.9% |
| RANDOM (20 draws) | 0.090 | 40.2% |

Cost: log read 1.0s; co-change state built from the pre-window history in 0.02s (H=1000, 4587 training commits before the first evaluation commit) ; update 0.005 ms/commit (H=1000), 0.009 ms/commit (12-month window); one default C2 query mean 2.24 ms (max 170.4 ms); BM25 query (both variants, incl. git diff) mean 26 ms; BM25 index build 2.0s for 417 test texts; whole online replay incl. all 8 states 7s.

### grafana

- N commits = 130, link pairs = 325; expensive tests at parent: mean 223 (min 200, max 253)
- Training log: first-parent commits from 2024-06-02 (26010 commits to tip); evaluation window starts 2026-06-02. Trained on 18156 commits with code (314 of them with an expensive test); 502 bulk commits (>50 changed files) excluded, 1 shallow-root commits skipped, 257 renames tracked by git (exact), 5 test renames by basename.

Main rankers (defaults; recall of link pairs):

| ranker | @10 | @25 | @50 | @100 | 1% | 5% | 10% | 25% |
|---|---|---|---|---|---|---|---|---|
| R-P2 | 28.0% | 37.2% | 48.6% | 63.4% | 14.8% | 28.3% | 34.8% | 51.1% |
| R-S1 | 34.5% | 50.8% | 67.1% | 82.2% | 20.0% | 36.9% | 48.9% | 71.1% |
| R-S1 +subwords | 34.8% | 52.9% | 69.5% | 83.7% | 20.6% | 38.8% | 51.1% | 72.6% |
| R-SP (P2+S1) | 39.1% | 53.8% | 64.3% | 82.5% | 22.5% | 42.2% | 52.6% | 67.7% |
| R-SP +subwords | 38.5% | 55.4% | 66.8% | 83.7% | 22.8% | 41.2% | 52.9% | 71.1% |
| C1 (H=1000,a=0.5) | 28.0% | 35.7% | 46.2% | 63.7% | 20.0% | 28.6% | 34.8% | 47.7% |
| C2 (H=1000,a=0.5) | 30.2% | 36.6% | 53.5% | 71.4% | 21.5% | 30.5% | 36.0% | 57.2% |
| F-ALL (C2+SP) | 35.1% | 48.3% | 67.1% | 86.8% | 24.3% | 37.8% | 47.1% | 70.8% |
| F-ALL +subwords | 34.5% | 48.9% | 66.2% | 88.0% | 23.4% | 38.5% | 47.7% | 70.5% |
| RANDOM (20 draws) | 4.3% | 11.2% | 22.3% | 44.5% | 1.5% | 5.2% | 10.3% | 25.1% |

Co-change grid (this is tuning on the evaluation set; recall at 5% of suite / at 25 tests; C2 / F-ALL with that C2):

| H | alpha | C1 5% | C2 5% | F-ALL 5% | C1 @25 | C2 @25 | F-ALL @25 |
|---|---|---|---|---|---|---|---|
| 100 | 0.0 | 21.5% | 17.5% | 30.8% | 26.8% | 26.2% | 43.1% |
| 100 | 0.5 | 21.8% | 18.8% | 30.5% | 26.8% | 27.7% | 43.4% |
| 100 | 1.0 | 21.8% | 20.3% | 30.8% | 27.1% | 29.2% | 44.0% |
| 1000 | 0.0 | 28.0% | 27.1% | 36.6% | 34.5% | 35.1% | 48.3% |
| 1000 | 0.5 | 28.6% | 30.5% | 37.8% | 35.7% | 36.6% | 48.3% |
| 1000 | 1.0 | 29.5% | 32.0% | 38.5% | 34.8% | 39.4% | 48.9% |
| inf | 0.0 | 27.7% | 31.4% | 39.1% | 34.8% | 42.5% | 53.8% |
| inf | 0.5 | 29.8% | 36.9% | 39.7% | 37.2% | 47.4% | 54.8% |
| inf | 1.0 | 29.8% | 37.5% | 40.3% | 37.8% | 49.2% | 55.7% |

Best C2 config at 5% on this repo (tuned on the evaluation set): H=inf, alpha=1.0 (C2 37.5%; fixed default H=1000, a=0.5 gives 30.5%).

| ranker | @10 | @25 | @50 | @100 | 1% | 5% | 10% | 25% |
|---|---|---|---|---|---|---|---|---|
| C2 best config (tuned) | 36.3% | 49.2% | 57.8% | 76.3% | 24.9% | 37.5% | 46.5% | 59.7% |
| F-ALL with best C2 (tuned) | 37.8% | 55.7% | 73.8% | 86.8% | 26.8% | 40.3% | 52.3% | 76.9% |

Sensitivity, excluding commits that touch more than 30 code files: N commits = 121, pairs = 294

| ranker | @10 | @25 | @50 | @100 | 1% | 5% | 10% | 25% |
|---|---|---|---|---|---|---|---|---|
| R-P2 | 29.3% | 38.4% | 50.0% | 64.3% | 15.3% | 29.6% | 36.4% | 52.4% |
| R-S1 | 35.7% | 51.0% | 67.0% | 82.3% | 21.8% | 37.8% | 49.3% | 70.4% |
| R-S1 +subwords | 36.1% | 53.1% | 69.7% | 83.3% | 22.4% | 39.8% | 51.4% | 72.4% |
| R-SP (P2+S1) | 40.1% | 55.8% | 65.6% | 83.3% | 23.8% | 43.2% | 54.4% | 69.4% |
| R-SP +subwords | 39.1% | 57.1% | 68.4% | 84.0% | 23.8% | 42.2% | 54.4% | 72.8% |
| C1 (H=1000,a=0.5) | 29.3% | 37.1% | 46.3% | 65.3% | 21.1% | 29.9% | 36.1% | 48.0% |
| C2 (H=1000,a=0.5) | 32.3% | 38.8% | 55.4% | 72.8% | 22.8% | 32.7% | 38.4% | 59.5% |
| F-ALL (C2+SP) | 37.4% | 50.3% | 69.4% | 88.8% | 25.9% | 40.5% | 49.0% | 72.4% |
| F-ALL +subwords | 36.7% | 51.0% | 68.0% | 90.5% | 25.2% | 41.2% | 49.7% | 72.4% |
| RANDOM (20 draws) | 4.5% | 11.6% | 22.6% | 45.2% | 1.6% | 5.4% | 10.6% | 25.4% |

Learning curve (default C2 / F-ALL with training restricted to the last M months before each commit; recall at 5% of suite / @25 tests; 'all' = full available history, H=1000):

| history | C2 5% | F-ALL 5% | C2 @25 | F-ALL @25 |
|---|---|---|---|---|
| 1 mo | 23.1% | 30.5% | 28.6% | 51.4% |
| 3 mo | 24.9% | 30.5% | 30.8% | 44.9% |
| 6 mo | 30.2% | 35.7% | 37.5% | 49.5% |
| 12 mo | 30.5% | 37.8% | 36.9% | 48.3% |
| 24 mo | 30.5% | 37.8% | 36.6% | 48.3% |
| all | 30.5% | 37.8% | 36.6% | 48.3% |

Cold share: commits whose changed code files ALL have no prior co-change with any expensive test: 24 of 130 commits, 76 of 325 pairs (23.4%). Pairs where no changed code file ever co-changed with that specific test before ('unlinked'): 182 of 325 (56.0%).

Recall at 5% of suite / @25 by group (cold = commit-cold; warm = other; unlinked = pair never linked):

| ranker | cold 5% | warm 5% | unlinked 5% | linked 5% | cold @25 | warm @25 | unlinked @25 | linked @25 |
|---|---|---|---|---|---|---|---|---|
| R-P2 | 25.0% | 29.3% | 15.4% | 44.8% | 28.9% | 39.8% | 22.0% | 56.6% |
| R-S1 | 28.9% | 39.4% | 33.0% | 42.0% | 36.8% | 55.0% | 42.3% | 61.5% |
| R-SP | 30.3% | 45.8% | 29.7% | 58.0% | 38.2% | 58.6% | 41.8% | 69.2% |
| C1 | 14.5% | 32.9% | 3.3% | 60.8% | 19.7% | 40.6% | 7.1% | 72.0% |
| C2 | 18.4% | 34.1% | 9.3% | 57.3% | 23.7% | 40.6% | 17.0% | 61.5% |
| F-ALL | 26.3% | 41.4% | 17.6% | 63.6% | 38.2% | 51.4% | 29.1% | 72.7% |
| RANDOM | 5.5% | 5.1% | 5.3% | 5.1% | 12.0% | 11.0% | 11.3% | 11.1% |

Pairs per group: cold 76, warm 249, unlinked 182, linked 143.

Secondary: first link per commit (N=130 commits). MRR of the best-ranked link, and mean position of it as a share of the suite (lower is better):

| ranker | MRR | mean first rank / N |
|---|---|---|
| R-P2 | 0.292 | 18.4% |
| R-S1 | 0.441 | 13.2% |
| R-S1 +subwords | 0.473 | 10.9% |
| R-SP (P2+S1) | 0.474 | 9.7% |
| R-SP +subwords | 0.495 | 8.6% |
| C1 (H=1000,a=0.5) | 0.407 | 20.7% |
| C2 (H=1000,a=0.5) | 0.440 | 16.1% |
| F-ALL (C2+SP) | 0.516 | 8.0% |
| F-ALL +subwords | 0.521 | 7.1% |
| RANDOM (20 draws) | 0.049 | 42.6% |

Cost: log read 4.2s; co-change state built from the pre-window history in 0.07s (H=1000, 12406 training commits before the first evaluation commit) ; update 0.006 ms/commit (H=1000), 0.009 ms/commit (12-month window); one default C2 query mean 1.45 ms (max 17.5 ms); BM25 query (both variants, incl. git diff) mean 23 ms; BM25 index build 3.7s for 865 test texts; whole online replay incl. all 8 states 9s.

### discourse

- N commits = 400, link pairs = 1050; expensive tests at parent: mean 627 (min 563, max 704)
- Training log: first-parent commits from 2024-06-03 (16164 commits to tip); evaluation window starts 2026-07-27. Trained on 11504 commits with code (1831 of them with an expensive test); 524 bulk commits (>50 changed files) excluded, 1 shallow-root commits skipped, 3518 renames tracked by git (exact), 3 test renames by basename.

Main rankers (defaults; recall of link pairs):

| ranker | @10 | @25 | @50 | @100 | 1% | 5% | 10% | 25% |
|---|---|---|---|---|---|---|---|---|
| R-P2 | 33.4% | 43.0% | 51.5% | 60.8% | 29.5% | 45.8% | 55.1% | 69.7% |
| R-S1 | 36.9% | 45.9% | 53.2% | 62.1% | 33.4% | 49.5% | 56.7% | 71.3% |
| R-S1 +subwords | 40.6% | 49.0% | 57.1% | 67.3% | 37.0% | 52.1% | 61.1% | 75.3% |
| R-SP (P2+S1) | 43.3% | 55.1% | 61.8% | 69.2% | 38.4% | 58.4% | 65.0% | 76.4% |
| R-SP +subwords | 45.7% | 56.6% | 63.6% | 70.7% | 40.1% | 59.6% | 67.0% | 79.1% |
| C1 (H=1000,a=0.5) | 37.8% | 44.1% | 50.6% | 55.6% | 34.8% | 46.6% | 52.2% | 60.7% |
| C2 (H=1000,a=0.5) | 35.6% | 42.7% | 48.7% | 56.8% | 32.0% | 44.7% | 52.4% | 65.3% |
| F-ALL (C2+SP) | 41.5% | 53.6% | 63.9% | 71.9% | 38.6% | 58.0% | 67.3% | 77.8% |
| F-ALL +subwords | 42.5% | 53.6% | 64.2% | 72.0% | 38.3% | 59.4% | 67.6% | 79.5% |
| RANDOM (20 draws) | 1.7% | 4.0% | 7.8% | 16.0% | 1.1% | 5.2% | 10.3% | 25.5% |

Co-change grid (this is tuning on the evaluation set; recall at 5% of suite / at 25 tests; C2 / F-ALL with that C2):

| H | alpha | C1 5% | C2 5% | F-ALL 5% | C1 @25 | C2 @25 | F-ALL @25 |
|---|---|---|---|---|---|---|---|
| 100 | 0.0 | 35.5% | 28.5% | 53.7% | 34.2% | 25.6% | 48.7% |
| 100 | 0.5 | 35.8% | 31.4% | 54.4% | 34.3% | 29.5% | 49.0% |
| 100 | 1.0 | 35.8% | 36.3% | 54.5% | 34.4% | 34.8% | 49.9% |
| 1000 | 0.0 | 46.2% | 41.0% | 56.7% | 43.0% | 39.0% | 51.7% |
| 1000 | 0.5 | 46.6% | 44.7% | 58.0% | 44.1% | 42.7% | 53.6% |
| 1000 | 1.0 | 47.1% | 48.4% | 58.9% | 44.4% | 45.9% | 54.6% |
| inf | 0.0 | 48.1% | 44.1% | 58.5% | 46.3% | 40.4% | 53.9% |
| inf | 0.5 | 47.9% | 50.4% | 59.7% | 46.4% | 48.0% | 55.2% |
| inf | 1.0 | 48.1% | 50.8% | 59.4% | 46.4% | 48.6% | 55.0% |

Best C2 config at 5% on this repo (tuned on the evaluation set): H=inf, alpha=1.0 (C2 50.8%; fixed default H=1000, a=0.5 gives 44.7%).

| ranker | @10 | @25 | @50 | @100 | 1% | 5% | 10% | 25% |
|---|---|---|---|---|---|---|---|---|
| C2 best config (tuned) | 41.7% | 48.6% | 54.8% | 62.5% | 39.0% | 50.8% | 57.7% | 68.5% |
| F-ALL with best C2 (tuned) | 44.4% | 55.0% | 65.0% | 72.9% | 41.4% | 59.4% | 68.8% | 79.3% |

Sensitivity, excluding commits that touch more than 30 code files: N commits = 372, pairs = 961

| ranker | @10 | @25 | @50 | @100 | 1% | 5% | 10% | 25% |
|---|---|---|---|---|---|---|---|---|
| R-P2 | 32.7% | 41.9% | 49.0% | 58.4% | 29.1% | 43.9% | 52.4% | 67.3% |
| R-S1 | 35.8% | 44.2% | 51.3% | 59.7% | 32.6% | 47.7% | 54.6% | 69.4% |
| R-S1 +subwords | 40.2% | 48.2% | 56.2% | 65.9% | 36.7% | 51.2% | 60.4% | 73.8% |
| R-SP (P2+S1) | 41.3% | 52.4% | 58.9% | 66.6% | 37.0% | 55.6% | 62.2% | 74.4% |
| R-SP +subwords | 44.1% | 54.2% | 61.1% | 68.2% | 39.1% | 57.2% | 64.4% | 77.4% |
| C1 (H=1000,a=0.5) | 36.0% | 41.8% | 47.7% | 52.7% | 33.6% | 44.3% | 49.2% | 58.0% |
| C2 (H=1000,a=0.5) | 35.5% | 41.2% | 46.6% | 55.0% | 32.3% | 43.1% | 50.7% | 63.5% |
| F-ALL (C2+SP) | 40.1% | 51.1% | 61.3% | 69.5% | 37.5% | 55.4% | 64.7% | 75.9% |
| F-ALL +subwords | 41.1% | 51.6% | 61.6% | 69.6% | 37.5% | 56.9% | 65.0% | 77.7% |
| RANDOM (20 draws) | 1.7% | 4.0% | 7.8% | 15.9% | 1.1% | 5.2% | 10.3% | 25.5% |

Learning curve (default C2 / F-ALL with training restricted to the last M months before each commit; recall at 5% of suite / @25 tests; 'all' = full available history, H=1000):

| history | C2 5% | F-ALL 5% | C2 @25 | F-ALL @25 |
|---|---|---|---|---|
| 1 mo | 27.7% | 53.0% | 26.3% | 47.9% |
| 3 mo | 36.3% | 54.1% | 34.9% | 48.9% |
| 6 mo | 41.3% | 55.0% | 38.7% | 49.6% |
| 12 mo | 43.4% | 57.0% | 40.9% | 51.7% |
| 24 mo | 44.5% | 57.8% | 42.5% | 53.4% |
| all | 44.7% | 58.0% | 42.7% | 53.6% |

Cold share: commits whose changed code files ALL have no prior co-change with any expensive test: 23 of 400 commits, 39 of 1050 pairs (3.7%). Pairs where no changed code file ever co-changed with that specific test before ('unlinked'): 525 of 1050 (50.0%).

Recall at 5% of suite / @25 by group (cold = commit-cold; warm = other; unlinked = pair never linked):

| ranker | cold 5% | warm 5% | unlinked 5% | linked 5% | cold @25 | warm @25 | unlinked @25 | linked @25 |
|---|---|---|---|---|---|---|---|---|
| R-P2 | 69.2% | 44.9% | 24.8% | 66.9% | 69.2% | 41.9% | 22.1% | 63.8% |
| R-S1 | 46.2% | 49.7% | 26.7% | 72.4% | 43.6% | 46.0% | 23.8% | 68.0% |
| R-SP | 71.8% | 57.9% | 33.3% | 83.4% | 71.8% | 54.5% | 29.5% | 80.8% |
| C1 | 7.7% | 48.1% | 1.5% | 91.6% | 7.7% | 45.5% | 1.0% | 87.2% |
| C2 | 25.6% | 45.4% | 10.1% | 79.2% | 23.1% | 43.4% | 8.4% | 77.0% |
| F-ALL | 61.5% | 57.9% | 26.3% | 89.7% | 51.3% | 53.7% | 19.4% | 87.8% |
| RANDOM | 4.5% | 5.3% | 5.1% | 5.4% | 3.8% | 4.0% | 3.7% | 4.2% |

Pairs per group: cold 39, warm 1011, unlinked 525, linked 525.

Secondary: first link per commit (N=400 commits). MRR of the best-ranked link, and mean position of it as a share of the suite (lower is better):

| ranker | MRR | mean first rank / N |
|---|---|---|
| R-P2 | 0.464 | 6.8% |
| R-S1 | 0.477 | 6.2% |
| R-S1 +subwords | 0.539 | 3.6% |
| R-SP (P2+S1) | 0.620 | 2.2% |
| R-SP +subwords | 0.647 | 1.8% |
| C1 (H=1000,a=0.5) | 0.556 | 11.3% |
| C2 (H=1000,a=0.5) | 0.530 | 10.8% |
| F-ALL (C2+SP) | 0.617 | 1.9% |
| F-ALL +subwords | 0.630 | 1.8% |
| RANDOM (20 draws) | 0.020 | 43.6% |

Cost: log read 3.5s; co-change state built from the pre-window history in 0.07s (H=1000, 8619 training commits before the first evaluation commit) ; update 0.009 ms/commit (H=1000), 0.013 ms/commit (12-month window); one default C2 query mean 1.52 ms (max 27.1 ms); BM25 query (both variants, incl. git diff) mean 26 ms; BM25 index build 8.9s for 1892 test texts; whole online replay incl. all 8 states 30s.

### next.js

- N commits = 307, link pairs = 777; expensive tests at parent: mean 1984 (min 1841, max 2690)
- Training log: first-parent commits from 2024-09-01 (12908 commits to tip); evaluation window starts 2026-09-15. Trained on 7420 commits with code (2351 of them with an expensive test); 635 bulk commits (>50 changed files) excluded, 1 shallow-root commits skipped, 244 renames tracked by git (exact), 20 test renames by basename.

Main rankers (defaults; recall of link pairs):

| ranker | @10 | @25 | @50 | @100 | 1% | 5% | 10% | 25% |
|---|---|---|---|---|---|---|---|---|
| R-P2 | 13.9% | 20.6% | 26.1% | 31.4% | 19.2% | 31.4% | 38.1% | 50.6% |
| R-S1 | 33.5% | 41.7% | 49.0% | 54.8% | 40.0% | 55.2% | 62.7% | 75.2% |
| R-S1 +subwords | 34.2% | 43.5% | 50.6% | 57.0% | 40.9% | 57.1% | 64.2% | 77.9% |
| R-SP (P2+S1) | 32.8% | 41.6% | 47.6% | 54.7% | 38.7% | 54.8% | 63.7% | 76.1% |
| R-SP +subwords | 33.7% | 42.6% | 49.9% | 56.6% | 40.7% | 57.0% | 65.8% | 78.4% |
| C1 (H=1000,a=0.5) | 30.0% | 35.3% | 38.9% | 43.8% | 34.1% | 43.8% | 48.4% | 57.7% |
| C2 (H=1000,a=0.5) | 29.9% | 34.6% | 39.0% | 43.6% | 33.8% | 43.5% | 48.5% | 58.8% |
| F-ALL (C2+SP) | 35.5% | 42.7% | 51.6% | 57.3% | 40.8% | 57.3% | 64.5% | 76.4% |
| F-ALL +subwords | 35.6% | 43.4% | 51.9% | 57.8% | 41.1% | 58.0% | 66.3% | 78.5% |
| RANDOM (20 draws) | 0.5% | 1.2% | 2.4% | 4.8% | 1.0% | 4.9% | 10.0% | 25.3% |

Co-change grid (this is tuning on the evaluation set; recall at 5% of suite / at 25 tests; C2 / F-ALL with that C2):

| H | alpha | C1 5% | C2 5% | F-ALL 5% | C1 @25 | C2 @25 | F-ALL @25 |
|---|---|---|---|---|---|---|---|
| 100 | 0.0 | 37.2% | 36.7% | 55.2% | 28.4% | 27.2% | 41.4% |
| 100 | 0.5 | 37.3% | 37.2% | 56.0% | 29.7% | 28.7% | 42.0% |
| 100 | 1.0 | 37.5% | 38.7% | 56.4% | 30.0% | 30.4% | 42.2% |
| 1000 | 0.0 | 42.9% | 42.3% | 56.5% | 34.9% | 33.7% | 42.9% |
| 1000 | 0.5 | 43.8% | 43.5% | 57.3% | 35.3% | 34.6% | 42.7% |
| 1000 | 1.0 | 44.1% | 44.8% | 57.3% | 35.5% | 34.9% | 43.0% |
| inf | 0.0 | 42.1% | 41.4% | 56.5% | 32.0% | 30.8% | 43.6% |
| inf | 0.5 | 42.7% | 44.0% | 57.1% | 34.0% | 34.4% | 43.1% |
| inf | 1.0 | 43.8% | 44.9% | 57.5% | 33.8% | 34.0% | 43.5% |

Best C2 config at 5% on this repo (tuned on the evaluation set): H=inf, alpha=1.0 (C2 44.9%; fixed default H=1000, a=0.5 gives 43.5%).

| ranker | @10 | @25 | @50 | @100 | 1% | 5% | 10% | 25% |
|---|---|---|---|---|---|---|---|---|
| C2 best config (tuned) | 27.4% | 34.0% | 38.5% | 45.0% | 32.7% | 44.9% | 49.3% | 59.6% |
| F-ALL with best C2 (tuned) | 34.7% | 43.5% | 51.9% | 57.5% | 42.0% | 57.5% | 64.9% | 76.8% |

Sensitivity, excluding commits that touch more than 30 code files: N commits = 304, pairs = 692

| ranker | @10 | @25 | @50 | @100 | 1% | 5% | 10% | 25% |
|---|---|---|---|---|---|---|---|---|
| R-P2 | 15.5% | 23.0% | 29.0% | 34.5% | 21.4% | 34.5% | 41.8% | 53.8% |
| R-S1 | 37.6% | 46.4% | 54.2% | 60.1% | 44.7% | 60.5% | 68.8% | 80.6% |
| R-S1 +subwords | 38.4% | 48.7% | 56.1% | 62.7% | 46.0% | 62.9% | 69.9% | 83.5% |
| R-SP (P2+S1) | 36.8% | 46.7% | 53.0% | 60.3% | 43.5% | 60.4% | 69.4% | 82.4% |
| R-SP +subwords | 37.9% | 47.7% | 55.6% | 62.7% | 45.7% | 63.2% | 71.8% | 84.8% |
| C1 (H=1000,a=0.5) | 33.7% | 39.5% | 43.2% | 48.0% | 38.2% | 48.0% | 52.3% | 61.4% |
| C2 (H=1000,a=0.5) | 33.5% | 38.9% | 43.4% | 48.1% | 38.0% | 48.0% | 52.5% | 62.9% |
| F-ALL (C2+SP) | 39.9% | 47.7% | 57.4% | 62.9% | 45.7% | 62.9% | 70.4% | 82.4% |
| F-ALL +subwords | 40.0% | 48.7% | 57.7% | 63.6% | 46.1% | 63.9% | 72.5% | 84.4% |
| RANDOM (20 draws) | 0.5% | 1.1% | 2.5% | 4.9% | 1.0% | 4.9% | 10.0% | 25.1% |

Learning curve (default C2 / F-ALL with training restricted to the last M months before each commit; recall at 5% of suite / @25 tests; 'all' = full available history, H=1000):

| history | C2 5% | F-ALL 5% | C2 @25 | F-ALL @25 |
|---|---|---|---|---|
| 1 mo | 30.4% | 55.3% | 25.7% | 40.5% |
| 3 mo | 35.8% | 56.2% | 30.4% | 40.2% |
| 6 mo | 39.0% | 56.1% | 31.5% | 40.0% |
| 12 mo | 42.1% | 56.8% | 33.6% | 42.0% |
| 24 mo | 43.1% | 57.4% | 34.6% | 42.6% |
| all | 43.5% | 57.3% | 34.6% | 42.7% |

Cold share: commits whose changed code files ALL have no prior co-change with any expensive test: 6 of 307 commits, 18 of 777 pairs (2.3%). Pairs where no changed code file ever co-changed with that specific test before ('unlinked'): 404 of 777 (52.0%).

Recall at 5% of suite / @25 by group (cold = commit-cold; warm = other; unlinked = pair never linked):

| ranker | cold 5% | warm 5% | unlinked 5% | linked 5% | cold @25 | warm @25 | unlinked @25 | linked @25 |
|---|---|---|---|---|---|---|---|---|
| R-P2 | 50.0% | 31.0% | 15.8% | 48.3% | 33.3% | 20.3% | 8.7% | 33.5% |
| R-S1 | 66.7% | 54.9% | 30.9% | 81.5% | 50.0% | 41.5% | 19.6% | 65.7% |
| R-SP | 61.1% | 54.7% | 30.9% | 80.7% | 44.4% | 41.5% | 19.8% | 65.1% |
| C1 | 5.6% | 44.7% | 2.2% | 88.7% | 5.6% | 36.0% | 0.5% | 72.9% |
| C2 | 11.1% | 44.3% | 4.5% | 85.8% | 0.0% | 35.4% | 0.7% | 71.3% |
| F-ALL | 50.0% | 57.4% | 27.5% | 89.5% | 16.7% | 43.3% | 8.9% | 79.4% |
| RANDOM | 5.3% | 4.9% | 4.9% | 4.9% | 0.8% | 1.2% | 1.2% | 1.2% |

Pairs per group: cold 18, warm 759, unlinked 404, linked 373.

Secondary: first link per commit (N=307 commits). MRR of the best-ranked link, and mean position of it as a share of the suite (lower is better):

| ranker | MRR | mean first rank / N |
|---|---|---|
| R-P2 | 0.180 | 18.7% |
| R-S1 | 0.438 | 5.3% |
| R-S1 +subwords | 0.461 | 3.6% |
| R-SP (P2+S1) | 0.398 | 4.0% |
| R-SP +subwords | 0.406 | 2.6% |
| C1 (H=1000,a=0.5) | 0.414 | 11.3% |
| C2 (H=1000,a=0.5) | 0.421 | 10.8% |
| F-ALL (C2+SP) | 0.489 | 2.9% |
| F-ALL +subwords | 0.495 | 1.9% |
| RANDOM (20 draws) | 0.007 | 42.4% |

Cost: log read 1.8s; co-change state built from the pre-window history in 0.06s (H=1000, 6411 training commits before the first evaluation commit) ; update 0.011 ms/commit (H=1000), 0.013 ms/commit (12-month window); one default C2 query mean 1.65 ms (max 80.2 ms); BM25 query (both variants, incl. git diff) mean 27 ms; BM25 index build 11.8s for 4253 test texts; whole online replay incl. all 8 states 41s.

### rust

- N commits = 100, link pairs = 1695 (SMALL set, N<100 commits or <300 pairs); expensive tests at parent: mean 20776 (min 20556, max 20949)
- Training log: first-parent commits from 2024-11-17 (3844 commits to tip); evaluation window starts 2026-10-25. Trained on 2378 commits with code (1087 of them with an expensive test); 1132 bulk commits (>50 changed files) excluded, 1 shallow-root commits skipped, 226 renames tracked by git (exact), 20 test renames by basename.

Main rankers (defaults; recall of link pairs):

| ranker | @10 | @25 | @50 | @100 | 1% | 5% | 10% | 25% |
|---|---|---|---|---|---|---|---|---|
| R-P2 | 0.2% | 0.7% | 1.4% | 2.8% | 4.5% | 16.5% | 28.1% | 46.0% |
| R-S1 | 4.2% | 6.7% | 9.1% | 12.5% | 17.0% | 34.2% | 44.8% | 66.0% |
| R-S1 +subwords | 4.1% | 5.9% | 7.9% | 11.2% | 16.9% | 34.3% | 45.4% | 67.6% |
| R-SP (P2+S1) | 3.1% | 5.4% | 7.8% | 11.2% | 15.6% | 32.2% | 44.4% | 67.4% |
| R-SP +subwords | 2.9% | 5.1% | 7.0% | 10.0% | 14.7% | 32.0% | 44.9% | 67.2% |
| C1 (H=1000,a=0.5) | 1.9% | 2.8% | 4.4% | 5.8% | 9.4% | 21.7% | 27.5% | 38.7% |
| C2 (H=1000,a=0.5) | 1.7% | 2.4% | 4.0% | 5.5% | 9.4% | 20.4% | 28.4% | 42.7% |
| F-ALL (C2+SP) | 4.3% | 6.0% | 8.4% | 11.4% | 16.3% | 33.5% | 43.7% | 64.8% |
| F-ALL +subwords | 4.1% | 6.2% | 7.7% | 10.6% | 15.2% | 33.3% | 43.2% | 64.8% |
| RANDOM (20 draws) | 0.1% | 0.1% | 0.2% | 0.5% | 1.0% | 5.1% | 9.8% | 24.7% |

Co-change grid (this is tuning on the evaluation set; recall at 5% of suite / at 25 tests; C2 / F-ALL with that C2):

| H | alpha | C1 5% | C2 5% | F-ALL 5% | C1 @25 | C2 @25 | F-ALL @25 |
|---|---|---|---|---|---|---|---|
| 100 | 0.0 | 19.9% | 16.7% | 31.3% | 1.3% | 1.1% | 4.7% |
| 100 | 0.5 | 19.8% | 17.2% | 31.3% | 1.4% | 1.2% | 4.8% |
| 100 | 1.0 | 19.6% | 18.5% | 32.1% | 1.8% | 1.4% | 5.0% |
| 1000 | 0.0 | 20.9% | 20.1% | 32.6% | 2.7% | 2.7% | 6.1% |
| 1000 | 0.5 | 21.7% | 20.4% | 33.5% | 2.8% | 2.4% | 6.0% |
| 1000 | 1.0 | 20.8% | 20.8% | 33.7% | 2.8% | 2.4% | 6.1% |
| inf | 0.0 | 20.7% | 18.3% | 32.1% | 3.9% | 4.0% | 6.5% |
| inf | 0.5 | 20.4% | 20.3% | 33.2% | 3.9% | 3.6% | 6.3% |
| inf | 1.0 | 20.3% | 20.5% | 33.8% | 2.7% | 2.6% | 6.3% |

Best C2 config at 5% on this repo (tuned on the evaluation set): H=1000, alpha=1.0 (C2 20.8%; fixed default H=1000, a=0.5 gives 20.4%).

| ranker | @10 | @25 | @50 | @100 | 1% | 5% | 10% | 25% |
|---|---|---|---|---|---|---|---|---|
| C2 best config (tuned) | 1.6% | 2.4% | 3.7% | 5.9% | 10.7% | 20.8% | 28.3% | 42.7% |
| F-ALL with best C2 (tuned) | 4.0% | 6.1% | 8.2% | 11.3% | 16.8% | 33.7% | 44.1% | 65.0% |

Sensitivity, excluding commits that touch more than 30 code files: N commits = 45, pairs = 406

| ranker | @10 | @25 | @50 | @100 | 1% | 5% | 10% | 25% |
|---|---|---|---|---|---|---|---|---|
| R-P2 | 0.5% | 1.0% | 1.5% | 4.2% | 5.4% | 22.2% | 34.5% | 54.7% |
| R-S1 | 6.2% | 8.1% | 10.8% | 14.3% | 21.2% | 43.1% | 53.0% | 69.0% |
| R-S1 +subwords | 5.9% | 8.1% | 10.8% | 14.3% | 20.4% | 46.8% | 58.1% | 75.1% |
| R-SP (P2+S1) | 4.2% | 7.9% | 9.6% | 13.3% | 18.2% | 41.9% | 55.4% | 77.3% |
| R-SP +subwords | 5.2% | 7.1% | 9.4% | 12.8% | 18.2% | 42.4% | 59.4% | 81.3% |
| C1 (H=1000,a=0.5) | 2.7% | 3.9% | 6.2% | 7.4% | 13.5% | 26.6% | 29.6% | 40.6% |
| C2 (H=1000,a=0.5) | 3.0% | 3.7% | 5.9% | 6.9% | 13.8% | 26.8% | 30.5% | 40.4% |
| F-ALL (C2+SP) | 6.9% | 7.9% | 10.8% | 14.0% | 19.7% | 44.1% | 55.7% | 75.1% |
| F-ALL +subwords | 6.4% | 8.9% | 10.8% | 14.0% | 20.0% | 43.8% | 56.4% | 77.3% |
| RANDOM (20 draws) | 0.0% | 0.1% | 0.3% | 0.5% | 1.1% | 5.1% | 9.8% | 25.0% |

Learning curve (default C2 / F-ALL with training restricted to the last M months before each commit; recall at 5% of suite / @25 tests; 'all' = full available history, H=1000):

| history | C2 5% | F-ALL 5% | C2 @25 | F-ALL @25 |
|---|---|---|---|---|
| 1 mo | 7.2% | 31.7% | 0.9% | 4.0% |
| 3 mo | 11.2% | 29.7% | 1.0% | 4.4% |
| 6 mo | 14.2% | 30.3% | 1.6% | 4.8% |
| 12 mo | 17.8% | 31.8% | 1.7% | 5.3% |
| 24 mo | 20.4% | 33.5% | 2.4% | 6.0% |
| all | 20.4% | 33.5% | 2.4% | 6.0% |

Cold share: commits whose changed code files ALL have no prior co-change with any expensive test: 0 of 100 commits, 0 of 1695 pairs (0.0%). Pairs where no changed code file ever co-changed with that specific test before ('unlinked'): 1260 of 1695 (74.3%).

Recall at 5% of suite / @25 by group (cold = commit-cold; warm = other; unlinked = pair never linked):

| ranker | cold 5% | warm 5% | unlinked 5% | linked 5% | cold @25 | warm @25 | unlinked @25 | linked @25 |
|---|---|---|---|---|---|---|---|---|
| R-P2 | n/a | 16.5% | 15.6% | 19.1% | n/a | 0.7% | 0.8% | 0.5% |
| R-S1 | n/a | 34.2% | 29.4% | 48.0% | n/a | 6.7% | 4.7% | 12.6% |
| R-SP | n/a | 32.2% | 27.6% | 45.5% | n/a | 5.4% | 3.9% | 9.9% |
| C1 | n/a | 21.7% | 0.6% | 82.8% | n/a | 2.8% | 0.0% | 10.8% |
| C2 | n/a | 20.4% | 1.3% | 75.6% | n/a | 2.4% | 0.0% | 9.4% |
| F-ALL | n/a | 33.5% | 19.4% | 74.3% | n/a | 6.0% | 2.1% | 17.2% |
| RANDOM | n/a | 5.1% | 5.1% | 5.0% | n/a | 0.1% | 0.1% | 0.1% |

Pairs per group: cold 0, warm 1695, unlinked 1260, linked 435.

Secondary: first link per commit (N=100 commits). MRR of the best-ranked link, and mean position of it as a share of the suite (lower is better):

| ranker | MRR | mean first rank / N |
|---|---|---|
| R-P2 | 0.038 | 9.5% |
| R-S1 | 0.212 | 5.0% |
| R-S1 +subwords | 0.222 | 4.0% |
| R-SP (P2+S1) | 0.144 | 4.2% |
| R-SP +subwords | 0.145 | 3.5% |
| C1 (H=1000,a=0.5) | 0.167 | 10.0% |
| C2 (H=1000,a=0.5) | 0.162 | 9.7% |
| F-ALL (C2+SP) | 0.228 | 4.4% |
| F-ALL +subwords | 0.211 | 3.9% |
| RANDOM (20 draws) | 0.005 | 17.2% |

Cost: log read 2.2s; co-change state built from the pre-window history in 0.08s (H=1000, 2285 training commits before the first evaluation commit) ; update 0.035 ms/commit (H=1000), 0.049 ms/commit (12-month window); one default C2 query mean 21.79 ms (max 198.0 ms); BM25 query (both variants, incl. git diff) mean 118 ms; BM25 index build 12.5s for 22506 test texts; whole online replay incl. all 8 states 107s.

