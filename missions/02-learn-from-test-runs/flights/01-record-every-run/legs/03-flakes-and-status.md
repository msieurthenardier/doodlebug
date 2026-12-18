# Leg: flakes-and-status

**Status**: completed
**Flight**: [Record every run](../flight.md)

## Objective
`dbug status`, and the MCP `index_status` tool, report a project's records:
- how many runs were recorded;
- failures by tag;
- usable failures, split into new tests and existing ones;
- verified flakes, derived across records;
- the size and health of the stored diffs.

Both surfaces are computed by one shared function, so their outputs are identical.

## Context
- Flight DD6 (flakes verify themselves across records) and DD7 (`dbug status` shows the records)
  are implemented here. The red-first flag `Entry.new`, `Record.state` and `Record.change`, and
  `runstate.read_change` come from **Leg 2**. The `ran` block, tiers and `schema_of` come from
  **Leg 1**.
- **Freshness contract (flight DD7).**
  - The source of truth is the record files and `changes/`.
  - Everything is recomputed on every call. Nothing is cached, so nothing is stale.
  - Reading is bounded: capped counts, with the number skipped reported.
- **Status today** is `engine.status(repo, config, rev, scope)`. It opens the cache read-only and
  never loads the model. Its result has schema `doodlebug.status/1`.
  - `cli.py` prints it (`args.command == "status"`).
  - `mcp_server.index_status` returns `engine.status(...)`, and a Sortie 01 test asserts the
    two are equal.
- **Module rules:**
  - `results.py` never opens the cache or imports engine or pipeline code.
  - The **shared full-status function** therefore lives in a small neutral module (for
    example `src/doodlebug/report.py`) that may import both `engine` and `results`.
  - `cli.py` and `mcp_server.py` call it, and `mcp_server` gains no import of `cli`.

## Inputs
- Legs 1 and 2's code (landed, uncommitted).
- `src/doodlebug/engine.py:status`.
- `src/doodlebug/mcp_server.py`: `index_status`, `_guarded`, its description text.
- `src/doodlebug/cli.py`: the `status` branch.
- `src/doodlebug/results.py`: `read`, `verified`, `FAILING`, and the version-2 types.
- `src/doodlebug/runstate.py`: `read_change`.
- `src/doodlebug/versions.py`: `STATUS_SCHEMA`.
- `tests/test_mcp_server.py`, which holds the status equality test.
- `docs/interface.md`'s status section.

## Outputs
- **`results.py`** (still no cache or engine import):
  - **`load_records(directory, *, max_files=20000) -> (records, notes, skipped)`**.
    - It reads `*.json` directly in the directory, sorted by name. `changes/` and the
      scaffold README are not records.
    - An unreadable or invalid file is counted in `skipped` with one note per kind, never
      raised.
  - **`derive_flakes(records) -> dict[id, FlakeEvidence]`**: a test id is a **verified flake**
    when, **on the same state**, the records hold a failure and a pass for it.
    - **The state.** For a version-2 record, the state is `Record.state.fingerprint`. For a
      version-1 record, it is `Record.tree`.
    - **A failure** is an entry whose `results` include `failed` or `error` in an attempt.
    - **A pass** is either of:
      - the entry's own `passed` result, as `verified()` uses today;
      - the id ran in an attempt of a record with the same state, with no failing result for
        it in that attempt, and not in that attempt's `skipped`.
    - **"Ran"** means the id is in `ran.ids`, or `ran.tier` covers it:
      - `all` covers every id;
      - `expensive` covers the ids whose failing entries carry `expensive: true`, from any
        record with that state;
      - `cheap` covers `expensive: false`.

      When an id's expensive flag is unknown (None), a tier shorthand does not count as a pass
      for it.
    - An attempt whose record noted a different state (Leg 2's note) still counts under the
      record's state. This approximation is documented.
    - Version-1 attempts have no `ran`, so only within-entry passes count.
  - **`summarize(directory, *, max_files=20000) -> dict`**, the `results` section:

    ```json
    {
      "dir": "<results dir, relative to the repo root when inside it>",
      "exists": true,
      "records": 0, "attempts": 0, "skipped_files": 0,
      "versions": {"1": 0, "2": 0},
      "failures": {"unknown": 0, "real": 0, "flaky": 0, "broken_base": 0, "infra": 0},
      "usable": {"total": 0, "new": 0, "existing": 0, "unknown": 0},
      "verified_flakes": 0,
      "changes": {"files": 0, "bytes": 0, "missing": 0, "corrupt": 0, "unreferenced": 0},
      "files": 0, "bytes": 0,
      "notes": []
    }
    ```

    - `failures` counts failing entries by tag.
    - `usable` counts failing entries not tagged `flaky`, `broken_base` or `infra`, and whose
      id is not a verified flake **on that entry's record's state**. It splits them by
      `Entry.new`: `true` counts as `new`, `false` as `existing`, and `None` or a version-1
      record as `unknown`.
    - `changes` counts the diff files in `changes/`, their bytes, the referenced diffs that
      are missing or corrupt (through `runstate.read_change`, capped at `max_files`), and the
      diff files no record refers to.
    - `files` and `bytes` cover the whole results directory.
    - With no results directory: `exists: false` and zeros.
- **New neutral module** (for example `src/doodlebug/report.py`):
  - **`status(repo, config, rev, scope) -> dict`** returns `engine.status(...)` plus
    `"results": results.summarize(results_dir)`.
  - The results directory is resolved from the **working tree's** config (`[results] dir`, or
    the default), even when `rev` is given, because records are working-tree files.
  - On a bare repository, or when no config is found, the section reports `exists: false` with
    a note.
  - The schema stays `doodlebug.status/1`. `results` is an added key, which the compatibility
    rule allows.
- **`cli.py`:** the `status` branch calls the shared function.
- **`mcp_server.py`:** `index_status` calls the shared function. Its description mentions that it
  reports recorded test runs, and the description test is updated.
- **Docs:**
  - `docs/interface.md`'s status section: the `results` keys, the definitions of usable and
    verified flake, the freshness contract and the caps;
  - the README, if it lists status fields;
  - `CLAUDE.md`: the neutral module's import rule.

## Acceptance Criteria
- [ ] **`dbug status` reports the records.** On a repository with no results directory,
  `results.exists` is false and every count is zero. With records, the counts match a
  hand-built fixture:
  - version-1 and version-2 files;
  - green and red runs;
  - a tagged flaky entry;
  - a `broken_base` entry;
  - new and existing failing tests.
- [ ] **A cross-record flake is verified.** Two version-2 records with the **same fingerprint**,
  one where test X fails and one where X ran (listed) and passed, make X a verified flake, and
  X's failure is not usable. With different fingerprints, X is not a flake, and its failure is
  usable.
- [ ] **The tier shorthand counts as a pass.** A record whose `ran.tier` is `expensive` counts
  as a pass for an id whose failing entry has `expensive: true`, on the same fingerprint. With
  `expensive: None`, it does not.
- [ ] **A within-entry flake counts too.** A failure and a pass on retry inside one entry make
  the id a verified flake. This matches `verified()`'s evidence, but without needing the
  `flaky` tag.
- [ ] **Unreadable files never fail the call.** An invalid file, an over-size file or a non-JSON
  file is counted in `skipped_files` with a note. Past `max_files`, the extra files are counted
  as skipped.
- [ ] **Diff health is reported:**
  - a referenced diff that is deleted counts as `missing`;
  - an edited one counts as `corrupt`;
  - an extra diff file no record names counts as `unreferenced`.
- [ ] **CLI and MCP are identical.** `mcp_server.index_status` returns exactly what `dbug status`
  prints, results section included. The existing equality test covers a repository with
  records.
- [ ] **No new imports where they don't belong.** `results.py` still imports no engine, pipeline,
  cache or model code. `mcp_server.py` does not import `cli` beyond what it did. The
  import-isolation tests pass and cover the new module.
- [ ] **Status stays read-only.** `dbug status` creates nothing in the repository or the cache.
  An existing test asserts this for the cache, and the leg extends it to the results directory.
- [ ] **The suite passes.** `uv run pytest -m "not slow"` passes, and ruff is clean.

## Verification Steps
- New tests in `tests/test_results.py` (or a new `tests/test_summary.py`):
  - `load_records`;
  - `derive_flakes` in every case above;
  - `summarize` counts;
  - caps and skipped files;
  - diff health.
- `tests/test_mcp_server.py`: the equality test with a results directory present.
- `tests/test_cli.py` or `tests/test_query.py`: `dbug status` output includes `results`, and
  status writes nothing.
- `timeout 900 uv run pytest -m "not slow" -q`, then
  `uv run ruff check . && uv run ruff format --check .`
- **Timing:** `summarize` over 1,000 synthetic records, logged with N = 3 and load average in
  the flight log.

## Implementation Guidance
1. `load_records` and `derive_flakes` in `results.py`, with tests from hand-built records.
2. `summarize`, including the diff health through `runstate.read_change`.
3. The neutral module's `status`, used by `cli` and `mcp_server`, with the equality test.
4. Docs.

## Edge Cases
- **Two records with the same fingerprint and the same failing id, no pass anywhere:** not a
  flake. Both failures are usable (two runs, two examples).
- **A version-1 and a version-2 record of the same commit tree with a clean state:** their states
  are equal (a clean fingerprint is the commit's tree), so they group.
- **The results directory is a symlink, or outside the repository through `[results] dir`:**
  `results_dir` already rejects paths outside the repository, and the same rule applies here.
- **A huge directory:** the cap applies, and the note says how many files were skipped.

## Design Review Amendments (cycle 1, binding)

These override the text above where they differ.

**1. The state is stored per attempt.**
- `Attempt` gains `fingerprint: str | None`. It holds the tested state's fingerprint for that
  attempt: the state passed in, or the one captured at record time.
- It is written for every version-2 attempt from now on. This is an additive field in
  `doodlebug.record/2`, which is unreleased, so no version bump is needed.
- `Attempt` also gains `changed: bool`, the attempt's `changed_during_run`.
- `record_run`'s transient "different state" note stays.
- Flake evidence groups by **(id, attempt fingerprint)**, never by the record's first state.
- The docs example and `entry_to_json`/`attempt` serialization are updated, and so are the tests
  that pin the shape.

**2. What counts as evidence:**
- **Within one outcome** (a retry inside one attempt of one entry): a `failed` or `error`
  result together with a `passed` result. This is always safe. Note that `verified()` spans
  attempts and is unchanged; `derive_flakes` does not use it.
- **Across attempts**, in one record or several: a failure in attempt A and a pass in attempt
  B, where both have the **same non-None fingerprint** and neither has `changed: true`.
- **Version-1 records** give within-outcome evidence only. Versions are never mixed.
- Unmapped entries (`id: None`) are never flakes.

**3. A pass from `ran`:**
- **No failure for that id in the attempt.** The id must have no failing result in that
  attempt, checked across **all** entries with that id, since parametrized cases share an id.
- **Listed in `ran.ids` and not in `ran.skipped`, or covered by the tier.** Tier coverage
  requires all three:
  - the id is not in `skipped`;
  - `skipped` is not cut by its cap;
  - the id's `expensive` flag is known. It is taken from entries with the same id and
    fingerprint, and if those flags conflict, there is no tier pass.
- **`ran.truncated > 0`:** an id missing from `ids` counts as unknown, not as a pass.

**4. Counts:**
- `verified_flakes` counts **distinct ids**.
- A **failing entry** is one with a `failed` or `error` result in some outcome.
- `failures` counts failing entries by tag.
- `usable` counts failing entries (one per record and entry), with `usable.distinct_tests` added.
  An entry is usable when its tag is not flaky, broken_base or infra, and its id is not a
  verified flake on that attempt's fingerprint.
- **Invariants:**
  - `usable.total == new + existing + unknown`;
  - `sum(failures.values())` equals the number of failing entries.
- `versions` counts by major, and other majors fall under `"other"`.

**5. Errors and config:**
- Status keeps failing exactly as today when there is no config, or on a bare repository
  without `--config`. The "no config, `exists: false`" sentence is dropped.
- **Config is loaded once:** `--config`, else `DOODLEBUG_CONFIG`, else the root. The `Config`
  object is passed to `engine.status`. The same holds in the MCP server.
- A `ConfigError` from `results_dir` (the `[results] dir` is outside the repository or in
  `.git`, or the repository is bare) becomes a note with `exists: false`. **Status never newly
  fails because of records.**
- Tests:
  - `--config` with a non-default `[results] dir`, through the CLI and through MCP;
  - a bare repository with `--config`.

**6. Bounded reading:**
- **Limits:** `max_files=5000` and a total budget of **256 MB** read. Files are read
  **newest first**, by name (run ids begin with a timestamp).
- **When a limit is hit:** `skipped_files` counts the rest, and a note says the flake and usable
  counts are partial.
- **Each record is reduced as it is read** to small facts (attempt fingerprints, failing
  entries, `ran` passes). Full records are not held.
- **Only regular files are read:** an `lstat` check, and `os.open(O_RDONLY | O_NONBLOCK)` with
  an `fstat` regular-file check before `read`. Symlinks are not followed, in `changes/`
  either. `OSError` from scanning becomes a note.
- **Each distinct diff hash is checked once.**
- **`changes` counters:**
  - `files` and `bytes` count `*.diff` only;
  - `corrupt` includes unreadable files;
  - `unreferenced` is null when records were skipped.
- **Timing acceptance:** `summarize` over 1,000 synthetic records takes **under 2 s** (N = 3,
  logged with the load average).

**7. Determinism and isolation:**
- `results` holds no time-dependent fields, `dir` is relative to the repository, and notes
  are sorted, one per kind.
- **The parity test** covers a non-empty results directory with a version-1 file, an invalid
  file and `changes/`, and keeps its `--all` variant.
- **An import-isolation test for the new module:**
  - it may import `engine` and `results`, and `engine` must not import it;
  - importing it loads no torch, transformers or numpy.
- **Pins to update:** `STATUS_DESCRIPTION` (in `mcp_server.py`) and the schema pins in
  `tests/test_docs.py`.

**Acceptance criteria added:**
- **A fixed test is not a flake.** One record, attempt 1 fails at fingerprint A, attempt 2
  passes at fingerprint B: the id is **not** a flake, and the failure is usable.
- **A rerun on the same state is.** The same with both attempts at fingerprint A: the id is a
  flake.
- **A changed tree gives no evidence.** A `changed: true` attempt contributes no evidence.

## Files Affected
- `src/doodlebug/results.py`: `load_records`, `derive_flakes`, `summarize`
- `src/doodlebug/report.py` (new; the name is the implementer's choice): `status`
- `src/doodlebug/cli.py`, `src/doodlebug/mcp_server.py`
- `docs/interface.md`, `README.md` (if needed), `CLAUDE.md`
- `tests/test_results.py` or `tests/test_summary.py`, `tests/test_mcp_server.py`,
  `tests/test_cli.py`, the import-isolation tests

## Citation Audit
Checked 2026-12-17 against Leg 2's landed code:
- `results.State`, `results.Change` and `Entry.new`;
- `runstate.read_change`;
- `mapping.mapper_for` and `universe_for`;
- `engine.status` (line 183), `mcp_server.index_status`, and the `cli` status branch.

All are present.

---

## Post-Completion
Completion steps — status transitions, flight-log update, checking off in the parent flight, and commit — are Flight Control protocol, driven by the execution workflow. Not repeated here.
