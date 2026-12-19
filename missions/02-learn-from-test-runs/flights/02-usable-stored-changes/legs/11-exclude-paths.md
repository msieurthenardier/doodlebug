# Leg: exclude-paths

**Status**: completed
**Flight**: [Usable stored changes](../flight.md)

## Objective
A project can name paths that never enter its stored changes. `[results] exclude` in
`doodlebug.toml` is a list of globs; a matching changed file is left out of the diff, the
manifest and the trace (DD13), and the change counts it as `excluded`. The version becomes 0.4.0.

## Context
- **Why** (DD13; flight log, HAT H2): in the-one's `0e4dfa06` change, 35 eval fixture pages took
  24% of the 64 KB whole, while `web/api.py` kept 7 of its 237 changed lines. The owner decided
  "we need to add config to exclude data, none of those evals should be in there."
- **The pattern to follow** already exists twice:
  - the results directory is kept out of the diff by a pathspec in `runstate._build_diff`:
    `spec = [f":(exclude,top,literal){results_rel}"]`, passed to every `_raw_list` call;
  - `[[tests]] exclude` is a list of globs, validated by `config._str_list` and turned into
    `:(top,glob,exclude){e}` pathspecs by `git.py` (the helper above `ls_files_stage`).
- **The config is already in hand where a change is built:** `runstate.capture(repo, config,
  ...)` and `runstate.for_commit(repo, config, commit, ...)` both take the `Config`. Their callers
  (`cli.py` `begin`, `results.capture_state`, `tests/recording.py`) need no new argument.
- **Compatibility:** 0.3.0 refuses an unknown `[results]` key (`config._check_keys`), so a
  config with `exclude` needs 0.4.0. Records stay readable by 0.3.0 and 0.2.0, because every
  results type keeps unknown keys in `extra` (`results.py` module text). The new `excluded` field
  must round-trip through both.

## Inputs
- Code: `src/doodlebug/config.py` (`Config`, the `[results]` parsing near `_check_keys(results,
  {"dir", "diff", "target"}, "[results]")`), `src/doodlebug/runstate.py` (`_build_diff`,
  `capture`, `for_commit`, `RunState`, the state file's `change` object, `read_state` and
  `check_state`), `src/doodlebug/results.py` (`Change`, its reading and writing), `git.py`'s
  pathspec helper, `src/doodlebug/scaffold.py` (`# [results]` section).
- Tests: `tests/test_config.py`, `tests/test_runstate.py`, `tests/test_results.py`,
  `tests/test_summary.py` (`_archive_020`, the subprocess run of real 0.2.0 code from
  `git archive a423751`).
- Docs: `docs/interface.md` (the `[results]` table and the stored change), `README.md`'s config
  section if it lists `[results]` keys, `CLAUDE.md`'s stored-change paragraph.

## Outputs
- `[results] exclude` parsed, validated and documented; applied in `_build_diff`.
- `excluded` in the state file's change and the record's `Change`.
- `__version__ = "0.4.0"`, and the README's version line and install pins.
- Tests per the criteria below.

## Acceptance Criteria
- [ ] **AC1, the config.**
  - `[results] exclude` is an optional list of non-empty strings, read into
    `Config.results_exclude: tuple[str, ...]`, a new last field defaulting to `()`.
  - A non-list, a non-string item or an empty string is a `ConfigError` from `_str_list`
    (its real message, "`exclude` in [results] must be a list of non-empty strings"; the test
    matches that text). Glob-specific checks (a leading `/` and so on) are out of scope, as for
    `[[tests]]`.
  - `dbug init --print` shows a commented `# exclude = ["fixtures/**"]` line in its `# [results]`
    section, with a one-line comment saying it keeps paths out of stored changes.
- [ ] **AC2, the diff.** In `_build_diff`, every exclude glob joins the results directory's
  pathspec as `:(top,glob,exclude){glob}`. Every `_raw_list` call there uses the same spec,
  including the one that decides recency, so an excluded path:
  - is not in the diff;
  - is not in the manifest, and so never in a trace;
  - is not scanned for secrets, not counted as withheld and takes no fill budget;
  - is not counted in the per-key budget (DD9), which counts stored bytes.
- [ ] **AC3, the count.**
  - The change carries `excluded: int`, the number of changed files the exclude globs matched.
    It is counted by one extra `_raw_list` call over the positive globs (`:(top,glob){glob}`),
    with the results directory still excluded, and **the same `filter_artifacts` predicate as
    `entries`**, so an excluded run artifact is not counted.
  - **Count before any early return.** Add `_Diff.excluded: int = 0`. Count right after
    `entries` and the artifact filter. Return `replace(_NO_DIFF, excluded=n)` on the empty
    path, and pass `excluded=` through `result()` (the `MAX_DIFF_FILES` branch included). A
    change whose every file is excluded records `excluded: n`, not a silent nothing.
  - **Every carrier**, each with a test:
    - `_Diff`, and `RunState.excluded: int = 0` (a new last field), set in `capture` and
      `for_commit`;
    - the state file: `to_json` writes `excluded` only when it is above 0. `check_state` accepts
      it explicitly (`set(ch) - {"excluded"} == _CHANGE`, a non-negative int through `_int`), and
      `read_state` reads it;
    - `results.Change.excluded`, through `_change_of` and `_over_budget` (an over-budget change
      still says `excluded`), `_CHANGE_OPTIONAL` and `_validate_change_fields` (a non-negative
      int);
    - **the `dbug begin` summary** in `cli.py` prints the count when it is above 0, for example
      "3 files left out by [results] exclude". No new entry in `RunState.notes`.
  - **A green run stores no `Change`,** so its record carries no `excluded`, and the trace has
    none either. That is by design: say so in the docs.
  - **State files:** 0.3.0 refuses a 0.4.0 state file that carries `excluded`. That is
    acceptable, because a state file is written and read by one install. A state with nothing
    excluded stays readable by 0.3.0.
  - That extra call is made only when `exclude` is non-empty: a project without it pays nothing
    (DD8).
  - `excluded` is written only when it is above 0. It is a new last field of `results.Change`
    (`int | None = None`) and of the state file's change object.
  - `read_state`/`check_state` accept it (a non-negative int), and refuse a bad value.
- [ ] **AC4, what it does not change.** A test asserts that, for the same tree:
  - the fingerprint with and without `exclude` is identical;
  - discovered tests are identical;
  - with `exclude = []`, and with an `exclude` glob that matches nothing, the stored diff is
    byte-identical to one built with no `exclude` key at all, and `excluded` is absent.
- [ ] **AC5, the effect.** A test builds a change with source, a test and a fixture directory
  whose files would otherwise be kept whole and crowd out the source. With the fixture directory
  excluded:
  - none of its paths appear in the diff or the manifest;
  - `excluded` equals the number of fixture files;
  - the source keeps more than it did without the exclusion (the freed budget is used).
- [ ] **AC6, both entry points.** `capture` (a working tree, including untracked files under an
  excluded path) and `for_commit` both honour it. A green run's trace (DD10) has no excluded
  path.
- [ ] **AC7, old readers.** A record whose change has `excluded` is read by the real 0.2.0 code
  (the existing `_archive_020` subprocess helper) with `skipped_files: 0`, and a `tag` rewrite
  by it keeps `excluded`. Do the same with the real 0.3.0 code (`git archive v0.3.0
  src/doodlebug`): refactor to `_archive(tmp_path, rev, name)`, and parametrize `_READ_020` and
  `_TAG_020`, whose version assert and `v020` directory are hard-coded. Keep the skip when a tag
  is absent.
- [ ] **AC8, docs.**
  - `docs/interface.md`: the `[results]` table gains `exclude`, and the stored change's text
    says excluded paths are left out before withholding and the fill, and are counted in
    `excluded`.
  - `CLAUDE.md`: one clause in the stored-change paragraph.
  - The config needs 0.4.0. State it as today's fact; do not describe older versions' behaviour.
- [ ] **AC9, the version.** `src/doodlebug/__init__.py` says `0.4.0`, and the README's version
  line and install pins say `v0.4.0`. Run `uv sync --reinstall-package doodlebug` so
  `test_installed_metadata_version_matches_module` passes. That touches no tracked file.
- [ ] **AC10, the replay for the HAT.** With the development build, build the change of the-one
  commit `0e4dfa06` against `main` with `runstate.for_commit`, reading a `Config` that adds
  `exclude = ["evals/**"]`.
  - Use the plain clone `/home/cprch/projects/doodlebug/workspaces/rec/the-one`, read-only: no
    checkout, no switch, no write to its `.git` or working tree. It is on `scratch/red-first`,
    with untracked HAT files, and must stay so.
  - **Use Python, not `dbug begin`** (which needs a working tree). Run from outside the clone,
    with the `Config` parsed from `git show 0e4dfa06:doodlebug.toml` and
    `dataclasses.replace(cfg, results_exclude=("evals/**",))`. Pass
    `target="main"`, `target_source="config"` and `results_rel=".doodlebug/results"`. The base
    is `e060aa96`.
  - **The clone is read-only:** before and after, record `git -C <clone> status --porcelain`,
    `git rev-parse HEAD`, and `find .git -newer <marker>`, and show that nothing changed.
  - **A control run:** the same call with `results_exclude=()`, so the comparison is by the same
    capture path.
  - Write both states as JSON: `/tmp/claude-1000/s/473987944388/scratchpad/hat/0e4dfa06-excl.json`
    and `/tmp/claude-1000/s/473987944388/scratchpad/hat/0e4dfa06-control.json`.
  - Report:
    - `excluded`, `files`, `truncated`, `cut`, `withheld`, `bytes`;
    - for both runs, the kept lines of `the_one/interfaces/web/api.py` and
      `the_one/interfaces/web/app.py` (the earlier capture kept 7 and 8);
    - that no `evals/` path is in the diff or manifest.
- [ ] **AC11, the suites.** `uv run pytest` passes in full. `uv run ruff check . && uv run ruff
  format --check .` is clean. Report the fast suite's time against the 53.5 s measured at the
  flight review.

## Edge Cases
- **A glob that matches nothing** is not an error and not a note.
- **A glob that matches a test file:** it is excluded from the stored change like any path. It is
  still discovered and still a test: exclusion is not discovery.
- **A glob that matches the results directory** changes nothing; it was excluded already.
- **A rename across the boundary** (excluded to kept or back). The diff runs with
  `--no-renames`, so a rename is a delete plus an add, each side matched by its own path. The
  kept side appears as `A` or `D` only. A test pins this.
- **Pathspec magic in a glob:** a glob is passed after the `:(top,glob,exclude)` prefix, exactly
  as `[[tests]] exclude` is. Do not add new escaping; match the existing helper.

## Verification Steps
- The tests named in AC1–AC7, then AC11's full suite and lint.
- AC10's replay output, logged in the flight log.

## Implementation Guidance
1. AC1, the config and the scaffold.
2. AC2 and AC3 in `runstate`: the spec, the count, `RunState`'s change, the state file.
3. `results.Change.excluded`, reading and writing.
4. The tests, AC4 to AC7.
5. AC8 docs, AC9 version, AC10 replay, AC11.

## Citation Audit
Citations are by symbol (`_build_diff`, `capture`, `for_commit`, `_check_keys`, `_str_list`,
`_archive_020`), checked against the code on `flight/02-release` at 2026-12-19.

---

## Post-Completion
Completion steps are Flight Control protocol, driven by the execution workflow.
