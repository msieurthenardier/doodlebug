# Flight Debrief: Index and query

**Date**: 2026-12-14
**Flight**: [Index and query](flight.md)
**Status**: landed
**Duration**: 2026-12-13 - 2026-12-14
**Legs Completed**: 4 of 4 (Leg 4, the hands-on session, was optional and was run)
**Plugin version**: mission-control 1.2.6

Inputs: the flight log (ground truth), a Developer debrief interview (code, tests, metrics), an
Architect debrief design review, and the owner's answers to two questions.

## Outcome Assessment

### Objectives Achieved

Flight 2 built doodlebug's library and CLI: `doodlebug.toml`, test discovery in the working tree
and at a commit (`--rev`, including bare and blobless clones), a per-user content-addressed
SQLite cache, the research's keyword ranking (BM25, path words, RRF) fused with a pinned local
embedding model, refresh inside each query within a time budget, JSON output with reasons and
budgets, `dbug index`, `status`, `init` and `model fetch`, and the library call
`doodlebug.search`.

- **Speed on rust (20,928 tests, network blocked, 20-thread CPU, N = 50 per cell):** fused p95
  4.55 s (text) and 5.82 s (diff) fully indexed; 7.62 s and 9.03 s with 39 tests to re-embed.
  All four cells under 10 s. A branch about 2,900 tests from the index (stress row, N = 20,
  not a criterion cell) went from p50 10.94 s to 7.64 s after the refresh-budget fix. The four
  criterion cells were not re-measured after that fix; the fix only stops work earlier, which
  is reasoned, not measured.
- **Agreement with the research:** on rust, 0 keyword-score mismatches at 1e-5 once three known
  input differences are set aside (the `rustc` stop word, the binary-file rule, ties); fused
  Spearman 0.90–0.98 on 9 real diffs over 5 trees. On grafana and discourse, 0 mismatches and
  fused Spearman about 0.9995, on synthetic diffs only (no real diff is readable offline).
- **The hands-on session** (owner present) checked answers on the-one, grafana and rust and
  added four changes, each reviewed and committed separately: query terms that matched no test
  (H1), literals as quoted text in the JSON (H2), automatic background indexing, off by default
  (H3), and `dbug init` printing an annotated example instead of guessing (H4). The owner
  judged the answers "look right" (the-one PR #168, 9 of the top 10 were tests the PR changed,
  against about 5 by chance) and "looks good" (rust).
- **First full rust vector build:** 57 min 16 s on CPU (44,667 chunks, 13.6 chunks/s, 713 MB
  peak RSS). Later trees: 0.4 s to 6 min.

### Mission Criteria Advanced

| Criterion | Flight 2 |
|-----------|----------|
| Build an index | Met: `dbug index`; no tracked file changed. |
| Find tests from the project's configuration | Met, reworded by the owner: the operator writes the globs; `dbug init` gives an annotated example (H4). Mission text annotated. |
| Refresh the index cheaply | Met: per-query refresh in a 3 s budget; incremental and cold rankings identical on the fixture; early answers say which tests ranked on keywords only. |
| Answer an agent's queries | Met: text or diff in, ranked tests with reasons, budgets, CLI JSON and library call. |
| Answer fast and offline | Met as measured on one machine (above). The mission's note to tighten 10 s after Flight 2 is left to the mission debrief; numbers recorded in the mission. Cold page cache and a laptop CPU not measured. |
| Combine meaning and keywords by default | Met for an install with the `semantic` extra; a plain install answers keyword-only and says so (owner-confirmed annotation). |
| Describe the tool as built | Partly: README, `CLAUDE.md` and `docs/interface.md` read line by line at landing; the results section of the interface doc is still design-stage (Flight 3). |

Mission success criteria are left unticked for the mission debrief, as with Flight 1.

## What Went Well

- **Measure-first protocol.** DD10's speed protocol was written into Leg 3 before any run;
  cells were run in blocks with N reported; the stress row was kept separate. It is the stress
  row that exposed the refresh-budget defect.
- **Design reviews caught real problems before code.** Planning reviews found the bare,
  blobless clones (hence `--rev`, DD12) and the guard placement (DD13). Leg 1's review found
  that `ls-tree` has no glob support and that `--batch-check` aborts on an absent blob; Leg 2's
  found the frozen Hugging Face cache path and a vacuous batch test; H3's two reviews found
  three high-severity issues (a build silently degrading into a throwaway overlay, a
  spawn/lock race, spawning into an unwritable cache) and a parent fd leak.
- **Content addressing paid off twice.** Per-query BM25 statistics in SQL needed no snapshot
  (DD5's fallback never triggered once postings were sorted before insert: cold rust index
  13–15 s → 4–6 s), and H3's background child and the foreground query share one cache with
  only `INSERT OR IGNORE`.
- **Determinism settled by measurement, then made structural.** Batched encoding changed fp16
  bytes in 18–33 of every 24–40 rows; batch 1 costs 0.86–1.19× and is enforced by a forward-spy
  test, since the tiny model cannot show the effect.
- **The owner's hands-on judgement changed the product for the better.** The "unmatched terms"
  note came straight out of a query whose key word had no tests; dropping the guessed starter
  came from seeing it match `conftest.py`. The owner considers the session the right place for
  H3 ("Right place") and reported no friction in pace or detail ("Nothing in particular").
- **Checkpoint commits within the hands-on leg** (one per reviewed change) kept every change
  recoverable and reviewable on its own.

## What Could Be Improved

### Process

- **No flight-wide review after Leg 4.** Legs 1–3 had a flight-wide Reviewer and a re-review;
  Leg 4's four changes and the close-out were each reviewed on their own, but no Reviewer has
  read the whole Leg 4 diff (`ce79357..77bf3a0`) as one change. H3 touches the cache, engine
  and CLI that Legs 1–3 were reviewed on. Recommended before merge (Action Items).
- **A budgeted loop had no stated bound.** DD6 said the refresh "counts embedding new blobs
  only" but did not state that the refresh path must be O(budget), independent of the backlog.
  Leg 2's tests used a handful of units, so the O(backlog) read-and-chunk loop survived design
  review, implementation review and the first flight review; only Leg 3's stress row found it
  (6.4 s of refresh against 3 s).
- **A planning estimate went into a design decision unchecked.** DD10 carried Flight 1's
  "roughly 2–35 minutes" build time, a GPU figure; Leg 3's design review re-estimated 1.5–2 h
  and the CPU build took 57 min.
- **A predictable prerequisite gap was handled as an anomaly.** The research clones hold only
  test blobs, so product-code diffs are unreadable offline for 39 of 49 rust changes and all
  grafana and discourse changes. This followed from the blobless finding at planning; it cost a
  25-minute candidate scan and forced synthetic diffs for two repositories.

### Technical

- **`engine.py` is the hot spot:** 946 lines, 43 functions; `search` alone is 181 lines,
  `_semantic_pass` 93, `_refresh_vectors` 84. Notes are slot-ordered strings, so every feature
  (H1, H3) adds a position-sensitive note and a test update; Flight 3 will add more.
- **Small duplication:** `DOODLEBUG_CONFIG` resolution exists in both `config.py` (~line 218)
  and `engine.py` (~line 930); the git-fallback `except (NotAvailableOffline, GitError)`
  pattern repeats (~lines 315, 382, 473, 933); a broad exception tuple around model load
  (~line 366) has no comment saying why.
- **Contract drift risk:** `doodlebug.query/1` gained additive keys (H1, H3) and H2 changed a
  field's rendering without a bump because no outside reader existed. That precedent will not
  hold once Flight 3's records are written by CI and read by later versions.
- **Cache growth:** no eviction; one rust tree is about 103 MB. Flight 4's many trees multiply
  it. Vector byte-identity holds per machine and torch thread default (recorded in DD6); the
  key carries device and dtype, not thread count or torch version, which matters only if a
  cache is shared across machines.
- **Rule wording vs `background.py`:** `CLAUDE.md` says the library never patches `socket`; the
  H3 spec added "the library never starts a process". `background.py` lives in the package and
  starts a detached `dbug index`, but only when the CLI passes its hook; `doodlebug.search`
  defaults to none. The rule as written holds; the wording should say so explicitly.
- **`NONCODE_SEG` contains `spec`,** so a diff under a `spec/` directory of product code
  returns `no_query`. A ranking-input question for Flight 4, not a fix here.

### Documentation

- `flight.md` design decisions were refined by legs through in-line "(Refined in …)"
  annotations; a reader must follow pointers to the leg files to see what was built. For later
  flights, update the decision text itself and keep the original as a dated note.
- `docs/interface.md`'s results section is still design-stage; Flight 3 owns it.

## Deviations and Lessons Learned

| Deviation | Reason | Standardize? |
|-----------|--------|--------------|
| `group = "stem"` became per-entry `siblings` and `exclude` (Leg 1) | Siblings do not match the owner globs; rust needs `.stderr`/`.stdout` joined | yes (done) |
| `--rev` reads use `diff-tree` against the empty tree, not `ls-tree` | `ls-tree` rejects `:(glob)` pathspecs | yes (done) |
| Blob presence from one `cat-file --batch-all-objects` call | Probing an absent blob costs about 15 s and `--batch-check` aborts | yes (done) |
| Binary files (NUL in first 8 KB) contribute no terms | Found as an expected difference in Leg 3's comparison | yes; Flight 4 states whether it matters |
| Refresh budget made to bound all refresh work (flight review) | Stress row: 6.4 s refresh against 3 s | yes: every budgeted loop states its bound |
| Comparison on synthetic diffs for grafana and discourse | No real diff readable offline | no; Flight 4 needs readable parent trees |
| `dbug init` no longer guesses (H4) | Owner: operators write their own globs; the guess caught helper files | yes (done) |
| Automatic background indexing added in the hands-on leg (H3) | Owner, after watching a 116 s `dbug index`; off by default | owner: right place; see Methodology Observations |
| String literals rendered as quoted text, no schema bump (H2) | Internal `L:` key leaked; no outside reader yet | no: Flight 3 sets a compatibility rule |
| Torch thread count not pinned; DD6 annotated | Pinning is process-wide; byte-identity holds per machine and thread default | yes (recorded) |

## Key Learnings

- **Budgets need complexity bounds, and backlog-sized tests.** A time budget is only as good as
  the slowest loop it does not cover. State "O(budget), independent of backlog" in the design
  and test with a backlog far larger than the budget.
- **Measure the stress case, not only the benign one.** The refresh-active cell (39 tests)
  passed comfortably; the defect lived in the far-branch case a design review asked for as a
  separate row.
- **The model load is the floor.** Warm rust queries are 4.4–4.5 s p50, of which model load is
  about 1.9 s. The refresh-active diff cell has about 1 s of margin at p95; a slower CPU or a
  cold page cache could cross 10 s. A resident process would remove the floor but contradicts
  "fresh command"; not worth doing without data.
- **Flight 5 must provision the cache explicitly.** A blind agent in a fresh clone meets state
  `none` (keyword-only) or `partial` (3 s of embedding per query; rust would take hours of
  queries to complete). Some agent sandboxes kill child processes at the end of a call, so
  automatic indexing cannot be relied on there. Pre-building and copying a snapshot
  (`wal_checkpoint` plus `VACUUM INTO`, as Leg 3 did) works; the choice changes what is measured
  and belongs in the protocol.
- **Flight 4 must budget builds per repository,** ordered by tree similarity, with a dedicated
  `DOODLEBUG_CACHE` per run, and decide whether rust is scored or only timed.
- **Flight 3 must align ids and set compatibility rules:** results name the group's owner path
  (`foo.rs`, never `foo.stderr`); decide the JUnit case → file mapping and whether `case` is
  ever filled; give records their own schema id with an explicit additive-key policy; never
  put labels in the cache; carry the base commit and tree a replay needs.
- **Patterns worth reusing:** a pure decision function with injected clock, lock and spawner,
  tested as a table (`background.decide`); a parent-held `flock` handed to the child so a dead
  child frees it, and "running" decided by the lock alone; dedicated caches and snapshots for
  evaluation runs.

## Methodology Observations

1. **Optional hands-on leg had no scope limit** (`/mission-control:agentic-workflow`, Phase 2b,
   interactive legs; plugin 1.2.6). The fix-vs-feature gate worked as written: the Flight
   Director classed H1 and H3 as features and ran design reviews before code. But H3 grew to a
   new 387-line module, 16 + 8 spec points, two design-review cycles, 25 tests and a blocking
   implementation finding, all inside "Leg 4", whose status stayed `in-flight` across five
   commits. Expected: either explicit guidance that a feature-class HAT change with design
   review becomes its own leg (leg file, review, and a flight-wide review after it), or
   explicit endorsement of building it inline. Cost: no flight-wide review of Leg 4 as a whole
   (see Process). The owner's view, asked directly: the session was the right place for it. The
   Architect's view: the right call to build, the wrong container. Recorded both; not judged.
2. **Flight-wide review happens once, before the interactive leg** (`agentic-workflow`, Phase
   2d then 2b; 1.2.6). Phase 2d reviews and commits after the last autonomous leg; the HAT's
   inline changes are then reviewed per change. When a HAT adds substantial code, nothing in
   the workflow triggers a second flight-wide pass before landing. Cost here: a gap the debrief
   had to flag rather than one the workflow closed.
3. **Design-review limit reached with a defect still to find** (`agentic-workflow`, Phase 2a
   max 2 cycles, applied to H3; 1.2.6). Both cycles found real issues; the implementation
   Reviewer still found a blocking one (`_prune` could unlink a held lock). The limit did what
   it should (moved on to code, where the bug was found); recorded as evidence that review
   depth did not predict where the bug was.
4. **Leg-revised decisions left as annotations** (`/mission-control:flight` and
   `agentic-workflow` 2a; 1.2.6). The skills say not to rewrite artifacts in place and to
   preserve the original framing; following that, DD2, DD6 and DD12 carry "(Refined in …)"
   annotations that disagree with the built behaviour until the pointer is followed. Cost:
   reader effort at the close-out and in this debrief; no rework.
5. **Recon and prerequisites did not ask "can each acceptance check read its inputs?"**
   (`/mission-control:flight`, Phase 4 apparatus premise audit; 1.2.6). The flight skill asks
   to audit an apparatus on both act and observe axes; the comparison criterion's input (real
   diffs readable offline) was not audited, though the blobless clones were known. Cost: a
   25-minute scan and synthetic diffs for two of three comparison repositories.

## Recommendations

1. **Run a flight-wide Reviewer pass over Leg 4 (`ce79357..77bf3a0`) before merging.** H3
   touches the cache, engine and CLI that Legs 1–3 were reviewed on; no reviewer has read the
   combined change.
2. **Split `engine.py` and give notes a structured form before Flight 3 adds features.**
   Separate the query pipeline, refresh and status from JSON and note rendering; derive note
   prose from structured notes so slot order is data, not string position.
3. **Make "state the bound of every budgeted loop, and test with a backlog larger than the
   budget" a design-review checklist item** for Flights 3–5 (and a Reviewer prompt line).
4. **Write cache provisioning into Flight 5's protocol and build budgeting into Flight 4's
   plan**, using Leg 3's snapshot method; do not rely on automatic indexing in agent sandboxes.
5. **In Flight 3, set the record schema's id, its compatibility rule, and the id mapping** (the
   group's owner path; JUnit case → file) before writing `dbug record`.

## Action Items

- [x] Flight-wide review of Leg 4's diff before merge (Recommendation 1): confirmed, one
  medium finding fixed (a clean build with no progress now cools down) and re-reviewed.
- [x] Single-source `DOODLEBUG_CONFIG` resolution (`config.py` and `engine.py`) — squawk
  [0001](../../../../squawks/0001-single-source-config-lookup.md).
- [x] Trim `test_cli_index_status_query_offline_with_empty_stderr` (7.9 s, a quarter of the
  fast suite) by sharing one indexed project across its subprocess calls, keeping it the only
  end-to-end offline-guard check — squawk [0002](../../../../squawks/0002-trim-cli-offline-test.md).
- [x] State in `CLAUDE.md` that `background.py` is the one place the package starts a process,
  only when the CLI passes its hook (`doodlebug.search` never does) — squawk [0003](../../../../squawks/0003-claude-md-process-rule.md).
- [ ] Before Flight 3: split `engine.py`, structured notes (Recommendation 2).
- [ ] Mission debrief: decide whether to tighten the 10 s criterion (numbers in the mission).
- [ ] Flight 4: revisit `NONCODE_SEG`'s `spec`, the binary-file rule's effect, the default
  query shape, and the 3 s refresh budget (no sweep was run).

## Test Metrics

- **Fast suite** (`uv run pytest -m "not slow"`): 137 passed, 0 failed, 0 skipped (2
  deselected), 27.5–33.4 s wall over three runs, no flakes. By file: `test_semantic` 38,
  `test_query` 26, `test_discover` 17, `test_background` 15, `test_keyword` 10, `test_config`
  8, `test_speed` 3, `test_cli` 2, `test_guard` 2 (with the slow ones: 139).
- **Slow suite** (`-m slow`, the real model, cached locally; skip elsewhere): 2 passed,
  3.4–4.4 s.
- **Ruff:** check clean; 57 files formatted.
- **Against Flight 1's baseline:** the root suite went from 2 placeholder tests in 0.15 s to 139
  tests in about 31 s. The sketch suite (61 tests, about 20 s) was deleted with the sketch;
  its ground is covered by the new suite except parity with the sketch, which Leg 3's one-off
  comparison replaced. 2.3× the sketch suite's tests for about 1.5× its time.
- **Where the time goes:** `test_cli_index_status_query_offline_with_empty_stderr` 7.9 s (three
  real subprocesses importing torch; earns its cost as the only end-to-end offline-guard and
  empty-stderr check); `test_real_detached_build_completes` 3.4 s (the only proof of the lock
  handover); `test_notes_and_json_for_each_background_state` 2.5 s setup (tiny-model build);
  `test_summary_cells_and_n` 2.2 s; everything else ≤ 0.7 s. Within the flight the fast suite
  went 76 tests / 6.5 s (Leg 1) → 101 / 21 s (Leg 2) → 111 / 25 s (after H1) → 138 / 53 s
  (H3 as first built) → 138 / 32 s (after H3's review fixes) → 137 / 31 s (landing).
- **Redundancy:** none found in the new suite; one duplicate help test removed in the flight
  review. Mild overlap between `test_query`'s CLI tests and `test_semantic`'s subprocess test,
  which alone checks the offline guard.
