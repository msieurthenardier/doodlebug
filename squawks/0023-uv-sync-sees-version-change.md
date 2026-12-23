# Squawk 0023: Make uv sync notice a version change

**Status**: open
**Type**: servicing
**Severity**: routine
**Reported**: 2026-12-23
**Completed**: —

## Report
After the version changed to 0.7.0, `uv sync` kept the old package metadata and
`test_installed_metadata_version_matches_module` failed. It needed
`uv sync --reinstall-package doodlebug`. Tell uv to watch the version file (`cache-keys` under
`[tool.uv]`, together with uv's default, `pyproject.toml`).

From the [Flight 05 debrief](../missions/02-learn-from-test-runs/flights/05-switch-and-background/flight-debrief.md).

## Evidence
- `pyproject.toml`: `dynamic = ["version"]`, read from `src/doodlebug/__init__.py`; no `cache-keys`.
- `uv sync` printed only "Audited 61 packages"; the test still saw 0.6.0.
