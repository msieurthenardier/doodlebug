# Leg: trace

**Status**: completed
**Flight**: [Usable stored changes](../flight.md)

## Objective
A record that stores no change carries a trace: a capped list of the paths its change touched,
taken from its manifest. That covers a green run, and a failing run over the key budget.
Green records carry `base` whenever a target resolves. The docs say what survives a squash, and
the replay of sortie 31 measures the budget and the trace on real data.

This leg and `key-budget` are the two halves of the flight's `lean-changes` leg. It was split at
design review for size. It comes after `key-budget`, which supplies the over-budget shape that
carries a trace.

## Context
- **The flight design decision implemented here:** DD10, whole, and DD9's replay. Read both in
  `../flight.md`.
- **Legs 1–7 are landed, uncommitted.** `key-budget` added:
  - `Change.stored`;
  - `_decide_storage`, and the over-budget shape in `record_run`;
  - status `over_budget`.
- **Today's code** (`src/doodlebug/results.py`). The numbers are from before `key-budget`;
  re-find them by symbol:
  - `record_run` (`:1748`): a new record's `base=state.base` (`:1875`), `change` set at `:1942`
    and `:1945`, and the store near `:1950`.
  - **Top-level keys:** `_TOP_KEYS` (`:662`), and `to_json` and `from_json`. `from_json`'s
    `optional=` tuple is near `:769`, its version 1 refusal near `:763`, and its positional
    `Record(...)` call near `:777`.
  - **`tests/test_results.py:189`** pins the top-level key list, for a record without a trace.
- **`src/doodlebug/change.py`:**
  - `Entry` (`:82`), with `path`, `status`, `kind`, `recency` and the rest;
  - `tier_of(kind, recency)` (`:61`);
  - `parse_manifest(data, diff_hash, path_ok)` (`:656`).
- **`src/doodlebug/runstate.py`:** `_path_ok` is defined at `:1199`, and used by the manifest
  readers (`:1331`, `:1624`).
- **What the design review confirmed about privacy:**
  - **Through the CLI,** `record_run`'s state is `check_state`'s output (`cli.py:345`), with
    `_drop_files` already applied. So a manifest built from that state lists no file withheld
    at record time.
  - **Library callers** can pass an unchecked state. So the trace builder must parse the
    manifest with the path predicate itself (AC2). That is a requirement, not an optimisation.
- **Sizes:**
  - records are written with `indent=2`, so each trace path costs about 10 bytes of JSON on top
    of its own length;
  - Leg 6's lean green records are at most 2,376 B;
  - the target is under 4 KB with a trace.

## Inputs
- `src/doodlebug/results.py`, `runstate.py` and `change.py`, as Legs 1–7 left them.
- `docs/interface.md`.
- Sortie 31's records at `6bc4ddb8` in `workspaces/rec/the-one`, which Leg 6 fetched. Leg 6's
  replay scripts are in `/tmp/claude-1000/s/473987944388/scratchpad/`.

## Outputs
- **`runstate.path_ok`:** a public name for `_path_ok`. Keep `_path_ok` as an alias, so no call
  site changes.
- **`results.py`:**
  - `MAX_TRACE`;
  - `Trace`, and `Record.trace`;
  - the trace builder;
  - writing, rewriting and clearing the trace in `record_run`;
  - validation.
- **Docs,** tests, and the flight log with the replay report.

## Acceptance Criteria

### The trace
- [ ] **AC1, `MAX_TRACE = 1024`** bytes of paths, with a comment citing DD10.
- [ ] **AC2, the builder**, `build_trace(manifest_text, withheld) -> Trace | None`, a pure
  function:
  - **The parse.** It parses the manifest with `change.parse_manifest(...,
    runstate.path_ok)`. On a parse error it returns None, and `record_run` notes "no trace: the
    manifest could not be read".
  - **`paths`:** the entry paths ordered by `change.tier_of(kind, recency)` and then path, which
    is DD2's fill order whatever the status. Paths are taken while the sum of
    `len(path.encode()) + 1` fits `MAX_TRACE`, stopping at the first that does not fit. If the
    first path alone is too long, `paths` is empty and `unlisted == total`, which is allowed.
  - **`total`:** the manifest's entries plus its `unlisted`.
  - **`unlisted`:** `total - len(paths)`.
  - **`withheld`:** the argument passed in. For a green record that is `state.withheld`; for an
    over-budget record, `change.withheld`. A test pins that the two are equal there.

  **Tests:**
  - ordering;
  - the cap;
  - a first path that is too long;
  - a manifest with `unlisted`;
  - a manifest that fails the parser, using secret-shaped paths built by concatenation.
- [ ] **AC3, the field.**
  - **`Record.trace`** is the last dataclass field, after `target_source`. It is written after
    `change` and before the extras, only when it is not None, as `{"paths": [...], "total": n,
    "unlisted": n, "withheld": n}`.
  - **Places to update:** `_TOP_KEYS`, `to_json`, and `from_json` (its `optional=`, its version 1
    refusal and its positional construction). Also `new_record` if it is passed through there.
  - **Validation is structural only:**
    - the paths are unique strings, each at most `CAP_TEXT`;
    - the path bytes are within `MAX_TRACE`;
    - `unlisted == total - len(paths)`;
    - every count is an integer of 0 or more;
    - a record never holds both `change.manifest` set and a trace;
    - version 1 refuses `trace`.

    **Why structural only.** Privacy is enforced when the trace is written (AC2). Refusing a
    whole record on read because a path fails `path_ok` would lose its tests, attempts and
    flakes if the deny list were ever tightened, and would not remove anything already
    committed. `docs/interface.md` states this. Tamper rows cover each structural rule.
- [ ] **AC4, when the trace is written.** **A record's trace describes the state of its `change`
  when it has one; otherwise, the state of its first attempt.**
  - **A new record:** a trace is built when the state has a manifest, `config.results_diff` is
    true, and no manifest is stored for it. That is green, or over the budget.
  - **A later attempt that sets the record's `change`:** the trace is replaced from that
    attempt's state. It is dropped (None) when that change is stored, or when the state has no
    manifest. That last case covers a null-hash change: everything withheld, or no diff.
  - **Absent when no diff was built:**
    - `diff = false`;
    - more than `MAX_DIFF_FILES` files;
    - the patch did not match;
    - a capture without a diff.

  **Tests, through `record_run`** on existing fixtures, with `KEY_CHANGE_BUDGET` monkeypatched
  where needed:
  - green gives a trace;
  - failing and stored gives none;
  - failing over the budget gives one;
  - green, then failing and stored, drops it;
  - green, then failing over the budget, rewrites it from the second state;
  - green, then failing with a null hash, clears it;
  - a stored failure, then a green attempt, gives none and leaves the change unchanged;
  - `diff = false` gives none.
- [ ] **AC5, `base` on green records.** A test, through an existing repository fixture with a
  config `[results] target`, shows a green record carrying `base`. With no target, `base` is
  null.
- [ ] **AC6, 0.2.0.** The Leg 6 subprocess helper shows that 0.2.0 reads a record with a trace as
  an extra, validates it, and keeps it through `tag`.

### Docs and replay
- [ ] **AC7, docs.**
  - **`docs/interface.md`:**
    - the trace: its content, cap, order, privacy, when it is written, rewritten or dropped,
      and why validation is structural;
    - that green records now publish changed file names (filtered by the deny list and the
      secret checks), and that `diff = false` turns this off;
    - `commit` and `key.branch` as labels that may not resolve after a squash;
    - what survives a squash: `base` plus the stored change, or less exactly the trace;
    - which records are not anchored: `base: null`, from `against: head`, a `--commit` run
      without a base, or a shallow clone;
    - that a 0.2.0 rewrite keeps the trace, which may then be stale.
  - **`CLAUDE.md`:** extend `key-budget`'s sentence: over the budget, or on a green run, the
    record keeps a trace.
  - **`tests/test_docs.py` passes.** If the record example gains a trace, it is canonical.
- [ ] **AC8, the lean-changes replay** (the flight's checkpoint). A scratch script, reusing Leg
  6's:
  1. **Order** sortie 31's records at `6bc4ddb8` by `created`, and walk them under DD9 with
     `KEY_CHANGE_BUDGET`. Use each stored diff's real size and an estimated manifest size of
     150 B per changed path (from Leg 3's 20.8 KB for 141 entries). State the order found.
  2. **Measure one real trace** built with `build_trace` from a real manifest: the replay clone's
     `begin` state from Leg 5's check, or a fresh `dbug begin --out-state` in
     `workspaces/f2-replay/the-one`, which is read-only apart from its output.
  3. **Report, in the flight log:**
     - per failing record: stored, a repeat, or over the budget;
     - the diff bytes kept and saved;
     - per green record: its Leg 6 size plus the measured trace size.
  4. **Expected:**
     - about two of the five changes stored, and about half the diff bytes saved;
     - every green record under 4 KB with a trace.

     Report what was measured. If another `KEY_CHANGE_BUDGET` fits better, report it and keep
     160 KB; the Flight Director decides.
  5. **The approximations,** said in the report: the old diffs have no manifests, and the
     uncommitted states are not in git.

  Nothing from the-one runs. Only read-only git commands, plus `dbug begin` in the replay
  clone.

### Tests and budget
- [ ] **AC9.**
  - `uv run pytest -m "not slow"` passes. `ruff check` and `ruff format --check` are clean.
  - No new git-building test.
  - Report `tests/test_results.py`'s and `tests/test_summary.py`'s medians of three, with
    `DOODLEBUG_RECORD=0`, before and after, in the same session.

## Verification Steps
- AC1–AC7 and AC9: the tests, mapped per AC, then the full fast suite and `ruff`.
- AC8's report in the flight log.
- **A manual check,** in a scratch repository, with the development build:
  - record a green run, then a failing run over a lowered budget (an environment override is
    not allowed; use the default, with large diffs);
  - show both traces;
  - run the installed 0.2.0 `/home/cprch/.local/bin/dbug status` on it, which reports
    `skipped_files: 0`.

## Implementation Guidance
1. **AC9's "before" medians.**
2. **`runstate.path_ok`,** `MAX_TRACE` and `build_trace`, with its pure tests.
3. **`Trace`, `Record.trace`,** their JSON and validation.
4. **`record_run`:** write, rewrite, and clear.
5. **The 0.2.0 test.**
6. **Docs.**
7. **The replay, then the manual check.**

## Edge Cases
- **A trace on a record of the over-budget shape:** the paths name files whose content was not
  stored. Intended.
- **A 0.2.0 tool adding an attempt that sets `change`:** 0.2.0 does not touch the trace, so it
  may describe an older state. Documented.
- **Paths are not secret-checked on read** (AC3). A hand-edited record can carry any path, as
  any hand-edited field can.

## Citation Audit
Lines from design review, before `key-budget`. They are re-found by symbol, since `key-budget`
shifts them:
- `results.py` `:662`, `:763`, `:769`, `:777`, `:1748`, `:1875`, `:1942` and `:1945`;
- `change.py` `:61`, `:82` and `:656`;
- `runstate.py` `:1199`, `:1331` and `:1624`;
- `cli.py` `:345`;
- `tests/test_results.py:189`.

## Files Affected
- `src/doodlebug/results.py`, `runstate.py` (the alias only)
- `tests/test_results.py`, `tests/test_summary.py`, `tests/test_runstate.py` (only if AC5
  needs it)
- `docs/interface.md`, `CLAUDE.md`
- The flight log

---

## Post-Completion
Completion steps (status transitions, the flight-log update, checking the leg off in the parent
flight, and the commit) are Flight Control protocol, driven by the execution workflow. They are
not repeated here.
