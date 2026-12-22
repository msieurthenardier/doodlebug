# Leg: train-cost-release

**Status**: completed
**Flight**: [Train and compare](../flight.md)

## Objective
The comparison is scored on the eval side only, as DD10 step 4 says. Training then runs for
real on both projects. The GPU and CPU cost is measured and written into the docs (DD11), and
doodlebug is released as 0.6.0.

## Context
- **Leg 3 landed `dbug train`.** Read its flight-log entry.
  - **Its real run on the-one** (CPU, 32.5 minutes end to end):
    - 23 examples in all, 13 on the train side;
    - fits of 83 s and 131 s;
    - peak memory of 2.8 and 5.2 GB (the process high-water mark);
    - scoring took 1647 s, almost all of it re-indexing under the new vector key.
  - **The two models are in the per-user cache:** `deaf1735…` (compare) and `3c356f3d…`
    (shipped).
- **The defect this leg fixes first: the comparison is not held out.**
  - `measure.measure` summarises every scored case, so the trained row's recall includes the 17
    train-side cases the comparison model learned from.
  - DD10 step 4 says "score stock, keyword and trained on the eval side".
  - Leg 3's Developer recomputed the eval side by hand from the report's case rows: trained
    minus stock is +0.542 at 1% and 0 at 5/10/25%, over 12 cases from 2 keys.
  - `dbug measure --model <compare>` has the same defect.
- **The GPU run needs the owner's approval** for a CUDA build of torch in `workspaces/gpu/`
  (DD11). The Flight Director passes the answer in the implementing prompt.
  - **Without approval,** the GPU row is "not measured (owner approval pending)", and
    everything else in this leg still lands.
- **The repository's torch is `2.11.0+cpu`.** `uv sync` and `uv.lock` are never changed by the
  GPU environment.

## Inputs
- `src/doodlebug/measure.py:measure`:
  - `scored_cases`, `case_ids`, `cases_digest` and `split(...)`;
  - the summaries per group (`items = [... for c, q, _, outs in scored_cases ...]`);
  - `paired`, `verdict`, and the case rows.
- `src/doodlebug/train.py:train`: the pre-run's `train_keys` and `eval_keys`, the
  `comparison_valid` check (`comparison["cases_digest"] == pre["cases_digest"]`), and the
  compare model's meta (`side`, `cases_digest`).
- `src/doodlebug/cli.py`: the `measure --model` path (`models.resolve` returns the meta).
- `src/doodlebug/measure_html.py`: the summary tables, the verdict and the case rows.
- `src/doodlebug/__init__.py:__version__` and `README.md`: 0.5.0 appears at lines 16, 45 and 48.
- `docs/interface.md`: the `dbug train` section from Leg 3.

## Outputs
- **`measure.measure(..., score_side="all" | "eval")`.** The default is `"all"`, so plain
  `measure` is unchanged.
- **`train` passes `"eval"`.** `cli measure --model` passes `"eval"` when the model's meta
  names the `compare` side.
- **The page** shows which side was scored.
- **A cost table** in `docs/interface.md`.
- **Version 0.6.0.**
- **Real-run numbers** in the flight log.

## Acceptance Criteria

### Scoring the eval side
- [ ] **`measure.measure(..., score_side="eval")` scores only the eval side.**
  - The split is computed over all scored cases, as now, and the verdict is unchanged.
  - Every summary, every group and every paired difference (stock minus keyword, trained minus
    stock) is computed only over scored cases whose `key_text` is in `split["eval"]["keys"]`.
  - Train-side cases stay in the case rows, each marked with its side (`"side": "train" |
    "eval"`), and are not counted.
- [ ] **`case_ids` and `cases_digest` still cover every scored case,** so a digest means the same
  thing in both modes.
  - The report gains `run.score_side`, `counts.scored_eval` and `eval_case_ids` (the sorted ids
    of the counted cases).
- [ ] **`score_side="all"` gives a report identical to today's,** with `run.score_side: "all"`
  and every case row marked with its side. The existing measure tests pass with only those
  additions accepted.
- [ ] **When the eval side has no scored case,** the summaries are empty, and a note says
  "no eval-side case was scored". Nothing crashes.
- [ ] **`train.train` passes `score_side="eval"`.** Its `comparison_valid` check is unchanged
  (the digest covers every scored case).
- [ ] **`dbug measure --model REV` passes `score_side="eval"`** when the model's
  `doodlebug-train.json` names `compare` among its sides.
  - When the current `cases_digest` differs from the model's, a note says so: "the records
    changed since this model was trained; its train side may now be scored".
  - A `shipped` model is scored over all cases. The page's existing gloss says it was trained
    on every record.
- [ ] **The page:**
  - above the summary tables, it states "Scored on the eval side: N cases from K keys; the M
    train-side cases are listed but not counted" (or "Scored over every case");
  - the case rows show their side;
  - the Training section's figures are unchanged;
  - with `score_side="all"` and no `trained`, the page differs from today's only by the side
    column and the one sentence.
- [ ] **Tests:**
  - an eval-only report counts only eval cases, and its paired differences use only eval pairs;
  - the default is unchanged apart from the new fields;
  - an empty eval side;
  - `cli measure --model` with a compare meta passes `"eval"`, and with a shipped meta passes
    `"all"`;
  - the train run's comparison has `run.score_side == "eval"`.

### The real runs
- [ ] **the-one on the CPU:** `dbug train --repo workspaces/rec/the-one --all --device cpu
  --html .../leg4/the-one-cpu.html > .../leg4/the-one-cpu.json`, in the background, with
  `uptime` logged before and after.
  - If the CPU fits are deterministic, the revisions equal Leg 3's and the vectors are reused.
    Log whether they were.
- [ ] **the-one on the GPU, only if the owner approved:**
  - **Setup:** `uv venv workspaces/gpu/.venv`, then `VIRTUAL_ENV=workspaces/gpu/.venv uv pip
    install -e ".[semantic]" --torch-backend auto`. Check that `git diff --quiet uv.lock`
    holds afterwards and that `torch.cuda.is_available()` is true there.
  - **The run:** `workspaces/gpu/.venv/bin/dbug train --repo workspaces/rec/the-one --all
    --device cuda --html .../leg4/the-one-gpu.html > .../leg4/the-one-gpu.json`.
  - **GPU training is not bit-reproducible,** so new revisions are expected. Re-indexing (CPU
    search encoding) is paid again. Log it.
  - **Without approval,** skip this and record why.
- [ ] **doodlebug on the CPU:** `dbug train --until <the time this leg starts, UTC> --device
  cpu --html .../leg4/doodlebug-cpu.html > .../leg4/doodlebug-cpu.json`, from the repository
  root.
  - It is expected to fall below 20 examples and train only the comparison model. Log the
    count.
  - **If it reaches 20 or more** (records keep growing), log it as measured; it is not a
    failure.
- [ ] **Logged in the flight log, per run:**
  - the examples per set and group;
  - compare and shipped, trained or why not;
  - the eval-side recall@k at 1/5/10/25% for trained, stock and keyword;
  - `trained_minus_stock`, the verdict and N;
  - `comparison_valid`, and the overlap;
  - each fit's seconds, steps, batch used and peak memory (with its kind);
  - the scoring seconds (re-indexing), the end-to-end seconds, and the load average before and
    after.
- [ ] **A single fit over 30 minutes on the CPU stops the leg** with a report (the divert
  criterion).
- [ ] **Afterwards:**
  - `git -C workspaces/rec/the-one status --porcelain` is empty;
  - the models directory holds at most 2 per side, and no `.tmp-*` or `.tomb-*` directory;
  - `uv.lock` is unchanged.

### Docs and release
- [ ] **`docs/interface.md` gains a "Training cost" table** from the measured runs: project,
  device, N examples, the fit's seconds, steps, peak memory and its kind, the scoring and
  re-indexing seconds, the end-to-end seconds, and the load average.
  - It states that re-indexing dominates (or what dominated instead), and when the numbers
    were measured.
  - Unmeasured rows say so.
- [ ] **`docs/interface.md`'s `dbug train` and `dbug measure --model` sections** say the
  comparison is scored on the eval side.
- [ ] **Version 0.6.0:**
  - `src/doodlebug/__init__.py`;
  - README's version line and both install URLs (`@v0.6.0`);
  - README's one-line summary of what the version adds (training and comparison);
  - any test that pins the version passes.
- [ ] **CLAUDE.md** names `score_side` where it describes measure's report, if it describes
  one there.
- [ ] `DOODLEBUG_RUN_LABEL=agent:developer uv run pytest -m "not slow"` passes, and so do
  `uv run ruff check .` and `uv run ruff format --check .`.

## Verification Steps
- `uv run pytest tests/test_measure.py tests/test_measure_html.py tests/test_train.py -q`.
- The quick suite and ruff.
- `jq '.comparison.run.score_side, .comparison.counts.scored_eval'` on each real run's JSON
  gives `"eval"` and the eval count.
- `git diff --stat uv.lock` is empty.
- `uv run dbug --version` prints `0.6.0`.

## Implementation Guidance
1. **`score_side` in measure,** then the page, train and cli, then the tests.
2. **The quick suite.**
3. **The real runs, in the background, one at a time** (they share the CPU):
   - the-one on the CPU;
   - then the GPU run, if approved;
   - then doodlebug.
4. **The cost table and docs,** then 0.6.0.

## Edge Cases
- **A model whose meta names both sides** (identical weights): treat it as `compare`, scored on
  the eval side.
- **A model saved before this leg** (no `side` in its meta): score all cases, with a note.
- **The GPU environment's `dbug` loads the per-user cache's models.** The cache path is the same
  (`$DOODLEBUG_CACHE`, else XDG, else `~/.cache/doodlebug`), so both environments share
  vectors and models. Log that.
- **A CUDA OOM:** Leg 3's halving fallback applies. Log the batch used.

## Files Affected
- `src/doodlebug/measure.py`, `measure_html.py`, `train.py`, `cli.py` and `__init__.py`.
- `tests/test_measure.py`, `tests/test_measure_html.py` and `tests/test_train.py`.
- `docs/interface.md`, `README.md` and `CLAUDE.md`.
- The flight log.

## Design Review Amendments (binding; they override the text above where they differ)
1. **Where the filter goes.** Build `side_of = {key_text: "train" | "eval"}` right after
   `split`. `split[...]["keys"]` holds dicts, so use `k["key_text"]`.
   - **In eval mode, filter the `Ranked` lists** (`rankeds`) to eval keys. That can happen
     after the build loop, or at every `group_summary`, `bootstrap`, `per_key` and `paired`
     call site. Either way, everything downstream follows.
   - **`coverage` is filtered too.**
   - **`by_case`, which feeds the case rows, is not filtered.**
2. **What stays run-wide, said in the docs:**
   - `counts` (`scored`, `unrankable`, `excluded_from_*` and the rest);
   - `fused_share*`, `*_calls`, per-tree rows, `run.searches`, `case_ids`, `cases_digest` and
     the verdict.

   Searches still run for train-side cases.
   - `counts.scored_eval` is `split["eval"]["cases"]`.
   - `eval_case_ids` is always the eval side's sorted ids, in both modes.
3. **A case row's `side` is `"train"`, `"eval"` or null** (a case on neither side, because its
   key has no scored case). The page shows "-" for null. In eval mode, such cases are not
   counted.
4. **Readers tolerate older reports.** The renderer reads `c.get("side")` and
   `run.get("score_side")`, and treats a missing value as `"all"`. A test checks that a report
   with neither field still renders.
5. **The verdict line follows the scored side.** In eval mode, `_verdict_html`'s "N scored
   cases from K changes" uses `scored_eval` and the eval keys, so it agrees with the new
   sentence.
6. **Detecting the side in `measure --model`:** `"compare" in meta.get("sides",
   [meta.get("side")])`.
   - A test covers a model with `sides == ["shipped", "compare"]` and `side == "shipped"`: it
     is scored on the eval side.
   - The digest-mismatch note is appended to `report["notes"]` in cli, before the JSON is
     printed and the page is rendered.
7. **The GPU install** is `VIRTUAL_ENV=workspaces/gpu/.venv uv pip install --no-sources -e
   ".[semantic]" --torch-backend auto`. The project's `tool.uv.sources` pins the CPU index.
   - Before the run, assert that `torch.__version__` has no `+cpu` and that
     `torch.cuda.is_available()` is true.
   - Log `torch.__version__` and the device name.
8. **Version.**
   - Change `__init__.py:9`, and README lines 16 (with the training sentence), 45 and 48.
   - Then refresh the editable metadata (for example `uv sync --reinstall-package
     doodlebug`), so `tests/test_cli.py`'s check against `metadata.version` sees 0.6.0.
   - `uv.lock` must stay unchanged; check it.
9. **doodlebug's own run.**
   - Compute `--until` (`YYYY-MM-DDTHH:MM:SSZ`, UTC) at the start of the leg, before any pytest
     run, and use it for the doodlebug run.
   - Zero cases or examples is a valid measured result. Log it as measured.
10. **The divert applies to a fit's seconds** in `cost`, not to the end-to-end time.
11. **docs/interface.md's report reference** (around the `case_ids` and `cases_digest` list)
    gains `score_side`, `scored_eval`, `eval_case_ids` and the case row's `side`.

## Citation Audit
Checked on 2026-12-22, after Leg 3:
- `measure.py` has `scored_cases` (around line 1344), `case_ids` and `cases_digest`
  (1374–1566), `split` at 809, `verdict` at 829, and `RANKERS` at 847.
- `train.py` has `train_keys` and `eval_keys` (around line 583), the `comparison_valid` check
  near 700, and the meta `side` at 664 and 715.
- `cli.py` has the `measure --model` resolution at about line 576.
- README has 0.5.0 at lines 16, 45 and 48, and `__init__.py:9` is `__version__ = "0.5.0"`.
- The models in the cache are `deaf1735…` and `3c356f3d…`.
