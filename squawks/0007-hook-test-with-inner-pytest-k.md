# Squawk 0007: test the recording hook through a real `pytest -k` session

**Status**: open
**Type**: servicing
**Severity**: routine
**Reported**: 2026-12-18
**Completed**: —

## Report
doodlebug's own recording hook passes `-k`'s deselected cases into the record as `ran.partial`.
The `Recorder` side is tested. The pytest glue is not: no test runs an inner pytest session with
`-k` through `tests/conftest.py` and checks the record it writes. A reviewer raised this in Flight 1
(Mission 02). The Flight 1 debrief confirmed it.

## Evidence
- `tests/conftest.py`, `pytest_deselected`: `self.recorder.deselect([i.nodeid for i in items])`.
  No test drives this.
- `tests/test_recording.py::test_deselected_files_are_partial_and_unknown_selections_are_not_complete`
  calls `Recorder.deselect` directly.
- `test_selection_is_an_allowlist_of_repository_relative_values` checks only how `-k` is parsed.

## Corrective Action
*(written at completion)*

## Verification
*(written at completion)*: one test runs an inner pytest session with `-k` (via `pytester` or a
subprocess, reusing an existing pytest-in-pytest setup in `tests/test_recording.py` if one fits).
The record it writes has `-k` in `run.selection`, the file holding the deselected case in
`ran.partial`, and `complete` not true. Add no more than about 1 s to the suite.
