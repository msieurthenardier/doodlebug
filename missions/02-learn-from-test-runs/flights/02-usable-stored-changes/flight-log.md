# Flight Log: Usable stored changes

**Flight**: [Usable stored changes](flight.md)

## Summary
In flight since 2026-12-19, on `flight/02-usable-stored-changes`, cut from `main` at `a423751`.
Leg 1 is in design.

## Flight Director Notes

### 2026-12-19: flight start
- **Phase file loaded:** `.flightops/agent-crews/leg-execution.md`. It has a Developer (Sonnet)
  and a Reviewer (Sonnet). The Accessibility Reviewer is off.
- **Prerequisites:**
  - `08912b1` is on `main`, through PR #5 (`a423751`).
  - The clone fetch is deferred to the lean legs.
  - The-one's owner is needed for the DD7 PR after the release.
- **Leg split.** `fill-and-manifest` is split into `fill-and-truncate`, `state-v2` and
  `records-and-status`, before any leg went in flight.
  - The reason: as planned, it touched a new module, `runstate.py` (1,292 lines),
    `results.py` (2,193 lines), status and the docs at once. Sortie 31's debrief found that
    legs of that size needed three Developer passes.
  - The split follows the layers that each carry their own tests:
    1. a pure module;
    2. the state;
    3. the results directory.

    The replay at `0e4dfa06` needs only `begin`, so it ends `state-v2`, before any record
    format changes.
  - The flight's legs list and its leg references were updated to match. No design decision
    changed.
- **Leg 1, `fill-and-truncate`: high risk.** It holds the truncation state machine, whose
  output must stay a valid patch (a divert criterion), and it introduces the manifest format.
  It gets a Developer design review.
- **Leg 1 design review, cycle 1** (Developer, Sonnet): **approve with changes**, with no high
  findings. The Developer verified git's behaviour in a scratch repository:
  - a type change's deletion section comes first, and `git apply` needs it first;
  - a mid-hunk cut after a context line applies;
  - a hunk ending on a change line fails;
  - hunk header counts that are too low are accepted silently, so only the randomised test
    (AC11) catches them.

  Folded in:
  - **AC10:** one `git apply` per budget, the way to get a clean base, and a truncatable type
    change (a symlink replaced by a file).
  - **AC12:** selection stops at the first entry that does not fit, the size check includes
    `unlisted`, and the result is within the cap by construction. A manifest always names a
    diff, so when every unit is cut there is none (DD4).
  - **AC13:** `max_entries` as a parameter, stricter clean paths, and canonical bytes
    required.
  - **AC2:** bodies are delimited by the header counts.
  - **AC4:** arguments validated, and the reserve computed in integer arithmetic.
  - **AC5:** the accepted no-reconsideration rule.
  - **AC16:** the timing runs set `DOODLEBUG_RECORD=0`.

  These clarify the rules; none changes a design decision. **No second cycle.** Leg 1 is
  `ready`.
- **Leg 1 landed** (`[LAND:leg]`, 2026-12-19). The Flight Director spot-checked it: 92 tests
  pass, the files are as described, and the status is `landed`. It is accepted with its logged
  AC9 deviation: the minimum of `ctx×3, +×500, ctx×3` ends at the first trailing context line,
  which is consistent with the cut rule. DD2's example sentence in `flight.md` is to be
  corrected at the debrief. 1 of 7 autonomous legs is done.
- **Leg 2 `state-v2`: high risk** (the state-file schema, the withholding rules, and inverted
  tests). Developer design review, cycle 1: **approve with changes**.
  - **High:**
    - two existing import tests would fail
      (`test_nothing_imports_change_yet`, and `runstate`'s import allow-list);
    - `begin`'s summary test pins the old key set;
    - `manifest_bytes(unlisted_extra)` would undercount its size.
  - **Medium:**
    - scan-cut entries were ambiguous with binary ones. They now get their counts from one
      `--numstat` call;
    - the scan budget can overshoot by one chunk. `CHUNK_SCAN` counts both blobs, and
      `SCAN_BUDGET` is lowered to 16 MB because `fill` parses every scanned unit. The replay
      reports peak RSS;
    - recency needs only one extra call, which supersedes DD2's "two calls" wording, with skip
      rules;
    - AC10 said "five", meaning six;
    - **the leg was too large.**
  - **Split:** into `withhold-and-fill` (the old AC1–AC9, with the tests and docs they need)
    and `state-file-v2` (the old AC10–AC13 and AC17–AC19). The flight's legs list now has
    seven autonomous legs, plus the HAT.
  - **The replay's limits are stated.** It is a clean detached tree, so every file is
    `committed`, and its 153 files are all `A` or `M`. The uncommitted tier is covered on real
    data later, by the red-first run in the-one.
  - **No second cycle:** the fixes follow the review's own recommendations, and the split
    follows its proposed cut. `withhold-and-fill` is `ready`.
- **Leg 2 `withhold-and-fill` landed** (`[LAND:leg]`). Spot-checked:
  - `tests/test_runstate.py` and `tests/test_change.py` pass;
  - the leg's status is `landed`;
  - the files changed are the ones the leg lists.

  Its `change._points` fix (quadratic, to linear, with output unchanged) is accepted as
  necessary: a section is no longer bounded by `MAX_DIFF`. 2 of 7 autonomous legs are done.
- **Leg 3 `state-file-v2`: high risk** (schema). No separate design review: its criteria were
  reviewed in `state-v2`'s cycle 1, and the split changed none of them. The Flight Director
  added `withhold-and-fill`'s outcomes and refreshed its citations against the working tree,
  including restoring `test_state_file_round_trip`'s plain equality. It is `ready`.
- **Leg 3 `state-file-v2` landed** (`[LAND:leg]`). The first fitness checkpoint at
  `0e4dfa06` passes and no divert triggered:
  - 77 of the 83 source files keep content;
  - the four core files are truncated, not withheld;
  - `begin` takes 0.36 s;
  - the manifest is 21 KB;
  - `git apply --check` exits 0;
  - `PER_FILE` stays 8 KB, because it never binds here.

  3 of 7 autonomous legs are done.
- **Anomaly routing: the clean tree's recency.** On a clean tree with a base, every file was
  labelled `uncommitted`. The cause is the Flight Director's own leg-2 spec: AC6 said "the call
  is skipped … every file is `uncommitted`" for `tree == head_tree`. Skipping the call was right;
  the label should be `committed`. Legs are immutable once landed, so the one-line fix and its
  test are **carried into Leg 4** (`records-and-status`, AC1), and stated there.
  `docs/interface.md:320` (`runstate/1`) is also Leg 4's (AC10).
- **Leg 4 `records-and-status`: high risk** (the record schema, read by the installed 0.2.0).
  It gets a Developer design review.
- **Leg 4 design review, cycle 1** (Developer, Sonnet): **approve with changes**.
  - **High:** pins the leg did not name:
    - `test_diff_health` asserts the whole `changes` dict;
    - three tests list `changes/` as `.diff` only, or treat `store_change`'s return as a bare
      hash;
    - `test_recording`'s ignore check.

    All are now named.
  - **Medium:**
    - **AC8's unit test was circular.** It is replaced by tests of invariants: the legacy keys
      stay valid, and records in 0.2.0's rewrite order still read. The review confirmed from
      `main` that a 0.2.0 rewrite keeps the new fields, sorted.
    - **The manual check** runs the installed tool by absolute path and checks its uv receipt
      (`rev=v0.2.0`), since the development build also prints 0.2.0 until the release. It adds a
      0.2.0 `dbug tag` rewrite check.
    - **The two-attempt tests** extend an existing git-building test instead of adding new
      ones.
    - **Status** has its own manifest check bound, one listing of `changes/`, and
      `withheld_by`/`withheld_kinds` totals per distinct change.
  - **Low:** the recency fix and its fake-`run` test were confirmed exactly right.

  No second cycle. Leg 4 is `ready`. The version stays 0.2.0 until the release step bumps it.
- **Leg 4 `records-and-status` landed** (`[LAND:leg]`). 713 pass. The manual 0.2.0 check
  passed:
  - the installed 0.2.0's `status` skips nothing;
  - its `tag` rewrite keeps every new field.

  4 of 7 autonomous legs are done.
  - **Note for the flight review:** `test_runstate.py`'s median ranged from 10 s to 19.9 s
    across legs under varying load. Only same-session differences mean anything. The flight
    review should take one quiet-host reading against DD8's budget.
- **Leg 5 `default-target`: high risk.** It changes the config that `dbug query` reads (DD12),
  moves a validation rule down into `git.py`, and changes the four callers of a target. It
  gets a Developer design review.
- **Leg 5 design review, cycle 1** (Developer, Sonnet): **approve with changes**, with no high
  findings. The nearer-base rule traced correctly through all five cases, including on the
  target branch itself. The Flight Director decided its four questions:
  - **Where does the fresh capture resolve?** In `results.capture_state`, so library callers
    get inference too. A `--commit` record with no flag now gains a target: an intended DD5
    change, documented.
  - **Which source wins** when `--target` equals the state's target? The state's.
  - **The 200-character cap** goes in `branch_name_problem`, as a new rule with its own
    message.
  - **The annotated config** gains a whole commented `[results]` section with `dir`, `diff`
    and `target`.

  Also folded in:
  - `Record.target_source` goes last, because of positional construction. It is added to
    `_TOP_KEYS` and `optional`, and to `new_record`. It is refused in version 1;
  - `_CONTROL` stays in `results`, and `git.py` gets its own copy;
  - the `origin/` strip is exact, and branches with slashes survive;
  - equal bases need no second call, and the no-history note is emitted only when no ref gives
    a base;
  - AC11's test stubs `origin_head`;
  - AC12 compares saved copies of the query code, because `cli.py` is already modified;
  - dead code: `results._base_of` is deleted.

  No second cycle. Leg 5 is `ready`.
- **Leg 5 `default-target` landed** (`[LAND:leg]`). 738 pass. The replay clone inferred
  `main` from `origin/HEAD`, with base `e060aa96`, the same base as Leg 3; doodlebug's own
  checkout stays `against: head`, with a note. 5 of 7 autonomous legs are done.

  **For the flight review:**
  - `git.run` gained an `exit_codes=` out-list. This is an unplanned shared-interface change,
    made so that `is_ancestor` can tell exit 0 from exit 1. Judge whether it fits
    `CLAUDE.md`'s `git.run` contract, or whether a narrower helper is better.
  - `test_runstate.py` rose 2.3 s, from three CLI-driven tests.
- **Leg 6 `lean-ran`: tiered high,** against the flight's "low risk". It changes the record
  format that the installed 0.2.0 reads, and flake derivation, where a wrong pass is a silent
  false flake. It gets a Developer design review. Its replay needs `git fetch origin main` in
  doodlebug's own clone `workspaces/rec/the-one` (GitHub over SSH). Neither local clone has
  `6bc4ddb8` yet.
- **Leg 6 design review, cycle 1** (Developer, Sonnet): **approve with changes**. The 0.2.0
  trace confirms the near form is conservative, and that a 0.2.0 rewrite keeps `tier_except`.
  - **High:**
    - **`cut` would miss a `skipped` list cut by the exceptions' room,** a silent false flake.
      The room is now computed identically on both sides (exceptions, then `skipped`, then
      `partial`), and a test pins it.
    - **The Flight Director's tier-drift edge case was wrong.** `_tier_pass` never consults the
      universe, so the near form has exactly the exact tier's behaviour, and the fingerprint is
      the real guard. The edge case now pins parity, and the `[BLOCKED:tier-drift]` trigger is
      removed.
  - **Medium:**
    - `tier_except` goes after `extra`, and `_ran_from_json` switches to keywords;
    - the 0.2.0 proof now runs a `git archive` of `a423751` in a subprocess, instead of
      importing it beside today's modules;
    - the replay loads the-one's config from `git show` into a scratch file, and uses
      `lazy_mapper` at the commit;
    - the `add_attempt` note stays for the list fallback.
  - **The Flight Director's decision on the id total:** exception ids count when writing, but
    not toward `MAX_RAN_TOTAL` at validation, where `MAX_EXCEPT` bounds them per attempt. A
    0.2.0 session that fills the budget cannot make 0.3.0 refuse the record. A stricter `cut`
    on read errs towards no pass.

  No second cycle: the changes correct the design within DD11, and the remaining risk is
  covered by tests the leg now names. Leg 6 is `ready`.

- **Leg 6 `lean-ran` landed** (`[LAND:leg]`). 785 pass.
  - **0.2.0:** the subprocess test and the manual check both show that 0.2.0 derives no flake
    from the near form, and the development build flakes only the id that was not excepted.
  - **Replay:** sortie 31's records go from 479 KB to 90 KB, with the uncommitted tests added
    to the universe, as a `--state` record maps them. Every 557-, 559- and 560-file run uses
    the near form, and every green near record is at most 2,376 B.

  6 of 7 autonomous legs are done.
  - **Deviation accepted:** exceptions may overlap `partial`. Real recordings list a file
    deselected whole as `partial`, and either way it is never a pass.
- **The Flight Director's own AC2 flaw, routed to the flight-end fix cycle (required):** with a
  small tier, a few-file run takes the near form. A 1-file run in doodlebug's own suite stores
  about 25 exceptions instead of 1 id. That is larger, and costs 0.2.0's pass derivation, for
  nothing.
  - **The fix:** the near form only when `len(exceptions) < len(ids)`, else the list. A test
    covers it, and the two existing tests Leg 6 changed go back to the list form where that
    rule says so.
  - **Why not now:** Leg 6 has landed, so it is not amended. The fix is one condition and its
    tests, and it does not change the-one's results, where 7 exceptions against 557 ids is
    unaffected.
- **Leg 7 `lean-changes`: high risk** (the over-budget change shape that 0.2.0 must read, and
  the trace's withholding rules). It gets a Developer design review.

- **Leg 7 design review, cycle 1** (Developer, Sonnet): **approve with changes**, with no high
  findings. It confirmed against `a423751` that 0.2.0 accepts the over-budget shape: it
  validates, the summary skips a null hash, and `tag` keeps `stored`. It also confirmed that
  through the CLI the trace's manifest comes after the record-time withholding
  (`_drop_files`). The Flight Director's decisions on its questions:
  - **The split.** `lean-changes` becomes `key-budget` (Leg 7: DD9, the budget, `stored`,
    status) and `trace` (Leg 8: DD10, `base` on green records, the squash docs, the replay),
    for size, as Leg 2 was split. The flight's legs list is annotated. There are now 8
    autonomous legs.
  - **A bad trace path on read:** validation is structural only. Privacy is enforced when the
    trace is written, by `parse_manifest` with the path predicate, which is required for
    library callers. Refusing a whole record would lose its tests and flakes if the deny list
    tightened, and would remove nothing already committed.
  - **A key scan cut short by `MAX_FILES` or `MAX_READ`:** the change is stored, with a note.
  - **A later failing attempt with a null-hash change** replaces the trace from its state, or
    clears it. The rule is that a record's trace describes its `change`.
  - **Also folded in:**
    - `_decide_storage` is a pure helper;
    - the prefilter applies before the read limits;
    - the size is the state's bytes plus the manifest's ASCII bytes;
    - `runstate.path_ok` is a public alias;
    - the `trace` plumbing places are listed;
    - the `indent=2` overhead is in the replay estimate;
    - citations are corrected;
    - the moot "same run id" edge case is dropped.

  No second cycle: the changes are a split and clarifications within DD9 and DD10. Both legs
  are `ready`.

- **Leg 7 `key-budget` landed** (`[LAND:leg]`). 815 pass. The manual check:
  - five failing runs stored;
  - the sixth recorded `stored: over_budget`, with its note;
  - the installed 0.2.0 reports `skipped_files: 0`.

  7 of 8 autonomous legs are done.
- **An anomaly routed to the flight review (must reproduce).** The Developer's first manual
  attempt, with two large untracked files (about 95 KB and 40 KB), recorded `hash: null` with
  `cut: 4`: nothing stored. The files were replaced, so their content is unknown.
  - **If they were single long lines,** cutting is correct: an indivisible first hunk.
  - **If they were multi-line,** it is a fill or truncation bug.

  The Reviewer reproduces both kinds in a scratch repository, multi-line `.py` files and a
  single-line file, before confirming.

- **Leg 8 `trace` landed** (`[LAND:leg]`). 844 pass. **All 8 autonomous legs are done.**
  - **The lean-changes checkpoint, as measured** (N=35 records):
    - 2 of the 5 distinct diffs are stored, saving 61.9% of the diff bytes. 160 KB and 128 KB
      give the same result;
    - 24 of the 28 green records are under 4 KB with the measured trace (1,339 B);
    - the other 4 are 50- and 51-id selection runs, stored as lists, which were already 4.7 KB
      in Leg 6. The trace is not what puts them over.

    The Flight Director logs the checkpoint met for whole-tier runs, and reports the 4 as
    measured.
  - **Routed to the flight review as a required fix:** an unknown key inside `trace` is refused
    on read. Everywhere else, records keep unknown keys as extras, so this would make 0.3.0
    discard a whole record written by a later version that adds a trace field. It must keep
    extras, as `Ran` and `Change` do.
- **Phase 2d: the flight review.** One Reviewer (Sonnet) covers all uncommitted changes.
  Besides its own findings, it is given three items:
  1. Leg 6's AC2 flaw (the near form only when it is smaller);
  2. the trace's unknown-key refusal;
  3. Leg 7's anomaly to reproduce.

  It is also asked to judge two earlier flags: Leg 5's `git.run` `exit_codes=`, and DD8's test
  time on a quiet reading.

- **The flight review passed** (`[HANDOFF:confirmed]`, cycle 2).
  - **Cycle 1** confirmed the two blocking items, A and B, and resolved the others:
    - C, Leg 7's anomaly, is the single-line case, not a bug;
    - D, the `git.run` out-list, was non-blocking, and replaced anyway by `_run_status`;
    - E, test time: 53.5 s against 49.4 s on `main`, about 8%, with no new test among the 15
      slowest.
  - **The fixes** (one Developer):
    - the near form only when it is smaller;
    - `Trace.extra`;
    - `_run_status`.

    846 pass.
  - **Cycle 2** verified all three, with no issues.
- **The commit.** All 8 autonomous legs are marked `completed`, and their checkpoints are
  checked in the spec. One commit, then a draft PR.
  - **The flight stays `in-flight`.** The Release step, `the-one-target-and-check` and the
    optional HAT remain. They need the owner.

- **The release step begins** (the owner said yes to the bump and the check).
  - **2.1, the version bump to 0.3.0:** one Developer, commit `61ce3c8`. It changes
    `__init__.py` and the README's version line and its two install pins (`v0.3.0`, valid once
    tagged). The 0.2.0 compatibility text is deliberately left as it is.
  - **2.2, the DD12 query check with the development build:** run by the Flight Director in
    doodlebug's own clone `workspaces/rec/the-one` (at `8cec1e34`), which it only reads.
    - **The setup:** `.venv/bin/dbug`, with `HF_HUB_OFFLINE=1`, `DOODLEBUG_AUTO_INDEX=0` and
      `DOODLEBUG_CONFIG` unset. The picker's argv was used: `query --repo R --config
      R/doodlebug.toml --budget 100% --shape a --refresh-budget 20 -- "subagent manager tool
      registration and run limits"`.
    - **The index was warm.** `dbug index` embedded nothing and took 2.8 s, so the cold time is
      not measurable without clearing the shared cache, and was not taken.
    - **Results:**
      - `--version` prints `doodlebug 0.3.0`;
      - the call exits 0, in 3.04 s, with an empty stderr;
      - the schema is `doodlebug.query/1`;
      - `query.mode` is `fused`, and `index.without_vectors` is 0;
      - 261 tests are ranked, and every row has `id.path` and `rank`.
    - **The passages.** 211 rows past the budget have `passage: null`. The installed 0.2.0's
      answer to the same call is identical: the same 261 paths in the same order, the same row
      and top-level keys, and the same 211 null passages. The picker reads a passage only when
      it is an object (`picker.py:204`).

    **The DD12 check passes** for the development build. It is repeated with the installed tool
    after the tag.
  - **Remaining:** the owner's review and merge of PR #6, the `v0.3.0` tag, `uv tool install`
    and the check again, then `target = "main"`.

- **The release is done** (each step on the owner's word):
  1. **PR #6** was marked ready, then merged by the owner as `57201bf`.
  2. **`v0.3.0`** was tagged on `57201bf` (annotated, like `v0.2.0`) and pushed. `main` reports
     `__version__ = "0.3.0"`.
  3. **`uv tool install --force "doodlebug[semantic,mcp] @ git+…@v0.3.0"`:** the receipt reads
     `rev=v0.3.0`, and `dbug --version` prints `doodlebug 0.3.0`.
  4. **The DD12 check again, with the installed tool.** It ran with the same environment, argv
     and clone as before.
     - The call exits 0, in 2.76 s, with an empty stderr. The schema is `doodlebug.query/1`.
       `fused`, and `without_vectors` is 0.
     - 261 tests are ranked, in the same order as 0.2.0's answer, and every row has `id.path`
       and `rank`.
     - The 50 passage objects all have `start_line` and `end_line`; 211 passages are null, as
       in 0.2.0.

     **It passes.**
  5. **`target = "main"`** was added to doodlebug's own `doodlebug.toml` on the branch
     `flight/02-release` (`0430509`, a Developer).
     - The next development run's record (`branch-flight-02-release-…-db8043d4.json`) has
       `target: main`, `target_source: config` and `base: 57201bf`.
     - `dbug begin` gives `against: base`, with the note "the target is main (from [results]
       target)".
     - The full fast suite passes.
- **Remaining for the flight:**
  - **`the-one-target-and-check`.** The DD7 PR to the-one, which its owner merges, then the
    red-first run under the-one's safety rules.
  - **The optional HAT.**
  - **Then the debrief.** It also fixes DD2's wording on the minimum, and on one extra
    recency call.

---

## Reconnaissance Report

Written 2026-12-18 during flight planning. The source is the [Flight 1
debrief](../01-record-every-run/flight-debrief.md): Recommendation 1, its Technical findings,
Recommendation 3, and Documentation. Every item was checked against `main` at `08912b1`, and
against the four diffs stored in a plain clone of the-one at `8cec1e34`.

| Item | Classification | Evidence | Recommendation |
|---|---|---|---|
| R1. Classify paths as source, test or other | confirmed-live | `runstate._finish` (`runstate.py:519`) sorts by `(p in test_paths, p)`. Every non-test path counts as "code". | In scope |
| R2. Fill order: source near the failing tests, then tests, then other, smallest first | confirmed-live | Same sort key: path order, with uppercase first (`CLAUDE.md` leads the red-first diff `f318bbd6`). **Constraint found:** the diff is built at `begin` (`capture`, `runstate.py:772`), before any test runs. `record` only rechecks it (`check_state`, `runstate.py:1199`). "Near the failing tests" needs a selection at record time. | In scope; how is a design decision |
| R3. Skip and continue instead of the one-way `full` latch | confirmed-live | `runstate.py:524-528`: `if full or used + … > MAX_DIFF: full = True`. | In scope |
| R4. A per-file limit well below 64 KB | confirmed-live | `MAX_DIFF` (`runstate.py:49`) is both the total cap and the per-section limit (`runstate.py:609`, `:646`). A section over it is **withheld**, not cut. In `f318bbd6`, `evals/baselines/m41-subagents.json` (57 KB) takes most of the cap. | In scope |
| R5. A manifest of cut files (path, status, lines added and removed) | confirmed-live | `results.Change` (`results.py:196-206`) and the state's change block (`_CHANGE`, `runstate.py:981`) hold counts only. | In scope; add as optional fields |
| R6. Withheld counts per reason and per kind, never per path | confirmed-live | `withheld` is one integer, incremented at four places in `_build_diff` (`runstate.py:603`, `:606`, `:610`, `:651`). | In scope |
| R7. A default target, so local runs diff against the merge base | confirmed-live | the-one's hook calls `dbug begin` with no `--target` (`scripts/run-tests.sh:624` in the clone). doodlebug's own hook calls `capture` with no target (`tests/recording.py:126`). `[results]` accepts only `dir` and `diff` (`config.py:209`). All 4 the-one diffs say `against: head`. **Nuance:** the red-first run `f318bbd6` ran at `e060aa96`, which was then the tip of `main`. A base would not have changed that diff: all 147 of its files (2 kept, 14 withheld, 131 cut) were uncommitted. A base matters for the three later runs at `0e4dfa06`. | In scope; mechanism is a design decision |
| R8. Document `cut` and the order in `docs/interface.md` | confirmed-live | `docs/interface.md:388-391` says "code files before test files … each group by path, cut at a file boundary". It does not say that everything after the first overflow is dropped, or that "code" means every non-test path. | In scope (rewritten for the new behaviour) |
| R9. Which state a training query uses when a later attempt fails (Recommendation 3) | confirmed-live | `results.py:1757-1763`: the record's `state` comes from the first attempt. `change` comes from the first **failing** attempt's state. Each attempt keeps its own `fingerprint`, but `change` does not say which one it came from. | Decision: pin it here, or leave it to Measure |
| R10. A leftover scratch path in doodlebug's own stored diff (squawk 0006) | needs-human-recheck | `test-records/changes/` holds 1 diff. It cannot be edited, because the file name is its hash. | Recommend retiring as won't-fix |
| R11. Suite time: a marker for the git-building `test_runstate.py` cases (Recommendation 5) | confirmed-live | `test_runstate.py` takes 13.6 s of the 61 s suite (Flight 1 debrief, N = 1). This flight adds tests to that file. | Consider: decide during the interview |

**Other facts found:**
- the-one's flight branch `0e4dfa06`, measured against its merge base, changes 158 files with
  20,598 added lines:
  - by top directory: 50 under `evals/`, 41 under `the_one/`, 40 under `tests/`;
  - by extension: 79 `.py`, 36 `.html`, 20 `.md`, 8 `.json`.

  A whole-branch diff is far over 64 KB, so the fill order decides what survives.
- The clone has `origin/HEAD -> origin/main`, so `origin/HEAD` can tell `dbug` the default
  branch.
- Both stored commits (`e060aa96`, `0e4dfa06`) and the branch `origin/flight/01-the-engine`
  are still in the clone. A replay of `dbug begin` at `0e4dfa06` can therefore show what the new
  rules keep from the committed part of the change. The uncommitted part cannot be replayed.

---

## Leg Progress

- `fill-and-truncate`: landed (2026-12-19), not yet reviewed or committed. `src/doodlebug/change.py`, `tests/test_change.py` and one `CLAUDE.md` sentence. Nothing imports `change` yet.
- `withhold-and-fill`: landed (2026-12-19), not yet reviewed or committed. `runstate.py` withholds by DD3, computes recency, fills with `change.fill` and builds the manifest; `RunState` carries it (the state file is still `runstate/1`). 671 fast tests pass; ruff clean. One fix to Leg 1's `change.py` (a quadratic `_points`).
- `state-file-v2`: landed (2026-12-19), not yet reviewed or committed. State file is `runstate/2` (manifest, counts, `target_source`), strict reader, recheck keeps manifest and counts in step, `begin` summary extended, `change.manifest_bytes(unlisted_extra)`. 673 fast tests pass; ruff clean. Replay at `0e4dfa06`: no divert criterion triggered.
- `records-and-status`: landed (2026-12-19), not yet reviewed or committed. Recency fix; `store_change` writes diff and manifest, `read_manifest`; `Change` has six typed, validated optional fields (DD6 fingerprint); `status` counts manifests and withheld; docs and `CLAUDE.md`. 713 fast tests pass; ruff clean. Verified against installed 0.2.0.
- `default-target`: landed (2026-12-19), not yet reviewed or committed. `resolve_target` (flag, `[results] target`, `origin/HEAD`), the nearer `base_of`, `git.is_ancestor`/`origin_head`/`branch_name_problem`, `Record.target_source`; `begin`, `capture_state` and the test hook call it. 738 fast tests pass; ruff clean. `dbug query` unchanged.
- `lean-ran`: landed (2026-12-19), not yet reviewed or committed. `ran.tier_except` (DD11): `MAX_EXCEPT = 100`, `TierExcept`, `Ran.tier_except` last field, the near branch in `_build_ran`, `_validate_ran`, `_Facts.add` and `_tier_pass`, the `add_attempt` note, docs. 785 fast tests pass; ruff clean. Replay of sortie 31: 479,387 B to 90,477 B (35 records).
- `key-budget`: landed (2026-12-19), not yet reviewed or committed. `KEY_CHANGE_BUDGET` (160 KB), `Change.stored`, `_key_change_bytes` (the reader's name-prefix parameter), pure `_decide_storage`, `_store_or_leave` in `record_run`, status `changes.over_budget`, docs. 815 fast tests pass; ruff clean. Manual check: 6th failing run on one key went over budget; installed 0.2.0 reads the directory with `skipped_files: 0`.
- `trace`: landed (2026-12-19), not yet reviewed or committed. `runstate.path_ok` (alias `_path_ok`), `MAX_TRACE`, `Trace`, `Record.trace`, `build_trace`, `_trace_of` in `record_run`, structural validation, docs and `CLAUDE.md`. 844 fast tests pass; ruff clean. Replay: 2 of 5 distinct diffs stored at 160 KB; 24 of 28 green records under 4 KB with the measured trace.

---

## Decisions

---

## Deviations

- **Leg 1, AC9's example.** The leg says a hunk shaped ctx x3, + x500, ctx x3 "has the whole hunk
  as its minimum". The rule it states (a cut falls right after a context line that follows a
  change; AC8 and AC11 say the same) puts the minimum at ctx x3, + x500, plus the first trailing
  context line, two context lines short of the whole hunk. I implemented the rule, and
  `test_the_minimum_of_a_long_change_run_is_the_run_plus_one_trailing_context_line` pins it. The
  spec wording should be corrected at the debrief.
- **Leg 2, `change.py` touched.** The leg said to build on Leg 1 as it is. `_points` called
  `header_for(k)` at every cut point, which re-summed the hunk's lines each time: O(n^2) per hunk,
  52 s for one 14,000-line file under a profiler (7 s in the test). I added `_Hunk.header_counts`
  and kept running old/new counts in `_points`. The output is identical (all 29 + 43 `test_change`
  tests pass unchanged). Needed because `MAX_DIFF` no longer bounds a section.
- **Leg 2, the state-file round-trip test.** `test_state_file_round_trip` compared a read state
  with the captured one. `runstate/1` does not carry the manifest or the new counts, so the test
  now compares against the captured state with those fields reset (as the leg says: they stay at
  their defaults from `from_json`). The `state-file-v2` leg should restore the plain equality.
- **Leg 2, `_build_diff`'s signature.** `commit_mode` is replaced by `filter_artifacts` (AC7: the
  filter follows "a base exists", in `capture` too), plus `head_tree`, `recency`, `max_scan`,
  `scan_budget`, `per_file`, `test_reserve` and `cap`. `capture` and `for_commit` pass the last five
  through (`cap` is clamped to `MAX_DIFF`; it is the AC9 test seam). The unused `repo` argument is kept.
- **Leg 2, numstat chunks by argument size only.** The cut files' `--numstat` call is chunked by
  `CHUNK_ARGS`, not `CHUNK_PATHS`, so it is one call unless the path arguments are huge.

---

## Anomalies

- **Leg 1.** A text-mode `subprocess` read turns CRLF into LF, so a CRLF diff read through
  `tests.conftest.git` (`text=True`) silently loses its `\r` and a truncated patch then fails
  `git apply`. The AC10 test reads the diff as bytes. `runstate` reads bytes, so it is not
  affected.
- **Leg 1.** `git diff` without `--no-renames` pairs a deleted and an added file as a rename. The
  AC10 test passes `--no-renames`, as `_build_diff` does.

---

## Session Notes

### 2026-12-18: design review, cycle 1
An Architect (Sonnet) reviewed the spec against the code. Verdict: **approve with changes**.
All findings were folded into `flight.md`:
- **High, DD2:** a prefix cut at any line boundary does not always apply. The Architect checked
  this with git. The rule is now a hunk state machine:
  - a modification is cut only after a context line or at a hunk boundary;
  - deletions, and sections with no hunks, are kept whole or cut;
  - type changes are decided per section;
  - no-newline markers stay with their line;
  - lines are split on `\n` only;
  - the guarantee covers UTF-8 content only.
- **High, DD3:** section size was otherwise unbounded below 8 MB. `MAX_SCAN` (about 1 MB) is
  added, and the size and missing-blob conditions are tested separately. The per-section
  `MAX_DIFF` clause is dropped in all three places that enforce it.
- **Medium, DD4:**
  - the strict readers (`_TOP`, `_CHANGE`) gain the new keys;
  - the new fields are validated when present;
  - the manifest is bound to its diff's hash and has its own cap;
  - `check_state` keeps the manifest and the counts consistent;
  - an upgrade table is added.
- **Medium, DD5:**
  - one `resolve_target` for the four callers;
  - only an explicit `--target` can refuse a state;
  - a `git.is_ancestor` helper;
  - `target_source` recorded.
- **Medium, DD7 and DD5:** the installed 0.2.0 tool would refuse doodlebug's own `target` key
  too, so that line moves to the release step. Also, doodlebug's repository has no
  `origin/HEAD` (checked).
- **Medium, DD2:** the run-artifact filter now applies to committed branch work in `capture`.
- **Low:** the test budget is a soft median; DD6 gains a fail-then-fail case; status totals
  include sidecars.
- **Adopted suggestions:** a new module for the fill and manifest; the limits as parameters.

### 2026-12-18: design review, cycle 2 (the last)
An Architect (Sonnet) checked the cycle-1 fixes. All were reflected consistently. Verdict:
**approve with changes**. The Flight Director folded in the new findings. No third cycle was
run: two is the limit, and the one open question went to the owner.
- **High, DD5:** with a state file, `target` and `target_source` come from the state, never
  from a fresh resolution. Otherwise a record could say `target=main, base=null`.
- **High, DD2:** a type change is one unit. The deletion section is kept whole when any of the
  new section is kept, and otherwise both are cut.
- **Medium, DD2:** the minimum is the smallest legal prefix, so a hunk that cannot be divided is
  kept whole or cut. The fitness checkpoint allows for such a cut. The replay counts how often
  it happens.
- **Medium, DD3:** a cumulative scan budget (`SCAN_BUDGET`). Content past it is cut and never
  stored unscanned.
- **Medium, DD5:** the nearer-base rule compares merge bases. When the two have diverged, the
  remote's is preferred. When one is missing, the other is used.
- **Medium, DD2:** do tests get no budget when source fills the cap? The owner chose to reserve
  about 20% of the cap for tests, with any unused part going back to source.
- **Low:**
  - the run-artifact filter applies to the main list whenever a base exists;
  - the count relations are defined;
  - the new fields are typed and validated;
  - `--commit` runs are always `committed`.

### 2026-12-18: spec approved
- The owner approved the spec. Status `ready`.
- Two prerequisites stay open before the first leg: `08912b1` reaching `main`, and the-one's
  owner being available to merge the DD7 PR after the release.

### 2026-12-19: amended after the-one's sortie 31 (DD9–DD12); status back to `planning`
The owner reviewed the-one's latest commit, `61a7a3ea` (the sortie 31 debrief, PR #444,
squash-merged as `6bc4ddb8`), and asked that four findings be folded into this spec. Each figure
below was measured on the-one's committed records and history, and none is asserted. That
follows the-one's debrief lesson: "probe the tool's real output".
- **Growth per branch (DD9).**
  - Sortie 31 left 35 records (479 KB) and 5 distinct stored diffs (287 KB).
  - Three of the diffs are 63–64 KB, written within 3 minutes of each other at the same commit.
  - The fix is a byte budget per key, filled first come first served. Past it, a failing run
    keeps a trace and no content.
- **Squash merges (DD10).**
  - 34 of the 35 records name `8cec1e34` (on `main`) and survive.
  - The last names `994fbe9c`, which is only on the branch. It is green, so it has no change,
    and its `tree` matches no surviving commit.
  - The fix: `commit` and `key.branch` become labels. Every record carries `base`. A record
    without a manifest carries a capped trace of the paths it changed (94 paths, 6 KB of names,
    on sortie 31).
- **Green record size (DD11).**
  - The `cheap` tier holds 564 files. The unit run ran 557 of them; 7 live and sandbox tests
    did not run.
  - The exact-tier shorthand missed, so 557 ids were listed. Green records take 428 KB of the
    479 KB.
  - The fix is `ran.tier_except`, written so that a 0.2.0 reader reads it conservatively.
- **The query interface (DD12).** the-one's picker pins:
  - `doodlebug.query/1`;
  - version 0.2.0 or later;
  - its argv;
  - 60 s.

  On a mismatch it falls back quietly. This flight changes none of them, and the release step
  checks them twice.
- **Shape.** A new leg, `lean-records`, delivers DD9–DD11, after `default-target`. The release
  step gains the DD12 checks. The criteria gain the mission's budget clause.
- **Out of scope, from the same debrief.** To raise after this flight, as squawks or a sortie:
  - ranking below file level (Flights 3 and 4);
  - a version key in the query's JSON, so the gate makes one call, not two;
  - telling a schema change from "not installed" in the picker's fallback.
- **Next:** one Architect review of DD9–DD12 against the code, then the owner's approval to set
  `ready` again.

### 2026-12-19: design review, cycle 3 (the amendments)
An Architect (Sonnet) reviewed DD9–DD12 against the code. It recomputed the sortie 31 figures
from the-one's git objects, read-only, and they all held. Verdict: **approve with changes**. The
Flight Director checked both high findings in the code before folding everything in:
- **High, DD9:** an over-budget change that kept `bytes` and `files` with a null hash fails
  `_validate_change` (`results.py:826`), in 0.2.0 too. The new shape is:
  - `hash` and `manifest` null;
  - `bytes` and `files` 0;
  - `cut` equal to every non-withheld file;
  - `stored: "over_budget"`, a closed set.
- **High, DD10:** a trace built from path lists alone could name a file withheld for its size or
  content, and it ignored `[results] diff = false`. **Redesigned:** the trace is now a capped
  view of the manifest, made at record time. It inherits the manifest's privacy and its
  `check_state` rechecks. It needs no new state-file field and no git call. It is absent
  whenever no diff was built, and it is dropped when a later attempt's change is stored.
- **Medium, DD9:**
  - **The sizing.** 256 KB would have kept 4 of the 5 diffs and saved only about 11%. The
    goal is now about two changes per key, about 160 KB, and the checkpoint reports the bytes
    saved.
  - **The first slot** is now a rule, not arithmetic. A first failure with everything withheld
    does not use it.
  - **Counting.** Records are matched on their `key` field, not on file names. Each diff and
    manifest pair counts once, a missing file counts 0, and the budget is soft under
    concurrent recorders.
- **Medium, DD11:** 0.3.0 needs its own branches in `_build_ran` (a subset rule),
  `_validate_ran`, `_Facts.add`, `_tier_pass`, `add_attempt`'s note and `MAX_RAN_TOTAL`.
  `MAX_EXCEPT` is now a count. Runs of 557, 559 and 560 files were measured, not 557 alone.
  The review confirmed that 0.2.0 reads the form conservatively.
- **Medium, the numbers:** a 2 KB trace would have put green records over the checkpoint's
  4 KB. `MAX_TRACE` is now about 1 KB.
- **Medium, the legs:** `lean-records` was too large, and the reason given for its order was
  wrong. It is split into `lean-ran` (DD11, independent) and `lean-changes` (DD9 and DD10,
  after Legs 1 and 2).
- **Medium, a prerequisite:** the plain clone is at `8cec1e34` and has no sortie 31 records.
  `git fetch origin main` is added, and the replays read the records at `6bc4ddb8`.
- **Low:**
  - **Anchoring.** The objective no longer says "every record is anchored": records with no
    base say `base: null`, and the docs say so. DD5's known limit is noted: a local `main`
    ahead of the remote.
  - **DD12's check** is concrete: the picker's environment, `.venv/bin/dbug`, a fixed query,
    the fields the picker reads, and 60 s on a warm index. Also a test that a query under a
    config with `[results] target` still answers.
  - **Status:** a total plus a capped list of keys.
- **Questions the Flight Director answered within the design** (the owner may overrule):
  - over-budget counts go in `cut`;
  - no trace beside a stored manifest;
  - a trace without a base is kept, and is labelled as not anchored;
  - `MAX_EXCEPT` is a count;
  - the replays read `main` at `6bc4ddb8`.
- **Next:** cycle 3 is the amendments' first cycle. A further cycle runs only if the owner asks.
  Then the owner's approval sets `ready`.

### 2026-12-19: amended spec approved
- The owner approved the amended spec, including the Flight Director's answers to cycle 3's
  questions. Status `ready`.
- **Prerequisites still open:**
  - PR #5 merged to `main`, which brings `08912b1` and this spec;
  - the plain clone's `git fetch origin main`, before Legs 3 and 4;
  - the-one's owner being available to merge the DD7 PR after the release.

### 2026-12-19: Leg 1 `fill-and-truncate` implemented
Developer. New `src/doodlebug/change.py` (standard library only) and `tests/test_change.py`
(92 tests, parametrized). `CLAUDE.md` gains one sentence. No other module changed.

**Tests per acceptance criterion**
- AC1: `test_kind_of_follows_the_rules`,
  `test_source_extensions_hold_the_required_list_and_exclude_prose_and_data`.
- AC2: `test_the_round_trip_of_a_parsed_section_is_byte_exact`,
  `test_counts_use_the_hunk_header_not_the_line_prefix`,
  `test_counts_over_all_sections_of_a_type_change`,
  `test_counts_for_binary_mode_only_and_empty_files`,
  `test_the_empty_string_after_the_final_newline_is_not_a_line`.
- AC3: `test_tier_of_is_the_single_definition_of_the_order`,
  `test_units_fill_in_tier_order_then_by_path`.
- AC4: `test_tests_receive_the_reserve_when_source_is_far_over_the_cap`,
  `test_an_unused_reserve_goes_back_to_source`, `test_no_test_units_means_no_reserve`,
  `test_other_gets_nothing_while_a_source_unit_is_cut_for_lack_of_budget`,
  `test_other_fills_when_the_only_source_cut_is_indivisible`,
  `test_fill_arguments_are_validated`.
- AC5: `test_shares_by_water_level`, `test_everything_fitting_is_kept_whole`,
  `test_a_small_file_is_whole_while_large_ones_share_the_rest`,
  `test_a_cut_frees_budget_for_the_others`,
  `test_per_file_limits_a_lone_huge_file_even_with_budget_left`,
  `test_a_removed_unit_is_not_reconsidered`.
- AC6: `test_the_cap_and_counts_hold_over_random_changes`,
  `test_every_unit_cut_gives_no_text_and_no_manifest`.
- AC7: `test_the_result_does_not_depend_on_input_order`.
- AC8: `test_a_modification_is_cut_only_after_a_context_line_that_follows_a_change`,
  `test_the_header_counts_are_rewritten_and_the_tail_is_kept`,
  `test_an_earlier_hunk_is_kept_whole_and_a_hunk_boundary_is_a_cut_point`,
  `test_a_hunk_ending_on_a_change_cannot_be_cut_inside`,
  `test_a_new_file_is_cut_after_any_line_and_its_header_becomes_k`,
  `test_a_modification_of_an_empty_file_is_cut_like_a_new_file`,
  `test_deletions_and_sections_without_hunks_are_whole_or_cut`,
  `test_a_type_change_is_one_unit_with_its_deletion_first`,
  `test_a_marker_belongs_to_the_line_before_it_and_is_never_counted`,
  `test_lines_split_on_newline_only_and_carriage_returns_stay`,
  `test_kept_text_always_ends_with_a_newline`, `test_an_unparseable_section_is_kept_whole_or_cut`.
- AC9: `test_a_modification_is_cut_only_after_a_context_line_that_follows_a_change` (minimum),
  `test_a_hunk_ending_on_a_change_cannot_be_cut_inside`,
  `test_the_minimum_of_a_long_change_run_is_the_run_plus_one_trailing_context_line`, and the
  new-file, deletion, no-hunk and type-change tests above.
- AC10: `test_truncated_diffs_still_apply_with_git` (one repository, 11 cases, budgets 300, 450
  and 1,000,000 bytes, one `git apply --check` per budget).
- AC11: `test_every_truncated_prefix_is_legal_over_generated_hunks` (fixed seed, over 500 hunks).
- AC12: `test_the_manifest_is_canonical_json_in_path_order`,
  `test_manifest_arguments_are_validated`,
  `test_past_the_cap_entries_are_chosen_in_fill_order_and_selection_stops_at_the_first_misfit`,
  `test_the_byte_cap_stops_at_the_first_entry_that_does_not_fit`.
- AC13: `test_the_parser_accepts_what_manifest_bytes_writes_and_round_trips`,
  `test_the_parser_rejects_each_reason` (44 parametrized reasons),
  `test_the_parser_rejects_a_path_the_caller_refuses_too_many_entries_and_a_missing_hash`.
- AC14: `test_check_against_diff`.
- AC15: `test_change_imports_only_the_standard_library`, `test_nothing_imports_change_yet`;
  `grep -rn "import change\|from doodlebug.change\|from . import change" src/` has no match.
- AC16, AC17: below.

**AC16 timing** (`DOODLEBUG_RECORD=0 uv run pytest tests/test_change.py -q`, wall time including
`uv` start-up): 0.76 s, 0.76 s, 0.81 s. Median 0.76 s, against the 3 s budget.

**AC10 negative check.** I changed `_points` to allow a cut after any change line in a
modification (`allowed = True`). `test_truncated_diffs_still_apply_with_git` failed, naming "a
first hunk that cannot be divided" and "a CRLF file" (`patch does not apply`), and the property
test failed too. Reverted with a file copy; `grep` confirms no trace in `change.py`.

**Full suite.** `uv run pytest -m "not slow" -q`: all passed (one record written to
`test-records/`, 665 executions). `uv run ruff check .` and `uv run ruff format --check .` clean.

**Notes for the next legs**
- `_parse`, `_points` and `_shares` are private but are the single source of truth; the tests
  use them directly.
- `fill` raises `ValueError` on two units with one path, and on a unit with several sections
  unless its status is `T`.
- `check_against_diff` is literal: a manifest with `unlisted > 0` that omitted a kept path would
  fail it. The cap is reached only with thousands of files, and kept units are listed first.

### 2026-12-19: Leg 2 `withhold-and-fill` implemented

**AC11 timing** (`DOODLEBUG_RECORD=0 uv run pytest tests/test_runstate.py -q`, wall time):
- before any change: 16.38 s, 18.09 s, 17.17 s. **Median 17.17 s**;
- at the end: 10.52 s, 9.89 s, 9.97 s. **Median 9.97 s**.

The end figure is lower than the start, so there is no growth; I attribute the difference to
machine load at the start (I changed no existing test's work). The new tests are 2 git-building
tests (both on the `branchy` fixture, one repository build each) and 4 scripted ones (no git). Before the `_points` fix the run was 22 s, and one test took 7 s.

**Tests mapped to ACs** (all in `tests/test_runstate.py` unless noted):
- AC1: `test_withheld_files_are_kept_out_and_never_named` (non-text and deny-listed names, `withheld_by`),
  `test_withholding_by_name_size_and_secret_on_a_branch` (a name shaped like a key).
- AC2: the same branch test (a committed blob over `max_scan`; an untracked file over a patched
  `BIG_FILE`, never stored), `test_missing_and_oversized_blobs_are_withheld_before_anything_is_read`
  (scripted), and the never-named test (70 KB no longer withheld: cut as one undividable line).
- AC3: `test_a_secret_in_either_section_of_a_type_change_withholds_the_unit_once`,
  `test_every_line_of_a_section_is_scanned_not_only_added_lines`.
- AC4: `test_scan_budget_cuts_in_fill_order_and_never_stores_what_it_did_not_scan` (tier order,
  overshoot by one unit, one numstat call, a note, the cost on tests, nothing unscanned stored),
  `test_numstat_marks_a_binary_file_null_and_chunks_follow_the_fill_order` (chunks by fill order and
  `CHUNK_SCAN`; a zero budget leaves no diff and no manifest).
- AC5: the never-named test (`withheld_by`, `withheld_kinds`, sums, manifest and records never
  name a path), the branch test (sums equal `withheld`).
- AC6, AC7, AC9: `test_recency_artifacts_and_the_order_a_reader_sees` (committed, uncommitted and
  both; a committed JUnit file absent from diff and manifest; stored order; manifest by path;
  a small `cap` cuts the `.md` files, not the source; `for_commit` is all `committed`).
- AC8: the same test (`manifest_hash`, the manifest names the diff hash, `fill`);
  `test_source_fills_first_and_the_test_reserve_keeps_a_test_file`.
- AC10: renamed `test_source_fills_first_and_the_test_reserve_keeps_a_test_file`,
  `test_tier_order_when_everything_fits`, `test_runstate_imports_only_git_change_config_discover_and_errors`;
  `tests/test_change.py::test_only_runstate_and_later_results_import_change`; the never-named test
  uses `max_scan=50000`, then asserts the file is no longer withheld.
- AC12: below.

**Manual check on doodlebug's own repository** (`capture(..., results_rel="test-records",
target="main")`): 10 files kept, 0 cut, 9 truncated, 0 withheld; 64,762 bytes; manifest 1,906 bytes.
Every file is `uncommitted` (Leg 1 is not committed yet, and this branch has no commits past `main`
that touch them):
```
whole     other   uncommitted  CLAUDE.md
truncated other   uncommitted  missions/.../flight-log.md, flight.md, legs/01-..., 02-..., 03-...
truncated source  uncommitted  src/doodlebug/change.py, src/doodlebug/runstate.py
truncated test    uncommitted  tests/test_change.py, tests/test_runstate.py
```
(The `other` files are listed first only here; the stored text order is source, tests, then other.)

**Full suite.** `uv run pytest -m "not slow"`: **671 passed**, 2 deselected, exit 0 (one new
record in `test-records/` per session, left untracked). `uv run ruff check .` and `ruff format
--check .` clean.

**Notes for the next legs**
- `runstate.recheck_diff` no longer rejects a section over `MAX_DIFF`; its total check stays.
- `RunState.withheld_by` and `withheld_kinds` default to zeroed dicts and `from_json` leaves them there.
- A 70 KB single-line file ends `cut`, because a line cannot be divided and its minimum exceeds
  its share. Real data with long lines (minified code) will show the same.

### 2026-12-19: Leg 3 `state-file-v2` implemented

**Tests mapped to ACs** (`tests/test_runstate.py` unless noted):
- AC1: `test_state_file_round_trip` (plain equality again; a `--target` capture reads back `target_source == "flag"`), the tamper table's `runstate/1` and `runstate/3` rows ("not a doodlebug.runstate/2 file"), `test_begin_summary_and_refusal_inside_the_tree`.
- AC2: `test_tampered_state_files_are_refused`, one row per rule (about 30 new rows): missing/null manifest, manifest or hash altered, `fill`, `truncated`, `cut`, `withheld_by`/`withheld_kinds` (keys, type, negative, bool, sum), manifest rewrites (unlisted, other diff hash, wrong fill, no entries, denied path `.env`, secret-shaped path built by concatenation, `../x`, kept flipped, duplicate path, over the cap, non-ASCII, not JSON), an empty change with a manifest; plus the `target_source` loop (None, unknown, non-string refused; `config` and `inferred` accepted).
- AC3: `test_a_file_withheld_only_at_record_time_is_dropped_from_a_tampered_state` (extended: consistent forged states built with `_forge`; reasons `name` and `secret`, `withheld_by`/`withheld_kinds`/sums, manifest entry dropped, new diff hash, `unlisted` kept through `unlisted_extra`, nothing left kept gives null diff and manifest with `cut` kept, a missing or stale manifest is not trusted, an untouched state is returned equal); `tests/test_change.py::test_unlisted_extra_is_counted_in_the_size_estimate_across_a_digit_boundary` (99 to 100 at the byte cap, every cap between).
- AC4: `test_begin_summary_and_refusal_inside_the_tree` (new key set, `manifest_bytes` equals the stored manifest's length, zeroed dicts).
- AC5: `test_a_bad_state_file_falls_back_with_a_note[v1]`; the renamed/extended tests above. The old `runstate/1` pins now assert that `runstate/1` is refused and `runstate/2` read.
- AC7: below.

**AC6** (`DOODLEBUG_RECORD=0 uv run pytest tests/test_runstate.py -q`, wall time):
- before: 10.15 s, 11.48 s, 9.60 s. **Median 10.15 s** (taken fresh at the start);
- after: 9.70 s, 12.67 s, 10.25 s. **Median 10.25 s**. Two earlier "after" runs (16.76 s, 17.51 s) were in a loaded period and are not used; a 9.42 s run was also seen. Growth against the fresh before: +0.10 s (about 1%); against Leg 2's before-figure of 17.17 s (load-affected) and end figure 9.97 s: +0.28 s.
- The new reader and recheck tests are pure (tampered JSON, in-memory states). No new git-building test beyond the existing `cap(proj)` ones; the target-source cases add two more `cap`s on the shared template repository.

**AC7.** `uv run pytest -m "not slow"`: **673 passed**, 2 deselected, exit 0. `ruff check` and `ruff format --check` clean.

**Replay at `0e4dfa06`** (clone `workspaces/f2-replay/the-one`, plain clone of `workspaces/rec/the-one`, gitignored; left in place for later legs; HEAD detached at `0e4dfa06` again after the apply check). `dbug begin --repo ... --target main --out-state <scratchpad>/state.json`, development build.
- **Base:** `e060aa96d8bfabe31257b13dfff4021a87605f06` (as expected). 153 files in the change, 100 `A` and 53 `M`. The tree is clean at a detached HEAD, but every manifest entry is `uncommitted` (see the anomaly below); the leg expected `committed`.
- **Time:** 0.36 s wall (`/usr/bin/time -v`), 0.259 s by `begin`'s own `seconds`. Limit 10 s.
- **Peak RSS of `begin`:** 32,420 KB (32 MB). **`change.fill` time:** 0.028 s (library capture, 0.245 s wall). Far below the 1 GB threshold.
- **Counts:** `files` 102 (with content), `truncated` 52, `cut` 39, `withheld` 4; `withheld_by` name 2, size 1, secret 1; `withheld_kinds` test 1, source 1, other 2. Diff 64,479 bytes; manifest 20,816 bytes (limit 128 KB); 141 entries, `unlisted` 0.

  | kind | whole | truncated | cut |
  |---|---|---|---|
  | test | 4 | 21 | 7 |
  | source | 46 | 31 | 6 |
  | other | 0 | 0 | 26 |

- **Scanned bytes:** about 1,038,260 (sections handed to the secret scan), 6.2% of `SCAN_BUDGET` (16 MiB), nowhere near the 25% anomaly line. No scan-budget cut, no notes.
- **Reserve:** test files kept 25 (4 whole, 21 truncated), 15,132 bytes of the 64,479, against a reserve of 20% (13,107 bytes), so the tests are the reserve plus some of the general share.
- **Cut because the minimum prefix exceeds `PER_FILE`:** 0. All 39 cuts are for lack of budget (7 tests, 6 source, 26 other). The long-single-line anomaly did not occur on this change.
- **Content checks (AC9):** 77 source files with content (at least one: yes); 25 test files kept (yes); no `other` file kept while 6 `source` files are cut (`other` kept is 0: holds); `begin` under 10 s (yes); manifest 20,816 bytes (under 128 KB).
- **The four core files' `kept`** (manifest entry; status M, source):
  | path | kept | kept_lines | added/removed |
  |---|---|---|---|
  | `the_one/db/repositories.py` | truncated | 8 | 4/1 |
  | `the_one/db/schema.py` | truncated | 15 | 9/1 |
  | `the_one/interfaces/web/api.py` | truncated | 7 | 20/217 |
  | `the_one/interfaces/web/app.py` | truncated | 8 | 23/62 |
  None is withheld or cut.
- **`git apply --check`:** `git checkout -q --detach e060aa96`, the state file's diff text written to the scratchpad, `git apply --check` exit 0, then back to `0e4dfa06`.
- **`PER_FILE` comparison** (library `capture` with `per_file` 6, 8, 12, 16 KB; source files with content / source files): 77/83 at every value, with identical diff bytes (64,479), `files` 102, `cut` 39 and 25 test files with content. **Decision: keep 8 KB** (no gain; far under the 10% rule). Why it did not move: with about 83 source files and 64 KB, a file's share (budget divided by the files) is already below 6 KB, so `PER_FILE` never binds on this change.

**Replay limits** (as the leg asked to say): a clean tree at a detached HEAD, so there is no real uncommitted tier; `D` and `T` paths and the scan-budget cut are exercised only by synthetic tests. The red-first run in the-one (`the-one-target-and-check` leg) covers the uncommitted tier on real data.

**Deviations and anomalies**
- Deviation: none from the leg's ACs. `recheck_diff` now returns a dict of dropped paths and reasons instead of a count (AC3); its only caller is `check_state`.
- **Anomaly (for review): on a clean tree, `capture` labels every file `uncommitted`.** `_build_diff` sets `moved` (the per-file committed/uncommitted split) only when `head_tree is not None and ref != head_tree and tree != head_tree`. With a clean tree, `tree == head_tree`, so `moved` is None and every file gets `capture`'s default `recency="uncommitted"`, although the whole change is committed. `for_commit` passes `recency="committed"`, so CI is right. Effect: the replay's tier order is by `uncommitted` for all 141 entries (the `committed` tier is empty), and the leg's expectation "every file is `committed`" did not hold. Counts, kinds, fill and the diff apply check are unaffected. Not fixed here (`capture` and its tests belong to Leg 2); a fix is one line in `capture` (pass `recency="committed"` when `base` and `tree == head_tree`), and would need a test. For the Flight Director to route.
- Anomaly: `docs/interface.md:320` still says `doodlebug.runstate/1`. It is not in this leg's Files Affected; left for the docs leg.

### 2026-12-19: Leg 4 `records-and-status` implemented

**Files.** `src/doodlebug/runstate.py` (recency fix; `store_change` returns `(diff_hash, manifest_hash)` and stores both; `_read_stored` shared by `read_change`; new `read_manifest`), `src/doodlebug/results.py` (`Change` fields, JSON, `_validate_change_fields`, `_change_of`, `_Facts`, `summarize`, `empty_summary`; imports `change` as `change_mod`), `src/doodlebug/scaffold.py`, `docs/interface.md`, `README.md`, `CLAUDE.md`, and tests in `test_runstate.py`, `test_results.py`, `test_summary.py`, `test_recording.py`.

**Tests per AC**
- AC1: `test_runstate.py::test_a_clean_tree_with_a_base_is_all_committed` (clean tree with base: all `committed`; no base: `uncommitted`; `recency="committed"` kept). `test_recency_artifacts_and_the_order_a_reader_sees` (dirty tree with a base) still passes unchanged.
- AC2: `test_store_and_read_change` (both files, 0644, once by inode, corrupt diff rewritten with the manifest kept, missing diff rewritten, None for no diff), `test_store_change_refuses_half_a_change` (no manifest, wrong manifest hash: `UsageError`, nothing written). Callers fixed: `test_stored_diffs_are_deduplicated_and_named_by_hash`, `test_a_second_attempt_keeps_the_first_state_and_change` (two files now), `test_recording.py` (`changes/x.json` not ignored).
- AC3: `test_read_manifest_reasons` (absent, bad name, other diff, bad hash, over `MAX_MANIFEST`, parse failure, not regular).
- AC4: `test_a_full_change_round_trips_with_a_fixed_key_order`, `test_a_0_2_0_change_has_none_of_the_fields_and_is_left_alone` (byte-for-byte), in `test_results.py`.
- AC5: `test_the_new_change_fields_are_validated_strictly` (22 parametrized cases, each through `dumps` and through `read` of an edited file), `test_fill_and_manifest_without_the_counts_are_refused_and_a_hashless_change_has_neither`.
- AC6: `test_change_of_copies_the_six_fields_from_a_state` (including a state with no diff); `test_summary.py::test_the_change_names_the_state_it_came_from` (pass then fail: failing attempt's fingerprint; fail then fail with a file written between: the first attempt's change unchanged).
- AC7: `test_a_diff_is_stored_only_for_a_run_with_a_failure` extended (both files, `read_change` and `read_manifest` of the record's hashes).
- AC8: `test_legacy_keys_of_a_full_change_stay_legacy_valid`, `test_a_0_2_0_rewrite_order_still_reads_typed`; the manual check below.
- AC9: `test_summary.py::test_manifest_health` (missing, corrupt, unreferenced, a stray non-json file ignored, totals), `test_a_manifest_naming_another_diff_is_corrupt`, `test_a_cut_scan_leaves_manifests_unreferenced_unknown` (skipped record file, and `max_files`), `test_withheld_counts_once_per_distinct_change_and_0_2_0_changes_are_apart`, `test_a_shared_change_is_counted_once_in_the_manifest_files`, `test_empty_summary_has_the_new_keys`; `test_diff_health` now asserts the five diff keys by key; `test_three_hundred_records_summarize_quickly` stores 300 manifests (summarize 0.09 s).
- AC10, AC11: `tests/test_docs.py` passes; the docs example gained the new fields (and is still the deterministic serialization).
- AC12: below.

**AC12, medians of three runs, `DOODLEBUG_RECORD=0`** (`-m "not slow"`)
| file | before | after |
|---|---|---|
| `tests/test_results.py` | 4.78 s (4.78, 4.96, 4.73), 144 tests | 5.13 s (5.02, 5.13, 5.18), 174 tests |
| `tests/test_runstate.py` | 18.64 s (18.64, 19.21, 17.88), 148 tests | 19.90 s (19.90, 20.24, 19.48), 151 tests |

`test_runstate.py` grew by about 1.3 s (`test_store_and_read_change` stores a second file, and two new tests read and refuse manifests, each with one `proj`). No new git-building test.

**Full suite:** `uv run pytest -m "not slow"`: 713 passed, 2 deselected, exit 0 (69.95 s, `DOODLEBUG_RECORD=0`). `ruff check .` and `ruff format --check .` clean.

**AC8 manual check** (scratch repository `/tmp/claude-1000/s/473987944388/scratchpad/ac8/repo`, one committed file, then an uncommitted source edit, an uncommitted test edit and a `.env`). Receipt confirmed first: `uv-receipt.toml` names `git = "https://github.com/msieurthenardier/doodlebug?rev=v0.2.0"`. Recorded with the development build (`uv run dbug begin` and `record --state`); the record's `change` has all six new fields.

Installed 0.2.0 (`/home/cprch/.local/bin/dbug status --repo ...`), the `results` section:
```
{"dir": ".doodlebug/results", "exists": true, "records": 1, "attempts": 1, "skipped_files": 0,
 "versions": {"1": 0, "2": 1, "other": 0},
 "failures": {"unknown": 1, "real": 0, "flaky": 0, "broken_base": 0, "infra": 0},
 "usable": {"total": 1, "new": 0, "existing": 1, "unknown": 0, "distinct_tests": 1},
 "verified_flakes": 0,
 "changes": {"files": 1, "bytes": 314, "missing": 0, "corrupt": 0, "unreferenced": 0},
 "files": 2, "bytes": 2646, "notes": []}
```
Records 1 and `skipped_files` 0 as expected; the manifest is neither counted nor called unreferenced.

Then the installed 0.2.0 `dbug tag <record> tests/test_a.py --as real --reason "compat check"` rewrote the record. The `change` object after it, with 0.2.0's key order (legacy keys, then the rest sorted):
```
{"hash": "656a3924f903f028c4b2986f7b6d15390b3cdc7ab5deb3e24f08b95dda15934f", "bytes": 314, "files": 2,
 "withheld": 1, "cut": 0, "against": "head", "fill": "tiers-shares/1",
 "fingerprint": "49823313040d93e35f4fddc41dc0adcb50b9501f",
 "manifest": "8e5ecdd006edab50c15ad177c09644fb6362e315f0a7e7495383d0a1e5bed982", "truncated": 0,
 "withheld_by": {"name": 1, "size": 0, "secret": 0},
 "withheld_kinds": {"test": 0, "source": 0, "other": 1}}
```
Development build after the tag: `results.read` gives a `Change` with `fingerprint`, `fill`, `manifest`, `truncated`, `withheld_by` and `withheld_kinds` intact and typed, `extra={}`, and the tag (`real`, "compat check") kept. Development `dbug status` over the same repository (excerpt):
```
"failures": {"unknown": 0, "real": 1, ...}, "usable": {"total": 1, "existing": 1, ...},
"changes": {"files": 1, "bytes": 314, "missing": 0, "corrupt": 0, "unreferenced": 0,
  "manifests": {"files": 1, "bytes": 384, "missing": 0, "corrupt": 0, "unreferenced": 0},
  "withheld_by": {"name": 1, "size": 0, "secret": 0},
  "withheld_kinds": {"source": 0, "test": 0, "other": 1}, "withheld_unknown": 0},
"files": 3, "bytes": 3037, "skipped_files": 0
```
Note on 0.2.0's `files: 2`: that is the record plus the one diff; 0.2.0 lists only `.diff` files in `changes/`, so the manifest is ignored, as predicted (the development build reports 3).

**Deviations and anomalies**
- Deviation: none from the leg's ACs.
- The carried recency fix is closed: Leg 3's anomaly (clean tree with a base labelled `uncommitted`) is fixed in `_build_diff` (`moved = set()` when `tree == head_tree` and `ref != head_tree`); the skip of the HEAD-to-state list stays.
- Anomaly: none unresolved. `docs/interface.md` now says `runstate/2`; Leg 3's note about it is closed. The size rule in the docs was also updated from 64 KB blobs to the 1 MB rule (`MAX_SCAN`) that Leg 2 implemented, since the withhold paragraph was stale.
- Note: `results.py` now imports `change` (pure; the CLAUDE.md sentence already lets `results` import it).

### 2026-12-19: Leg 5 `default-target` implemented

**Tests per AC**
- AC1: `test_is_ancestor_answers_both_ways` (True, False, equal, bad rev is `GitError`). `git.run` gained `exit_codes=` (receives the exit status of an accepted run), the only way to tell exit 0 from 1.
- AC2: `test_branch_name_problem_caps_the_length_at_200` (200 ok, 201 refused, also through `results._target_problem`), `test_branch_name_problem_keeps_the_record_rules`; the existing target tests pass unchanged.
- AC3: `test_config.py::test_results_target_is_read_validated_and_absent_by_default`, plus four bad-value rows in the invalid-config table.
- AC4: `test_origin_head_reads_the_ref_and_refuses_the_odd` (`main`, `release/1`, hostile `-x`, a ref outside `origin/`, deleted ref, a repository with no remote).
- AC5: `test_resolve_target_takes_the_first_that_applies` (flag beats config, config beats inference, inferred, none; `origin_head` stubbed).
- AC6: `test_base_of_takes_the_nearer_of_the_remote_and_local_bases` (local ahead, remote ahead, diverged gives the remote's) and `test_base_of_with_one_ref_the_target_itself_and_no_shared_history` (only local, on the target branch the base is HEAD, orphan gives the note only when no ref gives a base). Two git-building tests, one shared `_base_repo`. `test_record_run_origin_target_wins_and_shallow` now also asserts no "shares no history" note.
- AC7: `capture` and `for_commit` take `target_source`; exercised by the begin, record and hook tests below.
- AC8: `test_runstate.py::test_begin_resolves_the_target_and_says_where_it_came_from` (none, inferred, flag, config; the note).
- AC9: `test_a_record_without_a_state_infers_a_target_even_for_a_commit` (also the `--commit` behaviour change), `test_a_state_decides_the_target_whatever_the_config_says_later` (the DD5 regression: `target: null`, `against: head`; and `--target main` matching a config-sourced state keeps `config`). `results._base_of` deleted.
- AC10: `test_target_source_in_a_record` (canonical order after `target`, round trip, absent when None, a 0.2.0 rewrite order reads typed, bad value, no target, version 1 refused, `new_record` UsageError). The docs example gained `"target_source": "inferred"` and `test_docs.py` passes.
- AC11: `test_recording.py::test_the_hook_resolves_the_target_like_begin` (`git.origin_head` stubbed both ways).
- AC12: `test_query.py::test_a_query_under_a_results_target_answers_normally` (subprocess CLI `--keyword-only`, `engine.search(keyword_only=True)` and `cli.main`, all `doodlebug.query/1`).
- AC13: docs (`interface.md` "The target" and "The base", the record example, where-files-live; `ci-recipe.md`; `README.md`; `CLAUDE.md`), and the annotated config has a commented `# [results]` section with `dir`, `diff`, `target`; `test_init_prints_an_example_and_writes_it_commented_out` passes.

**AC14, `tests/test_runstate.py`, medians of three, `DOODLEBUG_RECORD=0`, `-m "not slow"`**
| | median | runs |
|---|---|---|
| before | 9.66 s | 10.19, 9.52, 9.66 |
| after | 11.93 s | 11.10, 11.93, 12.41 |

The file grew by 3 tests (three `proj` copies with `begin` and `record` through the CLI), about +2.3 s; the machine was probably also a little busier for the "after" runs (not measured at the same minute). No new git-building test beyond the two in AC6 (they are in `test_results.py`).

**Full suite:** `uv run pytest -m "not slow"`: 738 passed (junit `tests="738" failures="0" errors="0"`), exit 0. `ruff check .` and `ruff format --check .` clean. (This pytest setup prints no summary line; the count is from `--junitxml`.)

**AC12 comparison:** `_query` in `cli.py` is byte-identical to the copy saved before the leg (`diff` empty); the `query` subparser block is identical too; `git diff --stat src/doodlebug/pipeline/ src/doodlebug/engine.py` is empty.

**Manual checks**
- Replay clone `workspaces/f2-replay/the-one` (it already had `origin/HEAD -> origin/main`; `git remote set-head origin main` was run there anyway, changing nothing). `uv run dbug begin --repo <clone> --out-state <scratchpad>/s.json`: `against: base`, notes `['the target is main (from origin/HEAD)']`; the state file has `target: main`, `target_source: inferred`, `base: e060aa96d8bfabe31257b13dfff4021a87605f06`. Nothing of the-one's ran.
- doodlebug's own repository: `uv run dbug begin --out-state <scratchpad>/d.json`: `against: head`, notes `['no target: no --target, [results] target or origin/HEAD; the change is against HEAD']`; state `target: None`, `target_source: None`, `base: None`. `git symbolic-ref refs/remotes/origin/HEAD` here: "not a symbolic ref", so this checkout resolves to none, and its records say `against: head` until the release adds `target = "main"`.

**Deviations and anomalies**
- Deviation: `dbug begin` adds a "no target: ..." note when nothing resolved, so the manual check's "its notes say why" holds; `resolve_target` itself still returns a None note then (AC5). The library path (`capture_state`) and the test hook add nothing in that case. When `--target` is passed, `resolve_target` also returns a note ("the target is X (from --target)"), which `begin` and a fresh `record` capture print.
- Deviation: `git.run` gained an `exit_codes` out-parameter (not in the leg's Outputs) so `is_ancestor` can tell exit 0 from 1 through `git.run`.
- Anomaly: none unresolved. The `--shared` clone test near `test_runstate.py:404` still passes unchanged (on `main` the base is HEAD).
- Note (DD5's known limit, seen while writing a test): a local `main` that is ahead of `origin/main` and is the current branch gives the local base (HEAD), so the change is the uncommitted work only.

### 2026-12-19: Leg 6 `lean-ran` implemented

**Tests per AC**
- AC1: `test_max_except_is_a_count_within_max_ran` (and `assert MAX_EXCEPT <= MAX_RAN` beside the constant, with the why-a-count comment).
- AC2: `test_an_exact_tier_wins_over_a_near_one`, `test_a_near_tier_stores_its_exceptions_and_a_form_for_0_2_0`, `test_the_tier_with_the_fewest_exceptions_wins_then_tiers_order` (two tiers, and a tie in `TIERS` order), `test_the_near_form_takes_at_most_max_except_exceptions` (100 and 101), `test_the_near_form_is_never_used_without_a_fitting_tier_or_ids` (outside id, no universe, empty run, a universe function), `test_the_near_form_keeps_skipped_and_partial`; `test_tier_shorthand_on_and_off_with_the_same_hash` was updated (a one-file subset of `cheap` is now the near form).
- AC3: `test_a_near_record_round_trips_byte_for_byte` (with and without), `test_a_malformed_tier_except_is_a_record_error` (6 rows: list, string, missing key, missing key, extra key, null).
- AC4: `test_near_ran_validation_rejects` (17 rows: mixed `tier`, non-empty ids, truncated != count, count 0, unknown or non-string tier, 0 and 101 exceptions, unsorted, duplicate, empty, non-string, too long, skipped overlap, not an object), `test_a_version_1_record_cannot_hold_a_near_ran`, `test_exceptions_are_not_counted_toward_the_total_at_validation` (50000 listed ids plus one near attempt reads).
- AC5: `test_summary.py::test_0_2_0_reads_the_near_form_and_derives_no_pass_from_it` runs `git archive a423751 src/doodlebug` in a `python -I` subprocess (`sys.path` set in the script, because `-I` ignores `PYTHONPATH`; it asserts the module is the archive's and `__version__ == "0.2.0"`): `read`, `derive_flakes`, `summarize`, `tag`, `write`. It asserts `skipped_files == 0`, no flake, `verified_flakes == 0`, and that the development build reads back the rewritten record with `tier_except` typed and the tag set. Skips when `a423751` is absent. It ran (not skipped) here.
- AC6: `test_the_near_form_needs_the_room_for_its_exceptions` (fits, fits after a first attempt, fallback to the list when the room cannot hold them), `test_skipped_is_cut_to_what_the_exceptions_leave`, and on the reading side `test_the_exceptions_count_toward_the_budget_the_reader_sees`.
- AC7 (`test_summary.py`): `test_a_near_tier_passes_what_it_did_not_leave_out` (flake; an excepted id is not), `test_an_incomplete_near_attempt_gives_no_flake` (None, False), `test_a_near_tier_covers_only_its_own_expensive_flag`, `test_a_near_attempt_skipped_and_partial_ids_never_pass`, `test_a_near_attempt_with_a_failure_of_its_own_never_passes_it`, `test_a_skipped_list_cut_by_the_exceptions_room_gives_no_flake` (fails with the old `cut` room), and the parity test `test_a_test_missing_from_both_tier_and_exceptions_counts_as_the_exact_tier_does`.
- AC8: `test_the_unlisted_note_goes_with_a_loss_not_the_near_form` (near: no note; fallback: note; plain cut list: note).
- AC9: `docs/interface.md` (the near form, `MAX_EXCEPT`, the choice order, `truncated == count` for 0.2.0, the budget rule, the 0.2.0 rewrite key order, and the flake-pass sentence); the `derive_flakes` docstring. The record example was not changed. Neither README nor `CLAUDE.md` describes `ran`'s forms. `test_docs.py` passes.
- AC10 and AC11: below.

**AC11, medians of three, `DOODLEBUG_RECORD=0`, wall seconds of `uv run pytest tests/<file>.py` (process, includes start-up)**
| file | before | after |
|---|---|---|
| `test_results.py` | 3.67 s (3.67, 4.16, 3.34) | 3.37 s (3.35, 5.35, 3.37) |
| `test_summary.py` | 2.72 s (2.54, 2.72, 3.02) | 2.85 s (2.91, 2.85, 2.70) |

No git-building test was added (AC5's test reads only doodlebug's own objects; the added tests are pure). Noise (one 5.35 s run) is larger than any difference.

**Full suite:** `uv run pytest -m "not slow"`: 785 passed (junit `tests="785"`), exit 0. `ruff check .` and `ruff format --check .` clean. (738 before: +47 tests.)

**AC5 manual check** (installed `/home/cprch/.local/bin/dbug`, `doodlebug 0.2.0`, in a scratch repository `scratchpad/ac5`): `res/r1.json` (attempt 1 fails `x` and `w`, ran `x`, `w`) and `res/r2.json` (the same fingerprint, near attempt `expensive` minus `w`, ran 3 ids). `dbug status` with 0.2.0: `records: 2, skipped_files: 0, verified_flakes: 0`. The development build (`uv run dbug status` in the same directory): `records: 2, skipped_files: 0, verified_flakes: 1`; `derive_flakes` names `x` only, not `w` (an exception). Records built by `scratchpad/mk.py` with the test helpers.

**AC10, the replay** (`git fetch origin main` in `workspaces/rec/the-one`: `8cec1e34..6bc4ddb8`, succeeded; read-only `git show`/`ls-tree`/`cat-file` after that; nothing checked out, nothing of the-one's run). 35 sortie 31 records at `6bc4ddb8` under `.doodlebug/results/` (the default; no `[results] dir` in its config). Script: `scratchpad/replay.py` (`config.load` of `git show <commit>:doodlebug.toml` into a scratch file, `mapping.lazy_mapper(repo, cfg, commit)`'s universe, `_build_ran` from the stored ids, `dumps`; every result also checked to `loads` back equal and to keep `count` and `hash`).
- **Config:** the-one's `doodlebug.toml` is byte-identical at `8cec1e34` and `6bc4ddb8`. One record (`...c89fa02c`, commit `994fbe9c`) is not in the clone, so `6bc4ddb8` was substituted for its config and universe.
- **Finding, a dirty tree:** every unit run but two was captured on a dirty tree (`state.captured: begin`, `dirty`). Its ids hold 2-3 test files that the commit's tier does not have (`tests/test_test_history_cap_quota.py`, `..._picker.py`, `..._survey_displace.py`: added in the working tree). With the commit's universe alone only 3 records get the near form (strict replay below). In real use `dbug record --state` maps over the state file's test set, which holds the uncommitted tests, so the adjusted replay is the one that matches. The adjustment: the ids outside the commit's tier are added to `all` and `cheap` (they match `tests/test_*.py`). They are not read from the-one's state files (not available).

| replay | records | old bytes | new bytes | records with the near form | their old bytes | their new bytes |
|---|---|---|---|---|---|---|
| strict (the commit's universe) | 35 | 479,387 | 414,367 | 3 | 71,288 | 6,268 |
| adjusted (plus the dirty tree's added tests) | 35 | 479,387 | 90,477 | 16 | 422,395 | 33,485 |

Adjusted, per record (one attempt each; the form is `list` unless named):
| record | attempts | ran count | form | exceptions | old B | new B |
|---|---|---|---|---|---|---|
| ...t161633z-cb0bc593 | 1 | 5 | list | - | 1686 | 1686 |
| ...t162922z-646af8ba | 1 | 557 | near:cheap-7 | 7 | 26907 | 1932 |
| ...t164157z-1dd2511c | 1 | 1 | list | - | 2187 | 2187 |
| ...t165317z-9f3be7f7 | 1 | 559 | near:cheap-7 | 7 | 27040 | 1968 |
| ...t170257z-2d695e1b | 1 | 560 | near:cheap-7 | 7 | 27051 | 1923 |
| ...t173142z-eccf3499 | 1 | 1 | list | - | 1497 | 1497 |
| ...t173150z-41679762 | 1 | 1 | list | - | 1497 | 1497 |
| ...t173242z-c6d6dfaa | 1 | 2 | list | - | 1548 | 1548 |
| ...t173253z-a48ee71d | 1 | 1 | list | - | 2170 | 2170 |
| ...t173256z-588c1faa | 1 | 1 | list | - | 2168 | 2168 |
| ...t173330z-77c8f7aa | 1 | 2 | list | - | 1559 | 1559 |
| ...t173434z-562e97c6 | 1 | 3 | list | - | 1581 | 1581 |
| ...t173458z-f1cd0e44 | 1 | 1 | list | - | 9025 | 9025 |
| ...t173506z-a3d757d9 | 1 | 1 | list | - | 5310 | 5310 |
| ...t173528z-7d4d0de4 | 1 | 1 | list | - | 1501 | 1501 |
| ...t173536z-57c2888a | 1 | 1 | list | - | 2669 | 2669 |
| ...t174418z-4adb1f4d | 1 | 10 | list | - | 1930 | 1930 |
| ...t174744z-34504154 | 1 | 560 | near:cheap-7 | 7 | 27051 | 1923 |
| ...t175126z-3a8d573a | 1 | 560 | near:cheap-7 | 7 | 27060 | 1932 |
| ...t175234z-9b828f51 | 1 | 50 | list | - | 4659 | 4659 |
| ...t181601z-96a6cbad | 1 | 557 | near:cheap-10 | 10 | 26903 | 2077 |
| ...t182123z-6cb165f9 | 1 | 6 | list | - | 1728 | 1728 |
| ...t182540z-689c586f | 1 | 557 | near:cheap-10 | 10 | 26903 | 2077 |
| ...t183303z-0a8a04a9 | 1 | 557 | near:cheap-10 | 10 | 26939 | 2113 |
| ...t183640z-eeb0fdc6 | 1 | 557 | near:cheap-10 | 10 | 26939 | 2113 |
| ...t184054z-7c30075e | 1 | 557 | near:cheap-10 | 10 | 27573 | 2747 |
| ...t184456z-aca86d50 | 1 | 557 | near:cheap-10 | 10 | 26912 | 2086 |
| ...t184605z-52030f0c | 1 | 51 | list | - | 4759 | 4759 |
| ...t190137z-7e64ce56 | 1 | 557 | near:cheap-10 | 10 | 26912 | 2086 |
| ...t190241z-060a91f4 | 1 | 51 | list | - | 4759 | 4759 |
| ...t191147z-0499fe70 | 1 | 557 | near:cheap-10 | 10 | 26912 | 2086 |
| ...t191250z-c8cb067e | 1 | 51 | list | - | 4759 | 4759 |
| ...t191912z-d3d436ce | 1 | 557 | near:cheap-10 | 10 | 26912 | 2086 |
| ...t195310z-d2f456b0 | 1 | 260 | near:expensive-1 | 1 | 17441 | 2376 |
| ...t000049z-c89fa02c | 1 | 557 | near:cheap-7 | 7 | 26940 | 1960 |

- **Expected, met:** the 557-, 559- and 560-file unit runs all use `tier_except` (15 records of those sizes; all but 3 of them only in the adjusted replay), and the 260-file expensive run too (1 exception). Every green near record is at most 2,376 B (under 2.5 KB; the largest is the expensive run). The one red near record (`...7c30075e`, 2,747 B) is red: its size is its failure entries and test list, not `ran`.
- **Not near, as expected:** the 19 other records ran 1-51 files (selections), so they keep the list form, 1.5-9 KB.
- Counts: 16 near, 19 list; 479,387 B to 90,477 B (81% smaller); the near records alone 422,395 B to 33,485 B.

**Deviations and anomalies**
- Deviation (a real-data finding, AC4): the leg said an exception id is never `partial`. It can be: a file deselected whole never ran, and `partial` still lists it (test `test_deselected_files_are_partial_and_unknown_selections_are_not_complete` hit it as a failed recording). `_validate_ran` therefore checks only that the exceptions are disjoint from `skipped` (those ids ran, so are among the ids); the overlap with `partial` is allowed, with `test_a_partial_id_may_also_be_an_exception`. Harmless to flakes: an excepted id never passes either way. AC4's tamper row for the `partial` overlap was dropped.
- Deviation (test): `tests/test_recording.py::test_a_session_records_one_version_2_record` now asserts the near form (`TierExcept("all", ("tests/test_b.py",))`), since running one of the project's two files is now a near tier.
- Deviation (AC5): `python -I` ignores `PYTHONPATH`, so the subprocess script puts the archive on `sys.path` itself.
- Note: the replay's strict result depends on the universe at the record's commit; a dirty tree with new tests defeats the near form, which is the DD11 limit that the state file's test set removes in real use.
- Anomaly: none unresolved.

### 2026-12-19: Leg 7 `key-budget` implemented

**Tests per AC** (`tests/test_results.py` unless noted)
- AC1: `test_the_key_budget_is_160_kb` (the constant, with its DD9 comment beside `MAX_FILES`; not a config key).
- AC2 (`test_summary.py`): `test_key_bytes_count_distinct_diffs_and_manifests_once`, `test_key_bytes_do_not_mix_a_key_that_is_a_name_prefix` (`foo` / `foo-bar`, and pr vs branch), `test_key_bytes_with_an_odd_hashed_branch_name`, `test_key_bytes_a_missing_file_counts_zero_and_a_0_2_0_change_has_no_manifest` (missing diff, missing manifest, a 0.2.0 change, a symlink counts 0), `test_key_bytes_skip_an_invalid_record_and_a_change_free_one`, `test_key_bytes_report_a_partial_scan` (limits apply after the prefilter: other keys' files do not use them).
- AC3: `test_decide_storage_rules` (6 rows: repeat, first slot, partial, fits exactly, one over, empty key over); the `record_run` side is AC5. The partial-scan note is added only when the decision relied on it (`partial`, not a repeat, a stored change exists).
- AC4: `test_an_over_budget_change_round_trips_with_stored_last`, `test_the_over_budget_shape_is_validated_strictly` (12 rows, each also as a hand-edited file), `test_stored_needs_the_counts`; 0.2.0: `test_summary.py::test_0_2_0_reads_the_over_budget_shape_and_keeps_stored` (shared helper `_archive_020`, also used by Leg 6's test): 0.2.0 reads, summarizes with `skipped_files == 0`, `tag` keeps `stored` as an extra, and this build reads the rewritten record typed.
- AC5 (`test_summary.py`): `test_record_run_applies_the_key_budget` on the `repo` fixture with the budget monkeypatched: first stored, a repeat stored with no new files and no note, a different state over budget (shape, note, no new files, record reads back), another key gets its own first slot.
- AC6 (`test_summary.py`): `test_status_counts_over_budget_records_and_caps_the_keys` (records vs keys, cap 20, `more`, canonical-JSON order across key shapes, `empty_summary`, a missing directory).
- AC7: `docs/interface.md` (field list, "The key budget" paragraph, status), `README.md`, scaffold README, `CLAUDE.md`, one sentence each; `test_docs.py` passes.
- AC8: below.

**AC8, medians of three, `DOODLEBUG_RECORD=0`, wall seconds of `uv run pytest tests/<file>.py -m "not slow"`**
| file | before | after |
|---|---|---|
| `test_results.py` | 3.44 s (3.46, 3.44, 3.35) | 3.46 s (3.67, 3.46, 3.31) |
| `test_summary.py` | 2.76 s (2.76, 2.73, 2.80) | 3.22 s (3.22, 3.18, 4.00) |

`test_summary.py` grew by 0.46 s: it gained the AC5 test on a git fixture (one `git init` repository, no new git-building helper), the second `git archive` subprocess, and about 12 pure tests. Noise is about 0.3 s (one 4.00 s run).

**Full suite:** `uv run pytest -m "not slow"`: 815 passed (collected count), exit 0. `ruff check .` and `ruff format --check .` clean. (785 before: +30 tests.)

**Manual check** (scratch repository `scratchpad/kb`, branch `topic`, dev build `dbug record` of one failing JUnit case five times with one new ~8 KB-diff source file each; each is a different state):
- runs 1-5: stored, change `bytes` 8155, 16310, 24465, 32620, 40775 (`changes/` held 10 files, 125,090 B).
- run 6: `{'bytes': 0, 'files': 0, 'cut': 6, 'stored': 'over_budget'}`, note "the change was not stored: key branch=topic already stores 122 KB of its 160 KB budget"; nothing added to `changes/`.
- dev `dbug status`: `changes.over_budget` = `{'records': 1, 'keys': [{'branch': 'topic'}], 'more': 0}`, `skipped_files: 0`.
- installed `/home/cprch/.local/bin/dbug` (`doodlebug 0.2.0`) `status` on the same directory: `records: 6, skipped_files: 0`.

**Deviations and anomalies**
- Deviation (AC4 wording): "hash, manifest and fill are null" is the typed value, not a written key. As with 0.2.0's hashless change, null optional keys are omitted from the JSON, so `manifest` and `fill` do not appear in an over-budget record, and `hash` is a written `null`. Tests assert it.
- Deviation (AC4 validation): a `stored` change missing the Leg 4 group gives its own message ("a change with `stored` needs `truncated` and the other fields") rather than "all present or all absent".
- Anomaly (manual check, not a defect of this leg): the first manual attempt used large (~95 KB and 40 KB) untracked files and got `hash: null` with `cut: 4` (nothing fit the 64 KB diff cap in the fill, apparently the size of a whole file against the cap), so the run did not use the first slot, as DD9 says. Smaller files were used for the check shown above. Not investigated further.
- Deviation (none else); no anomaly unresolved.

### 2026-12-19: Leg 8 `trace` implemented

**Tests per AC**
- AC1: `test_the_trace_cap_is_1024_bytes` (`test_results.py`).
- AC2 (`test_results.py`, pure): `test_a_trace_lists_paths_in_fill_order_whatever_the_status`, `test_a_trace_stops_at_the_first_path_that_does_not_fit` (exactly full, one over, no later short path taken), `test_a_first_path_that_is_too_long_gives_an_empty_trace`, `test_a_trace_counts_the_manifests_unlisted`, `test_a_manifest_that_fails_the_parser_gives_no_trace` (a deny-listed `.env`, a secret-shaped path built by concatenation, bad JSON, a wrong diff hash, non-canonical bytes), `test_path_ok_is_public_and_keeps_its_old_name`. The "withheld equal" pin is in `test_a_failure_over_the_budget_carries_a_trace_of_its_state` (`trace.withheld == change.withheld`).
- AC3 (`test_results.py`): `test_a_trace_round_trips_and_sits_after_change` (key order, byte-identical rewrite), `test_the_trace_is_validated_structurally` (11 tamper rows), `test_a_trace_beside_a_stored_manifest_or_in_version_1_is_refused` (also an unknown key and a non-object), `test_a_path_that_fails_path_ok_is_not_refused_on_read`.
- AC4 (`test_summary.py`, through `record_run` on the `repo` fixture): `test_a_green_run_carries_a_trace_and_a_stored_failure_carries_none`, `test_a_failure_over_the_budget_carries_a_trace_of_its_state`, `test_the_trace_follows_the_change_attempts_set` (green then stored drops; green then over budget rewrites), `test_a_null_hash_change_clears_the_trace`, `test_a_stored_failure_then_a_green_attempt_leaves_both_alone`, `test_diff_false_gives_no_trace`.
- AC5: `test_a_green_record_carries_base_when_a_target_resolves` (`[results] target`; with none, `base` and `target` null).
- AC6: `test_0_2_0_reads_a_record_with_a_trace_and_keeps_it` (the shared `_archive_020`; 0.2.0 reads it, `skipped_files == 0`, sees `trace` as an extra, `tag` keeps it, this build reads it back typed).
- AC7: `docs/interface.md` ("The trace, and what survives a squash", after the key budget), `CLAUDE.md` (one clause); `test_docs.py` passes (the record example has a stored manifest, so no trace was added to it).
- AC9: below.

**AC9, medians of three, `DOODLEBUG_RECORD=0`, wall seconds of `uv run pytest tests/<file>.py -m "not slow"`**
| file | before | after |
|---|---|---|
| `test_results.py` | 3.40 s (3.30, 3.53, 3.40) | 3.48 s (3.48, 3.99, 3.48) |
| `test_summary.py` | 3.29 s (3.25, 4.14, 3.29) | 4.49 s (4.74, 4.44, 4.49) |

`test_summary.py` grew by 1.2 s: AC4 and AC5 require `record_run` through a git repository, so seven new tests use the existing `repo` fixture (about 0.12-0.33 s each; no new fixture or helper that builds git; the 0.2.0 test adds one more `git archive`). `test_results.py` gained about 20 pure tests at no measurable cost. Noise is about 0.3 s.

**Full suite:** `uv run pytest -m "not slow"`: 844 passed (collected count), exit 0 (815 before: +29). `ruff check .` and `ruff format --check .` clean.

**AC8, the replay of sortie 31 at `6bc4ddb8`** (scripts `scratchpad/dd9_walk.py`, `scratchpad/trace_replay.py`)
- **Order:** the 35 records sorted by `created` (2026-12-18T16:16:33Z to 2026-12-19T00:00:49Z). The 7 failing ones, in that order, walked under DD9 at 160 KB (`KEY_CHANGE_BUDGET`), each size the stored diff's real bytes plus 150 B per changed path (`files + cut + withheld`) for the manifest:

| created | record | diff bytes | est. diff + manifest | result |
|---|---|---|---|---|
| 16:41:57 | `1dd2511c` | 46,139 | 47,789 | stored (first slot) |
| 17:32:53 | `a48ee71d` | 63,484 | 67,684 | stored (115,473 B used) |
| 17:32:56 | `588c1faa` | 63,484 | (same) | repeat, stored, 0 B |
| 17:34:58 | `f1cd0e44` | 64,240 | 68,890 | over budget |
| 17:35:06 | `a3d757d9` | 64,240 | (same) | over budget |
| 17:35:36 | `57c2888a` | 64,243 | 68,893 | over budget |
| 18:40:54 | `7c30075e` | 49,328 | 57,578 | over budget |

- **Kept and saved:** of the 5 distinct diffs, 2 are stored (46,139 + 63,484 = 109,623 diff bytes) and 3 are not (64,240 + 64,243 + 49,328 = 177,811), so 61.9% of the 287,434 diff bytes are saved (63% counting the estimated manifests: 115,473 of 310,834 kept). That is about two of five and a little over half, as expected. Other budgets, same walk: 100 KB stores 1 diff; 128 KB gives the same as 160 KB; 192 KB stores 3 (184,363 B); 256 KB stores 4. Nothing fits better than 160 KB for "about two", so 160 KB stays; any value from about 118 KB to about 184 KB gives the same result on this one branch (N = 1 branch, 5 diffs).
- **One real trace:** `dbug begin --repo workspaces/f2-replay/the-one` (141 manifest entries, 4 withheld, manifest 20,534 B), then `build_trace`: 27 paths listed, `total` 141, `unlisted` 114, `withheld` 4. The trace adds **1,339 B** to a record (measured by `dumps` with and without it; `indent=2`).
- **Green records (28):** each one's Leg 6 size (`replay-adj.json`) plus 1,339 B. 24 of them are 2,836 to 3,715 B (under 4 KB). **4 are not**: `...175234z-9b828f51` 5,998 B, `...184605z-52030f0c` 6,098 B, `...190241z-060a91f4` 6,098 B and `...191250z-c8cb067e` 6,098 B. They were already 4,659 to 4,759 B in Leg 6 (50-51 test ids in the list form, not near-tier); the trace is not what puts them over 4 KB. The expected "every green record under 4 KB with a trace" is therefore **not met** for those four; the largest is 6,098 B. Flight Director to decide whether that matters (the 4 KB target was set against Leg 6's near records).
- **Approximations:** the old stored diffs have no manifests, so each manifest is 150 B per changed path; the green records' own manifests do not exist, so every green record gets the one real trace's size (1,339 B), though a green run touching few paths would add less; the uncommitted states of the sortie are not in git, so the trace measured is that of the replay clone's base-to-state diff, not of the sortie's own state.

**Manual check** (scratch repository `scratchpad/kb2`, branch `topic`, no target resolvable so `base` and `target` are null; dev build `dbug record`, default budget; each failing run adds one ~8 KB, 300-function source file, so the diffs are large and multi-line):
- green run (one untracked file): no `change`; `trace`: `{"paths": ["src0.py", "fail.xml"], "total": 2, "unlisted": 0, "withheld": 0}`.
- failing runs 1-4 stored (change `bytes` 16,594, 24,782, 32,970, 41,158; `files` 3 to 6).
- failing run 5: `{'bytes': 0, 'files': 0, 'cut': 7, 'stored': 'over_budget'}`, note "the change was not stored: key branch=topic already stores 115 KB of its 160 KB budget". Run 6 the same with `cut: 8`. Run 6's `trace`: `{"paths": ["src0.py", ..., "src6.py", "green.xml"], "total": 8, "unlisted": 0, "withheld": 0}`; no `manifest` on its change.
- installed `/home/cprch/.local/bin/dbug` (`doodlebug 0.2.0`) `status` on the same repository: `records: 7, skipped_files: 0`.

**Deviations and anomalies**
- Deviation (AC2 signature): `build_trace(manifest_text, withheld, *, diff_hash=None)`. `parse_manifest` binds a manifest to its diff hash, which the spec's two-argument signature does not carry. `record_run` passes `state.diff_hash`; with none, the builder reads the hash the manifest names itself, so every other strict check still applies.
- Deviation (AC3): an unknown key inside `trace` is refused on read (the leg listed no such rule); a hand-edited extra there has no place to be kept, as the block is typed.
- Anomaly (AC8): four green records stay over 4 KB, described above.
- Anomaly (manual check): the JUnit files written in the scratch repository's working tree appear in the trace paths (`fail.xml`, `green.xml`), as any untracked, non-ignored, non-`junit*.xml` file does. Not a defect.
- No other anomaly.

### 2026-12-19: Flight review fixes

1. **Near form only when smaller** (blocking). `results._build_ran` takes the near form from a
   tier only when `len(exceptions) < len(ids)` (fewest-exceptions and `TIERS` tie rules kept among
   the tiers that qualify), else the list. Tests: `test_a_small_run_of_a_big_tier_keeps_the_list_form`
   (3 ids against 90 gives the list; 60 against 90 the near form). Leg 6's two edits restored to the
   list form: `test_a_session_records_one_version_2_record` and the subset case in
   `test_tier_shorthand_on_and_off_with_the_same_hash`;
   `test_the_near_form_takes_at_most_max_except_exceptions` now uses a 250-file tier so the near
   form still applies at the 100-exception bound. `docs/interface.md` states the new condition.
2. **Unknown trace keys kept** (blocking). `Trace.extra`, read by `_take`, written back sorted after
   the known keys. Test: `test_an_unknown_trace_key_is_kept_and_rewritten`; the tamper row that
   expected refusal for an unknown trace key was removed (the non-object trace row stays).
   `docs/interface.md` gains an "Unknown keys" bullet in the trace section.
3. **`git.run` out-list removed** (non-blocking, done). `exit_codes=` is gone; a private
   `_run_status(...) -> (stdout, code)` holds the body and `run` wraps it with the same contract, env
   rules and timeout; `is_ancestor` uses it. `test_is_ancestor_answers_both_ways` passes unchanged;
   no test used the out-list.

Suite: `uv run pytest -m "not slow" -q` all passing; ruff check and format clean.

Reviewer verdicts recorded: Leg 7's anomaly is not a bug. It is the single-line case: multi-line
95 KB and 40 KB files store truncated content, and single-line files are cut, as designed. Test
time: 53.5 s on this branch against 49.4 s on `main`, run back to back.
