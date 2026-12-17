# Flight Log: Index and query

**Flight**: [Index and query](flight.md)

## Summary

Planned 2026-12-13; landed 2026-12-14. All four legs completed: `keyword-search`,
`semantic-default`, `speed-and-comparison` (rust: fused p95 under 10 s in all four cells, worst
9.03 s, N = 50; one refresh-budget defect found and fixed in the flight review) and the
hands-on `hat-and-alignment`, which added four changes from the owner's decisions: query terms
that matched no test (H1), literals as quoted text in the JSON (H2), automatic background
indexing off by default (H3) and `dbug init` printing an annotated example instead of guessing
(H4). The sketch was deleted at landing. Commits on `flight/02-index-and-query`: `ce79357`
(legs 1–3), `ae4cf44`, `3c33510`, `083abae`, `dab89c1` and the landing commit.

---

## Reconnaissance Report

Source: the Flight 1 debrief's action items and technical findings
(`../01-alignment/flight-debrief.md`), walked against the code on 2026-12-13.

| Item | Classification | Evidence | Recommendation |
|------|----------------|----------|----------------|
| Fix the `pyproject.toml` description and CLI help text; update `tests/test_cli.py` | confirmed-live | `pyproject.toml` `description = "Agent-driven test selection: pick the expensive tests that matter for a change, within a budget."`; `src/doodlebug/cli.py:build_parser` — `description="Pick the expensive tests that matter for a change, within a budget."`; `src/doodlebug/__init__.py` docstring "agent-driven test selection" | Leg 1 (it rewrites the CLI) |
| Decide whether to split index/query from `record`/results | confirmed-live (a planning decision) | no Flight 3 for results in `mission.md` | Decided in planning: split (DD1) |
| Delete the sketch once Flight 2 lands | confirmed-live | `docs/research_notes/Alignment sketch/` present (`sketch.py`, 848 lines) | Leg 4 (optional hands-on), after DD11's comparison in Leg 3; at landing if Leg 4 is skipped |
| Validate untested decisions early (in-query refresh budget, true p95, agent-style free text, config-driven scope) | confirmed-live | none measured | Leg 1 (config scope, keyword passes), Leg 2 (refresh), Leg 3 (p95), Leg 4 and Flight 4 (free text) |
| Cache keys include device and dtype | confirmed-live (design) | sketch `emb.py` keys; no product cache yet | DD4, DD5 |
| Settle the results schema before the benchmark | confirmed-live | — | Flight 3 (DD1) |

No item was retired.

---

## Leg Progress

### Leg 1: keyword-search (landed, 2026-12-13)

Built a keyword-only `dbug query`, `index`, `status` and `init`, and `doodlebug.search`.
Modules in `src/doodlebug/`: `guard`, `git` (the one hardened helper), `config`, `discover`
(working tree and `--rev`), `cache` (SQLite, with a connection-local overlay for read-only, locked
or unwritable caches), `keyword` (tokenizer, BM25, P2, SP, diff parser, passages), `engine` (the
query path), `scaffold` (`init`), `errors`, `versions`, and `cli`. `eval/configs/{rust,calcom,
grafana,discourse,nextjs}.toml` committed; `data/configs/the-one.toml` gitignored.

- Tests: 76 pass in about 6.5 s (`uv run pytest`); `ruff check` and `ruff format --check` clean.
- No network calls on the query path; a test runs the CLI and a library call under `unshare -rn`
  (available on this host, so the namespace, not only the guard, was exercised).

**Scope check** (one-off, `eval/runs/scope_check.py`, run in the sketch's environment; `--rev`
discovery with the committed configs vs the sketch's `rules.tree_tests` tier set, at one tree the
sketch indexed; zero skipped tests in every case):

| repo | tree | sketch | doodlebug | equal | skipped |
|------|------|-------:|----------:|-------|--------:|
| the-one | 22ee9a1a1d75 | 72 | 72 | yes | 0 |
| calcom | 0727982e6361 | 97 | 97 | yes | 0 |
| grafana | 11f224fa922c | 225 | 225 | yes | 0 |
| discourse | 2d0703ddf6f3 | 649 | 649 | yes | 0 |
| nextjs | 040b4c0f72e2 | 2099 | 2099 | yes | 0 |
| rust | 129949a65422 | 20552 | 20552 | yes | 0 |

On nextjs five of the twelve globs match nothing at that tree (a note, not an error). Every rust
group had all three members present (0 members left out).

**rust timings** (tree `129949a65422`, `eval/configs/rust.toml`, 20,552 tests, 32,443 blobs,
empty `DOODLEBUG_CACHE`, `unshare -rn`, this machine: 20 threads, CPU only; one machine, N small):
- cold `dbug index --rev`: 5.8 s wall (refresh 4.7 s); two earlier runs of the same step 4.0 s.
  Before sorting the postings rows by term before insert it was 13-15 s: see Decisions.
- 10 fresh `dbug query --rev` runs on the warm cache (5 diff-shaped, 5 free-text): p50 1.77 s,
  max 1.94 s, N = 10 (one diff run returned a `no_query`, 1.02 s, which is inside the 10).
  Keyword refresh inside a query (the check for already-cached blobs) 0.21-0.26 s.
- Rule fixed before the run: a refresh above 10 s adds the "keyword index was cold" note. The
  cold pass was 4.7 s, so **the note did not apply** and no divert check is raised; keywords stay
  the floor and `dbug index` is a convenience, not a requirement, on rust.
- Query inputs: replay data for rust has no blobs for product code, so the five diff texts are
  real `git diff`s of five replay commits whose changed blobs are present (parent trees differ
  from the queried tree; the queries ran against one tree to share one cache). They include
  `library/` and `compiler/` code. Stored in gitignored `eval/runs/q/`.

### Leg 2: semantic-default (landed, 2026-12-13)

Keyword plus semantic ranking by default, with vectors in the cache, the in-query refresh budget,
`dbug model fetch`, and every fallback answering keyword-only with a note. Modules changed or
added in `src/doodlebug/`: `semantic` (new: hub-cache path, completeness check, `fetch`, model
loading, chunking, query shapes, vector scoring), `cache` (vector tables, overlay for degraded
modes, `CACHE_FORMAT` 2), `engine` (vector state, `_refresh_vectors`, fusion, passages, notes,
`index`/`status` with vectors, `model_pin`), `keyword` (`parse_diff_signed`, `Query.diff_lines`,
`fuse_semantic`), `config` (`[query] mode`), `versions` (chunking constants, `VECTOR_FORMAT`), `cli`
(`model fetch`, `--shape`, `--keyword-only`, `--refresh-budget`, quiet stderr, guard wraps all but
`model fetch`). `pyproject.toml`/`uv.lock`: the `semantic` extra, dev group, torch from the PyTorch
CPU index on Linux (`uv pip list` shows no `nvidia-*`/CUDA packages; torch 2.11.0+cpu,
transformers 5.27.1, huggingface_hub 2.7.0, numpy 2.5.5), the `slow` marker.

- **Tests:** 101 total. `uv run pytest -m "not slow"`: 99 pass in about 21 s wall (includes
  interpreter starts and three subprocess runs that load torch); the 2 `slow` tests (real model:
  dimension 384, a plausible top result, batch independence on real bytes) run in about 4 s.
  ruff check and format clean. Leg 1's tests changed only where the empty autouse Hugging Face
  cache changes a note (the model-absent note now comes first).
- **Batch-independence rule: batch size 1, unpadded** (`Model.encode`). Evidence (real model,
  granite small r2, CPU fp32, this machine, 20 threads, chunks from the-one test files at tree
  22ee9a1a1d75): 24 full-length chunks: batch 1 took 2.62 s (9.2 chunks/s), padded batches of
  8 2.70 s and of 16 2.77 s, so batch 1 costs 0.95-0.97x of batching; 40 mixed-length chunks: batch 1
  4.08 s vs 4.73 s (8) and 4.72 s (16), 0.86x. The 1.5x limit is far from reached. Stored float16
  bytes differ from batch 1 in 22/24 (batch 8) and 18/24 (16) full-length rows and 33/40 and 27/40
  mixed rows, so batching would break "same ranking after a complete refresh". (The design
  review's 1.03-1.19x and 33/40 agree in direction.) Tests: a forward spy asserts every call has
  batch size 1 and an all-ones mask; byte equality alone, in different batch compositions and
  orders, on the tiny model; the same bytes check on the real model (`slow`). Thread counts were
  not re-measured (the design review found 1 and 4 threads differ from the default at fp16;
  recorded, not required).
- **Same ranking after a complete refresh:** a test builds a repository at an older commit, adds
  and changes tests, steps queries one blob at a time (`blob_limit=1`, the test seam) until
  `complete`, and compares with a cold `index` in a separate cache: identical stored vector bytes
  and identical `tests` and `index` JSON.
- **Refresh budget rule** as specified (blob started only if chunks x running s/chunk, seeded
  0.2, fits what is left; skipped blobs do not stop later ones). Tested with a fake clock: of a
  1-chunk, a 24-chunk and a 1-chunk blob, the two small ones embed and the large one is skipped
  and counted in the partial note.
- **Fetch check** (network on, the sandbox allowed it): `dbug model fetch` printed the repo, the
  pinned revision `2ab6fa8e...`, the path and files, `"fetched": false`, with no hub call
  (completeness check passed on the cached snapshot); the same under `unshare -rn` also exit 0.
  Not exercised for real: an actual download (the model was already cached, as expected).
  `HF_HUB_CACHE=<empty> unshare -rn dbug query ...` answered keyword-only with the
  `dbug model fetch` note, exit 0.

**Real-repository runs** (default model cache, fresh empty `DOODLEBUG_CACHE`, `unshare -rn`, `--rev`
mode on the replay clones, this machine: 20 CPU threads; N is small, one machine, not the speed
protocol, which is Leg 3):

| repo (tree) | tests | `dbug index` | chunks | vector time | fused query wall (3 queries) |
|---|---:|---:|---:|---:|---|
| the-one (22ee9a1a1d75) | 72 | 88.8 s wall (keywords 0.06 s) | 658 | 83.9 s (7.8 chunks/s) | 2.57, 3.65, 2.71 s |
| grafana (11f224fa922c) | 225 | 104.6 s wall (keywords 0.07 s) | 922 | 100.3 s (9.2 chunks/s) | 2.86, 2.88, 3.71 s |

Query wall times include start-up, model load (about 2 s), the keyword pass and query encoding;
complete vectors, so no refresh. Per query: two free-text (shape a, 1 piece) and one synthetic
diff (shape b, 2 pieces; 1 piece on grafana). Top 5 of the-one's query "the chat message shows a
pending approval badge for the operator" (budget 5; keyword rank / semantic rank):
`test_flow_chat_pending_approval` (1/1, score 0.0328), `test_flow_chat_pending_badge` (2/2),
`test_flow_chat_operator_input_visibility` (3/3), `test_flow_chat_queued_render` (4/4),
`test_flow_chat` (6/7). Top 5 of grafana's "dashboard keybindings and outline sidebar":
`dashboard-new-layouts/dashboard-outline` (1/1), `dashboard-new-layouts/dashboard-keybindings`
(2/4), `dashboards-suite/dashboard-keybindings` (3/3), `dashboard-new-layouts/dashboard-sidepane`
(6/2), `dashboard-new-layouts/dashboard-hide-sidebar` (4/5). The query texts are mine (not
replay-derived); the ranks illustrate that both rankings are filled and agree on most of the top.


### Leg 3: speed-and-comparison (landed, 2026-12-14)

The speed criterion measured on rust and the DD11 comparison with the sketch. **Criterion result,
as measured: the fused default's p95 is 5.82 s (warm, diff queries), 4.55 s (warm, text), 9.03 s
(refresh-active, diff) and 7.62 s (refresh-active, text); no run in the four criterion cells
exceeded 10 s (N = 50 each).** The refresh-active diff cell is the closest to the line (max
9.24 s). The stress row (a target about 2,900 tests from the snapshot, N = 20) is over 10 s in
every run (p50 10.94 s); it is reported separately and is not part of the criterion claim. This
entry does not tick the mission's criterion; that is the flight's landing. No defect was fixed in
the product code; `eval/speed.py` and `tests/test_speed.py` are the only committed artifacts of
the leg. The fast suite passes (`uv run pytest -m "not slow"`: all pass), ruff check and format clean.

**Machine.** The Flight 1 workstation (WSL2, 20 threads, CPU only, 15 GB, no GPU used), standing
in for the laptop; torch's default thread count (not overridden; `OMP_NUM_THREADS` unset). Every
build and timed run under `unshare -rn`; `GIT_NO_LAZY_FETCH=1`; a dedicated `DOODLEBUG_CACHE`
under `eval/runs/` (not `~/.cache/doodlebug`). Free memory before the timed runs: 1.0 GB free,
12.6 GB buff/cache (the page cache holds the cache file and model, so "warm").

**Candidate scan (rust).** 49 replay changes have a first parent whose tree is one of the sketch's
10 `index-v1-tier-*` trees. `GIT_NO_LAZY_FETCH=1 git diff --numstat` under a 30 s timeout: 10
readable (39 failed with the promisor-fetch error, none timed out); the scan took about 25 min.
Readable changes by parent tree: `e8852e0a` 4 (`83bb21f2`, `46611050`, `2f1798d9`, `c9288973`),
`588c7e92` 3 (`555a7776`, `b37c430e`, `76cca04c`), `db3dbc62` 1 (`3cbbd6ad`), `4cedc6bd` 1
(`0a4a7714`), `315ecf4a` 1 (`88db34ad`). Pre-run (`--keyword-only`): `555a7776` returns
`no_query` (changes no code file; excluded). So 9 diff queries on 5 parent trees; the minimum
(3 diffs on 2 trees) is met. Every parent tree: 0 skipped blobs, 0 skipped members. Diff sizes
(bytes): 5,044; 12,593; 2,243; 935 (`c9288973`); 39,260 (`3cbbd6ad`, 14 files); 8,086; 3,885;
564; 5,013. Text queries: 10 queries of 5-9 words from the changes' subjects in plain words, at
the pinned text tree `e8852e0a` (the parent tree with the most readable changes). Query files
are in `eval/runs/speed/q/` (gitignored).

**Vector builds (the first CPU build is a result).** `dbug index --rev` under `unshare -rn`, in
the background, polled.
- First tree `e8852e0a` (20,928 in-scope tests, 33,034 blobs tokenized): 33,074 units (blob,
  member path) embedded, **44,667 chunks, vector time 3,293.9 s (54.9 min), process wall 57 min
  16 s** (keyword part 3.2 s); 13.6 chunks/s, 10.0 units/s, 6.4 tests/s; peak RSS 713 MB. Rate
  measured in the first minutes (23:37-23:41): 11.5-14 chunks/s and 5.2-6.3 tests/s, which
  extrapolated to 55-65 min for the tree; the actual was 57 min. Flight 1's 28-35 min estimate
  was the sketch's batched GPU/bf16 figure, not the batch-1 CPU rate (as design review 1 said).
- Incremental (same cache), wall / `seconds`: `4cedc6bd` (20,828 tests) 354 units, 801 chunks,
  75.3 s (wall 1 min 23 s); `db3dbc62` (20,863) 1 unit, 2 chunks, 0.4 s; `588c7e92` (20,529)
  1,573 units, 3,313 chunks, 317.8 s (5 min 35 s); `315ecf4a` (20,224) 2,219 units, 4,058
  chunks, 374.2 s (6 min 35 s). Incremental rate 10.4-10.9 chunks/s.
- Comparison builds (grafana, discourse, in a separate cache): grafana 5 trees (225, 253, 213,
  213, 248 tests): 922, 687, 202, 0, 322 chunks (100.6, 78.2, 23.9, 0.0, 36.9 s); discourse 5
  trees (649, 622, 649, 636, 623 tests): 2,459, 722, 55, 84, 13 chunks (265.9, 82.5, 6.3, 9.3,
  1.6 s).
- Cache file: 103 MB after the first tree (vectors f16).

**Protocol as run (DD10).** `eval/speed.py` (committed): fresh `unshare -rn dbug query - --repo
workspaces/replay/rust --rev <tree> --config eval/configs/rust.toml` per run, query on stdin,
wall time around `subprocess.run`, default budget, default mode, `--compact` off. N = 50 per cell
(queries cycled round-robin), one untimed warm-up run per cell, cells in blocks (warm/diff,
warm/text, refresh/diff, refresh/text, stress) rather than interleaved, as design review 1
resolution 5 decided. Warm: cache dir used as is (vectors `complete`). Refresh-active: base tree
`e8852e0a` indexed completely (keywords and vectors), checkpointed (`wal_checkpoint(TRUNCATE)`) and
`VACUUM INTO` one file taken when only that tree was indexed; per run the file alone is copied to
a fresh directory, `sync`, 2 s untimed wait, then the run, then discarded. Target: `0b31cedb`
(sketch tree `8ee3f1b7`), the smallest changed-test set above 20 among the 10 sketch trees
relative to the base: 39 changed in-scope `.rs` files (computed from `ls-tree` over `tests/ui`,
`--no-renames` equivalent; the review's 95 was another pair). Stress target: `315ecf4a`, 2,498
changed `.rs` tests from the base (2,903 tests without vectors in the runs, which include
siblings). The refresh/diff queries are the nine diffs, run at the target tree (they are valid
text there, but not that tree's own change); the refresh/text queries are the ten text queries.
`index.vectors` state per run is in `eval/runs/speed/final/*.runs.json`.

**The four cells and the stress row** (seconds; p95 is the nearest rank, the 48th of 50 sorted
values; N = 20 for the stress row, where p95 is the 19th):

| Cell | N | p50 | p95 | top three | max | over 10 s | state / mode |
|---|---|---|---|---|---|---|---|
| warm / diff | 50 | 4.520 | 5.819 | 6.226, 5.863, 5.819 | 6.226 | 0% | 50 `complete`, 50 `fused` |
| warm / text | 50 | 4.389 | 4.548 | 4.579, 4.549, 4.548 | 4.579 | 0% | 50 `complete`, 50 `fused` |
| refresh-active / diff | 50 | 7.568 | 9.027 | 9.242, 9.156, 9.027 | 9.242 | 0% | 50 `partial`, 50 `fused` |
| refresh-active / text | 50 | 7.436 | 7.615 | 7.702, 7.616, 7.615 | 7.702 | 0% | 50 `partial`, 50 `fused` |
| stress / text (separate) | 20 | 10.942 | 11.143 | 11.185, 11.143, 11.107 | 11.185 | 100% | 20 `partial`, 20 `fused` |

Every run exited 0 with empty stderr, `query.mode: "fused"` and `no_query: null` (no run fell
back to keyword-only; no run reached `complete` in the refresh cells, so there is no separate
"completed" row). Per-query medians: warm/diff 4.29-4.83 s except the 39 KB, 14-file diff
`3cbbd6ad` at 5.80 s (shape B, more pieces to encode); refresh/diff 7.41-8.04 s except
`3cbbd6ad` at 9.02 s; text queries 4.30-4.47 s warm and 7.40-7.49 s refresh. Refresh cells:
`refresh_seconds` median 3.28 s (diff) and 3.30 s (text), max 3.45 s; tests without vectors per
run 44-53 (diff) and 41-51 (text) of 20,949 (the 39 changed tests plus siblings; 60-64 files "too
large for the refresh budget" were left, the note says so). Stress: `refresh_seconds` median
7.03 s (max 7.21 s), 2,891-2,911 tests left without vectors. Load average (1 min) read before and
after each block: warm/diff 2.07 -> 2.71, warm/text 2.71 -> 2.26, refresh/diff 2.26 -> 4.21,
refresh/text 4.21 -> 5.18, stress 5.18 -> 3.55; the load is mostly the runs' own torch threads
(it was 1.06 idle before the blocks), so the "wait if above 2" rule was applied at the start of
the whole run, not between blocks. The top CPU process was idle between blocks (checked once before the first block).

**Breakdown** (`eval/runs/speed/prof_child.py`/`prof.py`, gitignored; library call in a fresh
process under `unshare -rn`, 5 runs per cell, medians, 3 for the stress row; seconds):

| Stage | warm/diff | warm/text | refresh/diff | refresh/text | stress (3 runs) |
|---|---|---|---|---|---|
| process start to first line | 0.016 | 0.016 | 0.029 | 0.019 | 0.025 |
| doodlebug import (torch is imported inside model load) | 0.024 | 0.024 | 0.024 | 0.023 | 0.023 |
| discovery (`_prepare`: tree listing, presence, config) | 0.715 | 0.716 | 0.711 | 0.704 | 0.681 |
| keyword refresh (hash/tokenize what is missing, store) | 0.180 | 0.182 | 0.258 | 0.270 | 0.711 |
| keyword scoring (bm25 + paths + fuse) | 0.337 | 0.310 | 0.323 | 0.291 | 0.283 |
| vector state | 0.134 | 0.137 | 0.138 | 0.132 | 0.141 |
| model load (torch import, weights) | 1.931 | 1.926 | 1.932 | 1.949 | 1.910 |
| vector load | 0.187 | 0.101 | 0.177 | 0.082 | 0.069 |
| embedding refresh (budget 3 s) | 0.020 | 0.017 | 3.015 | 3.062 | 6.361 |
| query encoding | 0.207 | 0.000 | 0.075 | 0.000 | 0.000 |
| scoring (vectors vs query) | 0.193 | 0.273 | 0.164 | 0.270 | 0.071 |
| fusion, passages, JSON | 0.028 | 0.027 | 0.030 | 0.030 | 0.033 |
| library total in the profiling process | 4.014 | 3.875 | 7.059 | 6.954 | 10.514 |

(Query encoding is the model's `encode` time minus the embedding refresh's; the profiling process
totals 4.05, 3.92, 7.52 and 7.02 s from spawn, against 4.52, 4.39, 7.57 and 7.44 s as timed in
the p50 cells: the CLI's own extras and `unshare` are in the latter.) Keyword share of a warm
query is about 0.5-0.7 s (discovery 0.7 s is shared with it); the model load is 1.9 s (43-48% of a
warm query) and the embedding refresh is 3.0 s of a refresh-active one (40%). In the stress row
the vector share is 6.4 s against a 3 s budget (see anomalies) and the keyword share 0.7 s.

**Comparison with the sketch (DD11).** The sketch's vectors are GPU bf16; doodlebug's are CPU fp32
batch-1; rust groups differ by design (doodlebug embeds siblings). Method: one-off scripts in
`eval/runs/compare/` (gitignored). The sketch's own functions (`rank.p2_scores`, `rank.bm25_score`,
`rank.sp_rank`) run in its venv on the diff the sketch's `--commit` mode builds (`code_diff_text`,
`-U0`); doodlebug's `keyword` module computes S1/P2/SP in its venv from the same diff text; the
sketch's `query --json --budget 100%` and doodlebug's `engine.search(budget="100%")` give the
fused and semantic ranks. Tolerance 1e-5 relative.
- **Rust (5 real changes, 5 parent trees, all vectors `complete`, all fused):** raw (no
  neutralisation) keyword differences:

| Change (parent tree) | tests | P2 mismatches | S1 mismatches (max rel) | SP untied rank mismatches | fused Spearman | fused top-20 overlap | semantic Spearman | semantic top-20 overlap |
|---|---|---|---|---|---|---|---|---|
| `83bb21f2` (`e8852e0a`) | 20,928 | 86 (rel 1.0) | 11,942 (0.081) | 2,422 of 2,458 | 0.921 | 14 | 0.794 | 16 |
| `3cbbd6ad` (`db3dbc62`) | 20,863 | 0 | 12,616 (0.241) | 2,894 of 8,712 | 0.981 | 19 | 0.943 | 17 |
| `0a4a7714` (`4cedc6bd`) | 20,828 | 86 (rel 1.0) | 1,239 (1.5e-4) | 719 of 724 | 0.957 | 19 | 0.947 | 19 |
| `b37c430e` (`588c7e92`) | 20,529 | 0 | 403 (1.5e-4) | 2 of 269 | 0.903 | 16 | 0.899 | 16 |
| `88db34ad` (`315ecf4a`) | 20,224 | 0 | 472 (1.6e-4) | 0 of 328 | 0.976 | 20 | 0.975 | 19 |

  Explained entirely by three input differences: (1) `rustc` was removed from `STOP_PATH`, so a
  `compiler/rustc_*` diff gives path-word matches the sketch dropped (the 86 P2 differences, the
  tests with `rustc` in their name; expected, DD11); (2) **binary files**: doodlebug gives a file
  with a NUL byte in its first 8 KB zero terms and length 1 (Leg 1), the sketch tokenizes it; 7 of
  the 53 tests whose S1 differs by more than 0.1% in `3cbbd6ad` contain NULs (e.g. `no-nuls.rs`, 24%),
  and because BM25 shifts every score through the average document length, a handful of such
  files moves 12,616 scores by a median of 4e-5 relative; (3) the tie rule (id order vs the
  commit-seeded key), which accounts for the SP rank differences among tied tests; the "untied"
  count above includes tests whose SP score changed through (1) and (2). Proof: with `rustc`
  and the five planning-directory names restored in the module attributes and `normalize`
  patched to decode without the NUL rule (variant A) in a fresh keyword-only cache,
  **P2, S1 and SP have 0 mismatches at 1e-5 on all 5 changes** (max relative difference 0), and
  the SP untied-rank mismatches are 0 except 2 tests in `3cbbd6ad` (score differences of 2e-4
  relative, where float summation order flips a tie; the sketch sums sorted terms as well, the
  difference is at the 1e-16 level before ranking). A variant also keeping CRLF (the sketch does
  not normalise line endings) gave identical numbers, so line-ending normalisation had no effect
  on these five trees.
- **Grafana (5 trees) and discourse (5 trees): synthetic diffs** (deviation below). All 10: P2, S1
  and SP have **0 mismatches** at 1e-5, max relative difference 0.0; untied SP ranks identical
  (0 mismatches among 211-253 untied of 213-253 for grafana, 465-619 of 622-649 for discourse).
  Fused Spearman 0.9995-0.9998; semantic Spearman 0.9991-0.9997; fused top-20 overlap 19 or 20 in
  all 10 (grafana 19-20, discourse 19-20); semantic top-20 overlap 18-20. (Keyword-only SP top-20
  overlap 20 in 9 of 10; 11 in `ab757c42`, where 465 tests are untied and the tie rule decides
  the order of equal-score tests.) These agree because the diffs touch no `rustc`/`discourse`
  paths, the corpora have no NUL files, and the vector difference (bf16 GPU vs fp32 CPU) is small
  for ~250-650 tests.
- Fused/semantic on rust are lower than on the small repositories (Spearman 0.90-0.98 fused,
  0.79-0.98 semantic) because of the siblings (doodlebug embeds the `.stderr`/`.stdout` members,
  the sketch embeds only the `.rs`), the keyword differences above and bf16 vs fp32 over 20,000
  tests whose similarities are close to each other; the differences are reported, not fixed.
- No change was made to doodlebug's formulas or code; the binary-file rule is a deliberate Leg 1
  choice that the DD11 expected-difference list did not include, so it is added to the list by
  this entry.


---

### Flight review fixes (2026-12-14)

**Blocking: the refresh budget now bounds the whole vector refresh.** `_refresh_vectors` checks the
clock before each read batch and before each unit and stops once elapsed >= budget, so nothing more
is read or chunked after the budget is spent (a unit's chunk count still needs chunking, but only
for units reached before the budget ran out). Kept: keyword-rank order, the blob-start estimate
rule (a unit starts only if its estimate fits; smaller later ones may still fit), whole-unit
transactions, the vector state and notes. New test
`test_a_spent_refresh_budget_stops_all_reads_and_chunking` (internal clock seam, `READ_BATCH` = 2,
counting `git.read_blobs` and `semantic.chunk`): with a 3 s budget and one chunk per second, 3 units
are embedded, 2 read batches and 3 chunk calls happen, and the other 7 units are never read or
chunked.

Stress row re-run (rust, target `315ecf4a`, text queries, N = 20, same method as Leg 3:
`eval/speed.py`, `unshare -rn`, dedicated cache, base snapshot copied fresh per run, one untimed
warm-up, torch default threads; output in `eval/runs/speed/fix/`, gitignored):

| Stress row | N | p50 | p95 | max | over 10 s | `refresh_seconds` median (max) | too-large note |
|---|---|---|---|---|---|---|---|
| before (Leg 3) | 20 | 10.942 | 11.143 | 11.185 | 100% | 7.03 (7.21) | 3,676 files |
| after | 20 | 7.643 | 7.748 | 7.848 | 0% | 3.73 (3.83) | 41 files |

All 20 runs exited 0, `fused`, state `partial`, 2,891-2,911 tests left without vectors (as before).
The refresh now takes about the 3 s budget plus the cost of the unit in flight (3.7 s median).
The four criterion cells were not re-run: the change only adds two clock reads per unit and can
only stop work earlier; in the 39-test target the refresh ended well under its scan limit or at the
budget as before, so it cannot make those cells slower. The Leg 3 numbers for them stand.

**Non-blocking, fixed.** (1) The duplicate no-argument help test is one test now
(`tests/test_cli.py`, with the exit-code and `search` assertions). (2) `tests/test_speed.py` runs
1 run per cell instead of 3 (about 2.2 s, was 6.5 s); it still checks both cells and N. (3)
`[query] refresh_budget` rejects non-finite values (`math.isfinite`); `nan`, `inf` and `-1` are
cases in `test_invalid_config_is_an_error`. (4) `cache._set_aside` re-probes the file read-only
before moving it; if it is readable, or merely locked or busy, it is left in place. (5) Torch
threads are not pinned; DD6 has a dated note that vector byte-identity holds per machine and torch
thread default and that the equality test runs at one thread count. (6) Acceptance checkboxes
ticked in the three leg files (Leg 3's rust-changes and comparison items carry a one-line
deviation note). (7) `[model] repo` must match `^[A-Za-z0-9][\w.-]*/[\w.-]+$` with no `..`
segment (five bad forms are cases in `test_invalid_config_is_an_error`). (8) `engine.search`
validates `shape`, `budget` and `refresh_budget` before opening the cache.

**Accepted, not changed.** The duplicate `cache.have` call: `_prepare` calls it on all in-scope
git blobs (for presence) and `_refresh` on the kept tests' blobs after the skip decision; the sets
differ and merging them would couple presence to refresh, so it is left.

Suites after the fixes: `uv run pytest -m "not slow"` 109 passed in 23 s; `-m slow` 2 passed in
5 s; `ruff check` and `ruff format --check` clean.

## Decisions

- **Module `engine.py`, not `search.py`** (Leg 1): a module named `search` would be shadowed by
  the public function `doodlebug.search`. Module names are an acceptable variation.
- **`siblings` replaces `group = "stem"`; free-text P2 words are all the text's words; consumer
  words removed from `STOP_PATH` (`discourse`, `rustc`) and `NONCODE_SEG` (`missions`, `evals`,
  `sorties`, `squawks`, `maintenance`)** (as designed in the leg). DD11's comparison must account
  for these, and for rust groups embedding all members.
- **Postings are sorted by (term, blob) before insert.** Insert order mattered more than anything:
  the cold rust index went from 13-15 s to about 4-6 s. Also batches of 2000 blobs and a 64 MB
  page cache. No snapshot table is needed (the DD5 fallback is not triggered).
- **Disk-read blobs are re-hashed before tokenizing**; if the file changed since discovery its
  entry is not stored (a cache key always names the bytes read).
- **`index.skipped_missing_blobs` counts skipped tests**; an extra field
  `index.skipped_missing_members` counts siblings left out.
- **Library `search(shape=...)` raises a usage error** in this leg (no semantic shapes yet).
- **`status` opens the cache `mode=ro`**; SQLite may create `-shm`/`-wal` side files for a WAL
  database it opens read-only if they are absent. It never creates the database itself.
- **Search never fails on a cached-but-absent blob in a normal clone**: such blobs are assumed
  present (as specified); passage reads then fall back to `passage: null` if git cannot read them.
- **Leg 2: torch and transformers are pinned to the measured minor versions** (`torch>=2.11,<2.12`,
  `transformers>=5.27,<5.28`), not open-ended: an open range resolved to torch 2.15, which was not
  measured. `requires-python >= 3.12` agrees with the locked torch 2.11.
- **Leg 2: offsets are over normalised text** (CRLF to LF, UTF-8 with replacement), which the
  research did not normalise (recorded as a deviation in the design review). Changing
  `keyword.normalize` bumps `VECTOR_FORMAT`.
- **Leg 2: `INSERT OR IGNORE` hides constraint violations.** The vector writes use it so concurrent
  queries both succeed; a NULL vector would be skipped silently, so the transaction test uses a
  failing type instead. Callers always pass bytes.
- **Leg 2: `index.refresh_seconds` is keyword plus vector refresh time**; the cold-keyword note
  uses the keyword part only. `index.embedded_blobs` is new. `query` gains `pieces`, and `shape` is
  `"a"` for free text (one query), `null` in keyword mode. `config.model` names the model.
  `status` reports `vectors`, `with_vectors`, `without_vectors` and a `model` block (`usable`).
- **Leg 2: `dbug model fetch` without a config file uses the built-in default pin**, so it works in
  any directory; an explicit `--config`/`DOODLEBUG_CONFIG` that is missing or invalid is an error.
- **Leg 2: shared units and time.** The refresh budget's elapsed time includes reading blobs,
  chunking and storing, not only the model's forward passes; the running seconds per chunk covers
  chunking, encoding and storing. `index` skips vectors when the cache cannot be written (nothing
  would be saved) and says so.
- **Leg 2: a huge file's tokenization is bounded** by tokenizing a character prefix (400,000
  characters, grown by 4x if it holds too few tokens), which gives the same first 13,376 tokens.
  A free-text or diff query's text is cut at 131,072 characters before tokenizing (2,048 tokens
  never need more).

- **Leg 3: the refresh-active target is `0b31cedb` (39 changed tests), not the review's 95.** The
  smallest changed-test count above 20 among the sketch's 10 trees relative to the base
  `e8852e0a` (pairwise counts over `tests/ui` `.rs` files, excluding `auxiliary/`); every
  refresh run left 41-53 tests without vectors, state `partial`, as intended.
- **Leg 3: refresh/diff queries run the nine diffs at the target tree** (not the target's own
  changes, which are unreadable offline). They rank the same corpus a real agent query would.
- **Leg 3: the comparison's grafana and discourse changes are synthetic diffs** (see Deviations),
  so those 10 comparisons test the formulas and the fusion, not real-change behaviour.
- **Leg 3: the binary-file rule is kept** (a NUL in the first 8 KB means zero terms). It differs
  from the sketch and shows only in files with NULs (7 in the rust tree at `db3dbc62`); the
  effect is a relative score shift of 4e-5 (median) with outliers in the tests that contain NULs.
  Changing it would alter a Leg 1 decision for no measured benefit.
- **Leg 3: cells run in blocks with one warm-up each, not interleaved**, per design review 1.
  Block order warm/diff, warm/text, refresh/diff, refresh/text, stress.
- **Leg 3: no product code was changed**, including the refresh-budget overshoot anomaly below,
  because changing it after the measurement would change what the speed numbers describe; the
  owner or Flight Director decides.


---

## Deviations

- The diff-shaped timing queries are not "replay changes whose parent tree the sketch indexed" in
  the strict sense: only five commits had present blobs for their changed code, and they were
  queried against one indexed tree. See Leg 1 timings.
- `--shape` on the library and CLI was rejected until Leg 2; Leg 2 added it.
- **Leg 3: grafana and discourse comparisons use synthetic diffs, not replay changes.** Their
  replay clones are blobless as well: 0 of the 10 candidate changes per repository read offline
  (`git diff` fails with the promisor-fetch error, 4.9 s to fail; the sketch's own `--commit` mode
  fails the same way, "not available offline"). Each synthetic diff is one added product file
  (`public/app/features/<stem>.ts` or `app/models/<stem>.rb`, the stem from a test's file name)
  whose added lines are 15 lines of another test's content in the same tree, so the identifiers
  and literals exist in the corpus. Both the sketch (`--diff - --at`) and doodlebug received the
  same file; trees are the first five of the sketch's ten per repository. It exercises the formulas
  and fusion, not real changes. The protocol also asked for the vectors to be built "for their
  parent trees": done, for the same trees.
- **Leg 3: the timed diff cells use 9 diffs on 5 trees**, not "up to ten changes" (10 readable
  minus one `no_query`), and all five replay changes' diffs are the only offline-readable ones.
- **Leg 3: refresh cells' load average was 2-5 before some blocks** (mostly the previous block's
  own torch threads); idle load was 1.06 before the first block. Noted rather than waited out,
  since the effect on a timed block of load from its own predecessor's exit is a few hundred
  milliseconds at most, and the cells do not approach 10 s margins by that amount except
  refresh/diff (max 9.24 s).

---

## Anomalies

- The research's `NONCODE_SEG` contains `spec`, so a diff of `compiler/.../spec/...` code counts
  as no code files (one of the five rust diffs returned `no_query`). That is the research rule
  carried over; Flight 4 may revisit it for repositories that use `spec/` for product code.
- `rust` replay blobs exist only for tier tests, so `git diff` of product code fails there with
  lazy fetch off; replay-derived queries need blobs filled ahead of time (Leg 3 must check).
- Leg 2: the real model gives identical keyword and semantic top-4 on the-one's pending-approval
  query; not a defect (the query shares words with the file names), but a reminder that these
  three queries per repository say little about quality: Flight 4 scores it.
- Leg 2: a query's wall time on a warm cache is dominated by the interpreter, torch import and
  model load (2.6-3.7 s here), more than the keyword pass (about 0.2 s on rust). Leg 3 measures p95
  against the speed criterion.

- Leg 3: **the refresh budget is not a bound on the whole refresh.** In the stress row the
  embedding refresh took 6.36 s (median of 3 profiled runs; `refresh_seconds` 7.03 s in the timed
  runs) against a 3 s budget: once the budget is spent, `_refresh_vectors` still reads and chunks
  every remaining unit to estimate its cost and count it as "too large" (about 2,900 units),
  which costs another 3 s or so. In the 39-test target the effect is small (refresh 3.3 s). A
  stop once `elapsed >= budget` would bound it. Reported here, fixed in the flight review (see "Flight review fixes"; stress row 10.94 s to 7.64 s): it affects
  only the stress row, but a real branch far from the indexed tree would meet it, so Flight 4 or
  a fix before landing should decide.
- Leg 3: warm queries on rust take 4.3-4.8 s (3.9-4.1 s in-process), not the 2.6-3.7 s of the
  smaller repositories: discovery 0.7 s, keyword 0.5 s and vector load plus scoring 0.3 s grow
  with 20,000 tests; the model load (1.9 s) and process costs do not.
- Leg 3: a full-tree vector build for rust took 57 minutes on this CPU; the first agent session
  after a clone must run `dbug index` (or accept `partial` for hours of queries at 3 s each).


---

## Session Notes

### 2026-12-13: planning

- The owner accepted all planning recommendations: split off `record` as Flight 3, TOML config
  with a `--config` override, Hugging Face id plus exact revision with an explicit fetch,
  semantic as an optional extra, a per-user SQLite cache, three legs with an optional
  hands-on session.

### Flight Director Notes

- Phase file for design review: `.flightops/agent-crews/flight-design.md` (Architect on Sonnet).
- Design review 1 (Architect, Sonnet): approve with changes. Three high issues, all
  incorporated: the research clones are bare, blobless and shallow, so DD12 adds `--rev` mode
  (verified with `git config`); the guard moves to the CLI only (DD13); the keyword corpus
  statistics are computed per query in SQL over the current set (DD5). Medium issues
  incorporated: an explicit vector state enum and refresh-budget accounting (DD6), a
  batch-independence rule tested on stored vectors, non-blocking cache failure modes, the cache
  location removed from the project config, a safetensors-only fetch, the dev install and a tiny
  test model (DD4), the glob dialect and groups (DD2), the rust vector build planned as a
  background step, and the speed run split into its own leg (`speed-and-comparison`), which is
  the flight's divert point. Low issues incorporated: tie rules in the comparison, N of at least
  50 per case, replay-derived queries kept in gitignored `eval/runs/`, exit codes, the passage
  as untrusted content, and a consumer-free grep test. `unshare -rn` verified on this host.
- Leg tiers: `keyword-search` high (new cache, new interface); `semantic-default` high (cache,
  determinism); `speed-and-comparison` high (the speed criterion, a divert point).
- Design review 2 (Architect, Sonnet): approve with changes; no high issues. Spot-check of the
  rust replay clone: tier-scope blobs present (60/60 sampled in each of three trees), other blobs
  absent. Incorporated: a missing blob skips that test with a count (DD12); a built-in default
  model pin when `[model]` is absent (DD2); keyword-only `dbug index` and `dbug status` moved
  into Leg 1 (DD9); a library no-network test (DD13); quiet stderr at CLI scope (DD4); group
  documents and df in SQL (DD5); read-only cache opening; deleted files, symlinks, submodules
  and skip-worktree entries; git hardening on untrusted clones; fallback note precedence; the
  rust config must equal the tier scope, checked before the speed run (DD10); the-one's config
  kept out of git. Two items for the owner: the built-in default pin, and the mission criterion
  annotated for the optional `semantic` install. Two review cycles done; no escalation needed.
- The owner approved the spec, the built-in default model pin and the mission annotation for the
  optional `semantic` install (2026-12-13). Status set to `ready`.
- Execution started 2026-12-13 with `/mission-control:agentic-workflow`; phase file
  `.flightops/agent-crews/leg-execution.md` (Developer and Reviewer on Sonnet). Flight status
  `in-flight`.
- Leg 1 `keyword-search` designed. Tier: **high** (new cache with a freshness contract, new CLI
  and library interface, git on untrusted clones). Design review by a Developer follows.
  Choices made in the leg within the flight's acceptable variations: `siblings` per entry
  instead of `group = "stem"`; `exclude` globs per entry (rust's `auxiliary/`); free-text P2
  words are all the text's words (the research's text mode) rather than path-like tokens;
  consumer words removed from `STOP_PATH` (`discourse`, `rustc`) and `NONCODE_SEG`
  (`missions`, `evals`, `sorties`, `squawks`, `maintenance`).
- Leg 1 design review 1 (Developer, Sonnet): needs rework, three high issues, all verified by
  the reviewer on the rust clone and fixed: `--rev` discovery uses `diff-tree` against the empty
  tree (`ls-tree` rejects `:(glob)`); presence uses `--batch-all-objects` on promisor clones
  (`--batch-check` aborts on an absent blob there, about 15 s per probe); siblings by exact
  lookup in a full listing. Medium and low issues fixed: tokenizer reads vs capped passage
  reads (50), multiset group members, the diff parser made hunk-aware with any one-letter
  prefix, the config never read from a `--rev` tree, the guard restored by `main()`, missing
  blobs removed before statistics, `init` with no matches, budget validation, read-only
  `status`, `hash-object --no-filters`, `.git` snapshot order, captured git stderr and a
  minimum git version, numpy deferred to Leg 2, the cold-keyword rule fixed before the run.
  Owner sibling policy: an absent sibling blob is left out of its group (as the research did for
  an absent sibling); an absent owner blob skips the test. Substantive changes, so a second
  review follows.
- Leg 1 design review 2 (Developer, Sonnet): approve with changes; fixes reproduced on the
  rust clone (`diff-tree` with `:(top,glob)` 0.03 s; promisor marked by
  `remote.origin.promisor=true` only). Incorporated: presence reflects the clone's object store
  for every wanted blob on promisor clones, not the cache; sibling handling in working-tree
  mode (untracked, modified, deleted); the cold-keyword trigger defined on `refresh_seconds`;
  budget fractions after skips; newline paths and vanishing files; DD2 and DD12 in `flight.md`
  annotated as refined by the leg. Leg 1 status `ready`. [HANDOFF:review-needed] — design
  final; implementation next.
- Leg 1 landed (Developer report [LAND:leg]); Flight Director re-ran `uv run pytest` (76 pass)
  and ruff (clean), and spot-checked rust with `unshare -rn`: a first keyword query on an empty
  user cache 4.2 s, warm queries 1.27–1.30 s (N=3).
- Leg 2 `semantic-default` designed. Tier: **high** (vector cache and its freshness, the
  batch-independence determinism rule, the model supply path). Design review follows. Choices in
  the leg: embed missing tests in keyword-rank order inside the budget; tests without vectors
  get their SP rank imputed and embedded tests' semantic ranks are rescaled to the full set
  (the identity when complete, so the research formula holds); batch size 1 unless measured
  more than 1.5× slower than batching; `--keyword-only` as the operator's opt-in.
- Leg 2 design review 1 (Developer, Sonnet): approve with changes; experiments in the sketch's
  venv. Two high issues fixed: the HF cache path is frozen at import in huggingface_hub, so
  doodlebug resolves it per call and passes `cache_dir`, and an autouse test fixture isolates
  the real model; the batch-independence test is made structural (forward spy: batch size 1,
  all-ones mask), because the tiny model does not show batch effects while the real model does
  (33/40 fp16 rows differ under padded batches; batch 1 costs 1.03–1.19× batching, so the
  batch-1 rule holds). Medium issues fixed: signed diff lines for shape B on `Query`; fetch
  short-circuit, file listing and patterns, tests via monkeypatched hub calls; a budget rule
  that starts a blob only if its estimated cost fits (bounded overshoot) and an internal
  clock/limit seam; Leg 1 note tests updated and "extra missing" simulated by a test-only stub;
  `CACHE_FORMAT` 2; normalised offsets recorded as a deviation; bounded tokenization. Changes
  were additions and corrections recorded in the leg's "resolutions" section, not a redesign,
  so no second review: Leg 2 status `ready`. [HANDOFF:review-needed] — design final.
- Leg 2 landed (Developer report [LAND:leg]); Flight Director re-ran the fast suite (99 pass,
  `-m "not slow"`) and ruff (clean).
- Leg 3 `speed-and-comparison` designed: the speed protocol written before the run (warm and
  refresh-active, diff and text, at least 50 fresh runs per cell under `unshare -rn`, each diff
  query at its change's own parent tree), rust's CPU vector build as a background step, the DD11
  comparison on rust, grafana and discourse. Tier: **high** (the flight's divert point: a p95
  over 10 s stops the leg with `[BLOCKED:speed-criterion]` for the owner, with no tuning to
  pass). Design review follows.
- Leg 3 design review 1 (Developer, Sonnet): approve with changes. Probes: 49 rust replay changes
  over 10 sketch trees; only some diffs read offline (5 of the first ~12); the sketch's JSON has
  no raw keyword scores; the sketch's rust vectors are all `cuda/bf16`. Resolutions recorded in
  the leg: candidate scan with a timeout and minimums (3 diffs on 2 trees, else
  `[BLOCKED:too-few-rust-diffs]`); only the needed trees built; the refresh cell is realistic
  (keyword pass included) on the smallest changed-test target above 20, with a separate stress
  row; snapshots via checkpoint and `VACUUM INTO`; builds, then comparison, then timing in
  blocks with warm-up runs; score-level keyword comparison through the sketch's `rank` module.
  Build time re-estimated at 1.5–2 h for rust's first tree at batch size 1 (Flight 1's figure
  was GPU), so the leg runs about 3–5 h, mostly unattended. No second review (additions, not a
  redesign). Leg 3 status `ready`. [HANDOFF:review-needed] — design final.
- Leg 3 landed (Developer report [LAND:leg]): speed criterion met on rust in all four cells
  (worst: refresh/diff p95 9.03 s, max 9.24 s, N = 50). Anomaly accepted as in scope for this
  flight: the refresh budget does not bound reading and chunking of the remaining units after the
  budget is spent (stress row 6.4 s of refresh against a 3 s budget). It is a defect in this
  flight's own Leg 2 code against DD6, not an out-of-scope squawk, so it is fixed in the flight
  review's fix pass (early exit once the budget is spent, reading and chunking lazily per unit),
  with a unit test, and the stress row re-run.
- All autonomous legs landed (3 of 3; Leg 4 is the optional interactive session). Phase 2d:
  flight-wide review by a Reviewer (Sonnet) over all uncommitted changes.
- Flight review: Reviewer 1 [HANDOFF:confirmed] with 8 non-blocking findings; one fix pass
  (Developer) covered the Leg 3 refresh-budget defect and 7 findings (one accepted: the two
  `cache.have` calls serve different sets); Reviewer 2 [HANDOFF:confirmed], no issues. Legs 1–3
  status `completed`; committed together on the flight branch. Leg 4 (`hat-and-alignment`,
  optional, interactive) is next if the owner wants it.

### Leg 4: hat-and-alignment (completed, 2026-12-14)

- Owner chose the hands-on session. Cache for the session: `eval/runs/hat/` (the-one at tree
  `22ee9a1a…`, 72 tests, 658 chunks, vectors built in 82 s).
- **S1 (free text on the-one).** Query: "I've added a "Locked" check box to each routine so the
  operator can prevent the agent from modifying that routine even if self-configuration is
  enabled." 3.0 s, fused. The snapshot (2026-08-06) predates routines: no test contains
  "routine" or "configuration". Top 10 were studio editors with checkboxes, toggles and disabled
  controls (`flow_studio_tools_overrides` first, matching the literal `Locked`); semantic
  similarities flat (0.81–0.84). Owner: "that feature wasnt around at that time. so its hard to
  say, looks fine." Finding: the query's key word matched nothing and the answer did not say so.
  Owner: "I do the the unmatched is a good call now."
- **HAT change H1 (feature, fix-vs-feature gate: a feature, so a scoped design review first):
  report query terms that matched no test.** Draft spec:
  - After the keyword pass, a query term (identifier or literal, exactly as the BM25 ranker
    sees it: case-sensitive) is *unmatched* when its df over the tests in scope is 0 and its
    lowercase form is not a path word of any test in scope.
  - JSON (additive to `doodlebug.query/1`): `query.unmatched_terms` (sorted, at most 50; literals
    shown in quotes) and `query.unmatched_count`, `query.term_count`.
  - Note, text queries: "N of M query terms matched no test: a, b, c" (first 10, then "…").
    Diff queries (many identifiers never appear in tests): "N of M query terms matched no
    test" with no list (the list is in `query.unmatched_terms`). When every term is unmatched
    and no path word matched: "no query term matched any test; ranked on meaning alone" (fused)
    or "…; the order is arbitrary" (keyword-only).
  - Position: after DD6's fallback notes, before the config notes; the note-order test updated.
  - Cost: df is already computed for the query's terms; path words come from P2. No new cache
    data.
- **H1 design review (Developer, Sonnet): approve with changes.** All adopted; this is the
  live spec (supersedes the draft above where they differ):
  - *Definition.* M = the BM25 query terms (identifiers ≥ 5 chars and literals, as the ranker
    keeps them, case-sensitive); words dropped before BM25 are not terms. A term is matched when
    its df over the tests in scope is > 0 (taken from the scores already computed, no new query).
    An identifier with df 0 is still matched when any of its `split_words` parts is a path word
    that actually scored for some test (the set `path_scores` returns, after STOP_PATH, the
    3-char floor and the 20% rule). Literals: df only.
  - *Nothing matched.* When no term matched and no path word scored (including M = 0), the note
    is "nothing in the query matched any test; ranked on meaning alone" when fused, "…; the
    order is arbitrary" otherwise (keyword-only, `mode = keyword`, fallbacks).
  - *Partial note.* Text queries only: "N of M query terms matched no test: a, b, c" (first 10,
    then "…"; literals quoted and capped at 40 chars in the note). Diff queries get no partial
    note; the counts and list are in the JSON.
  - *JSON* (additive to `doodlebug.query/1`, always present, `--compact` too):
    `query.term_count`, `query.unmatched_count` (true count), `query.unmatched_terms` (sorted
    by raw term, at most 50, full text via the JSON text cleaner).
  - *Empty scope or `no_query`:* 0, 0, `[]`, no note.
  - *Note slot:* after the skip notes, before the config notes.
  - *Code shape:* one helper in `keyword.py`; `engine.py` only formats the note.
  - *Docs:* `docs/interface.md` and README state the definition (df over scope,
    case-sensitive, rescue only via scored path words, `term_count` counts identifiers ≥ 5
    chars and literals).
  - *Tests (minimal, keyword-only on the `repo` fixture):* one mixed text query (present,
    absent, absent literal, rescued camelCase); the all-unmatched case incl. M = 0; the note
    order test extended; one diff query (no list in the note, list in JSON); the empty-scope /
    no-query keys folded into the existing test.
  - No second design review: the changes are the reviewer's own fixes applied as written, on a
    small additive surface; the code gets a Reviewer pass before Leg 4's commit.
- **H1 implemented (Developer, Sonnet).** `keyword.unmatched_terms(query, contrib, matched)` (one
  helper; df from the BM25 contributions already computed, rescue only via path words that
  scored); `engine.py` formats the notes (nothing-matched note, text-only partial note, placed
  after the skip notes and before the config notes) and adds `query.term_count`,
  `query.unmatched_count`, `query.unmatched_terms` (always present, 0/0/[] for an empty scope or
  `no_query`). Docs: `docs/interface.md` (new "Query terms that matched no test" paragraph),
  `README.md`. Tests: `tests/test_query.py` gains `test_unmatched_terms_are_reported` (mixed text
  query incl. a rescued camelCase identifier, compact, a diff query with no note) and
  `test_nothing_matched_note_and_empty_scope_keys` (incl. M = 0 and empty scope); the shape and
  fixed-order tests were extended. Existing tests that queried "cart" (a 4-char word, so M = 0)
  or "checkout cart" now query `checkout_cart` / `submit_credentials` so they keep their note
  counts (they would otherwise get the new nothing-matched note, correctly). Suite: 111 passed
  (`-m "not slow"`, ~25 s); ruff check and format clean.
  Real HAT query (the-one @ 22ee9a1, budget 3, offline): text -> 11 terms, 3 unmatched
  (`L:Locked`, `configuration`, `routine`), note `3 of 11 query terms matched no test: "Locked",
  configuration, routine`, 2.7 s; s2.diff -> notes `[]`, 1233 terms, 662 unmatched, 4.7 s.
- H1 review (Reviewer, Sonnet): [HANDOFF:confirmed], no issues (fast and slow suites, ruff
  clean). Committed on the flight branch as a checkpoint within Leg 4; the leg stays
  `in-flight` while the session continues with S2.
- **S2 (real diff on the-one).** PR #168 "authenticated local API" (merge `1b473d9c`, parent tree
  `22ee9a1a…`; 131 files, +8,565/−1,123; 7 code files in the query, 16 pieces). 4.7 s, fused.
  9 of the top 10 were tests the PR itself changed (35 of 72 browser tests were changed, so
  about 5 expected by chance); `oauth_modal_flow` (#10) was raised from keyword rank 24 by
  semantic rank 2. Owner: "those look right".
- **S3 (output for an agent).** Full output (2 tests ≈ 3.8 KB), `--compact` (≈ 1.5 KB, id/rank/
  score), `--budget 5%` (4 of 72), `--keyword-only`, `--all` (same 72 here: the config lists
  only browser tests). Owner: "output looks fine" (compact stays as is). Finding: the internal
  literal prefix leaks into the JSON (`query.unmatched_terms` showed `L:Locked`; the same in
  `matched_terms`), undocumented. Owner: "yes fix the L: thing".
- **HAT change H2 (fix, inline; Flight Director's call: a format fix on one surface, the JSON
  rendering, no new behaviour).** It is a contract change to `doodlebug.query/1` (DD8) made
  deliberately: no outside reader exists yet, so no schema bump. Literals render in the JSON
  exactly as in the notes, as the quoted string (`"Locked"` → the JSON string `"\"Locked\""`),
  in `query.unmatched_terms` and in every test's `matched_terms`; the `L:` prefix stays
  internal (cache, ranking). `docs/interface.md` states the rendering.
- **H2 implemented.** `engine._term_label(term, cap=None)` is the one renderer: a literal becomes
  its quoted text (cut at `cap` only for notes, 40); used for `query.unmatched_terms`, every
  `matched_terms.terms[].term` (and so the `reason` line, built from those) and the notes. Internal
  keys, ranking and sort order unchanged. Docs: `docs/interface.md`, `README.md`. Test:
  `test_unmatched_terms_are_reported` adjusted, plus one `"L:" not in json.dumps(d)` assertion.
- H2 verified by the Flight Director (fast suite passes; no `L:` in the real query's JSON) and
  committed as `3c33510`.
- **S4 (fallbacks, grafana HEAD `64a4a8f936`, 254 tests, fresh cache `eval/runs/hat-grafana/`).**
  Query: "Alert rules stay in the pending state after the evaluation interval when the query
  returns no data".
  - Empty cache: 0.39 s, keyword-only, note "no vectors yet; run `dbug index` to build them;
    ranked on keywords only"; the model was not loaded. Top 5 were interval-variable and query
    editor tests (matched on "interval"); no alerting test.
  - No model (empty `HF_HUB_CACHE`): 0.27 s, exit 0, keyword-only, note names the pin and
    `dbug model fetch`; nothing written to the empty model cache; no network (`unshare -rn`).
  - `dbug index`: 254 tests, 1,052 chunks, 115.6 s, stderr empty.
  - Same query after indexing: 2.95 s, fused, no notes; top 2 are `alerting-suite/create-grafana-
    rule-gma` and `create-grafana-rule` (keyword ranks 10 and 9, semantic 1 and 2), #5
    `plugin-e2e/…/alerting.spec.ts`.
  - Owner on the notes: "good enough as is, thats what docs are for."
  - Owner on indexing: "seems to me it should be configurable to be on or off, or be run
    ad-hoc". Ad hoc exists (`dbug index`); a switchable automatic build is new behaviour
    (fix-vs-feature gate: a feature, design review before code). Open decisions put to the
    owner: build it in this flight or later; default; where the switch lives.
- Owner's decisions (2026-12-14): build automatic indexing **now, in this flight**; **off by
  default**; the switch is **`[index] auto` in `doodlebug.toml`, overridden by an environment
  variable**.
- **HAT change H3 (feature; risk tier high: process lifecycle, cache concurrency; design review
  before code). Automatic background indexing.** Draft spec:
  - *Switch.* `[index] auto = true|false` in `doodlebug.toml` (default `false`).
    `DOODLEBUG_AUTO_INDEX=1|0` overrides it; any other value is an error (exit 2, JSON), like
    other bad settings. Precedence: environment, then config, then off.
  - *Trigger.* Only `dbug query` (the CLI), never the library `search()`: the library starts no
    processes. A build is started when auto is on, the answer's vector state is `none` or
    `partial` after the query's own refresh, the semantic extra is installed, and the pinned
    model is in the local cache (nothing is fetched). Not with `--keyword-only` or `[query]
    mode = "keyword"`.
  - *The build.* The same work as `dbug index` for the query's repo, `--rev` (or working
    tree), config and scope, run as a detached child: `sys.executable -m doodlebug index …`
    with a hidden `--background` flag, its own session (`start_new_session`), stdin from
    /dev/null, stdout and stderr to a log file in the cache directory, lowered CPU priority
    (`os.nice(10)` in the child). The offline guard is installed as for any `dbug index`. The
    query never waits for it.
  - *One at a time.* The child takes a non-blocking `flock` on a lock file in the cache
    directory, keyed by cache file, repo root, tree and scope, for its whole life, and exits
    quietly if another build holds it. The parent checks the lock first, so a running build is
    reported, not duplicated. A cooldown stamp (last start time per key) stops respawning more
    than once per 10 minutes, so a build that keeps failing does not restart on every query.
  - *Concurrency.* The child writes through the existing cache code (WAL, one transaction per
    unit); the query's own refresh and the build may embed the same unit: the writes must be
    idempotent (to be confirmed by the review).
  - *Reporting.* JSON `index.background`: `"started"`, `"running"`, `"cooling_down"` or `null`.
    When a build is started or running, the "run `dbug index`" note becomes "vectors are being
    built in the background; ranked on keywords only" (state `none`) or "…; N of M tests have
    vectors so far" (state `partial`). `dbug status` reports a running build.
  - *Docs.* README (config, env var, the CPU cost on large repos), `docs/interface.md`,
    `CLAUDE.md` commands, `dbug init` starter shows `[index] auto = false` commented.
  - *Tests.* The decision (switch precedence, trigger conditions, cooldown, the lock) through an
    injected spawner; one real detached build on the tiny model in a temp repo that ends with
    vectors `complete`; no sleeps beyond a bounded wait for that one test.
- **H3 design review 1 (Developer, Sonnet): approve with changes; 3 high, 9 medium, 4 low.**
  All high and medium adopted; the lows adopted as listed. This revision is the live spec for
  H3 (supersedes the draft where they differ):
  1. *A build never degrades silently.* In background mode the cache uses a long busy timeout
     (30 s) and retries a locked write instead of falling back to the in-memory overlay; if
     the cache is degraded at any point the child stops (before loading the model when it is
     already degraded at open), exits non-zero, logs why, and records a failure.
  2. *The parent holds the lock.* `dbug query` takes the `flock` itself (`LOCK_EX|LOCK_NB`;
     failure means "running"), writes the state file under it, and passes the descriptor to
     the child (`pass_fds`); the child keeps it for its life and a dead child frees it. No
     child-side lock logic, no stale locks.
  3. *No spawn when the cache is not writable* (degraded, read-only, overlay) or the lock,
     state or log file cannot be created; every OSError on that path is swallowed
     (`background: null`), never failing or slowing the query, never writing outside the cache
     directory.
  4. *POSIX only.* `fcntl` imported lazily; on Windows auto is a no-op with one note when it
     was asked for. `os.nice(10)` inside the child, in try/except. Docs say "POSIX only".
  5. *Threads.* The child's environment gets `OMP_NUM_THREADS` and `MKL_NUM_THREADS` =
     `max(1, cores // 2)` (set by the CLI on the child only), plus `HF_HUB_OFFLINE=1`.
  6. *State instead of a bare stamp.* One small JSON state file per key:
     `{started, finished, exit, pid, with_vectors_before, with_vectors_after}`. The 10-minute
     cooldown applies only when the last run failed or made no progress; a clean run clears
     it; a stamp in the future counts as expired. `cooling_down` names the log and when the
     cooldown ends.
  7. *Explicit child arguments.* Absolute `--repo` and `--config`, `cwd` = repo root, `--rev`
     resolved to a commit in the parent; environment copied (caches inherited). `index` never
     starts a build (no recursion; tested).
  8. *Config.* `[index]` is added to the allowed tables with `auto` (boolean only); a bad
     `DOODLEBUG_AUTO_INDEX` exits 2 at the start of `query`, even with `--keyword-only`
     (pinned in a test). The working tree's config decides auto, as for every setting.
  9. *Notes.* The background note replaces the note it stands for, in the same slot: state
     `none` → "vectors are being built in the background; ranked on keywords only"; the
     other-key variant → "…built with another model or settings; being rebuilt in the
     background"; `partial` → the partial note says the rest are being built in the
     background, keeping the "too large for the refresh budget" suffix. `cooling_down` keeps
     the "run `dbug index`" note and adds "the last background build failed; see <log>".
     `null` changes nothing. `index.background` is an additive key (no schema bump).
  10. *Decision after the query's own refresh*, on the final vector state; triggers only when
      `semantic.available()` (no torch import in the parent), not `--keyword-only`, not
      `mode = "keyword"`, not `no_query`, tests non-empty.
  11. *Concurrency.* Writes are idempotent (`INSERT OR IGNORE`, one transaction per unit,
      batch-independent vectors); the child re-reads the done set every read batch to skip
      units the queries embedded meanwhile.
  12. *Working tree* builds are best-effort (discovery once; a file edited mid-build is stored
      under the blob actually read). Key = repo root + resolved commit or `worktree` + scope +
      model pin.
  13. *Files.* Lock, state and log under `<cache dir>/auto/`, named by a hash of the key; the
      log is truncated at each start; state older than 30 days pruned at spawn.
  14. *Stdio.* stdin `/dev/null`, stdout and stderr to the log, `start_new_session`,
      `close_fds`; a captured `dbug query` returns while the child still runs (tested).
      README notes that some agent sandboxes kill child processes at the end of a call (the
      state file then shows a failed run).
  15. *`dbug status`* stays read-only: probes the lock read-only and non-blocking, reads the
      state file, reports `background: {state: running|cooling_down|idle, log}`; creates
      nothing.
  16. *Hidden flag* for the child (`argparse.SUPPRESS`); the child's final JSON lands in the
      log; `dbug init` shows `# [index]` / `# auto = false` commented.
  - *Tests:* a table test of the pure decision function (precedence, triggers, cooldown,
    notes, `background` values) with injected lock, clock and spawner; one real detached build
    on the tiny model (bounded poll, ≤ 60 s, child reaped in `finally`, ends `complete`, exit
    0, lock free); one deterministic "lock held → running, no spawn"; degraded cache → no
    spawn; a child facing a held write lock retries instead of degrading.
  - The revision is substantive (lock ownership, state file), so a second design review runs.
- **H3 design review 2 (Developer, Sonnet): approve with changes; 1 high, 4 medium, 3 low.** All
  adopted; these amend the 16-point spec (the design-review limit of 2 cycles is reached; the
  code gets a Reviewer pass):
  - *Parent fd discipline (high).* The spawn is wrapped in try/finally that always closes the
    parent's lock fd, in-process callers and tests included. A failed `Popen` means no spawn,
    `background: null`, and the `started` state rolled back. The child never passes the fd on
    (its own subprocesses, git included, use `close_fds`); commented and tested.
  - *State semantics.* "Running" is decided by the lock alone, never the state file. `started`
    with no `finished` and the lock free (killed, crashed) is a failed run. State is written by
    temp file plus `os.replace`; unreadable state counts as a failed run, never an exception.
    The parent writes `started` (and the pid right after `Popen`, still holding the lock); the
    child is the only writer after that. Cooldown: exit 0 with `finished` clears it, even
    without progress; failure or a missing `finished` starts 10 minutes. A clean-but-partial
    run therefore re-spawns at most on later queries, which is accepted.
  - *Busy timeout.* `Cache.open(busy_timeout=…)` parameter (30 s for the child only; the
    module default stays 0.2 s); the busy handler is the retry, no extra loop. The child aborts
    when `cache.degraded` is set or `vector_key` returns −1, through a stop hook in the shared
    `_refresh_vectors` (no duplicated loop). Transactions stay one per unit with encoding
    outside them; a running build is not expected to degrade queries (README: it competes for
    CPU on small machines).
  - *Done-set re-read.* At most every 30 s, additive only (`done |= …`), through an optional
    callable; the foreground path is unchanged.
  - *Tests.* The child's environment also gets `DOODLEBUG_AUTO_INDEX=0`; the real-child test
    polls the state file's `finished` and a non-blocking lock probe (≤ 60 s), kills the process
    group in `finally`, asserts the child wrote to the test's cache only, is marked like the
    other tests that use the tiny model, and does not assert timing against the real child
    ("returns while the child runs" is tested with a fake spawner). The write-lock retry test
    uses a short injected busy timeout. A `dbug status` probe with the lock held reports
    `running` and creates no files.
  - *Low.* `status` opens the lock read-only and never creates it (missing → idle); the
    Windows no-op stands; the auto decision is evaluated only after the cheap conditions, and
    the switch is resolved once, before `--keyword-only` short-circuits.
  - *Suggestions adopted:* a header line in the child's log (start time, key, pid); the child
    writes its own `with_vectors_after`; README says `dbug index` remains the reliable path where
    sandboxes kill child processes.
- **S5 (starter config).** The research clones are bare (`dbug init` refused: "needs a working
  tree"); run on a scratch checkout of the-one's snapshot. The starter guessed
  `**/tests/browser/**/*.py` (expensive; also catches `conftest.py`, `seeders.py`,
  `_credential_registry.py`) and `**/test_*.py`, `**/*_test.py` (not expensive). Overlap is
  handled: a path matched by any expensive entry is expensive (`discover.py`). Owner: "in the
  real world, the operator will need to add their own configuration/regex to match their
  tests … point the project to the documentation, and say "create this configuration file".
  I'm not sure we should even include a default, other than just an example." Owner approved
  the proposal below ("yes").
- **HAT change H4 (behaviour change to an existing command; Flight Director's call: a
  simplification on one surface, `init` and its messages, so no design review; queued until H3
  lands because it touches the same files).** `dbug init` stops guessing:
  - `dbug init --print` prints an annotated example config: every setting explained in
    comments (`[[tests]]` keys, `[model]`, `[query]`, `[index]`) with defaults, and example
    `[[tests]]` entries for a few layouts (pytest, Playwright `*.spec.ts`, a browser folder)
    marked as examples to replace. It reads nothing from the repository.
  - `dbug init` writes the same text to `doodlebug.toml` with the example `[[tests]]` entries
    commented out; a query then fails with "no tests configured: edit [[tests]] in
    doodlebug.toml" (exit 2, JSON).
  - The missing-config error names the file to create and points to `dbug init --print` and
    the README's configuration section.
  - The guessing code (`scaffold._matches`, the convention list) is removed with its tests.
- **H3 implemented (Developer, Sonnet; not committed, leg status unchanged).**
  - *Files.* New `src/doodlebug/background.py` (request/info/state types, `decide` pure with a lazy
    probe, `start` with injected clock/lock/spawner, `probe_status`, `run_child`, lock/state/log
    paths under `<cache>/auto/`). `engine.py`: `search(..., background=hook)` (the library passes
    none), the hook is asked inside `_semantic_pass` at the two places the final vector state is
    known (`none`; `partial` after the refresh), notes replaced in their slots, `index.background`,
    `status().background`, `index(background=True)` (30 s busy timeout, no model load when the cache
    is unwritable, stops when the cache degrades), `_refresh_vectors(stop=, reread_done=)`.
    `cache.py`: `Cache.open(busy_timeout=)`. `config.py`: `[index] auto` (boolean), starter shows
    `# [index]` / `# auto = false`. `cli.py`: validates `DOODLEBUG_AUTO_INDEX` first in `query`,
    passes `background.start`, hidden `index --background STATE`. Docs: README, `docs/interface.md`,
    `CLAUDE.md`.
  - *Tests.* New `tests/test_background.py` (25 cases: decision table, precedence and spawn
    arguments, cooldown/rollback/unreadable state, held lock -> running and read-only status probe,
    platform and unwritable cache, notes for each state and the not-asked cases, partial note,
    library/`index` never spawn, bad env exit 2 with `--keyword-only`, write-lock wait, unwritable
    cache stops before the model, stop/reread seams, one real detached build: polls state
    `finished` plus a lock probe <= 60 s, kills the process group in `finally`) and 3 lines in
    `tests/test_config.py`. Suite: 138 passed `-m "not slow"` (~53 s), 2 passed `-m slow` (~4 s),
    ruff check and format clean; `pgrep` after the suites shows no doodlebug process.
  - *Deviations.* (1) The child writes its own pid into the state file at start (the parent writes
    `started` only): the spec had the parent write the pid after `Popen`, which races with a fast
    child's final write; the log header also carries the pid. (2) The key also includes the config
    path (two configs on one tree can differ in globs). (3) `-I -m doodlebug` is used for the child
    so the target repository as cwd cannot shadow modules. (4) The "no model load when the cache is
    unwritable" check applies in background mode only (foreground notes unchanged). (5) `cooling_down`
    note also says when the next attempt is allowed.
  - *Real run (grafana HEAD 64a4a8f936, 254 tests, fresh cache `eval/runs/hat-auto/`, offline via
    `unshare -rn`, `DOODLEBUG_AUTO_INDEX=1`).* The detached child survived the `unshare` parent's
    exit (own session, nice 10, ~8 cores). Q1: 0.42 s, keyword-only, `index.background: started`,
    note "vectors are being built in the background; ranked on keywords only". Q2 (11 s later):
    7.0 s (model load competing with the child; 3 s refresh budget), fused, partial 6/254,
    `background: running`, note "248 of 254 tests have no vectors yet ...; the rest are being built
    in the background (44 files were too large for the refresh budget)". `dbug status` during the
    build: partial 16/254, `background: {state: running, log: ...}`. Build finished after 133.8 s
    (state: exit 0, with_vectors_after 254; status `complete`, `idle`). Q3: 2.8 s, fused, complete
    254/254, `background: null`, no notes; top 2 are the two alerting rule specs as in S4.
    No process left running; nothing written to `~/.cache/doodlebug` (no `auto/` there).

- **H3 review fixes (Developer, Sonnet; not committed, leg status unchanged).**
  1. Blocking, fixed: `_prune` never touches the current key's lock/state/log (a keep set) and never
     unlinks a lock that is currently held (non-blocking probe), since `flock` leaves mtime alone.
     Test backdates locks with `os.utime`: the current and a held other lock survive, stale files and
     a free old lock go; a second query against a backdated held lock reports `running`.
  2. Fixed: `engine._background` checks the switch (`bg.switch_on`: env over config) before building
     the request, so with auto off there is no `resolve_tree`, no `paths_for`, no hook call;
     `bg.start` returns before `paths_for` when off. Hook tests now set `DOODLEBUG_AUTO_INDEX=1`.
  3. Fixed: `read_state` rejects non-numeric fields (bool included) as a failed run; the spawn path
     catches `(OSError, ValueError, TypeError)` (incl. `sys.executable` None) and rolls back.
  4. Fixed: the other-key test now makes real other-key vectors (re-keying `vec_done`) and asserts
     "built with another model or settings; being rebuilt in the background".
  5. Fixed: the real-child test reaps the child with a WNOHANG `waitpid` loop after `killpg`.
  6. Fixed: the 2.5 s subprocess test is now in-process (`cli.main`, `spawn_child` patched to fail),
     merged with the status and bad-switch checks and an off-means-untouched check.
- H3 re-review (Reviewer, Sonnet): [HANDOFF:confirmed]; all six fixes correct, no regressions,
  two harmless races noted (a free old lock taken between probe and unlink; a status probe
  briefly seen as "running"). Committed as a checkpoint within Leg 4. Next: H4 (`dbug init`).

- **H4 implemented (Developer, Sonnet; not committed, leg status unchanged).**
  - *Files.* `scaffold.py` now holds the annotated example (`example(entries_active=)`; the guessing code, convention lists, `_matches` and the "matched" count are gone from `scaffold.py` and `config.py`; `config_path` kept). `cli.py`: `init --print` reads nothing from the repo (works outside git); `init` writes the same text with the example `[[tests]]` commented out, never overwriting. `engine._prepare` raises `ConfigError("no tests configured: edit [[tests]] in doodlebug.toml")` (exit 2) for a config with no `[[tests]]` (applies to query, index and status; `config.parse` still accepts zero entries); the old "config names no tests" note is removed. `config.locate` missing-config error names the file to create and points to `dbug init --print` and the README configuration section. Docs: README, `docs/interface.md`, `CLAUDE.md`.
  - *Tests.* The two init tests became one (printed example parses with 4 entries outside a repo; written file parses to zero entries; refuses overwrite; query error text; missing-config error text); the `starter_text` line in test_config removed; three tests that used a zero-entry config now use a `zzz/**` glob. Suite: `-m "not slow"` all passed (~31 s), `-m slow` 2 passed, ruff check and format clean.
  - *Printed example (`dbug init --print`).*

```toml
# doodlebug configuration. Edit it, then run `dbug status` / `dbug query ...`.
# Reference: this file lists every setting with its default. Lines starting with `# ` are comments.

version = 1                     # required; the only version there is

# --- [[tests]]: where the tests are ---------------------------------------------------------
# One [[tests]] entry per kind of test; at least one is required. Keys:
#   paths      required. Globs naming the test files.
#   exclude    optional (default: none). Globs removed from `paths`.
#   expensive  optional (default: false). True for slow tests (browser, end-to-end): a query
#              ranks only expensive tests unless asked for everything (`--all`). A path matched
#              by any expensive entry is expensive, even if a cheaper entry matches it too.
#              If no entry is expensive, all tests are ranked.
#   siblings   optional (default: none). Extensions of files that join a test, e.g. [".stderr"]:
#              foo.py + foo.stderr form one test whose id is foo.py.
# Globs are git pathspec globs, relative to the repository root, case-sensitive:
# `*` stays inside one directory, `**` crosses directories.
#
# The entries below are EXAMPLES for a few layouts. Replace them with your project's own
# (`dbug init` writes this file with them commented out).

# Example: pytest unit tests next to the code.
[[tests]]
paths = ["**/test_*.py"]
exclude = ["**/fixtures/**", "tests/browser/**"]

# Example: Playwright end-to-end specs (slow, so expensive).
[[tests]]
paths = ["e2e/**/*.spec.ts"]
expensive = true

# Example: a browser-test folder (slow); helpers such as conftest.py do not match test_*.py.
[[tests]]
paths = ["tests/browser/**/test_*.py"]
expensive = true

# Example: rust ui tests, each with its expected-output file.
[[tests]]
paths = ["tests/ui/**/*.rs"]
expensive = true
siblings = [".stderr", ".stdout"]

# --- [model]: the embedding model (optional) ------------------------------------------------
# When absent, the built-in default below is used. `revision` must be an exact commit (40 or 64
# hex characters) so an upgrade never changes it. `dbug model fetch` downloads it (network).
# [model]
# repo = "ibm-granite/granite-embedding-small-english-r2"
# revision = "2ab6fa8ea2d674564defd37171ae19079b864b33"

# --- [query]: defaults for `dbug query` (optional) ------------------------------------------
# [query]
# budget = 20                   # tests returned: a count, or a string such as "5%"
# refresh_budget = 3.0           # seconds a query may spend embedding
# mode = "fused"                # "fused" (keywords plus meaning) or "keyword" (no model)

# --- [index]: background indexing (optional) ------------------------------------------------
# Build the vectors in the background after a query that finds none (POSIX only; off by
# default). The environment variable DOODLEBUG_AUTO_INDEX=1|0 overrides it. `dbug index` builds
# them on demand.
# [index]
# auto = false
```
- H4 review (Reviewer, Sonnet): [HANDOFF:confirmed]; every comment in the example checked
  against the parser and defaults. Nits carried to the close-out (S7): the no-tests error names
  `doodlebug.toml` even when the config came from `--config` (use the real path);
  `docs/working-notes.md` still says a starter can be generated from conventions. Committed as
  a checkpoint within Leg 4.
  - Owner on the example: "fina as is".
- **S6 (rust at scale).** Private copy of Leg 3's base snapshot (`e8852e0a`, 20,928 tests,
  vectors complete) in `eval/runs/hat-rust/`; `unshare -rn`; budget 6. Three text questions
  (two-phase borrows; async fn in trait lifetime error; semicolon suggestion for mismatched match
  arms) and one real change (`83bb21f2` "Rework how DefPathHashMap is stored in metadata", 2
  files): 4.19–4.70 s each, all fused, no notes. Top results: six `borrowck/two-phase-*`;
  `async-await/issue-74497-lifetime-in-opaque` and `self/*-async` lifetime tests;
  `suggestions/match-with-different-arm-types-as-stmt-instead-of-expr` and
  `match-prev-arm-needing-semi`; for the diff `rustc-env/def-path-hash-ice-157238` first.
  - Owner: "looks good, close out".
- **S7 (close-out)** started: a Developer deletes the sketch, closes the settled open questions
  in `docs/interface.md`, reads README, `CLAUDE.md` and the docs against the tool as built, and
  fixes the two H4 nits; the Flight Director reconciles the mission and flight artifacts.
- **S7 close-out (Developer).** Changes (not committed):
  - Deleted the alignment sketch with `git rm -r "docs/research_notes/Alignment sketch"`
    (last commit with it: `dab89c1`). `pyproject.toml`'s `extend-exclude = ["docs/research_notes"]`
    stays (nine other research folders remain). Untracked leftovers of the sketch (its `.venv`,
    `gpu-build/`, `tests/`, caches; gitignored) are still on disk, because the gitignored local
    scripts `eval/runs/scope_check.py` and `eval/runs/compare/*` (and `data/sketch/`) use them;
    delete that directory by hand when those are no longer wanted. Nothing committed depends on
    the sketch: no import or path in `src/`, `tests/`, `eval/speed.py` or `eval/configs/`.
    Living docs had no link to the folder; `docs/interface.md` mentioned "the sketch's `--commit`
    and `--range` modes stay as research tools" and "the sketch's per-revision layout"; both now
    say it was deleted at Flight 2's landing and is in git history (`dab89c1`).
  - `docs/interface.md`: header updated (Flight 2 landing); output section gains the schema name,
    `--compact` and the error form, and the "not yet embedded" example is the real note text;
    ranking section states `--keyword-only` / `[query] mode`, the fallback, the optional
    `semantic` extra and the default budget 20; "Which tests" states the config format and
    location; "Where things live" now has the real model pin, `dbug model fetch`, the cache
    location and format, and the TOML example replaces the illustrative YAML (no `results:` key
    until Flight 3); the cache section no longer says the cache is relocated by configuration
    (it is `DOODLEBUG_CACHE` only); Refresh states the 3 s refresh budget and what it bounds;
    Open questions lists what Flight 2 settled and keeps the genuinely open ones, with Flights
    3, 4 and 5 named.
  - `README.md`: the config example now shows `refresh_budget`, `mode` and `[index] auto`; the
    `--refresh-budget` line names the config key; the no-tests error text is described as naming
    the config path. `CLAUDE.md`: read against the tool, no mismatch found, unchanged.
  - `docs/working-notes.md`: the "starter configuration can be generated from conventions" line
    is annotated (dropped in Flight 2; `dbug init --print` prints an annotated example).
  - H4 nit: `engine._prepare` now names the real config file in the "no tests configured" error
    (`_config_name`: relative to the repository root when inside it, else the full path; the
    default case still reads `doodlebug.toml`). `tests/test_query.py` keeps the default
    assertion and adds one for `--config other.toml`.
  - Checks: `pytest -m "not slow"` all pass (137 collected, 29.9 s wall); `pytest -m slow` 2
    passed; `ruff check` and `ruff format --check` clean.
- S7 review (Reviewer, Sonnet): [HANDOFF:confirmed]; every new claim in README and
  `docs/interface.md` checked against the code. Nits not taken: the `docs/research_notes` lint
  exclude stays (other research folders remain there); two over-long doc lines.
- Flight Director reconciled `flight.md` (status `landed`; criteria, checkpoints, legs and the
  completion checklist ticked except "Code merged"; DD2 annotated for H4; a new "Added in
  flight" section for H1–H4; the sketch prerequisite annotated) and `mission.md` (Flight 2
  checked off; the starter-config sentence and the speed criterion annotated with what was built
  and measured; mission criteria left for the mission debrief). Leg 4 `completed`.
- [COMPLETE:flight] Flight 2 landed 2026-12-14.

### Leg 4 flight-wide review fix (2026-12-14)

- The flight-wide review found a possible respawn on every query: a clean build (exit 0) cleared
  the cooldown even when it added no vectors, so a unit that can never get one would start a new
  detached build per query. `background.cooldown_until` now holds the same 10-minute cooldown after
  a clean run with `with_vectors_after <= with_vectors_before`, or with either count missing; only
  a clean run that made progress clears it. Same 10 minutes: a shorter wait would still reload the
  model for nothing. The cooling-down note now reads "the last background build failed or made no
  progress; see <log>". Final rule is in `docs/interface.md` and README; this also settles the
  earlier line above ("failed run or made no progress"), which the code did not yet do. Decision
  table test renamed rows only (three rows).
