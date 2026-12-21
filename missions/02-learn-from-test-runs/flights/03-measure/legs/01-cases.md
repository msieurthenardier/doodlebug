# Leg: cases

**Status**: completed
**Flight**: [Measure](../flight.md)

## Objective
Turn a project's records into evaluation cases. Each case is one failing tested state, with
these parts:
- its usable labels, each in a group (new, existing or unknown);
- the stored change or trace that belongs to that state;
- the tree it will be ranked at.

Usability is decided exactly as `dbug status` decides it, through one shared check. Measure's
count of usable entries equals status's `usable.total`. This leg adds `src/doodlebug/measure.py`,
with case building only, and no command yet. The queries, metric, ranking and report are later
legs.

## Context
- **The design:** flight DD1 (module, imports, layering), DD2 (two-stage usability, the unit,
  pairing a change to its state, groups) and DD4 (the tree). Read them first.
- **How status decides usable** (`results.summarize`):
  1. `_read_records` (newest file name first, bounded by `MAX_FILES` and `MAX_READ`);
  2. `_Facts.add` for each record;
  3. `facts.finish()`, which fills `facts.flakes` with `(id, state)` pairs;
  4. a filter over `facts.failing`, which holds `(id, tag, new, states)` per failing entry.
     The entry is not usable when its tag is `flaky`, `broken_base` or `infra`, or when `id` is
     not None and any of its states is in `flakes`.

  `states` is the set of states the entry failed in. A state is the attempt's `fingerprint`, or
  the stand-in `~<file name>` for an attempt that has none (`_Facts.add`'s `state()`).
- **What the real data looks like** (checked 2026-12-20 with `results.load_records`):

  | Records | Total | Failing states | Failing attempts per failing record | Changes paired by fingerprint | Changes with no fingerprint (0.2.0) | Mismatched |
  |---|---|---|---|---|---|---|
  | the-one, `workspaces/rec/the-one/.doodlebug/results` | 73 | 17 distinct (18 failing records) | always 1 | 10 | 8 | 0 |
  | doodlebug, `test-records/` | 54 | 10 distinct (15 failing records) | always 1 | 14 | 1 | 0 |

  So the same state does recur across records, and the merge in AC4 is real. The stored kinds
  are 10 diffs and 8 `over_budget` traces for the-one, and 7 diffs and 8 `over_budget` traces
  for doodlebug.
- **"Newest" means the latest `created`,** with ties broken by the later file name. The read
  order (file name, newest first) is only a deterministic iteration order. File names are
  `{key}-{run}.json`, so they are not chronological.

  status reports 41 usable entries for the-one. Run `dbug status` to get the current number for
  `test-records/`.
- **Every record's `commit` exists in both repositories** (flight log, design review cycle 1).
- **The layering rule** (CLAUDE.md): `results` imports no engine code, and `report.py` is today
  the one module that joins the cache and the records. `measure.py` becomes the second in leg
  `rank-and-report`. In this leg it imports only `results`, `git`, `config` and `errors`.

## Inputs
- `src/doodlebug/results.py`:
  - `_read_records`, `_Scan`, `_Facts` (`add`, `finish`, `failing`, `flakes`) and `summarize`
    (its usable filter loop, `for i, tag, new, states in facts.failing:`);
  - `results_dir`, `Record`, `Attempt`, `Entry`, `Change` and `Trace`;
  - `MAX_FILES` and `MAX_READ`.
- `src/doodlebug/runstate.py`: `read_change`, `read_manifest` and `path_ok`.
- `src/doodlebug/git.py`: `resolve_commit`, which raises `GitError` for an unknown revision.
- Tests: `tests/test_summary.py`, which has the `summarize` tests and its hand-built directory
  helpers (`fixture_dir`), and `tests/test_results.py`, which has record builders.

## Outputs
- In `results.py`:
  - `usable(id, tag, states, flakes) -> bool`, the shared check;
  - `collect(directory, *, max_files, max_bytes) -> Collected`, the two-stage reader;
  - `read_change`, `read_manifest` and `path_ok`, thin wrappers over `runstate`'s.
- `src/doodlebug/measure.py` with `Label`, `Case`, `CaseSet` and `cases(...)`.
- `tests/test_measure.py`.

## Acceptance Criteria
- [ ] **AC1, one usable check.**
  - `results.usable(id, tag, states, flakes)` returns False when `tag` is `flaky`,
    `broken_base` or `infra`, or when `id` is not None and `(id, st) in flakes` for any `st` in
    `states`. Otherwise it returns True.
  - `summarize` calls it in its usable loop and keeps no copy of the rule.
  - Every existing `summarize` test passes unchanged.
- [ ] **AC2, the two-stage reader.** `results.collect(directory, *, max_files=MAX_FILES,
  max_bytes=MAX_READ)` works in three steps:
  1. it reads through `_read_records` (the same order and bounds as status);
  2. it feeds every record to one `_Facts`;
  3. it keeps a small per-record fact. It then calls `finish()`.

  **One source of truth for entries.** `_Facts.failing` becomes a tuple of a NamedTuple
  `Failing(id, tag, new, states, attempts)`. The first four fields are today's, and `attempts`
  is the frozenset of attempt numbers the entry failed in. `summarize` reads the first four by
  name, and its output is unchanged. `collect` does not recompute the entry loop. Each
  `RecordFacts` names its slice of the shared list (`failing: range` of indexes) instead of
  keeping a copy.

  It returns a frozen `Collected` (tuples and frozensets, no lists) with these fields:
  - `records`: a tuple of `RecordFacts`, in read order;
  - `failing`: the shared tuple of `Failing`;
  - `flakes`: the `frozenset` of `(id, state)` after `finish()`;
  - `notes`: `_Scan.notes()`;
  - `partial: bool`;
  - `skipped: int`.

  **`RecordFacts`** holds:
  - `name` (the file name), `key` (the mapping), `created`, `commit`, `base`;
  - `change` (the `Change` or None) and `trace` (the `Trace` or None);
  - `attempts`: per attempt, its `n` and `state`. Factor the state into a module function,
    `_attempt_state(attempt, v2, name)`, used by both `_Facts.add` and `collect`: the
    fingerprint for a version 2 attempt that has one, else `~<file name>`;
  - `failing`: a `range` into `Collected.failing`.

  A record is not kept beyond these facts. **Memory is bounded:** at most `MAX_FILES` records,
  a `Trace` at most `MAX_TRACE` bytes of paths, and a `Change` a few fields. `collect` raises nothing on a file's content: an
  unreadable or invalid file is counted, exactly as status counts it.
- [ ] **AC3, the wrappers.** `results.read_change`, `results.read_manifest` and
  `results.path_ok` call `runstate`'s, with the same signatures (`read_manifest(directory, h,
  diff_hash)`), and return the same results. `measure.py` never imports `runstate`. A new AST
  test, modelled on `test_results_imports_no_engine_cache_or_semantic` in
  `tests/test_results.py`, checks that `measure.py` imports none of `runstate`, `engine`,
  `report` or `pipeline` in this leg. Leg `rank-and-report` relaxes it to allow `engine`.
- [ ] **AC4, the cases.** `measure.cases(repo, directory, *, max_files=..., max_bytes=...) ->
  CaseSet` builds on `collect`.
  - **A usable entry** is one where `results.usable(...)` returns True.
  - **A case is keyed by (key, state).** The key is canonical JSON of the record's key, as
    `_Facts.over_keys` writes it. The state is the attempt's state. Cases are merged across
    records.
  - **Labels:** for every usable entry with an `id`, and every attempt it failed in, its id is
    a label of the case for that attempt's state. An entry with no `id` (unmapped) is counted in
    `CaseSet.counts["unmapped"]` and is never a label. A case with no labels does not exist.
  - **Label groups:** `new` gives "new", False gives "existing", and None gives "unknown". When
    records of one case disagree on an id's flag, the newest record's flag wins (latest
    `created`, then file name).
  - **The case's fields:**
    - `key` (the mapping) and `key_text`;
    - `state`;
    - `created`, the earliest `created` of its records;
    - `records`, a count;
    - `labels`, a tuple of `Label(id, group)` sorted by id;
    - `source`, the file name of the record that supplies the change (see AC5), or None;
    - `commit`, `base` and `against` (`change.against`, or None);
    - `change_hash` (`Change.hash`) and `manifest_hash` (`Change.manifest`);
    - `trace`: the paired record's `Trace` (`paths`, `total`, `unlisted`), or None;
    - `stored`, one of:
      - `"diff"`: the paired change has a readable `hash`;
      - `"over_budget"`: `change.stored == "over_budget"`, with its trace in `trace`;
      - `"trace"`: a trace with `stored` None;
      - `"none"`: anything else.
  - **Order:** `CaseSet.cases` is sorted by (`created`, `key_text`, `state`), so the result does
    not depend on file names.
- [ ] **AC5, a change belongs to one state** (flight DD2). For each record of a case, the record
  supplies the case's change or trace only when one of these holds:
  - `record.change.fingerprint` equals that attempt's fingerprint;
  - `record.change.fingerprint` is None (0.2.0 and version 1 changes) and the record has
    exactly one **failing state**. Count the states of any failing entry, usable or not, so
    pairing never depends on the flake set. Several attempts with no fingerprint share the
    stand-in, so they are one state.

  Otherwise the record supplies nothing, and `counts["unpaired"]` counts it once per (record,
  state). A record with no change and no trace is not unpaired: it simply supplies nothing.
  - **Among a case's supplying records,** the newest wins (latest `created`, then file name),
    preferring a stored diff over a trace.
    Its `commit`, `base` and `against` are the case's. A case no record supplies takes the
    newest record's `commit` and `base`, with `stored = "none"`.
  - **A diff is used only when it can be read.** A `change.hash` whose `results.read_change`
    returns a reason is counted in `counts["change_unreadable"]` and falls back to the record's
    trace, or to none.
  - **The diff readability check reads the whole diff once per case** (at most `MAX_DIFF`).
    That is accepted: it is a few files, and leg 2 reads the diff again by hash.
  - **A manifest is read only when its diff is paired and readable,** with
    `results.read_manifest(directory, manifest, change.hash)`. A manifest that returns a reason is counted in `counts["manifest_unreadable"]` and
    set to None.
  - The diff text and the manifest are **not** kept on the case. Leg 2 reads them again by hash.
- [ ] **AC6, the tree** (flight DD4).
  - `Case.tree` is the case's `commit` when `git.resolve_commit` accepts it, with
    `tree_from = "commit"`.
  - Else it is the `base`, if that resolves, with `tree_from = "base"`.
  - Else `tree` and `tree_from` are None, and the case is counted in `counts["no_tree"]`. The
    case stays in `CaseSet.cases`; the scorer skips it later.
  - Each distinct commit is resolved once. `git.resolve_commit` raises `GitError` or
    `UsageError` (for a malformed id): catch both. A test feeds a malformed commit string.
  - `repo` may be None (no git). Then every case has no tree.
- [ ] **AC7, parity with status.**
  - `CaseSet.counts["usable_entries"]` counts usable entries exactly as `summarize`'s
    `usable.total` does: `results.usable` over every `Failing` in `Collected.failing`, before
    deduplication, entries without an id included. `counts["unmapped"]` is the usable entries
    with no id, a subset of it.
  - It is pinned by a test on a hand-built directory, built with `test_summary.py`'s `rec` and
    `attempt` builders (`fixture_dir` lacks these cases, so build a richer one). The
    test covers each of these: a flake by retry, a flake across attempts, a `flaky` tag, a
    repeated failure in two records, an unmapped entry and a version 1 record.
  - Run on both real directories in the Verification Steps.
- [ ] **AC8, the CaseSet.** `CaseSet` is frozen. It holds:
  - `cases`;
  - `counts`, a dict with every count named above plus `cases`, `keys`, `labels` (by group)
    and `records`;
  - `notes` (from `collect`, plus one note per nonzero problem count);
  - `partial`.

  Nothing in this leg writes a file, imports `engine`, `report` or `runstate`, or loads a
  model.
- [ ] **AC9, the checks.** `uv run pytest -m "not slow"`, `uv run ruff check .` and
  `uv run ruff format --check .` all pass.

## Edge Cases
- **The same (key, state) in many records,** for example a test re-run on an unchanged tree.
  That is one case, its labels the union of the records' usable labels, and `records` gives the
  count.
- **The same state under two keys.** These are two cases: the key is the unit of independence.
- **A record whose failing attempt has no fingerprint, but whose change has one.** The pairing
  fails, so the record supplies nothing and the mismatch is counted.
- **A version 1 record.** Its state is `~<file name>`, its labels' group is "unknown", and it
  has no change.
- **An entry that failed in two attempts with different states** (a record whose tree changed).
  Its id is a label of both cases. It still counts once in `usable_entries`, as status counts
  it.
- **Usability is per entry, not per state.** An entry that failed in states A and B, where only
  B is a verified flake, is wholly unusable: it is a label of neither case. That is exactly what
  status does (`any(... in flakes)`).
- **An attempt whose tree changed during the run** (`changed`) still forms a case. Status counts
  its entries as usable, and parity follows status. The flake rules already ignore it as
  evidence.
- **Names and `created` disagree.** Two records of one case whose file-name order and `created`
  order differ. The later `created` supplies the change and the flag. A test pins it.
- **A version 1 or 0.2.0 record with two failing attempts and no fingerprints.** That is one
  state, so the change is paired. A test pins it.
- **A read stopped at a limit.** `partial` is True and the note says so, with the same wording
  status uses.
- **No results directory, or an empty one.** The `CaseSet` has zero cases and no error.

## Verification Steps
- **The new tests:** `uv run pytest tests/test_measure.py -x` with a timeout, covering AC1–AC8.
  The cases are built from hand-built record directories and a small git repository where AC6
  needs one. No model is loaded.
- **The whole quick suite and lint** (AC9).
- **On real data, read-only.** In the flight log, record:
  - `usable_entries` against `dbug status`'s `usable.total`;
  - the counts for cases, keys, `unpaired`, `no_tree`, `stored` by kind, and labels by group.

  Run it on both:
  - doodlebug's `test-records/` (repository `.`);
  - the-one's clone (`workspaces/rec/the-one`, directory `.doodlebug/results`).

  Use a small `uv run python -c` script. Only read: no checkout, no fetch and no write in the
  clone.

## Implementation Guidance
1. `results.usable`, then make `summarize` call it (AC1). Run `tests/test_summary.py`.
2. Factor the state stand-in out of `_Facts.add` so `collect` shares it. Then `RecordFacts`,
   `Collected` and `collect` (AC2), and the wrappers (AC3).
3. `measure.py`: `Label`, `Case`, `CaseSet` and `cases` (AC4–AC8).
4. The tests, the full quick suite, lint, and the real-data run.
5. **Docs.** There is no command yet, so no user docs change. Add one sentence to CLAUDE.md's
   results paragraph: `results.collect` and `results.usable` are the shared reader and check
   that `summarize` and `measure` use. Leg `html-docs-release` writes the full measure docs.

## Design Review
Cycle 1 (Developer, Sonnet): **approve with changes**. All findings are folded in:
- "newest" is `created`, then file name;
- the no-fingerprint pairing counts states, not attempts;
- the shared `Failing` NamedTuple, with `RecordFacts` ranges into it;
- `usable_entries` is taken over every `Failing`, and `unmapped` is a subset;
- per-entry usability is stated;
- the `stored` kinds are defined from `Change.stored` and `Trace`;
- the manifest is read with its diff hash, and only once the diff is paired and readable;
- `unpaired` is counted per (record, state);
- `GitError` and `UsageError` are caught, and `repo=None` is allowed;
- the AST layering test is named.

## Citation Audit
Citations are by symbol (`summarize`, `_Facts.add`, `_Facts.finish`, `_read_records`,
`load_records`, `results_dir`, `runstate.read_change`, `runstate.read_manifest`,
`runstate.path_ok`, `git.resolve_commit`). They were checked against `main` at `dd4cbca` on
2026-12-20.

---

## Post-Completion
Completion steps are Flight Control protocol, driven by the execution workflow.
