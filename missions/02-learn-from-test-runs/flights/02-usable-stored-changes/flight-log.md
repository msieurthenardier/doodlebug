# Flight Log: Usable stored changes

**Flight**: [Usable stored changes](flight.md)

## Summary
Planning. No leg has started.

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

---

## Decisions

---

## Deviations

---

## Anomalies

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
