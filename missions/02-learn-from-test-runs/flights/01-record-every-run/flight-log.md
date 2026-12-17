# Flight Log: Record every run

**Flight**: [Record every run](flight.md)

## Summary
Ready. Not started.

---

## Flight Director Notes

### 2026-12-17: planning
- **The owner's answers:**
  - capture the tree as tested, uncommitted work included;
  - store the tested change as a capped diff;
  - every run through the-one's runner records;
  - doodlebug's own records are committed in the public repository.
- **Earlier owner decisions:**
  - capture every run (red-first TDD runs are the most valuable);
  - one file or many does not matter;
  - doodlebug cannot control runs, so no runner is asked to re-run failures.
- **Read at planning, read-only:** the-one's `scripts/run-tests.sh` (main `8150cea1`). It writes
  JUnit per lane, its history recorder runs after a single lane and in the `--parallel` parent,
  and its plain pytest runs are not recorded today. the-one squash-merges (`… (#N)`) and does not
  ignore `.doodlebug/`.
- doodlebug has no root `doodlebug.toml`, which Leg 2 adds.
- No record files exist anywhere (the CI recipe never ran), so the version 2 format has nothing
  to migrate.

### 2026-12-17: design review, cycle 1 (Architect)
- **Verdict:** approve with changes.
- **DD3 verified** on a scratch repository: a temporary index plus a temporary object directory
  with the real store as an alternate kept `.git` byte-identical. Setting only the index file on
  `git add` wrote blobs into the real store, so every command needs all three variables.
  `git.run` strips `GIT_*` and needs an `env` parameter.
- **High findings, all folded in:**
  - the v0.2.0 release was missing before the-one's leg;
  - the state must be captured before the run, not at recording time (a run can take about 30
    minutes);
  - code and tests pin "a green first run writes nothing", and must be inverted on purpose.
- **Medium findings, all folded in:**
  - tags round-trip, with no silent upgrade from version 1;
  - the tier shorthand carries a count and a hash;
  - the status summary is built in the library, not through the engine, with MCP parity and a
    freshness contract;
  - the conftest hook mechanics;
  - the deny list for private files in public diffs, and the `CLAUDE.md` exceptions;
  - the-one runner gates: lane children, test-map mode, its own JUnit path, timeouts and skip
    flags;
  - the `runstate` module seam, which avoids a circular import through `mapping.py`.
- **Leg 1 split into three** (format, state and change, then mapping, flakes, status and docs).
- The release is a Flight Director step before the-one's leg.

### 2026-12-17: design review, cycle 2 (Architect)
- **Verdict:** approve with changes. The cycle-1 fixes were confirmed against the code.
- **High findings, folded in:**
  - begin-time capture must include the discovered test set, or mapping and tier hashes race
    the tree;
  - public diffs could leak secrets in ordinary edited files. A content scan was added, the deny
    list now covers every changed file, and withheld files are counted without their names.
- **Medium findings, folded in:**
  - `dbug begin` became its own subcommand;
  - the state file has a schema, is untrusted, falls back on a missing or stale file, and
    writes nothing to `changes/` at begin;
  - one shared status function serves the CLI and MCP, keeping the schema at `status/1` with
    `results` added;
  - the red-first flag is stored at record time instead of discovering the base tree at status
    time.
- **Low findings, folded in:** each leg's ownership and dependencies, begin gated on the
  runner's skip flags, cleanup when begin is killed, and both fingerprints kept when the tree
  changes during a run.
- **Docs:** each leg updates the docs for what it changes. No separate docs leg.
- **This was the second and final design-review cycle.** No high issue remains open.

---

## Leg Progress
