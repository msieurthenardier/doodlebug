# Squawk 0016: Note the USE_HUB_KERNELS coupling beside the transformers pin

**Status**: open
**Type**: servicing
**Severity**: routine
**Reported**: 2026-12-22

## Report
`semantic.no_hub_kernels()` keeps `dbug train --device cuda` offline by defaulting
`USE_HUB_KERNELS` to `NO`. That relies on transformers' variable name, read at call time in
`integrations/hub_kernels.py::_kernels_enabled`. If an upgrade renames it, the CUDA offline
failure comes back silently, because no automated test runs on CUDA.
- Add a comment beside the transformers pin in `pyproject.toml` saying to re-check the name on
  every bump.
- Add a CPU test that reads transformers' own `_kernels_enabled()` after `no_hub_kernels()` and
  asserts that it returns False. A rename then fails in CI instead of on a GPU.

From the [Flight 04 debrief](../missions/02-learn-from-test-runs/flights/04-train-and-compare/flight-debrief.md)
(recommendation 5).

## Evidence
- `pyproject.toml:16`: "transformers>=5.27,<5.28".
- `src/doodlebug/semantic.py:242`: `def no_hub_kernels`, `os.environ.setdefault("USE_HUB_KERNELS", "NO")`.
- The existing tests check only that the variable is set before `from_pretrained`, not that
  transformers honours it.
