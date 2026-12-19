# Leg: lean-ran

**Status**: completed
**Flight**: [Usable stored changes](../flight.md)

## Objective
An attempt that ran almost a whole tier stores the tier and its few exceptions,
`ran.tier_except: {tier, ids}`, instead of listing every id.

- **0.2.0 reads it conservatively:** "this many ran, the names not kept", so it derives no
  passes from it.
- **0.3.0 reads it exactly:** the tier passed, minus the exceptions.
- **The replay of sortie 31's records** shows the gain on real data.

## Context
- **Flight design decision implemented here:** DD11, whole. Read it in `../flight.md`: the
  measurement, the rule, the conservative form, and the five places 0.3.0 changes. The
  Architect's design review, cycle 3, checked every reader of `ran`. Only `results.py` reads
  it, which is confirmed again for this leg: no other module under `src/` touches `.ran`.
- **The flight called this leg low risk, but it is tiered high here.** It changes the record
  format that the installed 0.2.0 reads, and flake derivation, where a wrong pass is a silent
  false flake.
- **Legs 1–5 are landed, uncommitted.** None touched `Ran`. Leg 4 added `Change` fields and
  their key-order rules, which are the pattern for this leg's optional key.
- **Today's code** (`src/doodlebug/results.py`):
  - **The format:** `MAX_RAN = 5000`, `MAX_RAN_TOTAL = 50000` and `TIERS = ("all",
    "expensive", "cheap")` (`:60-62`). `Ran` is at `:124`. `_RAN_KEYS`, `_ran_to_json` and
    `_ran_from_json` are at `:456-485`, where `complete` and `partial` are already optional.
  - **`_validate_ran`** (`:796`) has two branches:
    - a tier: `ids` empty, not truncated;
    - a list: `truncated == count - len(ids)`, and `skipped` among the ids unless truncated.

    It returns the stored id count, which feeds `MAX_RAN_TOTAL` (`:1012`).
  - **`add_attempt`'s note** "N test id(s) were not listed in `ran`" (`:1480-1484`).
  - **`_build_ran`** (`:1496`) takes the first exact tier in `TIERS` order, else the list, cut
    to the room left under `MAX_RAN_TOTAL`.
  - **`_Facts.add`** (`:2038`, the `for a in rec.attempts` loop near `:2072-2104`):
    - derives passes only when `ran.complete is True and not ran.truncated and not
      counts.truncated`;
    - for a tier, appends `(tier, skipped | partial, cut, failing)` to `self.tiers`.
  - **`_tier_pass`** (`:2134`) skips an id in `skipped`, a cut attempt, or a failing id.
  - **The universe:** `mapping.universe_for` (`mapping.py:192`) gives the tiers as sets of ids.
- **Data for the replay.**
  - Sortie 31's records were committed to the-one in `61a7a3ea` and squash-merged to the-one's
    `main` as `6bc4ddb8`.
  - Neither local clone has it yet. `workspaces/rec/the-one`, doodlebug's own plain clone whose
    origin is GitHub, has `origin/main` at `8cec1e34`. `workspaces/f2-replay/the-one` clones
    `rec`.
  - The cheap tier at `8cec1e34` and at `994fbe9c` held 564 files. The unit runs ran 557, 559
    or 560 of them.

## Inputs
- `src/doodlebug/results.py` and `mapping.py`, as Legs 1–5 left them.
- `docs/interface.md`'s `ran` section, and the record example near `:607`, which
  `tests/test_docs.py` pins with `dumps(read(x)) == x`.
- Sortie 31's records at the-one's `6bc4ddb8`, for the replay.

## Outputs
- **`results.py`:**
  - `MAX_EXCEPT`;
  - `TierExcept`, a frozen dataclass of `tier` and `ids`;
  - `Ran.tier_except`, a defaulted optional field placed **after** `extra`, the last field.
    `_ran_from_json` (`:476-486`) builds `Ran` positionally with `extra` ninth, so it switches
    to keywords. The docstring says why the field is last;
  - its JSON, written only when it is not None;
  - the branches in `_build_ran`, `_validate_ran`, `_Facts.add`, `_tier_pass` and the
    `add_attempt` note;
  - the id budgets;
  - the `derive_flakes` docstring.
- **Docs:** `docs/interface.md` (the `ran` section; how 0.2.0 reads the form). Also the README
  or `CLAUDE.md` if either describes `ran`'s forms. A check: neither does today.
- **Tests,** the flight log, and a replay report in the flight log.

## Acceptance Criteria

### The encoding
- [ ] **AC1, `MAX_EXCEPT = 100`.**
  - **Why 100:** a constant beside `MAX_RAN`, with a comment. 100 is about 18% of the-one's
    cheap tier, and far above the 4–7 measured. The comment also says why it is a count, not a
    ratio: it bounds the record's bytes whatever the tier's size.
  - **A guard:** `assert MAX_EXCEPT <= MAX_RAN`, or a test.
- [ ] **AC2, `_build_ran` chooses the form:**
  1. **An exact tier** still wins, as now. The form is `tier: T`, `ids: []`, `truncated: 0`.
  2. **Otherwise, a near tier.** For each tier `T` in the universe with `set(ids) <= T` and
     `len(T - ids) <= MAX_EXCEPT`, the exceptions are `sorted(T - ids)`. `ids` is the full set
     (`sorted(ran_results)`), never the list cut to the room.
     - The fewest exceptions win, with ties broken in `TIERS` order.
     - The form is `tier: null`, `ids: []`, `truncated: count`, and `tier_except: {tier: T,
       ids: exceptions}`.
     - `skipped` and `partial` stay as now.
     - Only if the exceptions fit the room left under `MAX_RAN_TOTAL`, after `skipped` and
       `partial` (see AC6).
  3. **Otherwise, the list form,** as now.

  An empty `ids` never uses the near form. An id outside every tier means no tier can hold the
  run, so the list form is used.

  **Tests**, pure, with an in-memory universe:
  - exact;
  - near, one tier;
  - near, two tiers, where the fewest exceptions win;
  - a tie broken by `TIERS` order;
  - `MAX_EXCEPT` and `MAX_EXCEPT + 1` exceptions;
  - an id outside every tier;
  - no universe.
- [ ] **AC3, JSON.**
  - **Written:** `_ran_to_json` writes `tier_except` after `partial` only when it is not None, as
    `{"tier": T, "ids": [...]}`.
  - **Read:** `_ran_from_json` reads it as a known optional key into `TierExcept`. A malformed
    one (not an object, missing keys, extra keys) is a `RecordError`.
  - **Round trip:** a record without it round-trips byte for byte, and so does one with it.
- [ ] **AC4, `_validate_ran`, a third branch.** When `tier_except` is set:
  - `tier` is null, `ids` is empty, and `truncated == count`;
  - `tier_except.tier` is in `TIERS`;
  - its ids are sorted and unique, between 1 and `MAX_EXCEPT` of them, each at most `CAP_TEXT`;
  - `tier` is a string and `ids` a list of strings, checked before `in TIERS`;
  - its ids are disjoint from `skipped` and `partial`. They did not run, so they cannot have been
    skipped or partial. Nothing else about `skipped` can be checked, because validation has no
    universe;
  - `count >= 1`. This follows from the near form never being written for an empty run, and is
    checked.

  A non-null `tier` together with `tier_except` is refused. A record version 1 refuses
  `tier_except`, through the existing rule that version 1 cannot hold `ran`.

  **The id total,** a decision recorded for the flight review:
  - **The return is unchanged:** `len(ids) + len(skipped) + len(partial)`. The exception ids are
    **not** counted toward `MAX_RAN_TOTAL` at validation. They are bounded per attempt by
    `MAX_EXCEPT` instead.
  - **Why:** a 0.2.0 session that adds attempts to a 0.3.0 record does not count them, and can
    fill the 50000. Counting them at validation would make 0.3.0 refuse the whole record.
  - **Writing still counts them** (AC6), so a record 0.3.0 writes stays within budget.
  - A test covers a record at 50000 listed ids plus one near attempt: it reads.

  **The tamper table** has a row per rule, including the mixed `tier` and `tier_except` row.

### 0.2.0 and 0.3.0 readers
- [ ] **AC5, 0.2.0 compatibility, tested against 0.2.0's real rules.**
  - **Run the real 0.2.0 in a subprocess.** The 0.2.0 module cannot be loaded beside the
    current one: its `from doodlebug import …` would bind to today's modules. Instead:
    1. `git archive a423751 src/doodlebug | tar -x -C <tmp_path>`;
    2. run `python -I` with `PYTHONPATH=<tmp_path>/src`, and a small script given as `-c`, that:
       - `read`s near-form records written by 0.3.0 (a fixture built in the test);
       - calls `derive_flakes`, `summarize` and `write` on them;
       - and `tag`s one;
    3. the subprocess prints JSON, and the test asserts:
       - it validates;
       - no flake is derived from the near attempt;
       - after the 0.2.0 `tag` and `write`, the development build reads the record back with
         `tier_except` typed.
  - **No repository, no network.** It builds no repository and reads only doodlebug's own
    objects. It is skipped (`pytest.skip`) when `a423751` is not in the repository, as in a
    shallow CI checkout.
  - **The manual proof:** the installed 0.2.0, `/home/cprch/.local/bin/dbug` (its uv receipt
    naming `rev=v0.2.0`), runs `dbug status` on a scratch repository holding a record with the
    near form, a failing id, and a second attempt that failed it on the same fingerprint.
    Expected:
    - `skipped_files: 0`;
    - no verified flake for that id;
    - the development build's `status` reports the id as a flake only when it is not among the
      exceptions. Use one excepted id and one that is not.
- [ ] **AC6, the id budgets, computed identically when writing and reading.** The exception
  ids count toward `MAX_RAN_TOTAL` in **both** `_build_ran`'s `used` and `_Facts.add`'s `used`.
  `_Facts` adds them before the `eligible` check, as it does for the listed ids today.
  - **The room order in `_build_ran`:** the exceptions first, then `skipped`, then `partial`.
    `keep_skipped` is cut to `room - len(except)`, and `keep_partial` to `room - len(except) -
    len(keep_skipped)`.
  - **The fallback:** when the room left cannot hold the exceptions, `_build_ran` falls back to
    the list form, truncated as today.
  - **Tests:**
    - a record near `MAX_RAN_TOTAL`;
    - the case where `skipped` is cut because the exceptions took the room (see AC7).
  - **Reading a 0.2.0 session's attempts:** if 0.2.0 added attempts with more room than 0.3.0
    counts, `_Facts` sees less room, and `cut` is flagged more often. That errs towards no pass,
    which is safe.
- [ ] **AC7, `_Facts.add` and `_tier_pass`.** For an eligible attempt with `tier_except`:
  - **It counts** when `ran.complete is True` and `not counts.truncated`. It is exempt from the
    `not ran.truncated` gate, because its `truncated` exists only for 0.2.0.
  - **No passes come from `ran.ids`,** which is empty. The tier entry `(tier_except.tier,
    skipped | partial | except_ids, cut, failing)` is appended.
  - **`cut` for the near form** is `len(ran.skipped) >= min(MAX_RAN, room -
    len(except_ids))`, the same room `_build_ran` gave `skipped` (AC6). Today's `len(skipped) >=
    min(MAX_RAN, room)` would miss a `skipped` list cut by the exceptions' room, and count the
    cut skipped ids as passes: a silent false flake. A test pins this case.
  - **In `_tier_pass`,** an id in that set never counts as a pass. No new code is needed if the
    set is passed as the "skipped" member, but a test pins it.

  **Tests**, pure, in-memory records:
  - an id failing in attempt 1 and absent from attempt 2's exceptions is a flake;
  - an id among attempt 2's exceptions is not;
  - an incomplete attempt 2 (`complete` None or False) gives no flake;
  - an expensive id against a `cheap` near tier gives no flake;
  - a `skipped` list cut by the exceptions' room gives no flake for a skipped id beyond the
    cut.
- [ ] **AC8, `add_attempt`'s note.** The note "were not listed in `ran`" is suppressed when
  `ran.tier_except is not None`, because there `truncated` is not a loss. The list-form
  fallback (AC2/AC6) keeps the note, because there ids really were lost. A test covers all
  three: the near form, the fallback and the plain list.

### Docs and replay
- [ ] **AC9, docs.**
  - **`docs/interface.md`'s `ran` description** (in the record format, near the example at
    `:607`; find where `ran.tier` is explained):
    - the near form, `MAX_EXCEPT`, and the choice order;
    - that `truncated == count` here is for 0.2.0, which reads "the names not kept";
    - that the exception ids count toward the id budget when written, and are bounded by
      `MAX_EXCEPT` when read;
    - that a 0.2.0 rewrite keeps `tier_except` among its sorted extras, so its key order can
      differ from 0.3.0's canonical order. Nothing compares those bytes.
  - **The `derive_flakes` docstring** names the near tier.
  - **The example.** If the record example in `docs/interface.md` gains the form, it must be
    canonical, so that `test_docs.py` passes. It is not required.
- [ ] **AC10, the lean-`ran` replay** (the flight's checkpoint, on real data). Steps:
  1. **Fetch.** In `workspaces/rec/the-one` only, run `git fetch origin main`. This is
     doodlebug's own plain clone; nothing is written to `~/projects/the-one`. If the fetch
     fails (network or SSH), stop and report `[BLOCKED:fetch]` rather than working around it.
  2. **Read** every sortie 31 record under the-one's results directory at `6bc4ddb8`, with `git
     show` and `git ls-tree`, without checking out. `[results] dir` is in the-one's
     `doodlebug.toml` at that commit; the default is `.doodlebug/results/`.
  3. **Re-encode each record with DD11** in a scratch script under the scratchpad:
     - **The config:** the library never reads config from a revision. Write `git show
       <commit>:doodlebug.toml` to a scratch file and load it with `config.load(<that
       file>)`. Use the record's own commit when the clone has it, else `6bc4ddb8`, with the
       substitution noted. PR-branch commits are likely missing after the squash. If the
       config differs between a record's commit and `6bc4ddb8`, say so in the report.
     - **The universe:** `mapping.lazy_mapper(repo, cfg, commit)`, whose third member gives
       the tiers, at the same commit. This is `dbug record --commit`'s path; no checkout is
       needed.
     - **Rebuild each attempt's `ran`** with `_build_ran`, from the stored ids. `ran_results`
       maps each listed id to `["passed"]`, and each stored `skipped` id to `["skipped"]`.
       `partial` and `complete` are passed through from the stored attempt.
     - Keep the rest of the record, and `dumps` it.
  4. **Report, as a table in the flight log:** per record, the key, its attempts, `ran` count,
     the form chosen, the exceptions, and the old and new bytes. Then the totals.
  5. **Expected:**
     - each of the 557-, 559- and 560-file unit runs uses `tier_except`;
     - every green unit-run record is under 2.5 KB, without a trace (no trace exists until the
       `lean-changes` leg);
     - a record that misses this is listed with the reason.
  6. **Nothing from the-one runs.** No test, script or hook.

### Tests and budget
- [ ] **AC11.**
  - `uv run pytest -m "not slow"` passes. `ruff check` and `ruff format --check` are clean.
  - **No new git-building test.** AC5's `git show` of `a423751` reads doodlebug's own
    repository and builds nothing.
  - Report `tests/test_results.py`'s and `tests/test_summary.py`'s medians of three, with
    `DOODLEBUG_RECORD=0`, before and after, in the same session.

## Verification Steps
- AC1–AC9 and AC11: the tests, mapped per AC in the flight log, then the full fast suite and
  `ruff`.
- AC5's manual check with the installed 0.2.0, in a scratch repository under
  `/tmp/claude-1000/s/473987944388/scratchpad/`. Its output goes in the flight log.
- AC10's replay table and totals go in the flight log.

## Implementation Guidance
If the leg slips, the natural split points are the replay (AC10) and the manual 0.2.0 check. Say
so in the report rather than cutting them silently.

1. **AC11's "before" medians.**
2. **The type, its JSON and validation** (AC1, AC3, AC4), with the tamper rows.
3. **`_build_ran`** (AC2), with the budgets (AC6) and the note (AC8).
4. **`_Facts.add` and `_tier_pass`** (AC7).
5. **AC5's tests, then its manual check.**
6. **Docs** (AC9).
7. **The replay** (AC10). Do it last: it uses the finished `_build_ran`.

## Edge Cases
- **A run with a selection inside the tier** (`-k`, a few files): far below the tier, more than
  `MAX_EXCEPT` exceptions, so the list form.
- **`skipped` ids in the near form:** they ran but were all skipped. They stay in `skipped`, and
  never pass (as today).
- **An expensive tier minus a few,** or "all" minus a few: the same rule, and `_tier_pass`'s
  expensive-flag check applies unchanged.
- **The tier at read time differs from write time** (a test added later). `_tier_pass` never
  consults the universe. It matches by the id's `expensive` flag, so a cheap id absent from
  both the exceptions and the write-time tier counts as covered.
  - **This is the exact tier's behaviour today.** The near form inherits it and adds no new
    risk.
  - **The real guard is the fingerprint.** A pass counts only on the same non-None tested
    state, and within one state the test set cannot differ.
  - **The near form is stricter than the exact tier, not looser.** An id the run left out is
    named, so it is never a pass.

  Write this into `_tier_pass`'s comment. Add a test that pins **parity** with the exact tier
  for the same drift.
- **A 0.2.0-written record** never has `tier_except`, so it is unchanged.
- **A 0.2.0 session adds attempts to a 0.3.0 record:** see AC4's id total. The record stays
  readable.

## Citation Audit
Checked 2026-12-19 against the working tree after Leg 5:
- `results.py` `:60-62`, `:124`, `:456-485`, `:796`, `:1012`, `:1480-1484`, `:1496`, `:2038`,
  `:2072-2104` and `:2134`;
- `mapping.universe_for` `:192`;
- `docs/interface.md` `:607`.

Not verifiable here: `6bc4ddb8` and the record paths are not in either local clone until AC10's
fetch. The leg handles a missing commit by blocking.

## Files Affected
- `src/doodlebug/results.py`
- `tests/test_results.py`, `tests/test_summary.py`
- `docs/interface.md`
- The flight log

---

## Post-Completion
Completion steps (status transitions, the flight-log update, checking the leg off in the parent
flight, and the commit) are Flight Control protocol, driven by the execution workflow. They are
not repeated here.
