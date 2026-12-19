# Squawk 0011: Split CLAUDE.md's stored-change paragraph

**Status**: open
**Type**: servicing
**Severity**: routine
**Reported**: 2026-12-19
**Completed**: —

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
*(written at completion)*

## Verification
- A before-and-after list of the paragraph's facts matches one to one.
- No line is over the file's usual width.

## Sign-Off
*(written at completion)*
