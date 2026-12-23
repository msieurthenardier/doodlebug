# Squawk 0016: Note the USE_HUB_KERNELS coupling beside the transformers pin

**Status**: completed
**Type**: servicing
**Severity**: routine
**Reported**: 2026-12-22
**Completed**: 2026-12-22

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

## Corrective Action
- `pyproject.toml`: a comment beside the transformers pin names `USE_HUB_KERNELS`, where
  transformers reads it, and what relies on it.
- `tests/test_semantic.py`: `test_transformers_honours_no_hub_kernels` asks transformers' own
  `_kernels_enabled()`: True with the variable unset, False after `semantic.no_hub_kernels()`.

## Verification
The test passes on the CPU in the quick tier. With the variable misspelt in `no_hub_kernels` (a
temporary edit, reverted), it fails.

## Sign-Off
**Reviewer**: Reviewer agent (Sonnet), independent of the Developer
**Verdict**: confirmed
**Branch**: `squawk/turnaround-2026-12-22`
