# Leg: alignment-session

**Status**: completed
**Flight**: [Alignment](../flight.md)

## Objective

Use the sketch with the owner on the prepared changes, run the brief agent taste, and settle the
interface questions in `docs/interface.md`.

## Context

- **Interactive leg.** The Flight Director guides the owner one step at a time. No autonomous
  Developer or Reviewer cycle runs. Sketch changes requested in the session go to a Developer.
  Under the fix-vs-feature gate, anything that adds behaviour gets a short design review first.
- **Inputs from Legs 1–2** (commit `9c38b05`):
  - 60 prepared changes (`data/sketch/session/changes.json`); the known failures are in
    `oracle.json`, which only the Flight Director reads, to check the results after each query;
  - tier and broad indexes for every change;
  - three agent-taste workspaces under `$HOME/.doodlebug-scratch/agent-taste/`;
  - the timing and CPU build-cost tables in the flight log.
- **Findings to put to the owner:**
  - broad discovery counts `*_test.py` files in the-one's source tree as tests;
  - CPU first builds of all tests take 12–91 minutes per repository (estimate);
  - GPU-built and CPU-built vectors reshuffle near-ties in the top 10;
  - every default query spends about 2.3 s on imports and model load.

## Acceptance Criteria (verification steps, walked one at a time)

- [x] **S1. Read a real result.** A next.js real-CI change in default mode, human output. The
  owner judges what comes back and how the reasons read.
- [x] **S2. Modes and shapes.** The same change, keyword-only and shape A, against the default
  (B). The owner picks a default shape, or leaves it open.
- [x] **S3. Which tests count.** the-one in tier and in broad scope, with the `*_test.py` finding,
  plus a grafana example. The owner decides scope (all tests or a tier, and how a tier is
  defined) and granularity.
- [x] **S4. What an agent asks.** A text query, and a no-code change (`no_query`). The owner
  decides which inputs the product takes and the no-code rule.
- [x] **S5. Agent taste.** Up to three blind runs, with the transcripts reviewed and audited.
  Recorded as anecdote.
- [x] **S6. Where the index lives.** The CPU build costs and the refresh question. The owner
  decides location and refresh trigger, or leaves them open with what would settle them.
- [x] **S7. Interface doc.** `docs/interface.md` is written from the decisions and agreed by
  the owner. `docs/working-notes.md` points to it.

## Files Affected

- `docs/interface.md` (new) and `docs/working-notes.md` (pointer), written by a Developer.
- Sketch tweaks, if the owner asks for them.
- The flight log: session notes and decisions.
