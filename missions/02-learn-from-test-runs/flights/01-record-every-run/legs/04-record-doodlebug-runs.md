# Leg: record-doodlebug-runs

**Status**: completed
**Flight**: [Record every run](../flight.md)

## Objective
A plain `uv run pytest` in doodlebug's own repository records the session into a committed
results directory. It captures the tested state at the start and records at the end, through the
same library functions `dbug begin` and `dbug record` use.

## Context
- This is flight DD8. It depends on Legs 1, 2 and 3:
  - version-2 records;
  - `runstate.capture`;
  - `record_run(state=…)`;
  - the status summary, used to check the result.
- doodlebug's repository has **no root `doodlebug.toml`** today, and ignores `.doodlebug/`, the
  default results directory. The records must be committed, in the public repository, as the
  owner chose.
- Every run counts, including a partial `-k` run (the owner: capture every run). The Developer
  and Reviewer runs of later legs will therefore create records too. That is intended: they are
  real development runs.
- **The recording hook is test infrastructure, not package code.** It lives in
  `tests/conftest.py`. The core stays consumer-free, and nothing under `src/` names doodlebug's
  own layout.

## Inputs
- Legs 1–3's code.
- `tests/conftest.py`: the autouse `isolated` fixture and helpers.
- `.gitignore` (`.doodlebug/`), `pyproject.toml` (`[tool.pytest.ini_options]`, `addopts = "-q"`).

## Outputs
- **`doodlebug.toml`** at the root:
  - `[[tests]]` naming `tests/test_*.py`. None are marked expensive: doodlebug's suite is a
    single tier. The one entry has an explanatory comment;
  - `[results] dir = "test-records"`, a committed directory, not under `.doodlebug/`.
  - `dbug status` from the root works against it.
- **`test-records/`** with a short README (the scaffold's text, or a pointer to
  `docs/interface.md`). It is not ignored.
- **`tests/conftest.py`** hook:
  - **At `pytest_sessionstart`:** if recording is on, call `runstate.capture(...)`, with
    exceptions caught, and keep the state in memory.
  - **Collection:** `pytest_runtest_logreport` collects one `results.Execution` per test call
    (or per setup or teardown failure):
    - classname from the node id's class part;
    - name from the test name;
    - file from the node's path, relative to the root;
    - outcome mapped from pytest: passed, failed, skipped, and error for setup or teardown
      failures;
    - duration.
  - **At `pytest_sessionfinish(trylast=True)`:** call `results.record_run(executions, repo=…,
    state=…, mapper=…, universe=…)`. The mapper and universe come from the state's tests map
    (Leg 2's `mapping` helpers), with source `"library"`. The defaults apply: the branch key
    and a generated run id.
  - **When it does not record:**
    - `DOODLEBUG_RECORD=0` is set;
    - the session is collect-only (`--collect-only` or `--co`), or nothing ran;
    - the root is not this repository;
    - the process runs inside one of doodlebug's own test fixtures, where the `isolated`
      autouse fixture is per test and so has no effect at session level. Check the root
      instead.
  - **Failures are quiet.** Every error is caught and printed as **one line to stderr**
    (`doodlebug: recording skipped: <reason>`). The exit status is never changed, and nothing
    is printed on success apart from the recorder's own one-line summary, also to stderr.
- **`CLAUDE.md`:**
  - The "`.doodlebug/` in doodlebug's own repository stays gitignored" line gains "records go
    to the committed `test-records/` (`[results] dir`)".
  - "Data stays local" gains the exception for committed records.
  - A line says that development runs record automatically, the records are committed with the
    work, and `DOODLEBUG_RECORD=0` turns recording off.
- **The README's development section:** one line on the same.

## Acceptance Criteria
- [ ] `uv run pytest -m "not slow"` writes exactly one new `test-records/*.json` (version 2)
  with:
  - key `branch:flight/01-record-every-run`;
  - `state.captured: "begin"`;
  - `ran` covering the test files that ran;
  - a stored diff in `test-records/changes/` when the tree is dirty.
- [ ] `uv run pytest tests/test_tag.py` writes a record whose `ran` lists only that file.
- [ ] `DOODLEBUG_RECORD=0 uv run pytest -m "not slow"` writes no record.
  `uv run pytest --co -q` writes no record.
- [ ] A forced failure in the hook (for example a monkeypatched `record_run` raising, tested
  through a pytester-style subprocess) prints one stderr line and leaves the exit code and test
  results unchanged.
- [ ] `dbug status` at the root reports the records: `results.exists` is true, and the run and
  failure counts match.
- [ ] `git check-ignore test-records/x.json` reports nothing: the directory is not ignored.
- [ ] The fast suite passes, and its wall time changes by less than 2 s against Leg 3's figure
  at similar load.
- [ ] The flight log reports how many records and diffs this leg's own development produced,
  and their total size.

## Verification Steps
- Run the commands above and inspect `test-records/` with `ls` and `dbug status`.
- Use a subprocess test of the hook in a temporary copy, or a minimal temporary project with a
  copied conftest, or test the hook functions directly with fake reports. The implementer
  chooses, as long as the suite's own run is not disturbed.
- `uv run ruff check . && uv run ruff format --check .`

## Implementation Guidance
1. Add `doodlebug.toml` and `test-records/README.md`. Check `dbug status`.
2. Write the hook functions in `tests/conftest.py`, kept small. A helper module under `tests/`
   is fine.
3. Add the tests and docs.

## Edge Cases
- **Recording during the suite's own subprocess `dbug` calls:** they do not start pytest
  sessions, so there is nothing to guard.
- **A partial run:** recorded, with `ran` listing what ran.
- **A KeyboardInterrupt:** pytest still calls `sessionfinish`. Record what ran, as a real
  partial run.

## Files Affected
- `doodlebug.toml` (new), `test-records/README.md` (new)
- `tests/conftest.py` (plus an optional helper under `tests/`)
- `CLAUDE.md`, `README.md`

---

## Post-Completion
Completion steps — status transitions, flight-log update, checking off in the parent flight, and commit — are Flight Control protocol, driven by the execution workflow. Not repeated here.
