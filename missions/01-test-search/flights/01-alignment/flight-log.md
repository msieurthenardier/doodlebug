# Flight Log: Alignment

**Flight**: [Alignment](flight.md)

## Summary
Landed 2026-12-13. All three legs completed.
- Legs 1–2 built the throwaway sketch and prepared 60 changes, with indexes, timings and the GPU/CPU check.
- Leg 3, the owner session, settled the interface, recorded in `docs/interface.md`.

The decisions are in the Leg 3 entries below.

---

## Leg Progress

### build-sketch

**Phase A (offline core, keyword path, preflight, parity) - done 2026-12-13.**
- Environments: both `uv sync` clean. CPU env: torch 2.11.0+cpu (cuda False), transformers 5.27.0, Python 3.12.
  GPU env: torch 2.11.0+cu128 (cuda True), transformers 5.27.0. torch is pinned to 2.11.0 in both (the
  research's version; an unpinned CPU resolve picked 2.15.0).
- Code in `docs/research_notes/Alignment sketch/`: `guard.py` (socket guard, offline switches, `git()` helper,
  `NotAvailableOffline`), `rules.py` (scopes, code rule, tokenisers), `rank.py` (avg ranks, RRF, tie rule, BM25
  S1, P2, SP), `emb.py` (chunking, query shapes, encoder, vector store), `sketch.py` (index, query, preflight).
- git 2.43.0 does honour `GIT_NO_LAZY_FETCH` (the missing-blob read prints "lazy fetching disabled" and exits
  128). The helper also passes `-c protocol.allow=never` as a second lock. The preflight runs a live probe on a
  throwaway blobless clone to confirm both.
- Parity (AC7): oracle `tests/parity_oracle.py` imports the unmodified `replay.py`/`histcheck.py` through their
  argv shim (`python -I`), copies the SP slice from `evaluate()`. Four newest qualifying the-one commits, N=253
  tests each: the full integer rank vector is identical to the sketch's keyword-only ranking (so top-20 in the
  same order, 253/253 ranks equal, Spearman 1.0 on every commit). An earlier manual run on six commits (N=253,
  253, 253, 253, 244, 241) was also identical. The check is not a degenerate tie (asserted).
- Preflight on `workspaces/replay/nextjs` (HEAD, HEAD~3, the shallow-boundary commit): reports 9/2667 and 7/2666
  tier blobs missing, 0/7 and 0/0 changed code blobs missing, and "no parent" for the boundary commit.
  `git count-objects -v` identical before and after.
- Sketch tests (CPU env): 31 pass (guard, git helper on a blobless clone for both the blob-read and diff paths,
  scopes, ranking, CLI, store mismatch, atomic write, parity, model load under the guard).

**Phase B (embeddings, end to end on the-one) - done 2026-12-13.**
Machine: i9-13900H (20 threads), WSL2, 15 GB RAM; torch 2.11.0+cpu, `--threads 10`, fp32 on CPU. Parent tree
`7574399a2319` (parent `8d2555d2`) of commit `3b405adeae` (the newest qualifying the-one commit; 12 code files).
Commands (run from the sketch folder, `R=workspaces/replay/the-one`):
- `index --repo $R --key the-one --rev 8d2555d2 --scope tier --device cpu`: 253 tests, 4.63 MB, 30.9k BM25
  terms, index file 1.1 s. **CPU vectors: 3,430 passages, 1.66M tokens in 543 s: 6.3 passages/s, 3,087 tokens/s
  (encode only), 10 threads, fp32.** Early data point for the CPU build estimate (about 9 min for a 4.6 MB tier).
- Second `index` run: "index": "reused", "vectors": "reused".
- `index ... --scope broad --device cuda` (GPU env, bf16): 834 tests, 13.5 MB (max blob 356 KB), 83k terms;
  9,559 passages, 4.58M tokens in 51 s (189 passages/s, 112k tokens/s encode only, RAM peak 1.6 GB). The broad
  scope is about 3.3 times the tier by tests and 2.9 times by bytes.
- `query --commit 3b405adeae --budget 5` default shape B / shape A, `--keyword-only`, and
  `query --text "admin settings navigation drawer chat" --at 8d2555d2`; `--json` parses (`python3 -m json.tool`).
  A broad-scope default query ran once (vectors from the cuda build, query encoder on CPU).
- no_query: `query --commit 72cbb966` (docs-only) gives `no_query: no code files: none of the changed files
  counts as code`, exit 0. The the-one history had no test-only commit in the last 400 first-parent commits, so
  the test-only reason is covered by a unit test on a hand-made repository instead.

Top 5 (tier, commit 3b405adeae; short names under tests/browser/):
| mode | 1 | 2 | 3 | 4 | 5 |
|---|---|---|---|---|---|
| default B | test_router_core | test_flow_settings_gleepglorp_memory | test_flow_settings_gleepglorp | test_router_items | test_ui_copy_contract |
| default A | test_flow_settings_gleepglorp | test_router_core | test_flow_admin_settings_nav | test_flow_gleepglorp_follow_app_settings | test_flow_settings_gleepglorp_memory |
| keyword-only | test_flow_admin_settings_nav | test_flow_admin_encryption_page | test_router_core | test_flow_admin_tools_editor | test_flow_admin_knowledge_settings |
| text | test_flow_admin_settings_nav | test_flow_chat_drawer | test_flow_admin_navigation | test_flow_gleepglorp_drawer_chat | test_flow_admin_knowledge_settings |
The commit's own modified tests (research ground truth for this change) were not looked up or scored here; this
leg checks the tool, not the ranking. Broad top 1 is `the_one/interfaces/web/mcp_agent_test.py`, a `*_test.py`
file inside the source tree: the convention rule counts it, which is the kind of miss the session should see.

Inner timings, one warm run each (seconds; process start-up before the script about 0.01-0.02):
| query | imports | model load | index load | vector load | git | encode | rank | total since process start |
|---|---|---|---|---|---|---|---|---|
| default, shape B (tier) | 1.06 | 1.24 | 0.05 | 0.01 | 0.04 | 1.99 | 0.12 | 4.54 |
| default, shape A (tier) | 1.06 | 1.19 | 0.05 | 0.01 | 0.04 | 0.71 | 0.07 | 3.17 |
| default, text (tier) | 1.09 | 1.23 | 0.05 | 0.01 | 0.02 | 0.01 | 0.09 | 2.52 |
| keyword-only (tier) | 0.06 | 0 | 0.01 | 0 | 0.04 | 0 | 0.01 | 0.15 |
| default, shape B (broad) | 1.05 | 1.22 | 0.06 | 0.03 | 0.03 | 1.99 | 0.22 | 4.63 |
These are single warm runs on one repository (N=1 each), not the leg 2 p50/max measurement; imports are the
largest fixed cost after encoding.
Clone check: the-one replay clone HEAD, `for-each-ref` and `count-objects -v` identical before and after all
indexing and queries. Root `uv run pytest`, `ruff check`, `ruff format --check` pass; the sketch's 31 tests pass.


### prepare-session

**Progress note 1: ranges and fill (code and tests) - done 2026-12-13.**
- `query --range BASE..HEAD` and `preflight --range BASE..HEAD [...]` added to `sketch.py` (strict syntax: two shas, short
  shas allowed; `...`, `^`, names and single revisions are refused). The change is `git diff BASE HEAD` and the index is
  BASE's tree; the JSON `query` field records `input: "range"`, `base` and `head`. `preflight --range` rows are keyed by the
  range with `head`, `base`, `head_present`, `base_present`, `base_tree_present`.
- New files in the sketch folder: `fill.py` (the only code allowed to fetch or write into a clone), `snapshot.py` (AC9),
  `bench.py` (AC7), `agree.py` (AC6 and AC8), tests `tests/test_range.py` and `tests/test_fill.py`.
- `fill.py` fence, all before any network call: `--yes` required; the clone's real path (symlinks and `..` resolved) must be a
  direct child of `workspaces/replay/`; the clone must be a promisor clone with an origin. It uses its own subprocess helper
  (no `protocol.allow=never`, no `GIT_NO_LAZY_FETCH`) and git's lazy-fetch form with noop negotiation plus gc, maintenance and
  commit-graph locks. A test proves `sketch.py` and everything it imports (transitively, by AST) never import `fill`, and
  that `fill` is not in `sys.modules` after importing the sketch. The fence is tested on a local `file://` blobless clone
  under a temporary `workspaces/replay`-like root (no `--yes`, outside path, `..` escape, symlink escape, non-promisor
  clone, exact-blob fill in batches, `--estimate-only`, `--limit`).
- **Live 50-blob trial on `workspaces/replay/nextjs` (broad scope):** 50 ids in one batch, +14,760 bytes of packs, 0.4 s. Before
  and after were byte-identical for `config`, `shallow`, `packed-refs` and `for-each-ref` (sha256 equal); `gc.auto`,
  `maintenance.auto` and `fetch.writeCommitGraph` were unset in the clone's config before and after (the fetch passed them as
  `-c`); `FETCH_HEAD` (present from the research) was byte-identical. The only new files were one `.pack`, `.idx`, `.promisor`
  and `.rev` (the `.rev` is git's reverse index, written next to the pack). Transcript files: `data/sketch/session/trial-*`.
- Sketch tests (CPU env): 50 pass at this point (31 old + range 12 + fill 7).

**Progress note 2: changes and fill - done 2026-12-13.**
- Choice rule (deterministic; `data/sketch/session/choose_changes.py`, gitignored): next.js, grafana, discourse: cases sorted by
  `(n_code, pr, sha)`; the two lowest no-code cases plus 8 code cases at quantile positions `round(i*(M-1)/7)` (i=0..7) of the
  code cases, so the smallest and the largest are always in. the-one, cal.com, rust: the last 500 first-parent commits of the
  replay HEAD whose parent tree is present; candidates have at least 1 code file and at most 300 changed files, those touching a
  tier test (rust: a `tests/ui` `.rs` or its sibling) preferred; 8 at the same quantile positions over the code-file count,
  plus the newest test-only commit if any and the newest non-code commit (a second non-code one if there is no test-only).
  `changes.json` holds ids, kinds and revisions only; `oracle.json` (PR numbers, failing tests, run URLs) is separate and is
  read by no sketch code.
- Counts: 10 changes per repository, 60 in all (real-CI: 8 code + 2 no-code each; the-one 8 code + 1 test-only + 1 non-code;
  cal.com 8 + 1 test-only + 1 non-code; rust 8 + 2 non-code, no test-only commit in the last 500). Code-file counts span:
  next.js 1-86, grafana 1-50, discourse 1-69, the-one 1-82, cal.com 1-235, rust 1-164. All 215 case `mb` and `sha` commits were
  present, so no commit fetches were needed; the fill is blobs only.
- Preflight before the fill (changes ok / 10, tier then broad): next.js 10/10 and 0/10; grafana 10/10 and 0/10; discourse 10/10
  and 0/10; the-one 10/10 and 10/10 (complete clone); cal.com 0/10 and 0/10; rust 0/10 and 0/10. Scope blobs missing per change
  (tier): next.js, grafana, discourse, the-one 0; cal.com 66-100 (all of them); rust 30,975-32,277 of about 32,000-33,000.
  Broad: next.js 12,818-13,193 of 14,853-15,868; grafana 4,808-6,138 of 5,024-6,395; discourse 4,666-5,365 of 5,254-6,030;
  cal.com 496-756 (all); rust 41,416-43,199 of 42,426-43,992. Changed-code blobs missing: 0 except rust, 61 over its ten changes
  (the rust-c04 and rust-c05 merges).
- Estimates printed before each fill came from the mean size of already-present in-scope blobs (the server reports no size);
  they over-estimated (the rust tier estimate was 911 MB uncompressed, the pack growth was 16.8 MB, because the present blobs
  include big compiler sources). All estimates were under the caps.
- **Bytes fetched (pack growth), per repository, both scopes, trial included:** next.js 6.4 MB (13,383 broad blobs), grafana
  29.0 MB (12,524), discourse 14.2 MB (8,440), cal.com 2.35 MB (178 tier + 1,223 broad blobs), rust 25.3 MB (36,317 tier
  + 13,845 broad), the-one 0 (complete). All far under the caps (1 GB, rust 2 GB). One transient network failure
  ("Failed to connect to github.com port 443") interrupted the second next.js batch after 10,000 ids; the fill is idempotent
  and the retry fetched the remaining 3,333.
- Preflight after the fill, every repository: tier 10/10 ok and broad 10/10 ok (60/60 in each scope): base present, base-tree scope
  blobs present, changed code blobs present, model present. The broad scope was therefore **kept for all six repositories**.
- AC9 baseline snapshot after the fill: `data/sketch/session/snap-after-fill.json`.

**Progress note 3: builds - done 2026-12-13.**
- Vectors built in the GPU env (torch 2.11.0+cu128, bf16, RTX 4060 8 GB), restartable per change (`data/sketch/session/build_all.py`,
  logs `build-<key>-<scope>.jsonl`). Tier for all six repositories first, then broad (gate: 1,200 GPU-seconds per repository; none
  reached it, so no repository fell back to keyword-only; the largest was grafana broad at 661 s). 120 indexes built (60 changes x
  2 scopes), each with keyword index and vectors. No GPU out-of-memory, no tokens batch change. Re-running `index` reports
  `"index": "reused"` and `"vectors": "reused"` (shown by the build logs: next.js r10/rust r10 hit the same tree as another change;
  and by the unit tests and the Leg 1 check).
- Index sizes (per-revision pickles for the ten trees) and vector store, per repository: the-one tier 9.9 MB / broad 32.0 MB, vectors
  31.6 MB; cal.com 3.4 / 21.9, 14.8; grafana 5.1 / 189.0, 146.4; discourse 15.5 / 154.4, 73.1; next.js 36.2 / 100.7, 46.5; rust 93.9 /
  163.7, 80.4. Directory totals (`du -sh data/sketch/*`): the-one 71 MB, cal.com 39, grafana 325, discourse 232, next.js 175, rust 323.
  `du` after the first repository (the-one tier): 37 MB; no size concern.
- GPU build time and tokens (encode seconds are the build's own measure; tokens are exact counts of every unit of the first change's
  tree / the union of the ten trees, from `count_tokens.py`):

| repo | scope | tests at first tree | first tree tokens | union of ten trees tokens | GPU seconds, all ten builds (incremental) |
|---|---|---|---|---|---|
| the-one | tier / broad | 206 / 658 | 1.34M / 3.51M | 4.43M / 11.09M | 34 / 64 |
| cal.com | tier / broad | 100 / 757 | 0.33M / 2.70M | 0.72M / 5.22M | 10 / 72 |
| grafana | tier / broad | 213 / 5,232 | 0.37M / 17.34M | 1.12M / 58.70M | 15 / 661 |
| discourse | tier / broad | 613 / 5,281 | 1.01M / 10.47M | 2.65M / 28.34M | 35 / 310 |
| next.js | tier / broad | 2,049 / 18,103 | 3.27M / 7.67M | 4.68M / 10.51M | 61 / 151 |
| rust | tier / broad | 20,863 / 32,181 | 6.08M / 13.79M | 6.98M / 19.84M | 158 / 203 |

  (Broad builds reuse vectors already made for tier, so their GPU seconds are incremental.)

**Progress note 4: agreement and timings - done 2026-12-13.**

*AC6, GPU (bf16) against CPU (fp32) vectors* (`agree.py`, temporary data directory, the sketch's own `sketch.main(["query"...])` for
re-ranking, shape B, full ranking, five code changes per repository; `sample` = fixed stride sample of whole tests until at
least 40 passages, the spec's sample; `stress` = every test in the five queries' GPU top 20 re-embedded on CPU):

| repo | sample | tests / passages | min cosine | mean cosine | top-10 order changed (of 5 queries) | top-20 order changed | max rank shift of replaced tests |
|---|---|---|---|---|---|---|---|
| nextjs | sample | 12 / 43 | 0.99996 | 0.99998 | 0/5 | 0/5 | 51 |
| nextjs | stress | 88 / 814 | 0.99993 | 0.99998 | 1/5 | 4/5 | 56 |
| grafana | sample | 7 / 40 | 0.99992 | 0.99998 | 2/5 | 2/5 | 3 |
| grafana | stress | 66 / 370 | 0.99992 | 0.99998 | 3/5 | 5/5 | 7 |
| discourse | sample | 11 / 40 | 0.99995 | 0.99998 | 0/5 | 0/5 | 11 |
| discourse | stress | 88 / 547 | 0.99994 | 0.99998 | 3/5 | 5/5 | 30 |
| the-one | sample | 7 / 48 | 0.99997 | 0.99998 | 0/5 | 0/5 | 4 |
| the-one | stress | 97 / 1451 | 0.99994 | 0.99998 | 4/5 | 5/5 | 4 |
| calcom | sample | 14 / 52 | 0.99996 | 0.99998 | 0/5 | 2/5 | 2 |
| calcom | stress | 65 / 654 | 0.99995 | 0.99998 | 3/5 | 5/5 | 5 |
| rust | sample | 26 / 40 | 0.99997 | 0.99998 | 0/5 | 0/5 | 543 |
| rust | stress | 99 / 157 | 0.99995 | 0.99998 | 4/5 | 4/5 | 651 |

- Total: six fixed samples of 40-52 passages (263 passages in all) and six stress samples (3,993 passages in all). **Minimum cosine over everything is
  0.99992 (threshold 0.99): passed.** Mean 0.99998.
- **Finding for the session: the top-10 order is not stable under the GPU/CPU swap.** In the fixed sample, one repository (grafana,
  2 of 5 queries) changed its top-10 order, and calcom changed the top-20 order for 2 queries; in the stress check, top-10 order
  changed for 1-4 of 5 queries in every repository, and the top-20 order for 4-5 of 5. The cosine differences are about 1e-4, so
  the flips are near-ties among candidates, but the displayed order is not identical. The set of the top 20 was not compared here
  except through order. The rank shifts of replaced tests are small in the top (a few places) and large (tens to 651) in the
  plateau of tests with no keyword evidence, where scores are close together. I did not switch devices; the session still uses
  the GPU-built vectors. Query encoding is CPU fp32 in both columns, so this is document-side only.

*AC7, timings* (`bench.py`; CPU env's own Python, no `uv run`; 13th Gen Intel i9-13900H, 20 logical CPUs, WSL2 kernel
6.18.58.1-microsoft-standard-WSL2, torch 2.11.0+cpu, Python 3.12.3, 10 threads; tier scope; each query a fresh process; 8 code
changes per repository per cell, all runs OK, 144 runs, 0 timeouts; the whole bench ran about 8 minutes of its 90). Seconds.
"first" = first run of the cell, the smallest change (changes are ordered by size) in a fresh process after the builds; the page cache
cannot be dropped, so it is warm, and it is not a cold-cache figure. p50 and max are over the other 7 runs of the cell (N=7 per
cell, so these are small-sample figures and no p95 is claimed). Inner columns are the median over the cell's 8 runs.

| repo | cell | runs | first | p50 | max | imports | model load | index+vector load | git | encode | rank |
|---|---|---|---|---|---|---|---|---|---|---|---|
| nextjs | default B | 8 | 3.21 | 5.01 | 5.21 | 1.04 | 1.23 | 0.10 | 0.03 | 1.26 | 0.11 |
| nextjs | default A | 8 | 3.13 | 3.69 | 3.98 | 1.06 | 1.18 | 0.10 | 0.03 | 0.60 | 0.11 |
| nextjs | keyword-only | 8 | 0.24 | 0.20 | 0.34 | 0.06 | 0.00 | 0.02 | 0.04 | 0.00 | 0.04 |
| grafana | default B | 8 | 2.91 | 4.14 | 5.09 | 1.04 | 1.23 | 0.05 | 0.03 | 1.15 | 0.04 |
| grafana | default A | 8 | 2.96 | 3.54 | 3.78 | 1.05 | 1.21 | 0.05 | 0.03 | 0.61 | 0.04 |
| grafana | keyword-only | 8 | 0.14 | 0.15 | 0.18 | 0.06 | 0.00 | 0.00 | 0.03 | 0.00 | 0.01 |
| discourse | default B | 8 | 2.85 | 4.81 | 4.88 | 1.05 | 1.21 | 0.06 | 0.03 | 1.77 | 0.06 |
| discourse | default A | 8 | 2.88 | 3.64 | 3.81 | 1.04 | 1.22 | 0.07 | 0.03 | 0.69 | 0.06 |
| discourse | keyword-only | 8 | 0.20 | 0.16 | 0.18 | 0.06 | 0.00 | 0.01 | 0.03 | 0.00 | 0.01 |
| the-one | default B | 8 | 2.99 | 4.96 | 5.09 | 1.04 | 1.22 | 0.05 | 0.04 | 1.95 | 0.14 |
| the-one | default A | 8 | 3.15 | 3.70 | 4.29 | 1.07 | 1.20 | 0.05 | 0.04 | 0.71 | 0.13 |
| the-one | keyword-only | 8 | 0.19 | 0.19 | 0.27 | 0.07 | 0.00 | 0.00 | 0.05 | 0.00 | 0.01 |
| calcom | default B | 8 | 2.89 | 3.23 | 5.01 | 1.04 | 1.20 | 0.04 | 0.03 | 0.26 | 0.07 |
| calcom | default A | 8 | 2.92 | 3.34 | 3.89 | 1.06 | 1.22 | 0.04 | 0.03 | 0.27 | 0.06 |
| calcom | keyword-only | 8 | 0.16 | 0.15 | 0.20 | 0.06 | 0.00 | 0.00 | 0.04 | 0.00 | 0.01 |
| rust | default B | 8 | 3.23 | 5.29 | 5.58 | 1.05 | 1.18 | 0.28 | 0.05 | 1.92 | 0.27 |
| rust | default A | 8 | 3.33 | 4.14 | 4.43 | 1.04 | 1.17 | 0.28 | 0.05 | 0.76 | 0.28 |
| rust | keyword-only | 8 | 0.42 | 0.46 | 0.57 | 0.06 | 0.00 | 0.03 | 0.06 | 0.00 | 0.23 |

- Keyword-only timings are mostly process start-up, git and index load, with no model and no torch import.
- Rehearsal queries (not in the tables): broad-scope default B on each repository's largest change 4.9-6.7 s (next.js 6.67, rust 5.92,
  grafana 5.35, discourse 5.28, the-one 5.13, cal.com 4.91), and a text query 2.8-3.3 s. The 12 no-code changes (two per
  repository) return `no_query` in 0.10-0.16 s.
- **Divert criterion check:** the slowest default query was 5.58 s (rust, shape B); no repository is near 30 s. Imports (about
  1.05 s) plus model load (about 1.2 s) are 2.2-2.3 s of every default query; shape B encoding adds 0.3-2.0 s over A's 0.3-0.8 s, scaling with the number of changed files.
  Note the nextjs, grafana and rust default-B p50 includes the large changes (up to 86, 50, 164 code files).

*AC8, CPU encode throughput and extrapolated CPU first-build time* (fp32, 10 threads; a stride sample of about 200 passages per
repository after an 8-passage warm-up; `throughput.json`): next.js 3,948 tokens/s, grafana 3,929, discourse 3,915, the-one 3,793,
cal.com 3,749, rust 3,602 (rust has short passages: 16.8 passages/s). **These are estimates**, not CPU builds. Calibration: the-one's
measured CPU build (Leg 1) was 543 s for 1.66M tokens, which is 3,087 tokens/s; the sample rate would predict 438 s, so the sample
rate is about 24% optimistic. "adj" multiplies by 1.24 to match that calibration. Minutes:

| repo | tier, first tree (adj) | tier, ten trees (adj) | broad, first tree (adj) | broad, ten trees (adj) |
|---|---|---|---|---|
| the-one | 5.9 (7.3) | 19.5 (24.2) | 15.4 (19.1) | 48.7 (60.4) |
| cal.com | 1.5 (1.8) | 3.2 (4.0) | 12.0 (14.9) | 23.2 (28.8) |
| grafana | 1.6 (2.0) | 4.8 (5.9) | 73.5 (91.2) | 249.0 (308.9) |
| discourse | 4.3 (5.3) | 11.3 (14.0) | 44.6 (55.3) | 120.7 (149.7) |
| next.js | 13.8 (17.1) | 19.8 (24.5) | 32.4 (40.2) | 44.4 (55.1) |
| rust | 28.1 (34.9) | 32.3 (40.0) | 63.8 (79.1) | 91.8 (113.9) |

  Against the flight's divert criterion ("a CPU-only first index of a mid-sized repository measures in hours"): in the tier scope no
  first build is over about 35 minutes (rust, the largest); in the broad scope first builds range from 12 to 91 minutes (grafana
  broad, 17M tokens, is the worst), and "ten trees" is hours only for grafana broad. This is a figure for the session, not a decision.

**Progress note 5: workspaces, integrity, hygiene - done 2026-12-13.**

*AC9, clones untouched.* `snap-after-fill.json` (after the fill, before every index build, agreement check, timing run and
rehearsal query) and `snap-after-all.json` (after all of them: 120 index builds in the GPU env, 144 timed queries, rehearsals, the
agreement and throughput scripts, the token counts and the workspace queries) are **identical** for all six clones (`snapshot.py
diff` prints "identical"): `count-objects -v`, refs hash, `shallow`, `config`, `packed-refs`, HEAD, pack file names and sizes,
`.promisor` names, alternates, commit-graph; `index` and `gc.log` absent in all; `FETCH_HEAD` absent for rust, cal.com and the-one,
and unchanged by hash for the three clones that had one from the research. (The 50-blob trial and the fill are before the
first snapshot, as required.)

*AC10, agent-taste workspaces* (`$HOME/.doodlebug-scratch/agent-taste/<case-id>/`; builder `data/sketch/session/make_workspace.py`):
- nextjs-r05 (11 changed code files), grafana-r06 (15), discourse-r05 (13). **grafana-r05 was dropped:** the case's head sha cannot
  be fetched (the PR head has moved: `refs/pull/N/head` now points to a different commit, which the builder refuses), so the next
  grafana case (r06) was used. The other two fetched by sha. Network use: two `git fetch --depth=1` per workspace from the public
  upstream, plus `uv sync` (each workspace has its own synced `.venv`).
- `repo/`: `git init`, `mb` and `sha` fetched separately at depth 1 without a filter, as two root commits on local branches `base` (the
  merge base) and `main` (the head, checked out); no remote, no FETCH_HEAD, no reflogs. **Interpretation:** the leg says "no other
  refs", and also that `git log --all` shows exactly the two commits; the second needs a ref for the merge-base commit, so there are
  exactly two refs, `base` and `main`. The head's commit message and author are visible (accepted, as the leg says), and so are
  the merge base's. Sizes: next.js 395 MB, grafana 381 MB, discourse 316 MB working trees plus `.git`.
- `sketch/`: the stripped copy (`strip.py`): docstrings and comments gone, no `tests/` or README, its `pyproject.toml` and
  `uv.lock` say only `sketch`, the torch index is the only URL. Two source changes in the copy only: `preflight` is renamed `check`
  (the word contains "flight", which the audit forbids) and four path segments only the-one used (`missions evals sorties
  squawks`) are dropped from the non-code segment set; a test checks the copy ranks like the original on a hand-made repository.
- `data/`: tier index at the merge base, keyword plus vectors (GPU env). `run.sh` pins `--repo`, `--key` and `--data`, sets
  `SKETCH_DATA` and `GIT_NO_LAZY_FETCH=1`, and refuses a second `--repo`, `--data` or `--key` (tested; the sketch's parser also
  now refuses abbreviated options). `run.sh query --range <mb>..<sha> --budget 3` works in each workspace with the sockets blocked by
  the guard (11.4-12.5 s there, with a GPU build running at the same time); `run.sh check --range ...` reports all objects present.
- **Audit** (`audit_workspace.py`, per case):
  - no hit for `doodlebug`, `~/projects`, `eval/`, `research`, `flight`, `mission` over `sketch/` (minus `.venv`), `run.sh`
    and `repo/.git/config`;
  - in `data/`: no `doodlebug` or `~/projects`. The words `flight`, `mission`, `eval/` and `research` do occur there as parts of
    ordinary test vocabulary in the index (for example permission, admission, FlightRouterState, `eval/index`); they are listed in
    the audit output and are not leaks. The amendment's literal "no hit in data/" cannot hold for a test-content index;
  - `.venv`: no doodlebug project path (only the allowed `$HOME/.doodlebug-scratch` host path);
  - PR number and CI run URL: no hit anywhere outside `repo/`'s working tree;
  - failing test path (one per case): no hit in any non-index file outside the working tree (`repo/.git/index` excluded, it lists every
    tracked file). It does appear in `data/` as one entry among the suite's test paths (2 hits across the index and the vector store); the
    checkout holds the file as an ordinary repository file in all three cases; nothing marks it;
  - `git log --all`: 2 commits in each; `git remote`: empty; `repo/.git/config` has only the four default `core` keys.
- **Residual risk:** the agent's shell is not sandboxed (it could `curl` or read outside its workspace; the real upstream repository and
  the CI are public). Isolation is by placement and instruction, plus the transcript audit in the session.

*AC11, hygiene.* Sketch tests (CPU env): **61 pass** (31 from Leg 1 + range 12 + fill 7 + workspace 11). Root `uv run pytest`, `ruff check .`
and `ruff format --check .` pass. Nothing under `src/`, `tests/` or the root `pyproject.toml` changed (`git status` shows only the flight
files, the leg file and the untracked sketch folder). No clone or workspace code was executed (the workspace `repo/` is only read by
git and by the sketch as text). `~/projects/the-one` was not touched (only the replay clone is read). No background process is left
(`pgrep` clean).

**Leg summary.** All eleven acceptance criteria are met; deviations below. Landed 2026-12-13, awaiting review.

---

## Decisions

*(none yet)*

---

## Deviations

- build-sketch: torch is pinned to 2.11.0 in both environments (the leg said "a torch 2.11.x is fine"); the
  unpinned CPU resolve gave 2.15.0.
- build-sketch: git pathspecs are literal (`--literal-pathspecs`), which the research did not set. It changes
  nothing for ordinary names and makes paths like `app/[id]/page.tsx` exact.
- build-sketch: the test-only `no_query` case could not be shown on the-one's real history (no test-only
  commit in the last 400); it is covered on a hand-made repository, and a docs-only commit shows `no_query` on
  the-one.
- build-sketch: the preflight's `ok` flag also requires the model present; `--scope` is accepted by preflight
  (default tier) as the spec says tier.
- prepare-session: 8 queries per cell in the timing runs (the leg says about 10): the two no-code changes per repository return `no_query`.
- prepare-session: GPU/CPU agreement: the top-10 order did change (see progress note 4); not a deviation but recorded as a finding. The
  "about 200 passages" were six samples of 40-52 passages (263 in all) plus a stress sample; the spec's "about 35 per repository" is met by it.
- prepare-session: `repo/` has two refs (`base` and `main`) instead of one, so that `git log --all` shows the two commits.
- prepare-session: the audit of `data/` excludes substring matches inside ordinary test vocabulary and the failing-test path entry in the
  index; the failing-test check outside `data/` and the working tree has no hits. The `check` rename and four dropped path segments
  apply to the workspace's code copy only.
- prepare-session: grafana-r05 was replaced by grafana-r06 for the workspace (its head sha was no longer fetchable).
- prepare-session: `fill` estimates came from the mean of already-present in-scope blobs, which over-estimated; the server reports no size.

---

## Anomalies

- build-sketch: transformers prints "Token indices sequence length is longer than the specified maximum" when
  tokenising whole files for chunking (the same in the research); harmless, since chunks are cut to 480 tokens
  before encoding.
- build-sketch: CPU encode throughput (about 3k tokens/s at 10 threads) is much lower than the research's
  GPU; measured by `index`, not extrapolated here.
- prepare-session: one transient network failure ("Failed to connect to github.com port 443") interrupted the next.js broad fill after
  the first 10,000 ids; a re-run of the idempotent fill completed it.
- prepare-session: next.js's `FETCH_HEAD` (present from the research) is untouched by the fill (`--no-write-fetch-head`); `fill` creates
  one `.rev` file per pack in addition to `.pack`, `.idx` and `.promisor`.
- prepare-session: first-run timings are lower than the repeats because the first change is the smallest of each repository, not because of
  caching; "first run" here is not a cold-cache figure.

---

## Session Notes

### Flight Director Notes

- 2026-12-13: Flight set in-flight on branch `flight/01-alignment`. Crew phase file
  `.flightops/agent-crews/leg-execution.md` loaded; it is well formed (Developer: Sonnet,
  Reviewer: Sonnet).
- 2026-12-13: Leg 1 `build-sketch` designed. **Risk tier: high.** The leg is additive and outside
  the package, but it carries a security-sensitive surface. It reads untrusted clone content and
  must guarantee no network and no writes to clones on the query path. It also refactors
  research code that cannot be imported, where a quiet mistake would mislead the session. A
  Developer design review runs before implementation.
- 2026-12-13: Leg 1 design review (Developer): **approve with changes**. Applied:
  - AC7 parity redefined: a separate oracle importing the unmodified research modules through
    their own argv shim, the SP slice copied out of `evaluate()`, at least three qualifying
    commits, the top 20 integer ranks identical;
  - BM25 over distinct content keys, with terms iterated in sorted order;
  - the vector key includes the path;
  - rust groups embed the `.rs` blob only, mirroring the research;
  - `--no-renames`; no blob size cap;
  - the git helper checks every return code; preflight uses `rev-list --missing=print`;
  - two diff readers named; fusion over fractional ranks;
  - AC2(b) setup made explicit; more edge cases; `--no-textconv`;
  - the-one broad build may use the GPU.

  The leg is kept as one leg, ordered in two phases (offline core and keyword path, then
  embeddings), with a progress note between them. The flight's DD3 wording is corrected: only
  the-one's replay clone is complete; the other five are shallow and blobless.

  **No second review:** every change applies the reviewer's own prescribed fix, and no new design
  was introduced.

- 2026-12-13: Leg 1 `build-sketch` **landed** (Developer [LAND:leg]). Results:
  - 31 sketch tests pass;
  - keyword-only SP matches the research oracle exactly (all 253 ranks) on four qualifying
    the-one commits;
  - the clones are untouched.

  Not committed yet: per the workflow, the review and commit come at flight end, after Leg 2.
- 2026-12-13: Leg 2 `prepare-session` designed.
  - **Risk tier: high.** It deliberately writes into doodlebug's own replay clones (network
    fills), adds the only network-capable sketch code (`fill`), and builds the blinded
    agent-taste workspaces. A Developer design review runs before implementation.
  - **Choice made:** the agent-taste repositories are fetched fresh from the public upstream at
    depth 2 rather than cloned from the replay clones. That is simpler, carries no later
    history, and leaves the replay clones out of it. This replaces DD7's "fill blobs first, then
    clone"; the goal (blind, offline after preparation) is unchanged.
- 2026-12-13: Leg 2 design review (Developer): **approve with changes**.
  - Probes found `mb` and `sha` present for all 215 real-CI cases, so the fill is blobs only.
  - Fixes are recorded in the leg as binding "Amendments from Design Review":
    - case data split into `changes.json` (revisions) and `oracle.json` (failures, session
      only);
    - the fill uses git's lazy-fetch form, with noop negotiation and gc, maintenance and
      commit-graph locks, and its fence is enforced and tested in code;
    - tier is built before broad, with a build budget and restartable phases;
    - AC6 re-ranks through the sketch's own modules in a temporary directory;
    - bench has timeouts;
    - the range syntax is strict;
    - the snapshot covers more files;
    - agent repositories fetch `mb` and `sha` separately at depth 1;
    - the workspace sketch is a stripped copy, the audit is scoped by directory, and the
      residual sandbox risk is recorded.

  **No second review:** every change applies the reviewer's prescribed fix.
- 2026-12-13: Leg 2 `prepare-session` **landed** (Developer [LAND:leg]).
- 2026-12-13: Flight review (Reviewer, legs 1–2): **[HANDOFF:confirmed]**.
  - No blocking issues; the sketch's 61 tests and the root checks pass.
  - The safety contract was verified: guard, git flags, the `fill` fence, no clone code run,
    no remote model code, no eval reads, workspace stripping.
  - One non-blocking nit fixed at commit: the README now notes that `fill.py`'s git calls are
    the deliberate exception to the lazy-fetch and lock protections.

  Legs 1–2 are marked completed and committed. Leg 3 (`alignment-session`) is interactive with
  the owner and follows.
- 2026-12-13, **Leg 3 S1 (owner decision): the output is input to the agent.** The product
  returns JSON: an ordered list of tests, cut to a budget, with detail and scoring per test
  (ranks, matched terms, passage, score). Printing a human-readable list in a log is up to the
  operator or agent, not doodlebug.
- 2026-12-13, **Leg 3 S2 (owner decision): the default is keyword + semantic.** It gets better
  over time; the operator can opt into keyword-only (or other modes) either way.
  - Evidence shown (real-CI failures, 8 changes per repository, anecdote):
    - semantic helped on discourse;
    - semantic was mixed or worse than keyword-only on grafana;
    - nothing ranked next.js well.
  - Query shape: B (per-file pieces) stays provisional. A was as good or better on grafana and
    worse on discourse and next.js. Flight 3's benchmark settles A against B on the full case
    set.
- 2026-12-13, **Leg 3 S3 (owner decision): rank everything as a capability, but the value is in
  the expensive tests.**
  - The owner's reasoning: unit tests are fast and rarely need filtering (5,000 unit tests run
    asynchronously in 5–10 minutes). Browser and end-to-end tests are the bottleneck in an
    AI-driven world with fewer humans testing functionality, and that is where selection pays.
  - Evidence shown: in broad scope, unit tests (`insecure_exchanger.go` →
    `insecure_exchanger_test.go`) take the top ranks and push the expensive tests out of small
    budgets.
- 2026-12-13, **Leg 3 S3 (owner decision): configuration and state.** The owner's framing:
  - **The project's configuration says where the tests live** (and so what doodlebug reads and
    processes), rather than doodlebug guessing.
  - **doodlebug is as stateless as possible.** Test results live in the project's repository,
    not with the tool; the operator chooses whether to commit them.
  - **doodlebug does not run tests.** It finds the right tests; producing results is the
    operator's side.
  - Discussed, not yet settled:
    - **Inputs as files:** a config, a test inventory with classes or cost, and run results in
      a defined JSON format, possibly with converters from JUnit XML and runner list outputs;
    - **test ids:** a file plus an optional case;
    - **selection bias:** results should say whether a run was selected or full.
- 2026-12-13, **Leg 3 S3 (owner direction): the model lives in its own place, not in the
  project.**
  - The learned model ("the LLM file") can get large, and operators will not want it in their
    project repository.
  - The owner foresees a model trained across projects, in a distributed system, so that likely
    failures can be found in upstream and downstream projects.
  - So the model is central, in its own repository, and is reached through configuration. The
    app itself stays stateless as long as a separately hosted model is supported.
- 2026-12-13, **Leg 3 S3 closed (owner agreed).**
  - Mission updated: the criterion is reworded to "Find tests from the project's
    configuration", with expensive tests ranked by default, everything ranked on request, and
    test ids as a file plus an optional case.
  - New constraint "Stateless apart from caches".
  - Training, learning from results and cross-project models are out of scope for mission 01,
    but the owner states they are an important part of the product.
  - `docs/working-notes.md` has a new 2026-12-13 entry.
- 2026-12-13, **Leg 3 S4 (owner decision): inputs and the no-code rule.**
  - **Inputs:** a change (commit, range or diff), free text, a change plus text, and several
    queries in one session. An agent mixes them as it likes.
  - **No-code changes:** the agent probably would not call doodlebug at all for a no-code change
    such as a dependency bump. If it does, doodlebug cannot tell without more context; it is
    only being queried. So it answers honestly that there is no basis to rank, and says why. It
    adds no smoke set and no full-run advice; the agent decides.
- 2026-12-13, **Leg 3 S4 (owner restatement): "we're just a search tool: give me the tests for
  (search query)".** The core contract is a single operation: a query in, tests out.
  - A diff, a commit range or free text are all just forms of the query.
  - No other behaviour (running tests, advising full runs, smoke sets) belongs in the product.
- 2026-12-13, **S5 agent-taste mechanism.** Blinding is enforced by permissions, not only by
  audit.
  - Each run is a headless `claude -p` (Sonnet), started with its working directory set to the
    workspace, outside the doodlebug tree. No project `CLAUDE.md` is loaded; only the user-global
    one, which is a note about snapshot files.
  - Settings: `--setting-sources local` and `--strict-mcp-config` (no MCP servers). Only
    `Bash(./run.sh:*)` and `Bash(git:*)` are allowlisted, and WebFetch, WebSearch and Agent are
    disallowed.
  - **Smoke test:** an out-of-workspace Read was denied in headless mode, and an in-workspace
    Read was allowed. The first smoke test had allowlisted `Read` globally, which let it read
    outside the workspace; that was removed.
- 2026-12-13, **Leg 3 S4 revised (owner): doodlebug does not know what the code changes are.**
  The agent is expected to send appropriate search queries.
  - This supersedes the S4 input list ("a change, free text, a change plus text"). The product's
    input is the agent's query.
  - doodlebug reads the repository to build its index, but it is not handed a change or a diff to
    interpret. Whatever the agent sends (words, identifiers, file paths, or pasted diff text if
    it chooses) is query text.
  - The sketch's `--commit` and `--range` modes remain as research tools and for the benchmark's
    one-shot baseline. They are not the product interface.
- 2026-12-13, **Leg 3 S5: agent taste. Anecdote, N=3, no score claimed.**
  - Setup: three headless Sonnet runs, about 5–6 turns and about $0.07 each.
  - **Audit:** no tool call touched a doodlebug path, `eval/`, the oracle or research notes. The
    only denials were pipes into `python3`, which is not allowlisted.
  - **Results:**
    - **next.js (r05):** queries were the range plus one text query ("hot reloader app route
      handler error HMR dev overlay"). The pick was 10 files; the known failure
      (`test/development/skip-dev-overlay/index.test.ts`) was not picked.
    - **grafana (r06):** queries were the range plus one text query ("plugin backend
      authentication token exchange ..."). The agent judged the text query better than the
      range ranking. The known failure (`e2e-playwright/journey-tracking/search-to-resource.spec.ts`)
      was not picked.
    - **discourse (r05):** queries were the range plus one text query. The known failure
      (`plugins/chat/spec/system/plugin_admin_interface_compatibility_spec.rb`) was not picked.
  - **What the agents asked for:**
    - test files the change itself edits, ranked at the top;
    - a filter to browser and e2e tests;
    - a one-line explanation per result of how it relates to the change;
    - compact output (path and score);
    - no progress-bar noise on stderr;
    - a dependency or coverage signal (Go backend changes to the e2e tests that exercise them).
  - **Caveats:**
    - The task prompt pointed agents at `--range`, which predates the owner's "agent sends
      queries" decision. Flight 4 should give agents the query-only interface.
    - The three failures look loosely related to their changes (possibly broad or flaky), and
      the cases are public, so the agent's model may have seen them in training.
- 2026-12-13, **Leg 3 S6: workflow diagram published** for the owner's review (private artifact
  "doodlebug workflow", https://claude.ai/artifact/UhxN9H3WZf8AjRLT7X2pve).
  - It shows the steps: set up, warm the index, before the test run, test run, after the test
    run, learn (later).
  - Recommendations pending the owner's answer:
    - the cache is per-user and content-addressed, shared by all worktrees, with a shared tier
      later;
    - refresh is incremental inside every query, within a time budget, with a keyword-only
      fallback that says so.
- 2026-12-13, **Leg 3 S6 (owner decision): pin the model.**
  - The project's committed config names the model source and an exact revision (a commit in the
    model's own repository).
  - Updating it is an ordinary, reviewable edit by a person or a bot, never by doodlebug. With
    that, the project's commit hash pins code, tests and model together.
  - The cache key (content, path, model revision) is internal to the cache and is not in the
    config.
- 2026-12-13, **Leg 3 S6 (owner decision): cache and deployment.**
  - **Mission 1 is local-first:**
    - a developer's workstation, which is the owner's personal use case;
    - containers and CI, with a cache that can be mounted, restored or synced;
    - a content-addressed per-user cache, shared by all worktrees and clones, that can be moved
      by config.
  - **Enterprise (later):** doodlebug probably runs as a service the team stands up, over the same
    content-addressed cache with a shared tier.
    - Consequence to resolve then: the "offline at selection time" rule is written for a local
      tool, and an agent calling a hosted service makes a network call by definition.
    - A local warm process keeps the rule intact.
- 2026-12-13, **Leg 3 S6 (owner decision): answer anyway when the index is incomplete.**
  - Refresh is incremental inside every query, within a time budget.
  - Tests without vectors rank on keywords only, and the JSON reports how many and hints
    `dbug index`. With no index at all, the whole answer is keyword-only and says so.
  - A query never blocks for a cold build.
- 2026-12-13, **Leg 3 S6 (owner decisions): results and training.**
  - **Two flows.**
    - *Selection* is getting the tests to run: queries, on any branch, at any time.
    - *Training* is submitting test results to the model: from exactly one branch, main, so
      the model learns only after code and new tests merge. The owner judges the lag
      acceptable.
  - **The agent runs all of its own new and changed tests.** doodlebug ranks the merged corpus
    for the rest of the budget.
  - **Branch failures are THE training data** (owner: absolutely critical).
  - **The training unit is the merged change (the squash commit), not individual branch
    commits.** Operators will not keep one run per commit, and squash merges are common. Labels:
    - **(a) free, from main's history:** the tests added or edited with the code in the merged
      change. With TDD these are the tests written to fail first, likely exceptional training
      data;
    - **(b) recorded:** existing tests that failed at any point during the PR, keyed by
      PR/branch, not commit.
  - **record only, no collect step.** After each CI run, a results file per run, keyed by
    PR/branch, lists:
    - the failed tests, with retries and duration;
    - an agent-set tag from {`real`, `flaky`, `broken_base`, `infra`}, defaulting to
      `unknown`, with a one-line reason.

    The trainer links squash commits to records through the PR number, and trusts a tag more
    when the recorded evidence agrees: a `flaky` tag is *verified* when a rerun passed on the
    same code, and *claimed* otherwise.
  - **Tag uses:**
    - `real` becomes a selection label;
    - `flaky` is excluded from selection training and feeds a flake model;
    - `broken_base` and `infra` are dropped.
  - **doodlebug writes files only.** The operator's CI stores and commits them; doodlebug needs
    no git write access.
  - **Recommended but not explicitly decided:** main runs the full expensive suite periodically,
    so that the labels are not limited to tests that were selected.
  - **Superseded in this session:** results attached per commit, git notes, unique run refs, and
    the merge-time `collect` step.
- 2026-12-13, **Leg 3 S6 (owner decision): build `record` in mission 1.**
  - **Scope:**
    - read the runner's output (JUnit XML first) and write one results file per CI run, keyed
      by PR/branch;
    - add or change an agent tag with a reason after triage;
    - a documented storage recipe, with a GitHub Actions example.
  - **Out of scope:** git writes, linking records to squash commits, flake analysis, training.
  - Flight 3's benchmark should express the real-CI cases as record files. The mission's
    out-of-scope note is updated.
- 2026-12-13, **Leg 3 S6 (owner decision): training on main, per merged commit; full runs are not
  ours.**
  - Training consumes main one merged commit at a time. Under squash merges, one main commit is
    one PR and one example.
  - Whether main runs the full suite is the operator's concern, not doodlebug's. This withdraws
    the earlier "recommended periodic full run".
  - A failure on main leads to a new fix branch. Its runs are recorded, and on merge it becomes
    another training example labelled with that test.
  - Culprit finding is out of scope.
- 2026-12-13, **Leg 3 S6 (owner correction): failures on main.**
  - On the fix branch the agent triages and tags the failure as usual.
  - The main commit that broke the test is known, since main is stable. The record names it, so
    the trainer gets the breaking commit paired with that test (a selection miss, the strongest
    label), as well as the fix commit.
  - Identifying the breaking commit is the agent's or operator's job; doodlebug records it. This
    supersedes "culprit finding is out of scope" in the previous entry.
- 2026-12-13, **Leg 3 completed (S1–S7).**
  - `docs/interface.md` was written by a Developer from the session decisions, with one timing
    line corrected by the Flight Director, and the owner agreed it ("I think we nailed it").
  - Docs brought in line so the design does not revert:
    - `CLAUDE.md` ("What this is", the offline rule wording);
    - `README.md`;
    - a superseded banner on `docs/framing.md`;
    - `mission.md`: criterion reworded to "Answer an agent's queries", three open questions
      resolved, the speed question updated with measurements, `record` added to scope;
    - a pointer in `docs/working-notes.md`.
  - Carried to Flight 2: the descriptions in `pyproject.toml` and the help text in
    `src/doodlebug/cli.py` still say "pick the expensive tests that matter for a change"
    (source, not edited by the Flight Director).
  - Checks: ruff check, ruff format --check and pytest pass.
- 2026-12-13, **Flight landed.** All three legs completed. The interactive leg had no code
  changes, so there is no separate code review: the sketch was reviewed at the end of Legs 1–2
  ([HANDOFF:confirmed]). [COMPLETE:flight]
- 2026-12-13, **Debrief written; flight completed.**
  - Debrief: `flight-debrief.md`.
  - The debrief Architect found contradictions left in `mission.md`, all fixed: the outcome, the
    stateless constraint vs `record`, "tests and code", refresh wording, the unmeasured-cost
    note, and the flight list.
  - Flight checklists and summary updated, and the README marks `record` as planned.
