# Leg: prepare-session

**Status**: completed
**Flight**: [Alignment](../flight.md)

## Objective

Make the alignment session ready to run offline:

- choose about ten changes per repository and make every one fully available offline (filling
  missing objects once);
- pre-build the indexes;
- prepare up to three blind agent-taste workspaces;
- measure query timings with an outer clock and CPU build throughput;
- check that GPU-built vectors agree with CPU ones;
- prove that queries leave the clones untouched.

## Context

- Flight decisions: DD3 (one object source, deliberate one-time fill, offline queries), DD4
  (timing method, GPU build environment, agreement check), DD5 (two scopes), DD7 (agent-taste
  isolation), DD9 (cache keys). Read `../flight.md`, then the flight log's `build-sketch`
  entry, which is the ground truth for what the sketch does.
- **What Leg 1 left:**
  - The sketch is in `docs/research_notes/Alignment sketch/`: `sketch.py`, `guard.py`,
    `rules.py`, `rank.py`, `emb.py`, `tests/`, a CPU env, and a GPU env in `gpu-build/`.
  - It has 31 passing tests, and keyword-only SP matches the research exactly on the-one.
  - Commands: `index` (`--repo --key --scope --rev --device --keyword-only --data`), `query`
    (`--commit | --diff --at | --text --at`, `--budget --shape --keyword-only --json --explain
    --vectors --passages --threads --data`) and `preflight` (`--commit ... --json`). The data
    directory comes from `--data`, or `SKETCH_DATA`, defaulting to `data/sketch/`.
  - the-one's tier and broad indexes are already built.
- **Leg 1 data points:**
  - the-one tier CPU build: 3,087 tokens/s (encode only, 10 threads, fp32).
  - the-one GPU build: 112k tokens/s (bf16).
  - Fresh-command query totals on the-one (one warm run each): B 4.5 s, A 3.2 s, text 2.5 s,
    keyword-only 0.15 s. Imports and model load take about 2.3 s of each.
- **Clone state (verified at design):**
  - `workspaces/replay/the-one` is complete.
  - `calcom`, `grafana`, `discourse`, `nextjs` and `rust` are shallow and blobless (40–250 MB
    each). Their HEADs date from 2026-11-13 (calcom) to 2026-12-11, with 9.8k–74k commits
    reachable.
  - Leg 1's preflight on nextjs HEAD found 9 of 2,667 tier blobs missing, so most tier blobs are
    already present from the research. The broad scope, PR heads and rust will need more.
  - Disk: 724 GB free.
- **Real-CI cases:**
  - Files: `eval/cases/real-ci/{nextjs,grafana,discourse}.cases.json` (dicts with
    `cases`: 35, 98 and 82).
  - Fields per case: `key`, `pr`, `sha` (PR head), `mb` (merge base), `mb_date`, `code`
    (changed code files), `pr_tests`, `tests` (the confirmed failing tests), `confirmed`,
    `run_url`.
  - The change for a case is `mb..sha`: a PR may hold several commits, so it is not "the commit
    against its parent".
  - **Only the Flight Director's preparation and the session may read these files.** The sketch
    never does, and agent-taste workspaces never contain them.

## Inputs

- Leg 1 landed (uncommitted; this leg's changes join the same flight commit).
- The sketch's CPU and GPU environments are synced.
- Network is available for the fills and the agent-taste workspace fetches. Queries and timing
  runs stay offline.
- The GPU (RTX 4060 Laptop, 8 GB) is free.

## Outputs

- **Sketch additions** (small, tested):
  - `query --range BASE..HEAD`: the change is `git diff BASE HEAD`, and the index is BASE's
    tree. It covers the real-CI cases and the mission's "commit range" input.
  - `preflight --range BASE..HEAD`, the same idea for preflight.
  - A `fill` helper (script or subcommand) that takes a clone and a list of revisions and
    scopes. It computes the missing blobs (as the preflight does), estimates them, and fetches
    exactly those blob ids into **doodlebug's own replay clone** in batches. It needs an
    explicit `--yes` and refuses any path outside `workspaces/replay/`. It is the only sketch
    code allowed to touch the network or write to a clone, and it is not reachable from `index`
    or `query`.
  - A `bench` script for the outer-clock timing runs (DD4).
- **Session manifest** (gitignored): `data/sketch/session/changes.json`, listing per repository
  the chosen changes with id, kind (`commit` or `range`), revisions, short description, and,
  for real-CI cases, the PR number and failing tests. Only the session reads it.
- **Indexes and vector stores** for every chosen change's base tree, in both scopes (or as the
  repository caps below allow), under `data/sketch/<key>/`.
- **Agent-taste workspaces** (up to three), under
  `$HOME/.doodlebug-scratch/agent-taste/<case-id>/`, each holding:
  - `repo/`: a clone of the PR head with exactly two commits of history: the head and its
    merge-base parent. It has no remote, no other refs, and no doodlebug path in its config;
  - `sketch/`: a copy of the sketch's code with its own synced CPU environment, and **no**
    `tests/` folder (the tests name doodlebug paths and the oracle);
  - `data/`: a prebuilt index at the merge base;
  - `run.sh`: a wrapper that pins `--repo` and `--data` to the workspace;
  - nothing else. In particular: no case data, no failure lists, no flight artifacts.
- **Flight log `prepare-session` entry:**
  - the preflight table (before and after the fill);
  - bytes fetched per repository;
  - the agreement-check result;
  - the timing tables (p50 and max per repository, mode and shape, with the first run apart);
  - CPU throughput and extrapolated CPU build times per repository;
  - the integrity check;
  - the agent-taste workspace audit.
- Leg status `landed`.

## Acceptance Criteria

- [ ] **AC1, ranges.**
  - `query --range` and `preflight --range` work and are covered by tests on a hand-made repo:
    a range of several commits, and a range whose base is not the head's parent.
  - In range mode, the JSON `query` field records the base and head.
- [ ] **AC2, fill is fenced.**
  - `fill` refuses without `--yes`, and refuses a clone path outside `workspaces/replay/` (both
    tested).
  - It fetches only blob ids that the preflight lists as missing, in batches, using git's own
    promisor fetch: `git fetch origin --no-tags --no-write-fetch-head --recurse-submodules=no
    --filter=blob:none --stdin`, with ids on stdin. Confirm this works on git 2.43 with one
    small batch first.
  - It prints an estimate (count, and size where the server reports it) before fetching, and
    the bytes fetched (pack size delta) after.
  - `index` and `query` still cannot fetch (Leg 1's guard tests still pass).
- [ ] **AC3, changes chosen.** `changes.json` lists, per repository, 8–12 changes (fewer only
  where noted). Each repository's changes are:
  - **next.js, grafana, discourse**: real-CI cases (`range` kind, `mb..sha`), spread across
    change sizes (`n_code`), with no-code (`pr_tests` only) cases included where they exist;
  - **the-one, cal.com, rust**: recent commits with code changes, preferring commits that also
    touch a tier test, plus at least one test-only or non-code commit if one exists in the last
    500;
  - in every repository, at least one large change (many code files) and one small one.
- [ ] **AC4, offline availability.** After the fill, `preflight` reports every chosen change as
  fully available in the tier scope, offline: base present, base-tree tier blobs present,
  changed blobs present, and the model present. For the broad scope:
  - fully available too, unless a repository's fill would exceed its cap;
  - caps are 2 GB of new objects for rust and 1 GB for each other repository;
  - over cap, that repository's broad scope is dropped (or reduced to fewer changes), and this
    is recorded.

  The before and after tables are in the flight log.
- [ ] **AC5, indexes built.** For every chosen change, `index` at the base tree succeeds in
  tier scope and (within caps) broad scope:
  - vectors are built in the GPU environment (bf16), and keyword indexes are built for every
    change;
  - re-running `index` reports reuse;
  - total index sizes and build times per repository are in the flight log.
- [ ] **AC6, GPU/CPU agreement.** For one tier index per repository, re-embed a fixed sample of
  about 200 passages (about 35 per repository) on CPU (fp32), and compare with the GPU (bf16)
  vectors:
  - report the minimum and mean cosine;
  - for five queries per repository, report whether the top 20 differ when the CPU sample
    replaces the GPU vectors (or the rank shift for the sampled tests).

  If minimum cosine < 0.99 or any top-10 order changes, say so plainly in the flight log as a
  finding for the session. Do not silently switch devices.
- [ ] **AC7, timings.** `bench` runs fresh-command queries with an outer wall clock, invoking the
  CPU env's own Python directly (not `uv run`):
  - per repository: tier scope, about 10 queries from `changes.json`;
  - modes and shapes: default shape B, default shape A, keyword-only;
  - the first run reported separately from the repeats;
  - p50 and max of the outer total, with the median inner breakdown beside it;
  - CPU model, WSL2, threads (10) and torch version recorded;
  - no p95 claimed.

  rust is included. If rust queries in default mode exceed 30 s, note it against the flight's
  divert criterion and keep going.
- [ ] **AC8, CPU build cost.**
  - Measure CPU encode throughput (tokens/s, 10 threads, fp32) on a fixed sample of passages
    from each repository's tier.
  - Combine it with each repository's tier and broad token counts (from the built indexes) to
    give an extrapolated CPU first-build time per repository and scope.
  - Label it as an estimate, and include the-one's measured 543 s for calibration.
- [ ] **AC9, clones untouched by queries.** Snapshot every replay clone after the fill and
  before the timing runs, and again after all timing and session-rehearsal queries. The
  snapshot covers:
  - `git count-objects -v`;
  - a hash of `for-each-ref` output, `shallow`, `config`, `packed-refs`, and the names and sizes
    of the pack files;
  - HEAD;
  - whether `FETCH_HEAD`, `index` and `gc.log` exist, and their hashes.

  Before and after are identical. The fill happens before the first snapshot and is the only
  write.
- [ ] **AC10, agent-taste workspaces.** Up to three workspaces, from three different real-CI
  cases (at most one per repository where possible), whose PR head can be fetched.
  - **Building `repo/`:** fetch over the network from the public upstream. Use `git init`, then
    fetch the head and the merge base by sha at depth 2 (or the smallest depth that brings both
    the head and the merge-base tree). Check it out, then delete the remote and every ref except
    a local branch at the head.
  - **Building `sketch/` and `data/`:** copy and sync the sketch, and build the index at the merge
    base in tier scope, keyword plus vectors (GPU env allowed). Then `run.sh query --range
    <mb>..HEAD` works with the network blocked by the guard.
  - **Audit**, recorded in the flight log:
    - `grep -r` over each workspace for `doodlebug`, `~/projects`, `eval/`, the
      case's failing test paths and the PR's CI run URL finds nothing. The failing test files
      themselves exist in the checkout, as ordinary repository files; the check is that no
      list or label marks them;
    - `git log --all` in `repo/` shows only the two commits;
    - `git remote` is empty.
- [ ] **AC11, hygiene.**
  - All sketch tests pass in its CPU env, old and new.
  - Root `uv run pytest`, `ruff check .` and `ruff format --check .` pass.
  - Nothing under `src/`, `tests/` or the root `pyproject.toml` changes.
  - No code from any clone or workspace checkout is executed.
  - `~/projects/the-one` is untouched.
  - No background process is left running.

## Verification Steps

- AC1, AC2: `timeout 900 uv run pytest -q` in the sketch folder, plus the first-batch fill
  trial transcript in the flight log.
- AC3: `python -m json.tool data/sketch/session/changes.json` and a count per repository.
- AC4: `sketch.py preflight --json` for all changes, before and after. The tables go in the
  flight log.
- AC5: index logs, `du -sh data/sketch/*`, and a second `index` run showing reuse.
- AC6, AC7, AC8: the scripts' printed tables, copied into the flight log.
- AC9: the before and after snapshot files (kept under `data/sketch/session/`), with a diff
  that is empty.
- AC10: the audit commands and their output in the flight log, and one `run.sh` query per
  workspace.
- AC11: `git status --porcelain` and the root checks. `pgrep` shows no leftover processes from
  this leg.

## Implementation Guidance

1. **Range support first** (small): add `--range` to `query` and `preflight`, with tests. Reuse
   the existing diff readers with BASE and HEAD in place of parent and commit.
2. **Choose changes.**
   - Read the three `cases.json` files. Pick 8–12 cases per repository, stratified by
     `n_code`, including any `pr_tests`-only cases. Prefer cases whose `mb` and `sha` are both
     reachable in the replay clone. Check with `git cat-file -e` under `GIT_NO_LAZY_FETCH=1`;
     PR heads may only exist upstream.
   - If a PR head is missing from the replay clone, fetching it into the clone is part of the
     fill: `git fetch origin <sha>` without blobs, then fill blobs. That write is recorded too.
   - For the-one, cal.com and rust, use `git log` on the replay clone.
   - Write `changes.json`.
3. **Preflight, estimate, fill, preflight again**, per repository:
   - Start with tier scope for all repositories, then broad.
   - Watch the caps. For rust, estimate first; rust tier blobs at HEAD were about 46 MB of text
     in the research.
4. **Build:**
   - vectors with `uv run --project gpu-build python sketch.py index ... --device cuda`;
   - keyword indexes for all changes.

   Watch GPU memory (8 GB) and RAM (15 GB). Build one repository at a time.
5. **Agreement check (AC6) and CPU throughput (AC8)** in one small script. Both re-embed
   samples on CPU.
6. **Timing runs (AC7):** snapshot the clones (AC9) first, then run `bench`, then snapshot
   again.
7. **Agent-taste workspaces (AC10):** last, with an audit.
8. **Flight log:** write the `prepare-session` entry with all tables. Keep the case data out
   of any file the agent workspaces contain. The flight log itself is fine, as the agent never
   sees it.

## Edge Cases

- **A real-CI case's `mb` is past the replay clone's shallow boundary:** skip it, or fetch the
  needed commit. Record which.
- **A PR head is from a deleted fork and cannot be fetched:** drop that case, and record it.
- **A `pr_tests`-only case** (no code): the sketch returns `no_query`, which is expected and
  kept as a session example.
- **Server refuses fetching by blob id:** stop, record it, and fall back to cat-file lazy reads
  for that repository only with lazy fetch enabled explicitly, within the cap. If it is still
  too slow, drop that repository's broad scope.
- **GPU out of memory on long rust groups:** lower the token batch, and record it.
- **rust default-mode queries are slow:** they are the measurement. Do not tune them in this
  leg.

## Amendments from Design Review (binding)

These override the text above where they differ.

1. **Case data split.**
   - `data/sketch/session/changes.json` holds only ids, kinds and revisions. `bench`,
     `agree.py` and `fill` read only this file (or plain arguments).
   - `data/sketch/session/oracle.json` holds PR numbers, failing tests and run URLs. Only the
     session reads it.
   - No sketch code reads `oracle.json` or `eval/`.
2. **Deterministic choice.**
   - Pick cases at fixed quantiles of `n_code` over the sorted case list, plus the no-code
     cases. Record the rule.
   - Probes found `mb` and `sha` present as commits for all 215 cases, so no commit fetches are
     needed for next.js, grafana or discourse. The fill is blobs only.
   - For the-one, cal.com and rust, "touches a tier test" uses `rules` (for rust, a
     `tests/ui` `.rs`).
3. **`fill`'s command line** is git's own lazy-fetch form plus maintenance locks:

   ```
   git -c fetch.negotiationAlgorithm=noop -c gc.auto=0 -c maintenance.auto=false
       -c fetch.writeCommitGraph=false fetch origin --no-tags --no-write-fetch-head
       --recurse-submodules=no --filter=blob:none --stdin
   ```

   - Use batches of 5k–20k ids.
   - `fill` takes a plain list of revisions or ranges and a scope, never `changes.json`'s
     case data.
   - **Live trial:** 50 blobs on next.js first. Show that `for-each-ref`, `shallow`,
     `packed-refs`, `config` and `FETCH_HEAD` are byte-identical afterwards, and that only new
     `.pack`, `.idx` and `.promisor` files appeared. Record `gc.auto` and `maintenance.auto`
     before and after.
4. **`fill` is fenced in code.**
   - It uses its own subprocess helper, without the guard's `protocol.allow=never` and
     `GIT_NO_LAZY_FETCH`.
   - `sketch.py` and every module it imports never import `fill`. A test asserts this by
     import or AST check.
   - The `--yes` check and the path fence (resolved real path, so symlinks and `..` cannot
     escape `workspaces/replay/`) run before any network call.
   - The fence is tested on a local `file://` blobless clone under a temporary
     `workspaces/replay/`-like root, never against GitHub.
5. **Build budget.**
   - Build tier scope for all repositories first.
   - Gate broad scope on a token or size estimate: about 20 GPU-minutes per repository, within
     the object caps.
   - Run `du` after the first repository's builds and record it before continuing.
   - Every step is restartable and idempotent. Write a progress note in the flight log after
     each phase: ranges and fill; changes and fill; builds; agreement and timings;
     workspaces.
   - `no_query` cases still get their base index built, as session examples.
6. **AC6 mechanics.**
   - `agree.py` imports the sketch's own `emb` and `rank` modules and re-ranks with them, never
     a reimplementation. It works in a temporary data directory, so real stores are never
     touched.
   - It reports the min and mean cosine, plus the rank shift of the sampled tests across five
     queries per repository.
7. **Timing runs.**
   - Each query has a 120 s timeout, and the whole bench has a 90-minute budget.
   - Page cache cannot be dropped (no root). "First run" means the first in a fresh process
     after the builds, and it is labelled that way.
   - Keyword-only timings are mostly git and index load, with no model. Say so beside the
     table.
8. **`--range`** accepts only `BASE..HEAD` with two shas or short shas. It rejects `...`, `^`
   and a single revision.
   - BASE need not be an ancestor of HEAD. That is the normal `mb..sha` case.
   - `preflight --range` rows are keyed by range, with columns renamed to head and base.
9. **AC9 snapshot details.**
   - Bare clones have no `index` file: record "absent" for any missing file.
   - Hash an existing `FETCH_HEAD`.
   - Also cover `objects/info/alternates`, `objects/info/commit-graph*` and the names of the
     `.promisor` files.
10. **AC10 `repo/` construction.**
    - After `git init`, fetch `mb` and `sha` **separately, each at `--depth=1`, `--no-tags`,
      without a filter** (full blobs). Fall back to `refs/pull/N/head` for the head.
    - Both trees are then present as two root commits. `git diff mb sha` works, and
      `git log --all` shows exactly two commits; the head is not a descendant of `mb`, and that
      is expected.
    - Remove the remote afterwards.
    - Expect up to hundreds of MB per repository.
    - The head commit's message and author stay visible, which is acceptable. Record it.
11. **AC10 workspace sketch and audit.**
    - `sketch/` is a **stripped copy**: code without docstrings or comments that mention
      doodlebug, the research, flights or missions, and no `tests/` or README. Its
      `pyproject.toml` and `uv.lock` carry no doodlebug text; the torch index is the only URL.
    - Its environment is synced in the workspace. Try `uv sync --offline` first; network is
      allowed at workspace build time.
    - `run.sh` runs `exec <workspace venv python> sketch.py "$@"` with `--repo` and `--data`
      forced, `SKETCH_DATA` set, and `GIT_NO_LAZY_FETCH=1`. It never sets `HF_HOME` to a
      doodlebug path. A second `--repo` or `--data` from the caller is an error (tested).
    - **Audit, scoped by directory:**
      - over `sketch/` (minus `.venv`), `data/`, `run.sh` and `repo/.git/config`: no hit for
        `doodlebug`, `~/projects`, `eval/`, `research`, `flight` or `mission`;
      - over every file outside `repo/`'s working tree: no hit for the case's failing test
        paths, PR number or run URL;
      - hits inside `repo/` content are ordinary repository files and are expected. List them
        rather than failing;
      - `.venv` may embed host paths under `$HOME/.doodlebug-scratch`, which is fine. A
        doodlebug path in `.venv` is a failure.
    - **Residual risk, to record:** the agent's own shell is not sandboxed (it could `curl`, or
      read outside its workspace). Isolation is by placement and instruction, plus the
      transcript audit in the session.
    - There are three workspaces, one each from next.js, grafana and discourse.
    - If time runs short, AC10 may be finished at the start of the session leg instead. Record
      this; it does not block AC1–AC9.

## Files Affected

- `docs/research_notes/Alignment sketch/`: `sketch.py` (range, preflight range), a new
  `fill.py` (or subcommand), a new `bench.py`, a new `agree.py` (AC6 and AC8), tests for range
  and fill fencing, and README updates.
- Gitignored data: `data/sketch/**`.
- Scratch outside the repository: `$HOME/.doodlebug-scratch/agent-taste/**`.
- `workspaces/replay/*`: blob and commit fills only, via `fill`, recorded.
- `missions/01-test-search/flights/01-alignment/flight-log.md`: the leg entry.
- This leg file: status only.

## Citation Audit

Checked on 2026-12-13 against the current tree:
- `sketch.py` has `DEFAULT_DATA` (from `SKETCH_DATA` or `data/sketch`), the `index`, `query`
  and `preflight` subcommands, and the flags listed under Context.
- The case-file fields listed under Context are present in all three `cases.json` files.
- Replay clone sizes and HEAD dates were checked with `du` and `git log -1`.
- git lazy fetch's command line (`fetch --no-tags --no-write-fetch-head
  --recurse-submodules=no --filter=blob:none --stdin`) is how git 2.43's promisor remote fetches
  missing objects. AC2 asks for this to be confirmed on a small batch before relying on it.
