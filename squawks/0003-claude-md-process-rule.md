# Squawk 0003: State in CLAUDE.md where the package starts processes

**Status**: completed
**Type**: servicing
**Severity**: routine
**Reported**: 2026-12-14
**Completed**: 2026-12-14

## Report
Flight 2 added automatic background indexing (H3). `CLAUDE.md` says the library never patches
`socket`, and H3's spec added "the library never starts a process", but `background.py` lives in
the package and starts a detached `dbug index`. It does so only when the CLI passes its hook;
`doodlebug.search` passes none. The rule should say this explicitly so a future change does not
read it as a violation, or quietly widen it. Raised in Flight 2's debrief.

## Evidence
- `src/doodlebug/background.py:spawn_child` — `subprocess.Popen(...)` (the only `Popen` outside
  `git.py`'s git calls).
- `src/doodlebug/engine.py:search` — `background=None` by default; only `cli.py` passes
  `background.start`.

## Corrective Action
One sentence in `CLAUDE.md`'s rules: apart from git (`git.py`), the package starts a process
only in `background.py`, and only when the CLI passes its hook; `doodlebug.search` never does.

## Verification
Read against `grep -n "Popen\|subprocess" src/doodlebug/*.py`: `Popen` appears only at
`background.py:274` (`spawn_child`); `git.py` uses `subprocess.run` for git (lines 66, 84), and no
other module imports `subprocess`. `engine.search` takes `background: BackgroundHook | None = None`
and only forwards it as `hook`; `cli.py:118` is the only caller passing `background.start`. The
claim is exactly true, so no code change. `ruff check` and `ruff format --check` run clean.

## Sign-Off
**Reviewer**: Reviewer agent (Sonnet), batch review of 0001–0003
**Verdict**: confirmed
**Commit**: `squawk: turnaround 2026-12-14` on `flight/02-index-and-query`
