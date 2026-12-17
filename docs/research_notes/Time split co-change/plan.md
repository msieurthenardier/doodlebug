# Time-split experiment: does learning from history find the expensive tests?

Status: planned 2026-12-11; runs after the history check (`../History check paths vs strings/`).

## Question

If every commit is a training example (code that changed, and the tests that changed with it),
does a model learned from a repository's own history find the expensive tests for a new change
better than path rules or string matching, which need no history? And how much history does it
need before it helps?

## Method

- **Same repos, same "link pairs"** as the history check: `the-one`, Cal.com, Grafana, Discourse,
  Next.js, Rust; a link pair is a (commit, expensive test it modified) where the commit also
  changed code. The history check's test window is the evaluation window here.
- **Online, in commit order, no leakage.** For each commit in the evaluation window, predict from
  everything learned from earlier commits only; then learn from that commit and move on. This is
  "every commit is a training session", replayed.
- **Training history**: all reachable history before the evaluation window (deeper clones; only
  file names per commit are needed, so commit-only clones with `--filter=blob:none` suffice).
  Bulk commits (mass renames, formatting, vendoring: over a set number of files) are left out of
  training and counted.

## Models

- **C1, file co-change**: score(test | changed files) sums, over the changed code files, how
  often that file and that test changed in the same commit before, with older commits counting
  less (exponential decay; the half-life is a parameter, reported at two or three values) and
  normalised so that files changing in every commit do not dominate.
- **C2, with directory back-off**: as C1, but a changed file with no history of its own borrows
  from its directory and parent directories, down-weighted per level. Measures how much of the
  cold-start gap folders close.
- **Fusion**: C2 combined with the history check's string matching (S1) by reciprocal-rank
  fusion, and the union of the history check's rules for comparison.
- **Baselines**: the history check's P1, P2, I1, S1 at their own selection sizes; random at the
  same sizes.

## Measures

- Recall of link pairs at fixed budgets (10, 25, 50, 100 tests) and at 1%, 5%, 10% and 25% of the
  expensive tests, for every model and baseline, with N per repo.
- Learning curve: recall at a fixed budget against how much prior history the model had (for
  example 1 month, 3, 6, 12, all), to answer "how much history before it helps".
- Cold share: how many link pairs involve code files with no prior co-change history, and how
  each model does on those.
- Cost: time to build from full history and time per update and per query.

## Limits

Co-change is a stand-in for "would catch a bug": tests edited along with code are biased toward
obvious links, and a co-change model is rewarded for predicting habits, not failures. The result
says which signals predict related tests; it does not measure bugs caught. Recorded outcomes
(which tests failed for which change) are the stronger label when a consumer can save them.

## Later rungs (not in this run)

A small embedding model fine-tuned on the same pairs (contrastive, diff text against test text),
then measured on the same split; a fine-tuned generative model only if the embedding rung leaves a
gap worth paying for.
