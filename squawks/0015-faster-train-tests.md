# Squawk 0015: Faster train tests

**Status**: open
**Type**: servicing
**Severity**: routine
**Reported**: 2026-12-22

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
