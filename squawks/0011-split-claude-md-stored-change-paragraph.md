# Squawk 0011: Split CLAUDE.md's stored-change paragraph

**Status**: completed
**Type**: servicing
**Severity**: routine
**Reported**: 2026-12-19
**Completed**: 2026-12-21

## Report
`CLAUDE.md`'s "What this is" section carries the runstate and stored-change rules as long
run-on text. One line is over 300 characters ("A diff is stored only for a run with a failure
… A stored diff withholds …"), and the paragraph has grown with every flight. From the Flight
02 debrief ([debrief](../missions/02-learn-from-test-runs/flights/02-usable-stored-changes/flight-debrief.md), Documentation).

Break it into short bullets, wrapped to the file's width:
- keep every fact;
- state today's facts only, with no version history;
- change no rule.

## Evidence
- `CLAUDE.md`, the paragraph beginning "`src/doodlebug/runstate.py` (the tested state and the
  stored change)".
- `awk 'length>300' CLAUDE.md` finds one line.

## Corrective Action
- `CLAUDE.md`: the runstate and stored-change text (from "`src/doodlebug/runstate.py` (the tested
  state and the stored change)" to the `tests/fixtures/junit/` sentence) is now two short bullet
  lists, "runstate.py" (5 bullets) and "The stored change" (9 bullets), wrapped to 100 columns.
  The one-line `change.py` paragraph is wrapped at the same width. No fact or rule changed.

## Verification (plan)
- A before-and-after list of the paragraph's facts matches one to one.
- No line is over the file's usual width.

## Verification (results)
- Before-and-after check: every backticked token (constants, modules, symbols, paths, flags) in
  the old file is present in the new one (`diff` of the sorted unique token lists shows only an
  addition, `measure_html.py`, from the 0012 edit). The sentences were moved, not reworded.
- `awk 'length>300' CLAUDE.md`: no lines; the new bullets are all 100 columns or fewer.
- `uv run pytest tests/test_docs.py -q`: passed (4).
- `DOODLEBUG_RUN_LABEL=agent:developer uv run pytest -m "not slow" -q -x`: all passed (957 executions
  recorded), about 75 s.
- `uv run ruff check . && uv run ruff format --check .`: clean.

## Sign-Off
Independent Reviewer (Sonnet), batch review of the 2026-12-21 turnaround: `[HANDOFF:confirmed]`. every fact kept, no rule reworded; only the split into bullets and re-wrapping. Branch `squawk/turnaround-2026-12-21`.
