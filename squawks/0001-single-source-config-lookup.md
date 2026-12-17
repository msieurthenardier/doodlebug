# Squawk 0001: Single-source the DOODLEBUG_CONFIG lookup

**Status**: completed
**Type**: servicing
**Severity**: routine
**Reported**: 2026-12-14
**Completed**: 2026-12-14

## Report
The config lookup order (`--config`, then `DOODLEBUG_CONFIG`, then the working tree's
`doodlebug.toml`) is implemented twice. A change to the order or the env var in one place would
silently diverge from the other. Raised in Flight 2's debrief (Developer interview).

## Evidence
- `src/doodlebug/config.py:locate` — `env = os.environ.get("DOODLEBUG_CONFIG")`
- `src/doodlebug/engine.py:model_pin` (~line 930) — `explicit = config or os.environ.get("DOODLEBUG_CONFIG")`,
  used when no repository can be opened (`dbug model fetch` outside a repo).

## Corrective Action
Added `config.explicit_path(explicit)` (flag, else `DOODLEBUG_CONFIG`, else None) as the one place
that choice is made. `config.locate` and `engine.model_pin` both call it; `model_pin` also drops
its local `os` import and `Path(...)` re-wrapping. A helper rather than a shared constant keeps the
different fallbacks (error in `locate`, built-in model default in `model_pin`) with their callers.
No behaviour change.

## Verification
`uv run pytest -m "not slow" -q` passes (all tests, including the existing locate-precedence test
and the new `test_model_pin_honours_env_config_outside_a_repository` in tests/test_config.py);
`uv run ruff check .` and `uv run ruff format --check .` clean.

## Sign-Off
**Reviewer**: Reviewer agent (Sonnet), batch review of 0001–0003
**Verdict**: confirmed
**Commit**: `squawk: turnaround 2026-12-14` on `flight/02-index-and-query`
