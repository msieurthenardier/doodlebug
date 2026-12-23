# Squawk 0019: Remove operator paths from tracked files

**Status**: open
**Type**: defect
**Severity**: routine
**Reported**: 2026-12-23
**Completed**: —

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
