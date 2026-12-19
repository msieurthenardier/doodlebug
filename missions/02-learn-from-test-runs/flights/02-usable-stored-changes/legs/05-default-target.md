# Leg: default-target

**Status**: completed
**Flight**: [Usable stored changes](../flight.md)

## Objective
Local runs diff against the merge base with the project's target branch without anyone passing
`--target`. One library function, `resolve_target`, decides the target, first match winning:
1. `--target`;
2. `[results] target` in `doodlebug.toml`;
3. the branch `origin/HEAD` points to;
4. none.

Every caller uses it, and the record says where its target came from. `base_of` takes the
nearer of the remote and local merge bases.

## Context
- **Flight design decision implemented here:** DD5, whole. Read it in `../flight.md`, which has
  every rule: the order, inference, the nearer base, "with a state, the state decides", the
  refusal by an explicit `--target` only, and doodlebug's own config left for the release.
- **DD12 constrains this leg.** `dbug query` reads the config (`config.load` rejects unknown
  `[results]` keys), so `[results] target` is on the query path. A test must show that a query
  under a config with a valid `[results] target` answers normally. Nothing about `dbug query`'s
  flags, output or `--version` changes.
- **Legs 1–4 are landed, uncommitted.** After them:
  - `RunState.target_source` exists. It is `"flag"` when a target was passed, else None
    (`runstate.py:191`, set at `:952` and `:1033`).
  - `runstate/2` validates it against `_TARGET_SOURCES` (`:1228-1232`).
- **Today's code:**
  - `config.py`: `[results]` accepts only `dir` and `diff` (`_check_keys(results, {"dir",
    "diff"}, …)`, near `:209`).
  - `results._target_problem` (`results.py:323`) holds the branch-name rules for a record's
    `target`. `runstate` and `config` cannot import `results` (`CLAUDE.md`), so the rule must
    move down: see AC2.
  - `runstate.base_of` (`runstate.py:840`) returns the merge base with the **first** of
    `refs/remotes/origin/<target>` and `refs/heads/<target>` that exists, with notes for a
    shallow history, no shared history, and a missing branch.
  - `git.current_branch` (`git.py:192`) shows the `symbolic-ref --quiet --short` pattern.
  - `git.merge_base` is at `:224`. There is no `is_ancestor` helper yet.
- **The four callers of a target today:**
  - `cli.py` `_begin` (`target=args.target`, near `:296`);
  - `cli.py` `_state_for`, whose refusal compares only an explicit `args.target` (`:343`) and
    whose fresh capture passes `target=args.target` (`:351`);
  - `results.record_run`, which takes `state.target` only when `target is None`
    (`results.py:1693-1694`);
  - `tests/recording.py`, which calls `runstate.capture` with no target (`:126`).
- **The record.** Its top-level keys are `_TOP_KEYS` (`results.py:626`). `from_json` keeps
  unknown top-level keys as extras (`:730`), so 0.2.0 keeps a new `target_source` key as an
  extra. 0.2.0's validation does not read extras.
- **doodlebug's own repository has no `origin/HEAD`,** so its development runs keep diffing
  against HEAD until the release adds `target = "main"` to its config. That addition is **not**
  part of this leg.

## Inputs
- `src/doodlebug/config.py`, `git.py`, `runstate.py`, `results.py` and `cli.py`, and
  `tests/recording.py`, as Legs 1–4 left them.
- `docs/interface.md` and `docs/ci-recipe.md` (`--target` appears near `:144`, `:173` and
  `:297`).

## Outputs
- **`git.py`:** `is_ancestor`, `origin_head`, and `branch_name_problem` (moved from `results`).
- **`config.py`:** `Config.results_target`, and `[results] target`.
- **`runstate.py`:** `resolve_target`, the nearer `base_of`, and `target_source` set from the
  resolution.
- **`results.py`:**
  - `_target_problem` delegates to `git.branch_name_problem`;
  - `Record.target_source`, a typed optional top-level field;
  - `record_run` takes the target and its source from the state.
- **`cli.py`** and **`tests/recording.py`:** they call `resolve_target` and report its note.
- **Docs:** `docs/interface.md`, `docs/ci-recipe.md`, `README.md` where it mentions
  `--target`, and the annotated config that `dbug init --print` shows (`scaffold.py`). The
  annotated config shows `target` commented out, like the other entries.
- **Tests,** and the flight log.

## Acceptance Criteria

### The building blocks
- [ ] **AC1, `git.is_ancestor(repo, a, b) -> bool`.** It runs `merge-base --is-ancestor a b`
  through `git.run`. Exit 0 is True and exit 1 is False; any other exit is a `GitError`.
  A test covers both answers.
- [ ] **AC2, one branch-name rule.** `git.branch_name_problem(name) -> str | None` holds today's
  `results._target_problem` rules for a non-null name, with the same messages.
  - **A new length rule:** at most 200 characters, with its own message. That is the state's
    and the record's cap (`check_state`, and `_printable(target, CAP_RUN_ID)`), so a long
    config or inferred name can no longer make a state that `read_state` refuses, or a
    truncated record. A test covers 200 and 201.
  - **`results._CONTROL` stays** (`results.py:77`). `_url_problem` also uses it. `git.py` gets
    its own copy of the pattern.
  - `results._target_problem` keeps its `None` and `str` checks, then calls it.
  - `config.py` uses it for `[results] target`.
  - `runstate` uses it for an inferred name.
  - The existing target tests pass unchanged.
- [ ] **AC3, `[results] target`.** `config.py` accepts a `target` key in `[results]`: a string
  that passes `branch_name_problem`, else a `ConfigError` naming the key. It is stored as
  `Config.results_target`, with a default of None. A test covers a good value, a bad value and
  absence.
- [ ] **AC4, `git.origin_head(repo) -> str | None`.**
  - **How.** It runs `symbolic-ref --quiet --short refs/remotes/origin/HEAD` through `git.run`
    (`ok=(0, 1)`) and strips exactly one leading `origin/`. Any other shape gives None. A
    branch with a slash survives: `origin/release/1` gives `release/1`, which a test pins.
  - **When it returns None:** when there is no such ref, or when the result is empty or fails
    `branch_name_problem`.
  - **Tests** cover a clone with `origin/HEAD`, a repository without one, and a hostile name,
    where `branch_name_problem` refuses it.

### The resolution
- [ ] **AC5, `runstate.resolve_target(repo, config, flag) -> (target, source, note)`.** It is
  the single implementation of DD5's order:
  - `flag` → `("flag")`;
  - `config.results_target` → `("config")`;
  - `origin_head` → `("inferred")`;
  - else `(None, None)`.

  The note says which applied, for example "the target is main (from origin/HEAD)", and is None
  when nothing applied. `config` may be a bare `Config()` when none was loaded. A test per branch, plus one where the flag beats the config, and one
  where the config beats inference.
- [ ] **AC6, the nearer base.** `base_of(repo, commit, target, notes)`:
  - **Two candidates.** It computes the merge base of `commit` with each of
    `refs/remotes/origin/<target>` and `refs/heads/<target>` that exists.
  - **Choosing:**
    - when both bases are equal, it returns that base, with no second call;
    - when both exist and one base descends from the other (`is_ancestor`), it returns the
      descendant;
    - when they have diverged, it returns the remote's;
    - when only one ref exists, or only one gives a merge base, it returns that base.
  - **Keeping today's notes:**
    - a shallow history;
    - a branch not available locally;
    - a target that shares no history. Today this note comes from the first ref found; now it
      appears only when no ref gives a base.

    `test_results.py:797` (a stale orphan local `main` and a good remote) pins the remote
    winning. It must now also show no "shares no history" note.

  **Tests**, git-building, at most two, sharing one fixture:
  - the local branch ahead of the remote, so local wins;
  - the remote ahead, so the remote wins;
  - diverged, so the remote wins;
  - only local;
  - **on the target branch itself:** the base is HEAD, and the diff is the uncommitted work
    (DD5 pins this).
- [ ] **AC7, `capture` and `for_commit`** take a `target_source` argument (default: `"flag"`
  when `target` is set, else None) and store it in the state. Callers that resolved the target
  pass the resolved source.

### The callers
- [ ] **AC8, `dbug begin`** calls `resolve_target(repo, cfg, args.target)`, passes the target
  and its source to `capture`, and adds the note to its output notes.
- [ ] **AC9, `dbug record`, and the library path:**
  - **With a usable state,** the target and `target_source` come from the state. Only an
    explicit `--target` that differs refuses the state (unchanged, `cli.py:343`). A config or
    inferred target never refuses it.
  - **Without a state,** `results.capture_state` (`results.py:1599`) resolves the target itself
    with `resolve_target(repo, config, target)`. It is the one place for the fresh-capture path,
    reached from `cli._state_for` and from `record_run`'s no-state branch (`:1733`), so a library
    caller of `record_run(state=None)` also gets inference. `_state_for` passes `args.target`
    and does not resolve.
  - **A behaviour change, on purpose (DD5):** a `--commit X` record with no flag now gets an
    inferred or config target, and a base, where before it had none and an empty change. The
    docs say so, and the flight log notes it.
  - **`results.record_run`:**
    - with a state, when `target` is None or equals `state.target`, it takes `state.target`
      **and** `state.target_source`. So `--target main` matching a state whose source is
      `config` keeps `config`;
    - with a different explicit `target` (a library call; the CLI refuses that state first), the
      source is `"flag"`.
  - `results._base_of` (`:1574`) has no callers. Delete it.
  - **The DD5 regression test:** a `begin` that resolved no target (`against: head`), followed
    by a `record --state` in a repository whose config now names a target. The record keeps
    `target: null` and `against: head`. It never says `target=main, base=null`.
- [ ] **AC10, the record's `target_source`.**
  - **The field.** `Record` gains a typed optional field, `target_source`, written after
    `target` only when it is not None.
  - **The plumbing:**
    - the dataclass field goes **last**, defaulted, after `change`, because fixtures and
      `from_json` build `Record` positionally;
    - `_TOP_KEYS` gains it, and so does `_take`'s `optional`;
    - `new_record` (`results.py:~1136`) gains a `target_source` parameter;
    - in a version 1 record the field is refused.
  - **Validation.** It is one of `flag`, `config` or `inferred`, and present only when `target`
    is not None.
  - **Older records.** A 0.2.0 record, without it, stays valid. A record in 0.2.0's rewrite
    order, with `target_source` sorted among the extras, still reads with the field typed.
  - **Docs example.** `test_docs.py`'s record example stays valid. If it gains the field, it
    does so in canonical order.
- [ ] **AC11, doodlebug's own hook** (`tests/recording.py`) calls `resolve_target(repo, config,
  None)` and passes the result to `capture`.
  - **The test** stubs `git.origin_head`, or builds a temporary repository. It never asserts on
    the real checkout: a fresh clone of doodlebug has `origin/HEAD`, and this checkout does not.
  - **The manual check** confirms that this checkout resolves to none today (no config target,
    no `origin/HEAD`), so its records say `against: head` until the release.

### DD12 and docs
- [ ] **AC12, the query path is unchanged.** A test runs a keyword-only query
  (`engine.query`, or the CLI with `--keyword-only`) under a config with `[results] target =
  "main"`. It answers normally, with schema `doodlebug.query/1`.
  - **Both paths:** `cli.main([... "query", ..., "--keyword-only"])` and `engine.search(...,
    keyword_only=True)`, reusing `test_query.py`'s helpers. Neither loads the model.
  - **No query flag, output field or `--version` format changes.** `cli.py` is already modified
    by Legs 1–4, so a plain `git diff` proves nothing. Save a copy of the `query` subparser and
    of `_query` before starting, and compare them at the end. `git diff --stat
    src/doodlebug/pipeline/ src/doodlebug/engine.py` must be empty.
- [ ] **AC13, docs.**
  - **`docs/interface.md`:**
    - `[results] target` in the config section;
    - the resolution order with its notes;
    - the nearer base;
    - "with a state, the state decides";
    - `target_source` in the record format;
    - doodlebug's own repository as an example of a repository with no `origin/HEAD`.
  - **`docs/ci-recipe.md`:** where a target comes from in CI. The recipe keeps passing
    `--target "$BASE_REF"`, which is explicit and wins. Inference needs `origin/HEAD`, which a
    shallow or detached CI checkout may not have, so set the config key or keep the flag.
  - **`README.md`,** where it mentions `--target`.
  - **The annotated config** from `dbug init --print`. `scaffold._TAIL` has no `[results]`
    section today, so a whole commented-out `# [results]` section is added, with `dir`, `diff`
    and `target`, each explained in one line. Every line stays commented, so `parse` still sees
    no `results` table. `test_init_prints_an_example_and_writes_it_commented_out`
    (`test_query.py:213`) must still pass.

### Tests and budget
- [ ] **AC14.**
  - `uv run pytest -m "not slow"` passes. `ruff check` and `ruff format --check` are clean.
  - At most two new git-building tests (AC6). Everything else is pure, or uses the fixtures
    that exist.
  - Report `tests/test_runstate.py`'s median of three, with `DOODLEBUG_RECORD=0`, before and
    after, on the same machine within minutes of each other. Earlier legs' readings varied
    from 10 s to 19 s with load, so only the difference is meaningful.

## Verification Steps
- AC1–AC14: the tests, mapped per AC in the flight log, then the full fast suite and `ruff`.
- **A manual check in the replay clone** (`workspaces/f2-replay/the-one`, doodlebug's own
  throwaway clone, still at a detached `0e4dfa06`).
  - **It has `origin/HEAD`?** Check with `git symbolic-ref refs/remotes/origin/HEAD`. If it does
    not, run `git remote set-head origin main` in that clone only.
  - **Run `uv run dbug begin --repo <clone> --out-state <scratchpad>/s.json`** with no
    `--target`.
  - **Expect** the note "the target is main (from origin/HEAD)", `against: base`, and
    `target_source: inferred` in the state file. The base should be `e060aa96`, as in Leg 3.
  - Nothing of the-one's runs.
- **doodlebug's own repository:** `uv run dbug begin --out-state <scratchpad>/d.json` reports no
  target, and its notes say why.

## Implementation Guidance
1. **Measure AC14's "before" median.**
2. **`git.py`:** `branch_name_problem` (moved; `results` delegates), `is_ancestor`,
   `origin_head`.
3. **`config.py`:** the key.
4. **`runstate.py`:** `resolve_target`, the nearer `base_of`, and `target_source` through
   `capture` and `for_commit`.
5. **`results.py`:** `Record.target_source`, its JSON order and validation, and `record_run`.
6. **`cli.py` and `capture_state`:** `_begin`, then `capture_state` resolves, and `_state_for`
   passes the flag through. Then `tests/recording.py`. Run `tests/test_runstate.py` now. The
   `--shared` clone test near `:404` runs `begin` and `record` with no target, and will now
   infer `main`. On `main`, the base is HEAD, so `files == 2` should still hold. If it fails,
   pass `--target` there, or check the base.
7. **Tests:** AC12's query test, the DD5 regression test, and the two base tests.
8. **Docs.**
9. **The manual checks.**

## Edge Cases
- **`origin/HEAD` pointing at a ref outside `refs/remotes/origin/`:** `--short` gives
  something else. Only a result starting with `origin/` is accepted; otherwise None.
- **A target set in the config that exists neither locally nor remotely:** no base, with the
  existing "not available locally" note. `target` is still recorded, with source `config`,
  because DD5's precedence applies before the base is computed.
- **A shallow clone:** no base, with the existing note, whatever the source.
- **Detached HEAD:** resolution does not depend on the current branch.
- **`--commit` (CI):** `for_commit` takes the resolved target the same way. With `--target`
  passed, the source is `flag`.
- **A state from 0.2.0 (`runstate/1`):** refused as before. The fresh capture resolves the
  target.

## Citation Audit
Checked 2026-12-19 against the working tree after Leg 4:
- `config.py` `[results]` near `:203-214`;
- `results._target_problem` `:323`;
- `_TOP_KEYS` `:626`;
- `from_json`'s `_take` `:730`;
- `record_run`'s state target `:1693-1694`;
- `runstate.base_of` `:840`;
- `RunState.target_source` `:191`, `:952` and `:1033`;
- the `runstate/2` check `:1228-1232`;
- `git.current_branch` `:192`;
- `git.merge_base` `:224`;
- `cli.py` `:296`, `:343` and `:351`;
- `tests/recording.py:126`;
- `docs/ci-recipe.md` `:144`, `:173` and `:297`.

All match.

## Files Affected
- `src/doodlebug/git.py`, `config.py`, `runstate.py`, `results.py`, `cli.py`, `scaffold.py`
- `tests/recording.py`, and tests in `test_runstate.py`, `test_config.py`, `test_results.py`,
  `test_cli.py` or `test_query.py`
- `docs/interface.md`, `docs/ci-recipe.md`, `README.md`
- The flight log

---

## Post-Completion
Completion steps (status transitions, the flight-log update, checking the leg off in the parent
flight, and the commit) are Flight Control protocol, driven by the execution workflow. They are
not repeated here.
