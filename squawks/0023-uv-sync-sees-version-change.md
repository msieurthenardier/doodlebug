# Squawk 0023: Make uv sync notice a version change

**Status**: completed
**Type**: servicing
**Severity**: routine
**Reported**: 2026-12-23
**Completed**: 2026-12-23

## Report
After the version changed to 0.7.0, `uv sync` kept the old package metadata and
`test_installed_metadata_version_matches_module` failed. It needed
`uv sync --reinstall-package doodlebug`. Tell uv to watch the version file (`cache-keys` under
`[tool.uv]`, together with uv's default, `pyproject.toml`).

From the [Flight 05 debrief](../missions/02-learn-from-test-runs/flights/05-switch-and-background/flight-debrief.md).

## Evidence
- `pyproject.toml`: `dynamic = ["version"]`, read from `src/doodlebug/__init__.py`; no `cache-keys`.
- `uv sync` printed only "Audited 61 packages"; the test still saw 0.6.0.

## Corrective Action
Added `[tool.uv] cache-keys` to `pyproject.toml`: `pyproject.toml` and
`src/doodlebug/__init__.py`. A change to the version file now makes `uv sync` rebuild the package.
Setting `cache-keys` replaces uv's default list, so `pyproject.toml` is named again. No source
change; `uv.lock` is unchanged. `CLAUDE.md`, `README.md` and `docs/` do not mention the
`--reinstall-package` workaround (only past flight logs do), so none was edited.

Files touched: `pyproject.toml`.

## Verification
With uv 0.10.0, `__version__` changed temporarily from 0.7.0 to 0.7.999:
- without the keys, `uv sync` printed only "Audited 61 packages" and the installed metadata stayed
  0.7.0 (the defect);
- with the keys, `uv sync` rebuilt the package and the metadata read 0.7.999;
- after restoring the version, `uv sync` rebuilt it and the metadata read 0.7.0; a further
  `uv sync` rebuilt nothing.
`uv.lock` has the same sha256 as before and `uv lock --check` passes. `__init__.py` is unchanged.

## Sign-Off
**Reviewer**: Reviewer agent (Sonnet), independent of the Developer
**Verdict**: confirmed
**Branch**: `squawk/turnaround-2026-12-23`
