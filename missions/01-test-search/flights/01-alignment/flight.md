# Flight: Alignment

**Status**: completed
**Mission**: [Test search for coding agents](../../mission.md)

## Contributing to Criteria

This flight builds no product code. It settles the interface questions that the following
criteria depend on, and it takes the first real CPU speed and index-build readings:

- [x] Find tests without setup (which tests count; files or individual tests)
- [x] Query with a change or with text (what an agent asks, what comes back, how reasons read)
- [x] Answer fast and offline (first fresh-command timings on all six repositories)
- [x] Combine meaning and keywords by default (how the semantic part shows up; query shape A or
  B; CPU index-build cost)

---

## Pre-Flight

### Objective

Give the owner a working rough version of doodlebug's query to use on real changes in all six
research repositories, and let a coding agent try it briefly. Settle the interface from what
that shows:

- what an agent asks;
- what comes back, and how reasons read;
- which tests count (all tests or a tier; files or individual tests);
- where the index lives.

The rough version (the *sketch*) is assembled from the research ranking code and is thrown away
afterwards. The flight's lasting outputs are:

- the decisions, written into an interface doc that Flight 2 builds from;
- the first CPU timings against the mission's 10-second line;
- the first CPU index-build throughput.

### Open Questions

The questions the session exists to answer are listed under Checkpoints. They are resolved in
the session, not before it. Planning questions:

- [x] Where does the sketch live? → DD1
- [x] Which repositories? → all six research clones (DD3)
- [x] Does an agent try it? → yes, briefly and informally (DD7)
- [x] Where do missing git objects come from? → a one-time fetch ahead of time into doodlebug's
  own clones (DD3)
- [x] Can vectors be built on the GPU ahead of time? → yes, for the sketch only. CPU build
  throughput is still measured (DD4)
- [x] Query shape A or B? → the sketch does both and times both. The session decides (DD2,
  Checkpoint 3)

### Design Decisions

**DD1. The sketch is throwaway and committed outside the package**: it lives in
`docs/research_notes/Alignment sketch/`, with its own `pyproject.toml` and environment, like the
earlier research folders. Caches and outputs go to the gitignored `data/sketch/`, never next to
the code.
- Rationale: the work of the session is kept on record, but nothing rough enters
  `src/doodlebug/`. Flight 2 builds the product fresh from the decisions, and may copy code
  from the sketch deliberately. The folder is already excluded from lint.
- Trade-off: some code will be written twice.

**DD2. The sketch ranks the way the research measured**:
- Path-word matching and BM25 are fused by reciprocal rank (k=60, the research's "SP"). That is
  fused again with granite-small embeddings. A switch selects keyword-only.
- Two embedding query shapes, both timed:
  - A: one query of up to 2,048 tokens. CPU latency was measured for this shape.
  - B: per-file pieces, up to 16 of 480 tokens. The 53.5% recall was measured for this shape.
- Ties break as in the research: average rank, then a fixed tie key.
- Code comes from:
  - `History check paths vs strings/histcheck.py` (tier rules, code-file rules);
  - `Time split co-change/replay.py` (path words, BM25, fusion);
  - `Embedding rung/` and `Real CI failures/emb_score.py` (chunking, query shapes, vector cache).

  These scripts parse arguments and set globals at import, so they cannot be imported as
  libraries. Leg 1 refactors the needed pieces into the sketch. It does not import them.
- Rationale: what the owner sees is what the evidence is about.
- Trade-off: none of the ranking is re-tuned here.

**DD3. Read-only clones at query time; a deliberate one-time fill ahead of time**:
- **One object source per repository**:
  - **What the clones hold.** `workspaces/replay/the-one` is complete. The other five replay
    clones are shallow and blobless: file contents are fetched on demand, and commits near the
    shallow boundary can lack parents. The preflight reports "parent present" for that reason.
    The `workspaces/hist/` clones are shallow, lack PR head commits, and `hist/rust` is
    blobless too.
  - **What the sketch uses.** The sketch reads replay only: the index from the change's parent
    tree, and the diff from the change.
- **Ahead-of-time fill (Leg 2, `prepare-session`, with network):**
  - Choose the session's changes:
    - real-CI cases for next.js, grafana and discourse;
    - recent changes for the-one, cal.com and rust;
    - at least one change each for rust and the-one, since they have the largest test sets
      and no real-CI cases.
  - Run a preflight that reports, for each change, separately:
    - whether the commit and its parent are present;
    - whether every blob of the parent tree in scope (tests plus code) is present;
    - whether the changed blobs are present;
    - whether the model is present;
    - whether an agent clone can be made and checked out with the network blocked (for
      agent-taste changes).
  - Fetch whatever is missing into doodlebug's own replay clones. CLAUDE.md allows this; it is
    never done to a consumer's checkout. Record the bytes fetched in the flight log.
  - Rust's fill covers the in-scope trees of its chosen changes, which mostly share blobs. It
    is estimated before fetching and capped at 2 GB of new objects. If it would exceed the cap,
    rust uses fewer changes, or is dropped from the session and recorded as dropped.
- **At query time:**
  - Every git call runs with `GIT_NO_LAZY_FETCH=1` and `--no-optional-locks`.
  - A missing object fails with a clear "not available offline" message naming the cause. It
    never fetches.
  - The sketch never checks out or writes into a clone.
  - Nothing from a clone is executed. Files are read as text only.
- Rationale: this keeps queries offline and clones untouched, and finds problems before the owner
  arrives instead of during the session.
- Trade-off: the session is limited to changes chosen and prepared ahead of time. New changes
  need a fill step first.

**DD4. CPU-only queries, measured properly; vectors may be pre-built on the GPU**:
- **Environment:**
  - CPU-only torch wheel.
  - Python below 3.13.
  - `transformers` pinned to the research's 5.27, so the numbers match.
  - granite-small loads from the local cache only, at revision `2ab6fa8e`, with
    `trust_remote_code=False`.
  - Offline variables (`HF_HUB_OFFLINE`, `USE_HUB_KERNELS=NO`) are set before importing
    `transformers`.
  - The torch thread count is pinned and printed.
- **Offline guard:** the query entry point installs a socket guard (connect and DNS) that raises
  on any network attempt. A sketch test proves the guard fires. This is a candidate to copy into
  Flight 2, which must enforce no-network by test.
- **Query timing:**
  - An outer wall clock (`hyperfine` or `/usr/bin/time`), on the venv's own Python, not
    `uv run`.
  - Inside the process, a breakdown: imports, model load, index load, query encoding (A and B),
    ranking.
  - p50 and max over a fixed sample of about ten queries per repository, with the first run
    reported apart from repeats, since the page cache is warm after the first. About ten
    queries cannot support a p95, so no p95 is claimed. Flight 2 measures that.
  - CPU model, WSL2, core count, thread count and query shape are recorded with every timing.
- **Index build:**
  - The vector store for each repository may be built on the GPU ahead of the session. The
    mission allows a GPU for preparation. This keeps rust (about 35k passages) from costing
    hours.
  - That needs a second environment for building (CUDA torch, with the same pinned
    `transformers` and model revision), kept apart from the CPU-only query environment. Both
    live in the sketch folder.
  - Vectors are tagged with the device and dtype that made them.
  - A check re-embeds about 200 passages on CPU and compares them with the GPU vectors (cosine
    similarity, and the top-k order for a few queries). The result goes in the flight log. If
    they disagree beyond rounding, the session uses CPU-built vectors where it can.
  - CPU embedding throughput (tokens per second at the pinned thread count) is measured on a
    fixed sample and extrapolated to each repository. The figure is reported as an estimate and
    labelled so.
- Rationale: these are the mission's first real numbers for the 10-second line and for what a
  CPU-only user's first index would cost. Measuring shape B on CPU covers the biggest unknown.
- Trade-off: the session doesn't see a real CPU-built rust index. Flight 2 has to measure that
  directly.

**DD5. Two ways to decide which tests count, side by side**:
- The research's *expensive tier*: its per-repository rules from `histcheck.py`, hard-coded to
  these six repositories. That is fine in the sketch, but the "tier" naming and these rules do
  not go into `src/doodlebug/`.
- A broad discovery by common conventions, for example `test_*.py`, `*_test.go`, `*.spec.ts`,
  `*_spec.rb`, `tests/` directories and Rust UI test groups. This is new code with no research
  behind it. The sketch is where we learn what it misses.

A switch picks one per index. A "test" means a file, or a file group for rust (`.rs` plus its
`.stderr` and `.stdout`).
- Rationale: test scope is the mission's biggest open question, and the research numbers apply
  only to the tier.
- Trade-off: the broad discovery is rough. It is a demonstration, not the product's discovery.

**DD6. Input and output forms**:
- Input:
  - a commit (the change is the commit against its parent, and the index is the parent's);
  - a diff file or standard input;
  - free text.
- A budget can be a count or a fraction of the suite.
- Output: human-readable by default, JSON with `--json`.
- Each result carries the evidence behind it:
  - path words matched;
  - top BM25 terms;
  - the best-matching passage;
  - each ranker's rank before fusion, and the fused rank.
- The fusion constant and tie rule are printed with `--explain`.
- Changes with no code to query (test-only, or non-code changes) get an explicit "no query"
  answer, so the session can decide the product's rule.
- Rationale: the owner judges how reasons should read by seeing all the raw evidence first, then
  cutting it down.
- Trade-off: the first output is deliberately noisy.

**DD7. A brief, informal agent taste, with blinding by isolation plus audit**:
- **Changes:** up to three real-CI changes (from next.js, grafana or discourse) whose objects
  passed the preflight.
- **The agent's clone:**
  - A fresh clone at the change's commit, with later history removed: no remote, no other refs.
  - It lives **outside the doodlebug tree**, under `$HOME/.doodlebug-scratch/agent-taste/<case>/`,
    so `eval/`, `docs/research_notes/` and `workspaces/` are not siblings a relative path can
    reach.
  - The preflight proves it can be made and checked out with the network blocked. The change's
    blobs are filled first.
  - Its configuration names no doodlebug path.
- **The agent's sketch:**
  - A copy of the sketch and a pre-built index at the change's parent, in the same directory.
  - Pinned so it cannot read other clones or revisions.
  - Its output never shows failure data.
- **The agent and its task:**
  - A subagent with that directory as its only working area.
  - A task framed as a coding agent would meet it: "you made this change; decide which tests to
    run, using this tool".
  - The task text holds no case data.
- **Blinding:**
  - The tools available here cannot fully sandbox a subagent's reads. So blinding is enforced
    by isolation plus audit: the Flight Director reviews every tool call in the transcript.
  - Any read outside the agent's directory (`eval/`, `docs/research_notes/`, `workspaces/`
    outside its own case, CI logs) voids that run. A voided run is recorded as voided.
  - Flight 4 needs a real enforcement mechanism. This flight records what it learned about that.
- **Scoring:** the Flight Director, not the agent, checks the pick against the known failures
  afterwards.
- **Logging:** the flight log records:
  - each run's queries and pick;
  - that the PR head contains the PR's own test edits;
  - that public changes may be in the agent model's training data.
- Rationale: a first look at what agents actually ask, to shape the query interface.
- Trade-off: it is anecdote (N of 3 at most), labelled as such, and no score is claimed.

**DD8. Decisions are written in a living interface doc**: `docs/interface.md` records each
settled question, with the reason and what we saw. Anything left unsettled is marked open, with
what would settle it. It is described as current thinking, not as rules, and it doesn't link to
the stale parts of `docs/framing.md`. The flight log keeps the session notes and timings.
- Rationale: Flight 2 needs a single place for its design inputs. The owner asked that design
  thinking live in `docs/`, not `CLAUDE.md`, and not be framed as rules.
- Trade-off: none.

**DD9. Cache contracts for the sketch**:
- **Vector store**:
  - Keyed by (blob sha, model revision, chunking parameters, device and dtype, sketch format
    version), so indexes at different revisions share vectors. The format version is in the
    file name, so a mismatch is refused cheaply.
  - A blob sha is immutable, so entries never go stale.
  - On load, a mismatch in model or format is refused, never mixed.
  - Invalidated only by a change to the model revision, chunking or format version.
- **Per-revision index** (test list and BM25 text):
  - Keyed by (repository, tree sha, scope, sketch format version), and cheap to build: BM25
    plus a lookup into the vector store.
  - A tree sha is immutable, so entries never go stale.
  - Invalidated by a change to the scope rules or format version. Fetching more objects into a
    clone does not invalidate it.
  - The sketch has no "latest" or HEAD mode without a tree-sha key.
- **Model cache**: pinned revision, local only. Invalidated only by changing the pinned
  revision.
- Rationale: there is nothing to keep fresh, so the session cannot be misled by stale
  results.
- Trade-off: none.

### Prerequisites

- [x] Research clones of all six repositories exist under `workspaces/replay/` (full commit
  graph, blobless). The sketch uses these; `workspaces/hist/` is not used.
- [x] granite-small is in the local model cache (revision `2ab6fa8e`, `model.safetensors`
  present).
- [x] Real-failure cases for choosing changes exist in the gitignored `eval/cases/real-ci/`
  (next.js, grafana, discourse).
- [x] SQLite with full-text search is available (3.50.4).
- [x] Network is available during Legs 1 and 2 for:
  - the two environment installs (CPU query, GPU build; pinned `transformers`);
  - the one-time object fill (DD3).
- [x] The GPU is available during Leg 2 for pre-building vector stores. Without it, rust goes
  keyword-only in the session, and its CPU cost is extrapolated.
- [x] The preflight (DD3) reports every chosen change as fully available offline, before Leg 3.
- [x] The owner is available for the session (Leg 3).

### Pre-Flight Checklist
- [x] All open questions resolved (session questions are the flight's work, listed as
  checkpoints)
- [x] Design decisions documented
- [x] Prerequisites verified (the network, GPU and preflight items are verified in Legs 1–2)
- [x] Validation approach defined
- [x] Legs defined

---

## In-Flight

### Technical Approach

**Leg 1, build the sketch (crew).**
1. Environments:
   - Create the sketch's CPU-only query environment (CPU torch, pinned `transformers`, Python
     below 3.13).
   - Create a separate GPU build environment (CUDA torch, same pins).
2. The script (`sketch.py`):
   - Refactor the research pieces into one script (DD2). Add the broad convention discovery
     (DD5).
   - `index`: a repository, a tree and a scope. Builds the per-revision index and fills the
     vector store.
   - `query`: a commit, a diff or text, plus a budget and a shape (A or B). Gives ranked tests
     with evidence and timings.
   - `preflight`: lists changes and reports offline availability (DD3).
3. Offline by default:
   - The socket guard and `GIT_NO_LAZY_FETCH=1` are on in every command.
   - A small test in the sketch folder proves the guard fires. It runs in the sketch's own
     environment, since the package's pytest does not collect it.
4. Try it on the-one, whose replay clone is checked first for completeness:
   - index;
   - query in both modes and both shapes;
   - JSON output;
   - a "no query" change.
5. Review:
   - no code from a clone is executed;
   - no git call can fetch;
   - no remote model code;
   - no failure data in agent-facing output.

**Leg 2, prepare the session (crew).**
1. Choose the session changes, about ten per repository (DD3), and run the preflight.
2. Estimate the fill and check it against the 2 GB rust cap. Fill missing objects once. Re-run
   the preflight until every chosen change, and each agent-taste clone, passes with the network
   blocked.
3. Build the vector stores (GPU environment) and per-revision indexes for every chosen change,
   in both scopes. Run the GPU-against-CPU vector agreement check.
4. Measure:
   - fresh-command query timings: an outer wall clock and the inner breakdown; shapes A and B;
     both modes; p50 and max per repository; first run apart from repeats;
   - CPU embedding throughput on a fixed sample, extrapolated per repository and labelled as an
     estimate.
5. Check that queries leave the clones untouched. Snapshot each clone before and after the
   timing runs:
   - object counts (`git count-objects -v`);
   - a hash of the ref list, `shallow`, `config`, `packed-refs` and pack files;
   - HEAD;
   - whether `FETCH_HEAD`, `index` and `gc.log` exist and are unchanged.

   The fill in step 2 is the only allowed write, and it happens before this check.
6. Record everything in the flight log:
   - the preflight table;
   - bytes fetched;
   - the agreement check;
   - timings with machine details;
   - throughput.

**Leg 3, the alignment session (owner + Flight Director, crew on call).**
- Walk the prepared changes in all six repositories with the owner. Look at what comes back in
  both scopes, both modes and both query shapes.
- Adjust the sketch live. A Developer makes changes at the owner's direction; the Flight
  Director does not edit code.
- Midway, run the agent taste (DD7) and review its transcript, including the blinding audit.
- Close by writing `docs/interface.md` (DD8) and summarising the timings in the flight log.

### Checkpoints
- [x] 1. Sketch built and the guard proven (Leg 1). Session prepared (Leg 2):
  - every chosen change and agent-taste clone passes the preflight offline;
  - indexes are built and the GPU/CPU vectors agree;
  - timings and CPU throughput are recorded;
  - clones are verified untouched.
- [x] 2. **What an agent asks**: decided which inputs the product takes (change, text, several
  queries, a mix), and the rule for changes with no code to query
- [x] 3. **What comes back and how reasons read**: decided the output shape, the reason wording,
  and query shape A or B (from recall evidence and CPU timings)
- [x] 4. **Which tests count**: decided scope (all tests or a tier, and how a tier is defined
  without consumer specifics) and granularity (files or file groups, or individual tests)
- [x] 5. **Where the index lives**: decided its location and what triggers a refresh, given the
  measured CPU build cost
- [x] 6. Agent taste run on up to three changes, and its transcripts reviewed and audited
- [x] 7. `docs/interface.md` written and agreed by the owner

### Adaptation Criteria

**Divert if**:
- Fresh-command queries are far over 10 seconds on CPU (for example, over 30 s on rust) in both
  query shapes, with no obvious fix. The default-on semantic decision then needs a mission-level
  conversation before Flight 2.
- A CPU-only first index of a mid-sized repository measures in hours. Whether the default-on
  embedding is viable for CPU-only users then needs a mission-level conversation.
- The session shows the outcome itself is wrong. For example, agents need something other than
  a ranked list, or the owner wants tests run after all.

**Acceptable variations**:
- Dropping or adding repositories or changes in the session (new changes need a preflight
  first).
- Leaving granularity or index location open in the interface doc, with what would settle it.
- Rust being keyword-only in the session if its vector store could not be pre-built.
- Fewer than three agent-taste runs, or voided runs.
- Changing the sketch's ranking details in the session, recorded in the flight log. Those
  changes are not claimed as improvements without measurement.

### Legs

> **Note:** These are tentative suggestions, not commitments. Legs are planned and created one
> at a time as the flight progresses. This list will evolve based on discoveries during
> implementation.

- [x] `build-sketch` - Assemble the throwaway query sketch from the research code:
  - CPU query and GPU build environments;
  - index, query and preflight commands;
  - both scopes, both query shapes, keyword-only switch, reasons, JSON, timings;
  - socket guard with its test;
  - tried on the-one.
- [x] `prepare-session` - Choose and preflight about ten changes per repository, fill missing
  objects once (rust capped at 2 GB), and pre-build vectors and indexes. Then:
  - check GPU/CPU vector agreement;
  - measure CPU query timings and build throughput;
  - verify the clones are untouched by queries.
- [x] `alignment-session` - Interactive session with the owner: try the sketch on the prepared
  changes, run the brief agent taste with its audit, settle the interface questions, and write
  `docs/interface.md`.

---

## Post-Flight

### Completion Checklist
- [x] All legs completed
- [ ] Code merged (pending: the operator merges) (the sketch folder and `docs/interface.md`)
- [x] Tests passing (`uv run pytest`, `uv run ruff check .`, and
  `uv run ruff format --check .` still pass for the package; the sketch's guard test passes in
  the sketch's own environment)
- [x] Documentation updated (`docs/interface.md`; `docs/working-notes.md` points to it)

### Verification
- The preflight passes offline for every prepared change. A query on each repository works in
  both modes, with the clones unchanged afterwards (object counts, refs, config, packs, HEAD).
- The flight log holds:
  - fresh-command timings per repository, mode and query shape (p50 and max, first run apart);
  - the CPU embedding throughput, with machine and thread count.
- `docs/interface.md` answers checkpoints 2–5, or marks each as open with what would settle it.
  The owner agrees to it.
- The agent-taste transcripts are summarised and audited in the flight log, and labelled as
  anecdote.
