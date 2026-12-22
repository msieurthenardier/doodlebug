# Flight: Train and compare

**Status**: in-flight
**Mission**: [Learn from test runs](../../mission.md)

## Contributing to Criteria
- [ ] **One command trains a project model.** `dbug train` trains from the records, from the
  configured base model, on the GPU or the CPU, offline. It leaves out `flaky`, `broken_base` and
  `infra` failures, keeps the model outside the project, and keeps old models and their vectors
  from piling up. Measure encodes with the trained model through the same code as with the
  stock model.
- [ ] **Each training says how it did,** the trained side. The comparison model trains on the
  older records and is scored on the newer ones, the shipped model trains on all of them, and the
  report gives N and labels a small set small. `dbug status`'s line moves to Flight 5.
- [ ] **The cost is known.** Training time and peak memory for the-one on this machine's GPU and
  CPU, with N and host load, plus the re-indexing time.
- [ ] **The docs describe it:** training and where models live. The switch-over and going back
  to stock are Flight 5's.
- **Mission open questions this flight settles:**
  - **red-first runs in training:** both groups train and both count toward the minimum (DD6);
  - **the training stack:** a plain torch loop in the `semantic` extra, with no new dependency
    (DD7);
  - **how the trained model is identified:** a directory with the SHA-256 of its weights as the
    revision (DD8);
  - **training labels beyond failures:** not in this flight. Failures only.

## Pre-Flight

### Objective
Answer with numbers whether a model trained on a project's own failures finds that project's
failing tests better than the stock model.
- **The suite is fixed first.** Measure ranks every case against a suite that holds its failing
  tests: the record's commit plus the tests its branch's merge commit added (DD2).
- **`dbug train`** trains a comparison model on the older records and scores it against stock
  and keyword on the newer ones, on the same cases and suites. It then trains the shipped model
  on all records, and reports both, with N, and with the cost on the GPU and the CPU.

Searches do not use trained models yet: switching over, going back to stock and background
training are Flight 5.

### Open Questions
- [x] **Split the mission's "Train and switch"?** Yes (DD1). The owner had no preference, so the
  Flight Director's recommendation stands.
- [x] **Which suite a case is ranked against?** E now (DD2; the owner, 2026-12-21).
- [x] **Store the tested state's test files now (C's data)?** No, deferred (DD4; the owner,
  after design review cycle 1).
- [x] **Red-first failures in training?** Train on both, and both count toward the minimum
  (DD6; the owner).
- [x] **The training stack?** A plain torch loop (DD7; the owner).
- [x] **Where the minimum of 20 applies?** To the shipped model only (DD9; the owner).
- [x] **What one example is?** A distinct (query text, label) (DD6, measured on the data).
- [x] **A HAT?** Yes, at the end, on the-one's real data (the owner).

### Design Decisions

**DD1: Split the mission's Flight 4.**
- **Flight 4 "Train and compare":**
  - the ranking suite;
  - `dbug train` and model storage;
  - measure's `trained` ranker;
  - the cost.
- **Flight 5 "Switch and background":**
  - searches use the trained model once its index is complete;
  - `[model]` accepts trained models and goes back to stock;
  - idle-time background training;
  - `dbug status`'s comparison line.
- **Rationale:** the mission's Flight 4 held four or five independent decision clusters.
- **Trade-off:** two planning rounds, and the trained model reaches searches one flight later.

**DD2: Each case is ranked against a suite that holds its failing tests (option E).**
- **The cause was checked at planning, read-only.** Every label measure could not rank in
  0.5.0 was a new test file, uncommitted when it ran:
  - 13 of 13 on the-one (clone at `657a2323`);
  - 17 of 17 on doodlebug.

  All of them are on main now, added by the squash merge of their own key's branch. Later
  recorded commits on the key do not hold them. Option A (a later commit) is retired by the
  data. Option C, the tested state, can't be rebuilt from today's records: 11 of the-one's 13
  were `over_budget`, with traces only.
- **The merge commit `M`, one per key:**
  - for each label absent at a case's commit tree, find the oldest first-parent commit on the
    target that adds its path:
    `git log --no-renames --diff-filter=A --first-parent --format=%H <ref> -- :(literal)<path>`,
    last line;
  - `M` is the oldest of those over the key's labels;
  - `--no-renames` keeps a `diff.renames` setting from hiding an add;
  - the ref is passed after `--end-of-options`, as `git.resolve_tree` does.
- **The ref:** `refs/remotes/origin/<target>`, else `refs/heads/<target>`, as
  `runstate.base_of` reads them.
  - `cli.py` resolves the target with `runstate.resolve_target` and passes it into
    `measure.measure` and `train`. `measure.py` keeps its import rule: no `runstate`.
  - The `git log` and the `diff-tree` below are new helpers in `git.py`, with timeouts, through
    `git.run`. No env, no writes.
- **The overlay** is the tests `M` itself added: `git diff-tree --no-renames --diff-filter=A
  -r M^1 M`, then filtered to the in-scope tests discovered at `M`. A root `M` (no parent) is
  diffed against the empty tree (`git.empty_tree`).
  - A path that is also in the commit tree keeps the commit's version.
  - Tests other branches merged between the commit and `M` are **not** included.
- **No `M`** (a branch never merged, no target, or a shallow clone): the case stays on its
  commit tree. A label still missing stays "absent at tree", and the case's note says why
  (`no merge commit found`, `no target`, or `history is shallow`).
- **The JSON stays `doodlebug.measure/1`,** with additive fields only:
  - `tree_from` (`commit` or `base`) is unchanged;
  - each case gains `overlay`: `{basis: "merged", commit: M, tests: N}` or null;
  - `counts` gains the cases per basis;
  - the page shows each case's basis.
- **The overlay is decided in a second pass, after `cases()`.** Cases are built per record;
  `M` needs all of a key's cases.
- **Measured at planning** with a throwaway script (`option_e2.py`, the session scratchpad),
  using this rule:
  - **the-one:** 29 of 29 cases have every label rankable (17 under 0.5.0). The overlays add
    16, 6 and 10 tests to suites of about 810–830.
  - **doodlebug:** 32 of 32 (15 under 0.5.0).
- **Leakage, stated in the report:**
  - an overlay test is scored as merged, which may include edits made after the fix;
  - its siblings, the other tests `M` added, are in the suite too, so the label is not handed
    to the ranker (unlike option D);
  - the report counts cases per basis.
- **Rationale:** the only basis that scores today's red-first cases without new data.
- **Trade-off:** two git calls and one discovery at `M` per key. The leakage stays moderate
  until C exists.

**DD3: The engine takes an overlay of extra tests, for measure and train only.**
- **The argument:** `engine.index` and `engine.search` gain a keyword-only `extra_tests`
  (default `None`), passed to `prepare._prepare`. It holds `FoundTest`s discovered at `M`, whose
  members are all `source="git"`, so `refresh` and `render` read them from the object store as
  they read any tree's blobs.
- **How it joins:**
  - overlay tests join `p.tests` after scope;
  - a path already in the tree wins;
  - `Prepared.all_ids` gains their ids, so `keyword.analyze` parses a query that names one;
  - the `present` blob check in `prepare` applies to them unchanged.
- **The query path is unchanged:**
  - `cli.py`'s `query`, `mcp_server.py` and `report.py` never pass the argument;
  - it is not in the MCP schema;
  - with `None`, the existing `test_query.py` and `test_mcp_server.py` suites pass unmodified,
    and one new test compares `extra_tests=None` with the argument omitted.
- **Measure's unit of indexing becomes the suite** (tree, `M` or none), not the tree:
  - `by_tree` becomes `by_suite`;
  - `test_ids_at` runs at the tree and at `M`;
  - `queries_for` and the "absent at tree" and "outside scope" checks use the suite's ids;
  - two keys sharing a commit tree with different overlays are two suites.
- **Output metadata:** `repo.rev` in a search's output stays the case's tree. The case's
  `overlay` names `M`.
- **Caches** are keyed by blob, so no key changes. The extra cost is suites times models, and
  DD11 counts it.

**DD4: Storing the tested state's test files (option C) is deferred.**
- **The owner's decision,** after design review cycle 1. E scores every case today. C's
  `tested` basis could not be checked on real data in this flight, and it touches the
  withholding surface, committed bytes in both projects, and `dbug status`'s accounting of
  `changes/`.
- **It becomes a later flight or sortie,** picked up if E's leakage turns out to matter. The
  mission's Known Issues carry it.

**DD5: The evaluation set can be frozen and checked.**
- **`--until TIME`** on `measure` and `train` keeps only records created at or before `TIME`.
- **Every report carries `case_ids`,** the full sorted list of the cases it scored, after
  `--until` and `--max-cases`, and `cases_digest`, the SHA-256 of that list.
  - `--max-cases`' "left out" notes stay as they are, but `case_ids` is the one list of what
    counted.
- **`dbug train` stores the digest with each model.** Two runs are comparable only when their
  digests match. A record merged late, even one dated before `--until`, is a new record and
  makes a new digest.
- **Rationale:** debrief recommendation 4. doodlebug's own records grow with every pytest
  session.

**DD6: Training examples.**
- **An example is one distinct (anchor text, label id, label blob)** on the side being trained.
  - The label must be rankable in its case's suite, and in the `new` or `existing` group.
    Labels from `flaky`, `broken_base` and `infra` failures are already out (`results.usable`).
  - Repeated failing runs with the same query and the same label text collapse into one
    example. Different diffs on one branch stay separate.
- **Anchor:** the case's primary query from `measure.queries_for` (the stored diff, else the
  paths), shaped exactly as the search encodes it (`semantic.query_pieces`).
  - When the search would encode several pieces (shape B), the anchor is the piece the base
    model scores highest against the positive.
  - The example count stays one per distinct (query text, label id, label blob); pieces do not
    multiply it.
  - Training sees what the search encodes, with no train/serve mismatch, and anchors stay
    within the piece length.
  - A case with no query gives no example.
- **Positive:** the label test's chunk (`semantic.chunk`, the search's chunking) that the base
  model scores highest against the anchor.
- **Hard negative:** the best chunk of the highest keyword-ranked test in the same suite that is
  neither a label of any case of that key nor an overlay test.
  - The overlay tests are `M`'s other adds: on-topic siblings, which would be false negatives.
- **Groups:** red-first and existing labels train together, and both count toward the minimum.
  The report gives the counts per group and side, and scores the groups apart as 0.5.0 does.
- **Measured at planning** (`option_e2.py`):

  | Project | All records | Train side | Eval side |
  |---|---|---|---|
  | the-one | 23 | 13 | 10 |
  | doodlebug | 17 | 8 | 9 |

  Other definitions give, on the-one, 32 for (case, label) and 19 for (key, label).
- **Overlap:** one of the 7 eval-side label files on the-one is also a train-side label. The
  report counts eval labels whose test file is a training label.

**DD7: The training loop: plain torch, in the `semantic` extra.**
- **Model:** a full fine-tune of the configured `[model]` (granite-small by default), with the
  search's tokenizer and maximum lengths, and anchors at `Q_MAX_A`.
- **One encoding path:**
  - `semantic.py` factors its CLS pooling and L2 normalisation into one function, which the
    search's `Model.encode` and the trainer both call;
  - `train.py` loads its own train-mode copy (`.train()`, gradients on); `semantic.Model` stays
    inference-only;
  - a test saves a trained tiny model, loads it through `semantic.load`, and checks that its
    fp32 vectors match the trainer's own eval-mode forward for the same texts
    (`allclose`, atol 1e-4). Exact bytes are not expected: the search encodes one unpadded
    text at a time, and the trainer pads batches.
- **Loss:** in-batch negatives plus the hard negative (multiple-negatives ranking loss, scale
  20), the research's recipe (`docs/research_notes/Embedding rung/stage4_train.py`).
- **Fixed settings:**
  - AdamW, learning rate 3e-5, 4 epochs, batch `min(16, examples)`, a fixed seed;
  - no duplicate texts in a batch;
  - no epoch selection, because a validation slice of a few examples would pick noise.
  These constants are pinned by a test before any real training.
- **Edges:**
  - **0 examples:** nothing trains, and the report says so.
  - **1 example:** it trains against its hard negative alone.
- **Device:** CUDA when `torch.cuda.is_available()`, else the CPU, with `--device` to override.
  The training dtype is fp32.
- **Imports:** `src/doodlebug/train.py`.
  - torch and transformers are imported only inside its functions.
  - It imports `measure` (for `cases`, `queries_for`, `split` and `paired`), `semantic`,
    `engine`, `results`, `config`, `cache`, `git` and `versions`, never `runstate`, `report`
    or `pipeline`.
  - Only `cli.py` imports it.
  - **CLAUDE.md's rule for `measure` becomes "only `cli.py` and `train.py` import it",** and an
    AST test pins which modules import `measure` and `train`.
  - Only `train` calls `Cache.drop_vectors`. `measure` still writes the cache only through
    `engine`.
- **Offline:** the CLI's offline guard applies. The base model comes from the local hub cache.
- **No process is started.** `train` runs in the foreground. Background training is Flight 5.

**DD8: Where trained models live, and how they are named.**
- **Location:** `<cache root>/models/<project>/<revision>/`, where the cache root is
  `$DOODLEBUG_CACHE`, else `$XDG_CACHE_HOME/doodlebug`, else `~/.cache/doodlebug`.
  - **`<project>`** is the repository's first root commit id in sorted order. It is stable
    across full clones and names nothing.
  - **A shallow clone is refused** by `train` and `measure --model` ("history is shallow"),
    because its boundary commits look like roots.
  - **The directory holds:** `config.json`, the base model's tokenizer files, `model.safetensors`
    and `doodlebug-train.json`.
  - **`doodlebug-train.json`** records the base repo and revision, the side (`compare` or
    `shipped`), example counts per group, `cases_digest`, `--until`, the seed, the device,
    seconds and peak memory.
- **Writing:** into a temporary directory beside it, then renamed, so a crash never leaves a
  directory that looks complete.
- **Identity:** the repo `local/<project>` at revision = the SHA-256 of `model.safetensors`
  (64 hex characters). `vector_spec` and the cache keys are unchanged.
- **Loading:** one resolver, `semantic.model_path(repo, revision)`, is used by
  `snapshot_files`, `available` and `Model`.
  - For `local/`, it points only at the models directory and never falls through to the hub.
  - **The weights' SHA-256 is computed once, at train time,** and is the revision.
  - **On load,** the resolver checks the file's size and mtime against `doodlebug-train.json`,
    and hashes `model.safetensors` once per process, memoised by (path, size, `mtime_ns`). A
    mismatch is "not available".
  - **`available()` never hashes.** The search path loads the model per call, so a hash per
    load would cost about 0.2–0.5 s per search.
  - The path given to `from_pretrained` is absolute.
  - `semantic.fetch` refuses `local/` with a clear error.
- **Not yet in config:** `[model] repo = "local/..."` is rejected by `config.parse` until
  Flight 5, with an error naming `dbug measure --model`.
  - Measure and train build their `Config` with `dataclasses.replace` and bypass `parse` by
    design. The engine does not re-validate.
  - `Config.model_source` gains `"local"`, and its comment and the one renderer that outputs it
    (`render.py`) say so.
- **Retention:**
  - the newest 2 models of each side per project;
  - `train` deletes older ones with their vector entries through a new
    `Cache.drop_vectors(spec)`, which deletes a key's rows in `vec_key`, `vec_done` and
    `vec_chunk` in one transaction;
  - it waits under the busy timeout like any writer, and is skipped with a note when the cache
    is degraded;
  - pruning runs last, after the eval suites are indexed;
  - a pruned directory is first renamed to a tombstone, then deleted, so a concurrent load sees
    either a whole model or none;
  - when the cache is degraded (its overlay views), the drop is skipped with a note, never
    applied to the views.

  GPU training is not bit-reproducible, so every retrain has a new revision; retention is what
  bounds the vectors.
- **Never written into a repository,** and never committed.

**DD9: The minimum of 20 gates the shipped model only.**
- **The shipped model** trains on all records' examples (DD6), and only when there are at least
  `TRAIN_MIN_EXAMPLES` = 20. Below that, `train` reports "N of 20 examples" and trains nothing
  to ship.
- **The comparison model** trains on the train side however few examples it has (none: not
  trained). The report gives its count and labels the result small under measure's verdict
  rule.
- **On today's data:**
  - **the-one:** 23 examples, so the shipped model trains. The comparison model has 13.
  - **doodlebug:** 17, below the minimum. The shipped model does not train; the comparison
    model trains on 8.
- **The HAT expects "small":** the eval side holds about 12 cases from 2 keys.
- **Rationale:** the owner's choice, so that a first reading exists now.

**DD10: `dbug train` runs the comparison and reports it.**
- **The steps:**
  1. build the cases, their suites (DD2) and the split (`measure.split`);
  2. count examples and check the minimum (DD9);
  3. train the comparison model on the train side;
  4. score stock, keyword and trained on the eval side;
  5. train the shipped model on all examples;
  6. prune (DD8).
- **Scoring** reuses measure's run with a `trained` ranker on the same cases and suites:
  - every suite is indexed under each model first, with the trained run using
    `dataclasses.replace(config, model_repo=..., model_revision=..., model_source="local")`;
  - `refresh_budget=0`, and each result's mode is recorded;
  - trained-minus-stock differences are paired per case and bootstrapped by key
    (`measure.paired`).
- **`_search` handles rankers by kind:**
  - `stock` and `trained` are semantic: the same "no vectors", "keyword mode" and "partial
    vectors" exclusions apply to both, so a trained search that fell back to keyword is
    excluded, never scored;
  - `keyword` is keyword-only;
  - `counts` gains `excluded_from_trained` beside `excluded_from_stock`.
- **`RANKERS` is per run:** `("stock", "keyword")`, plus `"trained"` when a model is given.
  - The loops in `measure.py`, `measure_html.py`'s ranker list and the page tests take the
    run's rankers.
  - A page with no trained row is unchanged.
  - The paired section gains trained-minus-stock beside stock-minus-keyword.
- **Output:** a `doodlebug.train/1` JSON report (`TRAIN_SCHEMA` in `versions.py`):
  - both models' `doodlebug-train.json`, or why one was not trained;
  - the comparison, as a `doodlebug.measure/1` report with the `trained` row;
  - the eval-label overlap count (DD6);
  - the cost: seconds per step, peak memory, and the indexing time of the eval suites under
    the trained model.
- **`--html FILE`** writes the comparison page: measure's page with the trained row and the
  paired section. Standard terms are glossed (the owner's rule).
- **`dbug measure --model <revision>`** adds the `trained` ranker on its own, for a model of
  this project.

**DD11: The cost is measured, not estimated.**
- **What is measured:** the shipped model on the-one's records (23 examples), once on the GPU
  and once on the CPU.
  - Wall time per step, and peak memory: `torch.cuda.max_memory_allocated` on the GPU, the
    `ru_maxrss` delta on the CPU.
  - N, and the load average before and after.
  - Re-indexing the-one's in-scope suite with the trained model. Search encoding is CPU-only
    (`semantic.Model`), so re-indexing, not training, is expected to dominate, and the table
    says so.
- **The GPU run needs a CUDA build of torch,** in a separate environment under
  `workspaces/gpu/` (`uv venv`, then `uv pip install -e ".[semantic]" --torch-backend auto`).
  That is a large download, so the owner is asked before it runs. The repository's own
  `uv sync` stays CPU-only, and the separate environment never rewrites `uv.lock`.
- **The CPU opt-in:** if CPU training of the-one's shipped model takes more than 30 minutes,
  CPU training requires `--device cpu` explicitly, and the docs say so. That follows the
  mission's rule ("CPU training is measured first"). At about 23 examples it is expected to take
  minutes.

### Prerequisites
- [x] **the-one's clone** at `workspaces/rec/the-one`: plain, fast-forwarded to `657a2323`,
  with 127 records. Every crew prompt that runs against a consumer names this path.
- [x] **The base model** is in the local hub cache (`semantic.available` returns None).
- [x] **No open squawks.** 0004 (background build from the MCP server) is completed, as the
  mission's Known Issues asked before this flight.
- [x] **The RTX 4060 (8 GB)** is present and free (`nvidia-smi`: 1.2 GB used).
- [x] **The data was checked before the spec** (debrief recommendation 2): E's coverage and the
  example counts (DD2, DD6).
- [ ] **A CUDA torch environment** in `workspaces/gpu/`, set up in Leg 4 after the owner
  approves the download (DD11).

### Pre-Flight Checklist
- [x] All open questions resolved
- [x] Design decisions documented
- [ ] Prerequisites verified (the GPU environment waits for Leg 4, by design)
- [x] Validation approach defined
- [x] Legs defined

---

## In-Flight

### Technical Approach
1. **The suite** (Leg 1):
   - the `git.py` helpers;
   - the engine overlay;
   - measure's suites, the `overlay` field and the counts per basis;
   - `--until`, `case_ids` and `cases_digest`.

   Real measure runs on both projects are logged per basis before any training code exists.
2. **Local models and the trained ranker** (Leg 2), testable with the tiny model and no
   training:
   - the shared pooling function;
   - `local/` storage, the resolver, the load check, the config refusal and retention;
   - `Cache.drop_vectors`;
   - per-run `RANKERS` and `_search`'s handling of the trained ranker;
   - `dbug measure --model`;
   - every page change for a third ranker: the trained row and the trained-minus-stock paired
     section.
3. **`dbug train`** (Leg 3):
   - `train.py`: examples, anchors from `query_pieces`, hard negatives, the loop and the edges;
   - the minimum;
   - the `doodlebug.train/1` report and `--html`.

   The loop's constants are pinned by a test before any real training, and tests use the tiny
   random model.
4. **Real training, cost and release** (Leg 4):
   - `dbug train` on the-one's clone and on doodlebug;
   - cost on the GPU and the CPU;
   - docs: README, `docs/interface.md`, CLAUDE.md;
   - version 0.6.0.
5. **HAT** (Leg 5): the owner reads the-one's comparison page.

### Checkpoints
- [ ] With the overlay unset, the query and MCP suites pass unmodified.
- [ ] Real measure runs logged per basis with N: the-one 29 of 29 and doodlebug 32 of 32 cases
  with every label rankable, or the difference explained.
- [ ] The training constants are pinned by a test before any real training.
- [ ] A trained tiny model loaded through `semantic.load` encodes as the trainer does (atol
  1e-4).
- [ ] `dbug train` on the-one's clone writes both models outside the repository (`git status`
  clean), and the report's comparison has N, the verdict and the paired differences.
- [ ] The GPU and CPU cost are logged with N and host load.
- [ ] The owner passes the HAT.

### Adaptation Criteria

**Divert if**:
- **The real `merged` run makes fewer than 80% of the-one's cases fully rankable.** Re-plan the
  basis.
- **CPU training of the-one's shipped model takes more than 30 minutes.** Apply DD11's opt-in,
  and re-plan the device policy with the owner if it takes more than 2 hours.
- **The encoding check fails:** a trained model's vectors through `semantic.load` differ from
  the trainer's for the same text.
- **The real example count on the-one falls below 20,** against the planned 23. Report it to the
  owner before the HAT.

**Acceptable variations**:
- Batch size, if 16 does not fit the 8 GB GPU at the anchor length. Logged with the reason.
- The page's layout for the trained row.

### Legs

> **Note:** These are tentative suggestions, not commitments. Legs are planned and created one
> at a time as the flight progresses.

- [x] `ranking-suite`: the git helpers, the engine overlay, measure's suites and `overlay`
  field, and the frozen set (`--until`, `case_ids`, `cases_digest`); real runs on both projects
  (DD2, DD3, DD5).
- [x] `local-models`: shared pooling, `local/` models (storage, resolver, load check, config
  refusal, retention), `drop_vectors`, the `trained` ranker, `dbug measure --model`, and the
  page's trained row (DD7's encoding path, DD8, DD10).
- [x] `train`: `train.py` (examples, anchors, negatives, loop), the minimum, and the
  `doodlebug.train/1` report with `--html` (DD6, DD7, DD9, DD10).
- [x] `train-cost-release`: real training on both projects, GPU and CPU cost, docs, and 0.6.0
  (DD11).
- [ ] `hat-train-and-compare`: the owner reads the-one's comparison page; fixes inline.

---

## Post-Flight

### Completion Checklist
- [ ] All legs completed
- [ ] Code merged
- [ ] Tests passing
- [ ] Documentation updated

### Verification
- `uv run pytest -m "not slow"` and ruff pass.
- `dbug measure --repo workspaces/rec/the-one --all` reports each case's `overlay` and the
  counts per basis.
- `dbug train --repo workspaces/rec/the-one --all --html <page>` writes two models under the
  per-user cache, never in the clone (`git status` stays clean), and a report with N, the
  verdict, and trained, stock and keyword recall@k with paired differences.
- `dbug train` on doodlebug reports "17 of 20 examples" (or its count at the time) and trains
  only the comparison model.
- The cost table in `docs/interface.md` gives GPU and CPU time, peak memory, N and the
  re-indexing time.
- The owner passes the HAT.
