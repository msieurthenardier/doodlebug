# Mission: Learn from test runs

**Status**: completed

## Outcome

A project's own test runs make doodlebug better at choosing that project's tests. Each run of a
project's tests is recorded: which tests ran, which passed, and which failed. In the background,
without slowing anyone down, doodlebug retrains its small model on those records. Searches move
to the new model once it is ready. Each retraining says, with numbers, whether the new model found
recorded failures better or worse than the stock model.

## Context

Mission 01 built the search (keyword plus a small embedding model) and the results record
(`doodlebug.record/1`, `dbug record`, `dbug tag`). Sortie 01 made it installable, reachable by
agents over MCP, and in use on the-one. Training was always planned as "an important part of
the product" (`docs/working-notes.md`, 2026-12-13), and was out of scope for Mission 01 only.
`docs/interface.md` ("Results and training: two flows") already describes the shape:
- results are recorded per run;
- a trainer learns from main, one merged change at a time;
- `real` failures are labels;
- `flaky` failures never train selection.

**Evidence so far** (`docs/research_notes/`):
- **Fine-tuning on edit history barely helped.** It used the tests people edited together with
  code, never failures.
  - **Proxy evaluation, 5 repositories:** fine-tuning granite-small added −1.2 to +4.4 points at
    5% of the suite. After fusion with keyword search, the gain was +0.6 to +2.5 points, and
    −0.6 on one repository.
  - **Real CI failures, 215 cases:** the tuned model alone added +1.4 to +3.3 points (not
    paired-tested). Fused with keyword search it scored 53.0%, against 53.5% without tuning.
  - **the-one produced no training examples at all:** no commit had edited an expensive test
    together with code.
- **Failures have never been tried as a training label.** The worst misses on real failures are
  tests that share neither paths nor words with the change, for example a stylesheet change
  that broke a homepage test. Only failure data can teach those links.
- **Most raw failures are noise.** 60–87% of raw CI failures were flakes or breakage already
  on main.
  - A test's own history predicted flakes moderately (AUC about 0.67–0.70); its code did not.
  - Ranking flaky tests lower hurt: −7.2 points at 1% of the suite (166 cases).
- **Cost:** a full fine-tune of granite took 1.3–13 minutes on the laptop GPU (RTX 4060, 8 GB,
  this machine). CPU training was never measured. A new model means re-indexing: 491 s on CPU
  for the-one's 259 browser test files (Sortie 01), and seconds to about a minute on the GPU.

**No data exists yet.** Records start when recording starts, so the comparison of with and
without training builds up over time. Early training sets will be small, and their numbers are
labelled as such.

**The owner's decisions (2026-12-17):**
1. **Recording**
   - Record from now on. No history is imported.
   - Record passes and re-runs as well as failures.
   - Capture every run. Under test-driven development the first run of new tests fails before
     the code exists, and that may be the most valuable run of all.
   - Whether runs share a file or get one each does not matter to the owner.
   - doodlebug does not control how a project runs its tests. It records whatever runs
     happen, and does not require a runner to re-run failures.
   - Records are committed in the project and reach main with the branch.
   - Both the-one and doodlebug record.
2. **Training data**
   - `flaky`, `broken_base` and `infra` failures never become training examples.
   - Flaky tests are never ranked lower.
3. **How training runs**
   - Each training is a full rebuild from the base model on the whole record collection.
     Incremental updates come later.
   - Training uses whatever the machine has: the GPU if present, otherwise the CPU.
   - It runs in the background, throttled. Neither development nor searches wait on it.
4. **The model**
   - The base model is configurable, with granite-embedding-small-english-r2 as the default.
   - When a training completes, searches switch to the new model as soon as its index is
     complete: always, not gated on the comparison. The comparison is reported either way.
     - **Amended 2026-12-22** (Flight 5 planning, the owner): by default searches switch only when
       the comparison has at least 8 eval keys and the new model is no worse than stock. The
       config can force the trained or the stock model.
   - No training happens below about 20 usable failures (failures left after flaky, broken
     and infra ones are removed). Until then searches use the stock model, and status says
     how many usable failures have been collected.
   - CPU training is measured first. If it takes hours, it needs an explicit opt-in.
5. **Packaging:** doodlebug stays an installed tool, not a container.
6. **Later:** a flaky-test report and per-test flags are likely a follow-up sortie, once data
   exists.

## Success Criteria

- [x] **Every test run is recorded.** When a recording project runs its tests through its usual
  command, a results record is written for that run.
  - The record lists each test that ran, with its outcome on each attempt (passed, failed,
    errored, skipped).
  - Every run is kept, including a first run in which new tests fail before their code exists.
  - When the records hold both a pass and a failure for the same test on the same commit, that
    failure is marked as a verified flake without anyone tagging it.
  - A record keeps enough to rebuild, at training time, the change the run tested, even after
    the branch is squash-merged and deleted.
  - Recording adds no step for the person or agent running the tests, and changes nothing about
    how the tests run.
  - The files recording adds to a project stay within a budget for count and size that Flight 1
    sets.
- [x] **Recording works on two real projects.** the-one and doodlebug both record their runs.
  - Their records are committed with the branch that produced them and reach main when it
    merges.
  - the-one's part is a change in the-one, reviewed and merged by its owner.
- [x] **One command trains a project model.** From the records on main, one command trains a new
  model for the project, once there are at least about 20 usable failures.
  - It starts from the configured base model, with granite-small as the default.
  - It uses a GPU when the machine has one, and otherwise the CPU.
  - It sends nothing over the network.
  - Failures tagged `flaky`, `broken_base` or `infra` are left out of training.
  - The trained model is kept on the user's machine, outside the project, and is never
    committed.
  - Searches encode text with the trained model exactly as they do with the stock model.
  - Old models and their vectors do not pile up without limit.
- [ ] **Training never gets in the way.** Training runs in the background, at low priority, when
  enough new usable failures have arrived.
  - Running tests, committing and searching never wait for it.
  - It never starts during a test run, or while the machine is busy.
  - Searches keep using the current model until the new model's index is complete, then switch
    in one step, when the comparison supports it or the project's config asks for it.
  - A project can go back to the stock model by configuration.
- [x] **Each training says how it did.** After each training, doodlebug reports how often the new
  model and the stock model found recorded failures they were not trained on, using a time
  split.
  - The metric is fixed before any data is scored: recall at fixed fractions of the suite, as
    in the research.
  - The compared model trains on the older records and is scored on the newer ones. The model
    that ships trains on all of them, and the report says so.
  - The report gives N, and labels a small set as small.
  - The numbers are reported whichever way they come out.
  - `dbug status` shows the latest comparison and which model searches use.
- [x] **The cost is known.** Training time and peak memory for the-one are measured on this
  machine's GPU and on its CPU, with N and host load. The re-indexing time is included.
- [x] **The docs describe it.** The README, `docs/interface.md` and `CLAUDE.md` describe:
  - recording;
  - training and the switch-over;
  - where models live;
  - how to go back to the stock model.

## Stakeholders

- **The owner**, who runs the-one and doodlebug and wants their selection to improve with use.
- **Coding agents in those projects**, which ask doodlebug for tests and should get better
  answers over time without doing anything differently.
- **the-one**, whose test runner gains a recording step and whose repository gains committed
  records.

## Constraints

- **Searches stay offline and fast.**
  - Training is never on the search path, and a search never waits for training or loads
    training code.
  - Training is offline too: the base model is fetched ahead of time, as today.
- **The core stays consumer-free.**
  - Nothing under `src/doodlebug/` names the-one's paths, commands or conventions.
  - the-one's recording step is a change in the-one, made in a plain clone and merged by its
    owner.
  - doodlebug's own development never writes into the-one's working tree or `.git`, and
    the-one's safety rules in `CLAUDE.md` apply to every run there.
- **Models and data stay local.**
  - Trained models live in a per-user location outside every project, and are never committed.
  - The only data committed is the records, in the recording project.
- **Report what was measured.** Comparisons are given with N, and small sets are labelled small.
  - Evaluation uses a time split: a model is never scored on failures from records it trained
    on.
  - The sealed held-out rules in `CLAUDE.md` apply.
- **Full rebuilds only.** Incremental or replay training is out of scope.
- **The process rule holds.** Apart from git, the package starts processes only in
  `background.py`, and only when the CLI passes its hook. Training's background job follows that
  rule.
- **Flaky tests are never ranked lower.**
- **The repository is public.** No private project names, local paths or personal details go into
  tracked files.
- **Optional extras stay optional.** Training dependencies are imported only by the training
  code, as `torch` is today. An install without them still records and searches.

## Environment Requirements

- **Development:** this WSL2 machine, Python with uv, git.
- **GPU training:** the RTX 4060 Laptop GPU (8 GB) on this machine, with CUDA builds of torch
  for training (`uv tool install --torch-backend auto` or an equivalent). The repository's own
  `uv sync` pins CPU torch, so GPU tests and measurements need a separate environment. CPU
  training must also work, and be measured.
- **The model:** granite-embedding-small-english-r2, already in the local model cache
  (`dbug model fetch`).
- **the-one:** recording is set up and tried in a throwaway plain clone, following the-one's
  safety rules:
  - test runs through `scripts/run-tests.sh` only;
  - `THE_ONE_TEST_NETNS=1`;
  - `THE_ONE_TEST_HISTORY=0` in clones;
  - at most 3 lanes.

  The owner's own the-one checkout is not touched.

## Open Questions

- **The record format.** Should passes and attempts be added to `doodlebug.record/1`, or go in
  a new version? Today a run with no failures writes nothing.
- **Record volume and committing.** Every run is kept and committed. Does that mean one file per
  run or per branch, what size budget, and who commits (the agent with its work)? For passes, is
  a per-file list enough, rather than one entry per case?
- **What the training query is.** For a failure on a branch: the branch's whole diff against its
  merge base, or the diff at the failing commit? What does the record store so the diff survives
  a squash merge?
- **Red-first runs.** Under test-driven development, new tests fail before the code exists.
  These are a different label from an existing test that a change broke. How do the two labels
  differ in training, and do red-first failures count toward the minimum of 20?
- **Linking records to merged changes.** `docs/interface.md` plans to link records to squash
  commits through the PR number, but nothing builds that link. Is it needed, or do records carry
  their own diffs?
- **Training labels beyond failures.** Should tests added or edited together with the code on
  main also train the model? That label is free and already in git, but on the-one it produced no
  examples for the expensive tests in the research.
- **When to retrain.** After how many new records or failures, and how often at most?
- **Training stack and dependencies.** sentence-transformers or a plain torch loop, which
  optional extra, and how GPU builds of torch are installed beside the CPU-only default.
- **What "idle" means.** Which signal counts as idle: load average, a test runner's process, GPU
  use? Lowering a process's CPU priority does not stop it from competing for the GPU.
- **How the trained model is identified.** Possibly a hub-shaped directory under doodlebug's
  per-user directory, with a SHA-256 of the weights as its revision. That would let the cache
  key, config validation and model loading stay unchanged.

## Known Issues

- [x] Sortie 01 squawks 0004–0006 (a background build started from the MCP server, README
  operational notes, `render_json`'s home). 0004 touches the background-process code that
  background training extends, so it had to be completed before Flight 4. All three are
  completed: 0006 in Flight 1, and 0004 and 0005 in the 2026-12-21 turnaround (PR #11).
- [ ] Storing the tested state's test files (option C, the Flight 3 debrief) is deferred: a
  later flight or sortie, if ranking against the merged tests (option E) leaks too much.
  Decided at Flight 4 planning.
- [ ] `measure.measure` is about 540 lines with 14 parameters (the Flight 4 debrief). Splitting it
  into stages is deferred to a maintenance flight: Flight 5 does not change its signature.
- [x] doodlebug's own repository ignores `.doodlebug/`, the default results directory. Its
  records need a committed `[results] dir`. Done in Flight 1: `test-records/`.

## Flights

> **Note:** These are tentative suggestions, not commitments. Flights are planned and created one
> at a time as work progresses. This list will evolve based on discoveries during implementation.
>
> **Renumbered 2026-12-18** (Flight 1 debrief): "Usable stored changes" was inserted as Flight 2.
> In artifacts written before then, "Flight 2" means Measure (now Flight 3) and "Flight 3" means
> Train and switch (now Flight 4).

- [x] Flight 1: **Record every run.**
  - Settle the data contract while commits still exist: passes, every run including red-first
    runs, the stored change, and the size budget.
  - Recording is wired into doodlebug's own test runs, with a committed results directory.
  - the-one's runner records through a PR in the-one.
  - A HAT checks that records reach main in both projects.
  - Recording starts as early as possible, so data builds up while the later flights are built.
- [x] Flight 2: **Usable stored changes.** From the Flight 1 debrief: none of the 4 diffs the-one
  stored holds a source or test file.
  - The stored diff fills with what a training query needs: source near the failing tests first,
    then tests, then other files, smallest first; a file that does not fit is skipped, not the end.
  - A per-file limit well under the 64 KB total.
  - A manifest of files cut for size (path and line counts, no content). Withheld files are
    counted per rule and per kind, never named.
  - Local runs diff against the merge base with a target branch, so committed branch work is
    included.
  - Checked on real output: a red-first run in the-one stores source files.
- [x] Flight 3: **Measure.**
  - A harness turns records into training and evaluation examples.
  - It runs the time split and scores the stock model, with N, before any training exists.
  - It answers whether the data can support a comparison, before the training machinery is
    built.
- [x] Flight 4: **Train and compare.** *(Split from "Train and switch" on 2026-12-21, at
  Flight 4 planning.)*
  - The ranking suite: each failure is ranked against its commit plus the tests its branch's
    merge added, so red-first failures can be scored.
  - `dbug train`: a full rebuild from the base model, on any device, offline, leaving flaky,
    broken and infra failures out; the shipped model needs at least 20 examples.
  - The comparison: a model trained on the older records, scored against stock on the newer
    ones.
  - Cost is measured on the GPU and on the CPU.
  - A HAT on the-one with real recorded data.
- [x] Flight 5: **Switch and background.**
  - Searches switch to the trained model once its index is complete and the comparison supports
    it, and the project can force it or go back to stock.
  - Background training starts when the machine is idle, and is throttled.
  - `dbug status` shows the latest comparison and which model searches use.
- [ ] Flight 6 *(optional)*: Alignment, a hands-on session to try it together and adjust. *(Not flown:
  the owner closed the mission on 2026-12-24.)*
