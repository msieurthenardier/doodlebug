# Leg: speed-and-comparison

**Status**: completed
**Flight**: [Index and query](../flight.md)

## Objective

Measure the speed criterion on rust (fresh `dbug query` processes, default fused mode, network
blocked, warm and refresh-active, p50/p95/max with N), record rust's first CPU vector build, and
compare doodlebug's ranking with the sketch's on replay changes (DD11), fixing any unexplained
keyword-formula difference.

## Context

- Design decisions (`../flight.md`): DD10 (speed protocol; written here before the run), DD11
  (comparison: scores, untied ranks, expected differences), DD6 (refresh budget, vector state),
  DD12 (`--rev`; missing blobs). The mission criterion: "A query from a fresh command answers
  within 10 seconds at p95 on the largest benchmark repository, on a laptop CPU, with network
  access blocked." This workstation (20 threads, CPU only, 15 GB) stands in for the laptop, as
  in Flight 1; the numbers are labelled with it.
- **Divert point:** if the fused default's p95 exceeds 10 s in either case, stop after recording
  the numbers and the breakdown, set nothing else, and report `[BLOCKED:speed-criterion]` with
  the evidence. The owner decides (the mission allows switching the default to keyword-only
  with the numbers recorded). Do not change the default or tune to pass.
- Legs 1 and 2 landed (flight log). Relevant results: rust keyword queries 1.3–1.9 s fresh;
  model load about 2 s; the-one and grafana fused queries 2.6–3.7 s; vector build about 7.8
  chunks/s on the-one (658 chunks, 84 s), batch size 1. Flight 1 estimated rust's tier first
  build on CPU at 28–35 minutes (6.08M tokens).
- The replay clones are bare, rust and calcom blobless: only the sketch's filled blobs exist (the
  tier tests at the ten parent trees per repository, and the changed files of the replay
  changes). Leg 1 found product-code diffs are available only for those filled changes.
- The sketch (reference, its own environment `docs/research_notes/Alignment sketch/.venv`) can
  rank a replay change with `python sketch.py query --repo <clone> --key <repo> --commit <sha>
  --scope tier --json` (default mode, its data in `data/sketch/`). It is run read-only, only for
  this comparison. Its vectors may be GPU bf16; semantic differences against doodlebug's CPU
  fp32 batch-1 vectors are expected in near-ties.

## Inputs

- Legs 1–2 code (uncommitted on the branch), `eval/configs/*.toml`, `data/configs/the-one.toml`.
- `data/sketch/<repo>/index-v1-tier-<tree>.pkl` (the trees the sketch indexed) and the replay
  clones' history (which commits are the replay changes: commits whose first parent's tree is one
  of those trees; the sketch's `preflight`/fill logs under `workspaces/replay/*.log` and Flight
  1's flight log name them).
- The real model in the local Hugging Face cache.

## Outputs

- `eval/speed.py` (committed): runs the protocol from a JSON list of query files and prints a
  summary JSON. It names no repository; repository, rev, config and queries are arguments.
- Query inputs and raw results in gitignored `eval/runs/speed/` and `eval/runs/compare/`.
- Any fix to doodlebug found by the comparison, with a unit test.
- Flight log: Leg 3 entry with the protocol as run, the numbers, the breakdown and the comparison.

## Acceptance Criteria

### Before the run
- [x] For rust, pick the replay changes the sketch filled (up to ten). For each change, its parent
  tree: `dbug status --rev <parent> --config eval/configs/rust.toml` reports zero skipped tests
  and zero skipped members, and the change's diff (`git diff <parent> <change>`) reads without
  error (lazy fetch off). Changes that fail are excluded, with the reason logged.
  (Met with a deviation: 9 diffs on 5 trees; see the flight log's Deviations.)
- [x] Free-text queries: 10 short agent-style queries (5–20 words each) written from the chosen
  changes' subjects in plain words, saved in `eval/runs/speed/`. Diff queries: each change's
  diff, saved there too.
- [x] Nothing else heavy runs on the machine during timed runs (the vector build has finished;
  `uptime` load average logged before and after each batch).

### Vector build (also a result)
- [x] With `DOODLEBUG_CACHE` set to a dedicated directory (not the user's default cache), build
  vectors for the first chosen parent tree with `dbug index --rev` under `unshare -rn`, run in
  the background and polled, never blocking a single shell call past its timeout. Log wall time,
  tests, blobs, chunks and chunks per second. Then index the other parent trees (incremental)
  and log each.

### Speed protocol (DD10, fixed here before the run)
- [x] **Warm case:** every query runs at its change's parent tree (diff queries) or at the first
  chosen tree (text queries), vector state `complete`, default mode (fused, shape B for diffs),
  default budget, `--compact` off. Each run is a fresh process:
  `unshare -rn .venv/bin/dbug query --repo workspaces/replay/rust --rev <tree> --config
  eval/configs/rust.toml -` with the query on stdin. Wall time measured outside the process.
- [x] **Refresh-active case:** a snapshot of the cache taken when only the first tree is indexed
  is copied to a fresh directory before each run (copy time not counted); the query runs at a
  later parent tree whose changed tests lack vectors, so the state is `partial` and the default
  3 s refresh budget is used. The JSON's `index.vectors`, `with_vectors`, `without_vectors` and
  `refresh_seconds` are logged per run; runs whose state is not `partial` are reported
  separately, not mixed in.
- [x] **N:** at least 50 runs per case and query kind (warm/diff, warm/text, refresh/diff,
  refresh/text), queries cycled round-robin, order interleaved across cells. Report p50, p95,
  max and N per cell, and the share of runs over 10 s. Thread count is torch's default; logged.
- [x] **Breakdown** (5 runs per cell, a one-off profiling script outside `src/`, library call
  in a fresh process): process start and imports, discovery, keyword pass, vector state and
  load, model load, embedding (refresh), query encoding, scoring and fusion, JSON. Logged as
  medians.
- [x] Every run's JSON has `query.mode: "fused"` (warm) or a `partial` state (refresh); any run
  that fell back to keyword-only is counted and explained.

### Comparison with the sketch (DD11)
- [x] For 5 rust changes and 5 changes each of grafana and discourse (vectors for their parent
  trees built with `dbug index`, logged): run the sketch's `query --commit <sha> --json` and
  doodlebug's `query --rev <parent>` with that change's diff on stdin, `--all --compact` off,
  then compare per test:
  - keyword scores (S1, P2, SP): equal within a relative tolerance of 1e-5, except where an
    expected difference applies — `STOP_PATH` without `discourse`/`rustc`, `NONCODE_SEG` without
    the five planning-directory names, normalised line endings, the tie rule (compare untied
    ranks only), rust groups (doodlebug embeds siblings; keyword documents are the same);
  - semantic and fused: top-20 overlap and Spearman correlation of the fused ranks, per change.
- [x] Every keyword difference outside the expected list is either fixed in doodlebug (with a
  unit test that pins the corrected formula) or explained in the flight log. Semantic
  differences are reported, not fixed (device, dtype and batching differ by design).
  (Met with a deviation: the grafana and discourse changes are synthetic diffs; see Deviations.)

### Quality
- [x] `uv run pytest` passes; ruff clean. `eval/speed.py` has a small unit test on a fixture
  repository (it runs and its summary has the cells and N), marked `slow` if it needs the real
  model.
- [x] The flight log's Leg 3 entry gives: the machine, the protocol as run (any change from this
  spec, and why), the build numbers, the four cells, the breakdown, the comparison tables, and
  whether the criterion was met. It does not tick the mission's criterion; that is the flight's
  landing.

## Design review 1 resolutions (authoritative where they differ from the text above)

1. **Candidates.** Enumerate rust replay changes by matching each commit's first-parent tree to
   the sketch's `index-v1-tier-<tree>` names (the review found 49 such commits over 10 parent
   trees). Test each diff's readability with `GIT_NO_LAZY_FETCH=1 git diff --numstat` under a
   30 s timeout; unreadable or timed-out ones are excluded, logged. The review found 5 readable
   among the first ~12 (four on parent `e8852e0a`, one on `315ecf4a`). Pre-run every readable
   diff once and exclude any that returns `no_query` (Leg 1's `spec` rule), logged.
   **Minimums:** at least 3 readable, non-`no_query` rust diffs on at least 2 parent trees for
   the warm/diff cell; below that, stop and report `[BLOCKED:too-few-rust-diffs]` with the scan.
   Leg 1's diffs in `eval/runs/q/` may be reused if they read at their own parent. **Text
   queries** run at one pinned tree: the parent tree with the most readable changes.
2. **Trees to build.** Only the trees the cells need: the text tree, the diff cells' parent
   trees, and the refresh pair's base tree (below). Not all ten.
3. **Refresh cell (decided):** realistic, so it includes the keyword pass. Base: a tree indexed
   completely (keywords and vectors). Target: the chosen tree with the **fewest changed in-scope
   tests above 20** relative to the base (the review saw 95 between `0b31cedb` and
   `e8852e0a`; one agent branch's worth, not thousands). The snapshot is taken when the base is
   complete and the target has nothing. A **stress row** (a target thousands of tests away, e.g.
   about 3,000 changed) is run with N = 20 and reported separately; it is not part of the
   criterion claim. Log `refresh_seconds`, the keyword share and the vector share per run.
4. **Snapshot method.** With no writer running: `PRAGMA wal_checkpoint(TRUNCATE)`, then
   `VACUUM INTO` (or the sqlite3 backup API) to one file; per run, copy that file alone to a
   fresh directory on disk (no `-wal`/`-shm`), `sync`, wait 2 s untimed, then run. Each run's
   copy is discarded.
5. **Order and heat.** Builds first (rust, then grafana and discourse), then the comparison,
   then the timed runs last on an idle machine. Cells run in blocks (warm/diff, warm/text,
   refresh/diff, refresh/text), each block preceded by one untimed warm-up run. "Warm" means
   the cache file and model are in the OS page cache; free memory is logged. Per-query timings
   and diff sizes are reported. With N = 50 the nearest-rank p95 is the 48th value: report the
   top three values and the max alongside it. A cell fails if any run has a non-null
   `no_query`.
6. **Build time.** Flight 1's 28–35 minutes was the sketch's batched GPU/bf16 figure
   extrapolated. At batch size 1 on CPU the review estimates rust's first tree at roughly 50k
   chunks and 1.5–2 h, plus incremental trees. Measure the rate in the first minutes, log the
   extrapolation, and keep going (the build is the expected long step; it resumes
   incrementally if interrupted). The whole leg is expected to take about 3–5 hours of wall
   time, mostly unattended builds.
7. **Keyword comparison at score level.** The sketch's JSON has only ranks and rounded top
   terms, and is cut to its budget. The comparison script therefore runs in the sketch's venv,
   loads the sketch's index for the parent tree and calls its `rank.p2_scores`,
   `rank.bm25_score` and `rank.sp_rank` directly on the same code-file diff the sketch's
   `--commit` mode builds; doodlebug's S1/P2/SP per test come from its `keyword` module in
   doodlebug's venv, given the same diff text. Scores within 1e-5 relative, plus equality of
   untied ranks. The sketch's own `query --commit --json --budget 100%` output is kept for the
   fused/semantic comparison. The only intended input difference is the tie key (the sketch's
   commit-seeded key versus doodlebug's id order).
8. **Test counts.** Leg 1's scope check proved equality per tree (20,552 at `129949a6`); Flight
   1's 20,863 was another tree. The join is per tree, so counts match by construction; any
   unmatched row is a finding.

## Verification Steps

- The summary JSON from `eval/speed.py` for the four cells (N ≥ 50 each), quoted in the log.
- `index.vectors` per run in the raw results (`eval/runs/speed/`).
- The comparison tables in the log, with the expected-difference column filled.
- `uv run pytest`, ruff.

## Implementation Guidance

1. **Find the changes.** From `data/sketch/rust/index-v1-tier-<tree>.pkl` file names (trees) and
   the replay clone's history: `git log --format='%H %T %P'` and match each commit's first
   parent's tree to a sketch tree. Read-only git only.
2. **Build** in the background (`nohup … &` or the harness's background mode) with output to a
   log under `eval/runs/speed/`, and poll with short checks; a single tool call must not wait
   for the whole build.
3. **`eval/speed.py`.** Arguments: `--dbug PATH`, `--repo`, `--config`, a JSON manifest of
   cells (each: tree, query files, case, a cache template directory for refresh), `--runs N`,
   `--out DIR`. For each run: copy the template cache if the case says so, start a process with
   `unshare -rn`, feed the query on stdin, time it with `time.perf_counter()` around
   `subprocess.run`, save the JSON, record state fields. Summary: per cell N, p50, p95 (nearest
   rank), max, share over 10 s, fallbacks.
4. **Profiling script** (one-off, gitignored, under `eval/runs/`): call the engine's internal
   steps with timers in a fresh process; it may import doodlebug internals.
5. **Comparison script** (one-off, gitignored): run the sketch in its own venv, doodlebug with
   `.venv/bin/dbug`; join per test path; the sketch's JSON exposes per-test ranks (`P2`, `S1`,
   `SP`, `emb`, fused) and scores — read its output format from `sketch.py:cmd_query`/`emit`.
   doodlebug's per-test JSON has `ranks.keyword`, `ranks.semantic`, `score` and
   `matched_terms`; if a keyword sub-score (S1 or P2 separately) is needed and not exposed,
   compute it in the script through doodlebug's `keyword` module, not by adding JSON fields.
6. **Fixes** go in `src/doodlebug/keyword.py` (or where the formula lives) with a unit test; the
   whole leg's results are re-run for the affected cells after a fix.

## Edge Cases

- **A parent tree with skipped tests:** exclude that change (logged); never time a run with
  skipped tests.
- **Refresh run that reaches `complete` within the budget** (few changed tests): report it in a
  separate row; pick a later tree with more changed tests if most runs complete.
- **Huge diffs** (rust has changes touching 100+ code files): include them; shape B caps at 16
  pieces. Report the diff sizes.
- **Machine noise:** if load average is above 2 at the start of a batch, wait and log it.
- **Sketch query fails** on a change (missing index or vectors): exclude that change from the
  comparison, logged.
- **The sandbox blocks `unshare` or background processes:** report it; do not drop the network
  block from the protocol.

## Files Affected

- `eval/speed.py` (new, committed), `tests/test_speed.py` (new).
- Possibly `src/doodlebug/keyword.py` and its tests (comparison fixes).
- `eval/runs/**` (gitignored): queries, raw JSON, logs, one-off scripts.
- Flight log.

## Citation Audit

Checked 2026-12-13: `data/sketch/rust/` holds tier index files per tree and `vectors-v1.sqlite`
(80 MB); `workspaces/replay/rust.log` exists; Flight 1's flight log gives rust's tier first tree
at 20,863 tests and 6.08M tokens, and the CPU estimate of 28–35 minutes; Leg 2's log gives 658
chunks in 84 s on the-one. `sketch.py` has `query` with `--commit` and `--json`, and `emit`.

---

## Post-Completion
Completion steps — status transitions, flight-log update, checking off in the parent flight, and commit — are Flight Control protocol, driven by the execution workflow. Not repeated here.
