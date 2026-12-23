# Squawk 0019: Remove operator paths from tracked files

**Status**: completed
**Type**: defect
**Severity**: routine
**Reported**: 2026-12-23
**Completed**: 2026-12-23

## Report
Ten tracked files contain the operator's machine username or absolute home path. The repository is
public, and `.flightops/FLIGHT_OPERATIONS.md` ("Never leak operator identity") keeps such details out
of artifacts, code and tests. They have been on `main` since Flight 2. Found while checking the Flight 5 commit, which adds none.

- Two stored diffs in `test-records/changes/`.
- The Flight 2 flight log and seven of its leg files.

Reproduce: `git grep -l "$(whoami)"`.

## Evidence
- Stored diffs `e9c51e1c…` and `1c26190b…`, from `568bb0d` (#7), each with a manifest and a record
  that name it by hash. Editing a diff in place would break that hash.
- `missions/02-learn-from-test-runs/flights/02-usable-stored-changes/`: `flight-log.md` and legs
  04, 06, 07, 08, 09, 11 and 12.

Notes for whoever completes it:
- Removing a stored diff means removing its manifest and the record's reference too (a change stores
  both or neither). It also takes those runs' diffs away from `dbug measure` and `dbug train`:
  report any change in the case counts.
- The files stay in git history. Rewriting history is a separate decision for the owner.
- `runstate` withholds secrets from stored diffs but not home paths, so this can happen again. Any
  rule for that is a design decision and not part of this squawk.

## Corrective Action
Removed the machine username and absolute home path from the ten files.

- Eight markdown files: the home-directory prefix became `~/`; the clone path under this
  repository became the repo-relative `workspaces/rec/the-one`. No other text changed.
- The two stored diffs and their two manifests were deleted rather than edited, since editing a
  diff breaks the hash that names it. In the two records that named them, `change` is now `null`
  and a `trace` was added, built from each manifest with `results.build_trace` (changed paths
  only, no content). This is a hand-made shape, not one the recorder writes itself: for a failing
  run it sets `change`, and writes a `trace` only beside a change that stores no manifest
  (`results.record_run`; the "When" bullet for the trace in `docs/interface.md`). The reader
  accepts `change: null` with a `trace`, and it was chosen because it claims nothing untrue.
  `state`, `attempts` (fingerprint, `changed`) and `tests` are unchanged. `stored:
  "over_budget"` was not used because it would be untrue. Why the change is absent is recorded
  only here.

Files touched:
- `missions/02-learn-from-test-runs/flights/02-usable-stored-changes/flight-log.md`
- the same flight's `legs/`: `04-records-and-status.md`, `06-lean-ran.md`, `07-key-budget.md`,
  `08-trace.md`, `09-the-one-target-and-check.md`, `11-exclude-paths.md`, `12-wider-context.md`
- `test-records/branch-flight-02-release-a8780d5a-20261219t150207z-7a0b678b.json`
- `test-records/branch-flight-02-release-a8780d5a-20261219t150212z-2422b8b6.json`
- deleted: `test-records/changes/e9c51e1cc4af3063294f998445f56d45101227b93fbc1b109f972d81fc9b7339.diff`
  and `1c26190be149a533261e8bda51b0f2ffaa5200542304e9f1ae0b7a5395e98ca1.diff`
- deleted: `test-records/changes/23c802fc5ccf03d78cc7e9818af66c2810786f4df81c73e1fae93e82f2fcaaab.json`
  and `e8393089de1f67b3196ac8ca6fe1156b259071be20f52e17caaad6e14a6664e5.json`

Git history still holds the old content; it was not rewritten.

## Verification
- `git grep -l "$(whoami)"`: no matches (exit 1). No match for the encoded forms
  `-home-<username>-` or `%2Fhome%2F<username>`, none in tracked file names, and a recursive grep of
  the working tree (without `.git` and `.venv`) finds none.
- `doodlebug.results.read` reads all 196 records in `test-records/`.
- `dbug status`: 196 records, 0 skipped; changes and manifests have 0 missing, 0 corrupt and
  0 unreferenced files.
- `uv run dbug measure --keyword-only` before and after, on the same records and cache: cases 49
  and 49, keys 7 and 7, scored 49 and 49, eval-side 17 and 17, `cases_digest` identical
  (`532f66de...`). The two `flight/02-release` cases moved from `diff` to `trace`: they have no
  diff query now (diff-ranker cases 14 to 12, keys 6 to 5; diff recall at 10% 0.786 to 0.750),
  and keep their paths query, with the same rank (1). `paths_rescue` went from 35 to 37, and
  coverage `source_present.yes` fell from 14 to 12 (`unknown` 34 to 36). Their two
  diffs are also no longer available to `dbug train`; `train` was not run.

## Sign-Off
**Reviewer**: Reviewer agent (Sonnet), independent of the Developer
**Verdict**: confirmed
**Branch**: `squawk/turnaround-2026-12-23`
