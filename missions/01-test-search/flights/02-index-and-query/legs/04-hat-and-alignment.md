# Leg: hat-and-alignment

**Status**: completed
**Flight**: [Index and query](../flight.md)

## Objective

The owner uses `dbug` on real repositories and judges whether the answers, the reasons and the
fallbacks are what an agent needs; issues are fixed inline (fix-vs-feature gate), then the sketch
is deleted and the docs and mission are read line by line against what was built.

## Context

- Interactive leg: the Flight Director presents one step at a time, the owner runs or watches
  it and reports; no autonomous implementation. Fixes that add behaviour go through a scoped
  design review first; look-and-feel fixes ride inline (agentic-workflow 2b).
- Legs 1–3 are committed (`ce79357`). Measured: rust p95 under 10 s in all cells; the-one and
  grafana fused queries 2.6–3.7 s.
- Repositories: the research clones under `workspaces/replay/` (read-only, `--rev`), with configs
  from `eval/configs/` and `data/configs/the-one.toml`. Never the owner's working copy of a
  consumer. A dedicated `DOODLEBUG_CACHE` under `eval/runs/` is used so the owner's default cache
  is untouched unless they choose otherwise.
- The JSON contract (DD8, `doodlebug.query/1`) is read by agents; a change to field names or
  meanings during the session is a deliberate contract change, recorded, not an inline tweak.

## Inputs

- The committed code; the model in the local cache; vectors already built for the-one, grafana
  and rust trees in Leg 2–3 caches under `eval/runs/`.

## Outputs

- Flight log: one dated entry per step (what was run, what the owner judged, any fix).
- The sketch folder `docs/research_notes/Alignment sketch/` deleted, and links to it updated.
- Docs and the mission brought in line with the tool as built.

## Acceptance Criteria (verification steps, one at a time)

- [x] **S1. Free text on the-one.** The owner writes a question about a feature they know; we run
  `dbug query` (fused) and read the top 10. The owner judges relevance and the reasons.
- [x] **S2. A real diff.** A change from the-one's replay history is pasted as diff text; the owner
  judges the top 10 against what they would run.
- [x] **S3. Output for an agent.** `--compact`, `--budget 5%`, `--all`, `--keyword-only`; the owner
  judges whether the JSON (reasons, passages, notes) reads well for an agent.
- [x] **S4. Fallbacks.** On grafana with an empty cache: the keyword-only answer and its hint, then
  `dbug index`, then the fused answer; and an empty model cache giving the `dbug model fetch`
  note. The owner judges the notes.
- [x] **S5. Starter config.** `dbug init --print` on a scratch checkout; the owner judges the
  starter.
- [x] **S6. Rust.** A few rust queries, to feel the speed and the answers at scale.
- [x] **S7. Close-out.** The sketch deleted (and `pyproject.toml`'s lint exclude for
  `docs/research_notes` kept, since other research folders remain); `docs/interface.md` open
  questions this flight settled are closed (config format, default budget, refresh budget);
  README, `CLAUDE.md` and the mission read line by line against the tool as built; tests and
  ruff pass; committed.

## Verification Steps

Each step's outcome is recorded in the flight log with the owner's judgement in their words.

## Edge Cases

- **The owner wants a new behaviour:** scoped design review before any code (fix-vs-feature).
- **A finding needs a new flight** (for example a ranking change): recorded for Flight 4's
  benchmark or a squawk, not built here.

---

## Post-Completion
Completion steps — status transitions, flight-log update, checking off in the parent flight, and commit — are Flight Control protocol, driven by the execution workflow. Not repeated here.
