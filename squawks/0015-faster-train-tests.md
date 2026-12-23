# Squawk 0015: Faster train tests

**Status**: completed
**Type**: servicing
**Severity**: routine
**Reported**: 2026-12-22
**Completed**: 2026-12-22

## Report
Flight 04 raised the quick tier from 71 s to 113 s. `tests/test_train.py` (19.1 s, 37 tests) runs
a real torch fit on the tiny model in each of six tests (1.3–3.4 s each), and
`tests/test_measure.py` rose from about 6 s to 17 s. The fix:
- share one module- or session-scoped trained-model fixture across the train tests;
- mark the heaviest train and trained-measure runs `slow`;
- aim for a quick tier under about 75 s, with no assertion lost.

From the [Flight 04 debrief](../missions/02-learn-from-test-runs/flights/04-train-and-compare/flight-debrief.md)
(Test Metrics).

## Evidence
- The slowest tests are `test_train.py::test_above_the_minimum_both_models_train...` (3.35 s),
  `test_the_command_prints_the_report_and_writes_the_page` (3.24 s),
  `test_below_the_minimum_only_the_comparison_model_trains` (3.21 s),
  `test_a_digest_that_changed_makes_the_comparison_invalid` (3.02 s) and
  `test_measure.py::test_eval_side_paired_differences_use_only_eval_pairs` (3.05 s).
- The per-file totals come from `--durations=0` on 2026-12-22.

## Corrective Action
- `tests/test_train.py`: the world builder is now a plain function, and a module-scoped
  `shared_run` fixture does one `dbug train --all --html` run that the command test and the
  below-minimum test both read. The fixture holds only text and tuples, so no test can change
  what another sees. The below-minimum test now reads the command's JSON (and checks its `html`
  key) where it used to call `train.train`; its other assertions are unchanged.
- Marked `slow`: the above-minimum and changed-digest train tests (`tests/test_train.py`) and
  `test_eval_side_paired_differences_use_only_eval_pairs` (`tests/test_measure.py`).
- `pyproject.toml`: the `slow` marker's description covers these.
- `README.md` (Development): the comment on `uv run pytest` no longer says every `slow` test
  loads the real model.
- `CLAUDE.md` says the same in two places (Commands, and the note on vectors and the real model)
  and is not changed: editing it needs the owner's approval.

The shared fixture saves one whole run rather than a fit: a fit on the tiny model is about 0.2 s,
and a run's time is mostly encoding and indexing. The three marked tests now run only in the full
and `slow` tiers. These behaviours are now covered only by the `slow` tier: training the
shipped model, `comparison_valid` false in `train`, and the eval-side `trained_minus_stock`
pairing.

## Verification
On one host, `uv run pytest -m "not slow"`:

| | Tests | Time |
|---|---|---|
| Before (recording on, `--durations=60`) | 1,053 executions | 114 s wall |
| Before, second run (recording off, `--durations=0`) | the same | 103 s wall |
| After (recording on, `--durations=25`) | 1,052 passed, 5 deselected | 87.7 s (89 s wall) |

**The target of about 75 s was not reached.** Before the change, train and measure tests together
were about 35 s of 99 s of test time, and only part of that is training or trained measures; the
rest of the quick tier is outside this squawk. No assertion was dropped (the below-minimum test's
`list_models` check now compares the revisions the fixture captured). `uv run pytest -m slow`:
5 passed, including the three moved tests.

## Sign-Off
**Reviewer**: Reviewer agent (Sonnet), independent of the Developer
**Verdict**: confirmed
**Branch**: `squawk/turnaround-2026-12-22`
