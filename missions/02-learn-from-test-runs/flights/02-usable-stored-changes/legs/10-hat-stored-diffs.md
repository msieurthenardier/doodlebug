# Leg: hat-stored-diffs

**Status**: completed
**Flight**: [Usable stored changes](../flight.md)

## Objective
The owner opens real stored diffs written by 0.3.0, and judges whether each holds what a training
query needs. A training query needs the source that changed, the tests that changed, and enough
around them to read the change. The owner also judges whether the manifest tells a reader what
was left out. This is a human acceptance test: the Flight Director guides, one step at a time, and
the owner judges.

## Context
- **The flight's checkpoint:** "HAT: the owner opens real stored diffs and judges them fit for a
  training query" (`../flight.md`, the `hat-stored-diffs` leg). It is optional; the owner opted
  in.
- **The files**, copied read-only into `/tmp/claude-1000/s/473987944388/scratchpad/hat/`:
  - **`red-first.diff`** (5,604 B) and **`red-first.manifest.json`**: Leg 9's red-first run in
    the clone (`scratch/red-first`, base `6bc4ddb8`). Four files: one source, one test, and two
    other.
  - **`0e4dfa06.diff`** (64,479 B) and **`0e4dfa06.manifest.json`** (141 entries): the real
    the-one change at `0e4dfa06` against base `e060aa96`, captured by 0.3.0's `begin`.
    - **Kept:** source 46 whole and 31 truncated; tests 4 whole and 21 truncated.
    - **Cut:** 6 source, 7 tests and 26 other.
    - **Withheld:** 4 (2 by name, 1 by size, 1 by secret).
- **The last step depends on the-one's own work.** It needs a stored diff from real the-one work,
  after its owner merges PR #448. The flight spec allows the leg to land without it if the owner
  says so (Flight 1 debrief, Methodology Observation 2).

## Acceptance Criteria (verification steps, one at a time)
- [x] **H1, the red-first diff.** It holds the committed source change and the failing test, and
  its manifest names all four files with the right kind and recency.
- [x] **H2, a large real change, whole and truncated.** In `0e4dfa06.diff`, a truncated source
  file still shows its hunks' beginnings in a readable way. Its cut point is clear, from the
  manifest's `kept` and `kept_lines`. The four core files (`repositories.py`, `schema.py`,
  `api.py`, `app.py`) are present.
- [x] **H3, what was left out.** From the manifest alone, a reader can tell which files were cut,
  and why (kind and recency). The withheld files are counted, but never named.
- [x] **H4, the judgment.** The owner says whether these diffs are fit for a training query, and
  names anything that would make them more useful: candidates for the debrief or a squawk.
- [x] **H5 (waived by the owner, 2026-12-19):** a stored diff from real the-one work after PR #448 merges.

## Outcome (2026-12-19)
- **H1–H4 accepted by the owner** on the final replay set:
  - red-first;
  - `19fa99cb` (small);
  - `c3df3d73` (mid);
  - `0e4dfa06` (large, `evals/**` excluded).

  Rendered as local pages, with Legs 11 and 12 in. The owner: "the files seem fine to me".
- **The HAT drove two features** into the flight:
  - DD13 `exclude` (Leg 11), from H2's eval pages;
  - DD14 wider context (Leg 12), from H1's "super sparse".
- **H5 was waived** by the owner at the debrief, with the replays as the evidence. The first real 0.4.0 diff from the-one's next flight is a follow-up.
- *(Was: H5 is pending.)* It needs a diff from real the-one work after the 0.4.0 release and
  the-one's `exclude` PR. The owner is holding the-one's next flight until an iteration is
  judged usable, which it now is. H5 is to be waived or run at the debrief.

## Fixes
A fix the owner asks for during the HAT that adds behaviour is a feature: it goes to the debrief
or a later flight, not inline. Look-and-feel fixes only.

---

## Post-Completion
Completion steps are Flight Control protocol, driven by the execution workflow.
