#!/usr/bin/env python3
"""Filter/count table from build_cases.py outputs.  usage: python -I counts.py <cases_dir>"""
import json
import os
import sys

D = sys.argv[1]
REPOS = [("nextjs", "next.js"), ("grafana", "grafana"), ("discourse", "discourse")]
ROWS = [
    ("window_since", "window (PR runs created on or after)"),
    ("pr_runs_listed", "PR runs of the workflow listed"),
    ("pr_runs_failed", "  of which latest attempt failed"),
    ("pr_runs_jobs_fetched", "runs whose jobs were read (failed or re-run)"),
    ("exp_jobs_failed", "failed expensive-test jobs (all attempts)"),
    ("exp_jobs_failed_log_ok", "  log parsed, failing tests found"),
    ("exp_jobs_failed_log_empty", "  log parsed, no failing test (setup, build, runner loss)"),
    ("exp_jobs_failed_log_mass", "  more than 50 failing tests in the job"),
    ("exp_jobs_failed_log_skipped_mass_run", "  not read: run already over 50 failing tests"),
    ("exp_jobs_failed_log_missing", "  log expired or missing"),
    ("exp_jobs_failed_log_nolog", "  log not fetched"),
    ("main_exp_jobs_failed", "failed expensive-test jobs on the default branch (push runs)"),
    ("shas_with_failing_tests", "PR head commits with failing expensive tests"),
    ("shas_dropped_mass", "  dropped: more than 50 failing tests (infrastructure / wholesale)"),
    ("pairs_total", "(head commit, failing test) pairs in the rest"),
    ("pairs_drop_flaky_rerun", "  dropped: passed on a re-run of the same commit"),
    ("pairs_drop_main_pm1d", "  dropped: also failed on the default branch within 1 day"),
    ("pairs_drop_other_pr_pm1d", "  dropped: also failed in another PR within 1 day"),
    ("pairs_drop_passed_later_without_change", "  dropped: passed on a later push that changed no code and not the test"),
    ("pairs_filtered", "pairs kept (filtered)"),
    ("pairs_confirmed", "  of which confirmed"),
    ("pairs_confirmed_repeat", "    failed on 2+ attempts/runs of the same commit"),
    ("pairs_confirmed_fixed_later", "    passed after a later push that changed code or the test"),
    ("branches_with_filtered_pairs", "PRs with kept pairs"),
    ("cases_drop_base_not_default", "  dropped: PR not against the default branch"),
    ("cases_drop_no_rankable_test", "  dropped: no failing test exists at the merge base"),
    ("case_tests_new_in_pr_dropped", "failing tests added by the PR itself (dropped)"),
    ("case_tests_not_in_repo_dropped", "failing tests from other repositories (dropped)"),
    ("cases", "**cases (one per PR)**"),
    ("cases_confirmed", "**  of which with a confirmed failing test**"),
    ("case_tests", "failing tests in cases"),
    ("case_tests_confirmed", "  confirmed"),
    ("case_tests_modified_by_pr", "  modified by the PR itself"),
    ("cases_no_code_change", "cases whose PR changed no code file (config, lockfiles, assets, tests only)"),
]
data = {}
for k, _ in REPOS:
    p = os.path.join(D, f"{k}.cases.json")
    if os.path.exists(p):
        data[k] = json.load(open(p))["counts"]
ks = [k for k, _ in REPOS if k in data]
print("| step | " + " | ".join(n for k, n in REPOS if k in data) + " |")
print("|---" * (len(ks) + 1) + "|")
for key, label in ROWS:
    vals = [str(data[k].get(key, 0)) for k in ks]
    if all(v == "0" for v in vals):
        continue
    print(f"| {label} | " + " | ".join(vals) + " |")
