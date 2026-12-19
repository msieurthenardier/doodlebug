# Leg: wider-context

**Status**: completed
**Flight**: [Usable stored changes](../flight.md)

## Objective
When DD2's fill leaves room, a small change shows the code around it. After the fill, files kept
**whole** are widened, in fill order, from git's 3 lines of context towards the whole file, until
the stored diff reaches `WIDEN_TO` (32 KB) or every eligible file is whole-file (DD14). Each
level is one git call.

## Context
- **Why** (DD14; flight log, HAT H1): the red-first diff used 5,604 B of the 64 KB, and the owner
  called it "super sparse". A reader cannot see what the changed constant is used for, or the
  function a test calls.
- **The owner's judgment on a big change** (`0e4dfa06`) was "looks ok" apart from the excluded
  evals. A change that fills the cap must come out **byte-identical** to today. Widening uses
  only room the fill left.
- **Leg 11 just landed** (`exclude` in `runstate._build_diff`, uncommitted on this branch). Build
  on it; the flight review covers both legs together.
- **The pieces:**
  - `runstate._build_diff` produces the `-U3` patch per file with `git diff-tree -p` over
    `:(top,literal)` paths, scans it (`SECRET_PATTERNS`, `SCAN_BUDGET`), and calls
    `change.fill`.
  - `change.py` is pure: `_parse` and `_Sec`/`_Hunk`, `_render`, `_truncate`, `fill`,
    `manifest_bytes`, and `FILL = "tiers-shares/1"`.
  - The manifest's `fill` is checked by `parse_manifest` (`raw["fill"] != FILL` is an error),
    and the record's `Change.fill` carries the same id.

## Design (settled at the design review)
1. **One git call per level, not pure re-hunking.** Git's hunk headers carry a function-context
   tail, and the patch call reads attributes (`diff=` drivers). Pure code could not reproduce
   that exactly.
   - **The levels:** `WIDEN_LEVELS = (10, 25, 50, 1 << 20)`, where the last means the whole
     file (a blob is at most `MAX_SCAN`). `WIDEN_TO = 32 * 1024`, and the target is
     `min(widen_to, cap)`.
   - **Each level** is today's `diff-tree -p` call, with the same flags plus `--unified=<n>`,
     over the still-eligible paths. It goes through `_chunks` and the `CHUNK_SCAN` weights, with
     the same `exp`/`_sections` check. Wide text counts into `scanned`. If `SCAN_BUDGET` is hit,
     widening stops; nothing is cut.
   - **A file leaves the candidates** when its text did not grow (it already reaches both ends).
   - **The whole-file level** is requested only for files whose larger blob fits the remaining
     room plus their current size.
   - **No extra call at all** when `filled.bytes >= target` or no candidate exists (DD8).
2. **Candidates:** files kept `whole`, with status `M`, one section, parsed as a modification.
   Never `A`, `D`, `T`, binary, mode-only, truncated or cut files.
3. **Pure `change.widen(filled, units, fetch, *, target)`.** `fetch(level, paths)` is supplied
   by `runstate`: it does the git call and the secret scan, and returns `{path: text or None}`.
   - It walks the levels, and within a level takes files in fill order `(tier, path)`.
   - It accepts a file's new text if `total - old + new <= target` **and** `_parse` gives one
     section for the same path, with `added`/`removed` equal to the entry's. Otherwise the file
     keeps its previous level.
   - It rebuilds `text`, `hash` and `bytes`. `entries`, `files`, `truncated`, `cut` and the
     manifest are unchanged.
   - `change.fill` is unchanged in behaviour. `Filled` gains the per-path texts in text order
     (`parts`) and an unpersisted `widened` (path to level), for reporting.
4. **Secrets, per file per level.** `fetch` runs `has_secret` on exactly the text that would be
   stored. Wider text contains every line of the narrower one, so a file that trips stops at
   its **last passing level**. Nothing about the tripping text is recorded: no withheld count,
   no name.
5. **The fill id stays `tiers-shares/1`.** It names how files were chosen, not how much
   context. A wider `whole` patch is invisible to every reader:
   - `check_against_diff` compares paths;
   - nothing outside `change.py` reads `added`, `removed` or `kept_lines`.

   A new id would make 0.3.0 skip new records (`_validate_change`, `check_state`,
   `parse_manifest`). No reader changes. No stored `widened` field: the `begin` JSON may report
   per-level counts, but the record does not.
6. **The keyword `widen_to`** on `_build_diff`, `capture` and `for_commit`, like `per_file` and
   `cap`.
7. **The DD9 cost.** A small change's diff grows. The red-first one goes from 5.6 KB to about
   18 KB, so a key holds about 5–8 distinct widened diffs before `over_budget`. This is accepted
   and documented.

## Acceptance Criteria
- [ ] **AC1, `change.widen` is pure and deterministic,** tested with a fake `fetch`:
  - levels apply in order, and the target is respected;
  - a file that cannot fit a level keeps its last fitting level;
  - truncated, cut, `T`, `A`, `D` and binary units are untouched;
  - a text whose `_parse` counts differ from the entry's is refused;
  - the output's text, hash and bytes are consistent, and in `(tier, path)` order.
- [ ] **AC2, exact text (git-building).** Build one repo with:
  - a file with no trailing newline;
  - adjacent changes;
  - a change at each end of a file;
  - a `.gitattributes` `diff=` driver.

  At each level, the stored text for each file equals `git diff -U<n>` for that file. Keep
  within DD8: about five git-building tests in this leg in all.
- [ ] **AC3, cost.** Count the `diff-tree -p` calls through the `run` callable:
  - 0 extra when `bytes >= target` or nothing is a candidate;
  - at most 8 otherwise (source levels, then test levels; amended: DD14 widens tier by tier).
- [ ] **AC4, unchanged where it should be:**
  - a change that fills the target gives a byte-identical diff and manifest with and without
    widening;
  - so does a change below the target whose files are all truncated or cut;
  - after widening, `bytes <= min(cap, widen_to)`.
- [ ] **AC5, secrets.** Build a secret-shaped string by concatenation, about 20 lines from a
  change, so the file passes at 10 and trips at 25. The file stays at 10. The string is in
  neither the diff nor the manifest, and the withheld counts are unchanged.
- [ ] **AC6, the fill id and readers.**
  - `FILL` stays `tiers-shares/1`, and no reader changes.
  - Through Leg 11's `_archive` helper, the real 0.2.0 and 0.3.0 code read a record with a
    widened stored diff: `skipped_files` 0, `corrupt` 0.
- [ ] **AC7, `git apply --check`.** The AC2 repo's widened stored diff applies to its base, with
  a temporary index.
- [ ] **AC8, existing tests.** List every existing test that asserts an exact small diff
  (about 4 in `test_runstate.py` and 2 in `test_query.py`). Either pass `widen_to=0` or invert
  them on purpose, and say which in the flight log.
- [ ] **AC9, docs.**
  - `docs/interface.md`'s stored change: the widening rule, the levels, `WIDEN_TO`, secrets at
    the last passing level, widened files still `whole`, the fill id unchanged, and the DD9
    cost.
  - `CLAUDE.md`'s stored-change paragraph: one clause.
  - **A correction:** the patch call does read attributes (`attrs=True`, needed for `-diff` and
    `binary`). Make sure no doc claims otherwise; the textconv and external diff stay off by
    flag.
- [ ] **AC10, the replays for the HAT.** With the development build, rebuild each change
  **read-only** in the plain clone `/home/cprch/projects/doodlebug/workspaces/rec/the-one`, with
  Leg 11's AC10 method and its before-and-after proof that nothing was written:
  - the red-first state: the clone's working tree on `scratch/red-first`, with `capture` and a
    `Config` from the working tree. Prove that `capture` writes nothing to the clone;
  - `0e4dfa06` with `exclude = ["evals/**"]`;
  - two more real the-one commits on `origin/main`: one small (under about 10 changed files)
    and one mid-size (about 20–40). Pick them from `git log origin/main` by `--shortstat`, each
    against its first parent's merge base with `main` (use `for_commit` with `target="main"`).

  Use `exclude = ["evals/**"]` for all of them. Write each state to
  `/tmp/claude-1000/s/473987944388/scratchpad/hat/<name>-w.json`, and report:
  - bytes before and after widening;
  - files per level;
  - the extra git calls and wall time;
  - the fill id;
  - for red-first, how many such runs fit one key under DD9.
- [ ] **AC11, the suites.** The full `uv run pytest` and ruff are clean. Report the fast suite's
  time against Leg 11's 60.6 s.

---

## Post-Completion
Completion steps are Flight Control protocol, driven by the execution workflow.
