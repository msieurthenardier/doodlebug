#!/usr/bin/env python3
"""Real-failure tables with VDB-default.  usage: python -I agg_real.py <scored_vdb_dir>
Imports the real-failure study's aggregate.py (copied unchanged as aggregate_rf.py) for case views, recall and bootstrap."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import aggregate_rf as A  # noqa: E402

COLS = [("SP", "SP"), ("EMB", "Qwen"), ("EMBg", "granite"), ("VDB", "VDB-default"), ("VDBb", "VDB-B"),
        ("F_VDB_SP", "RRF(VDB-default,SP)"), ("F_VDBb_SP", "RRF(VDB-B,SP)"), ("F_EMB_SP", "RRF(Qwen,SP)"),
        ("F_EMBg_SP", "RRF(granite,SP)"), ("RANDOM", "RANDOM")]
BUDS = [("1%", ("pct", 1)), ("5%", ("pct", 5)), ("10%", ("pct", 10)), ("25%", ("pct", 25)), ("@25", ("abs", 25)),
        ("@100", ("abs", 100))]
data = A.load()


def tab(title, v, fn=A.change_recall):
    print(f"\n{title}\n")
    print("| budget | " + " | ".join(n for _, n in COLS) + " |")
    print("|---" * (len(COLS) + 1) + "|")
    for bn, b in BUDS:
        print(f"| {bn} | " + " | ".join(A.pct(fn(v, m, b)) for m, _ in COLS) + " |")


for setname, conf in (("filtered", False), ("confirmed", True)):
    pooled = []
    for key, name, _ in A.REPOS:
        if key in data:
            v = A.view(data[key], conf)
            pooled += v
            tab(f"### {name}, {setname} set, N = {len(v)} cases: change-level recall", v)
    print(f"\n## Pooled, {setname} set, N = {len(pooled)} cases, {sum(len(ts) for _, ts in pooled)} failing tests")
    tab("### Pooled change-level recall", pooled)
    tab("### Pooled test-level recall", pooled, A.test_recall)
    print("\n### Paired differences in change-level recall, percentage points, 95% case-bootstrap interval\n")
    print("| A - B | " + " | ".join(n for n, _ in BUDS) + " |")
    print("|---" * (len(BUDS) + 1) + "|")
    lab = dict(COLS)
    for a, b_ in [("VDB", "SP"), ("VDB", "EMBg"), ("VDB", "EMB"), ("VDBb", "SP"), ("VDBb", "VDB"), ("F_VDB_SP", "SP"),
                  ("F_VDBb_SP", "SP"), ("VDB", "RANDOM")]:
        cells = []
        for bn, b in BUDS:
            e, lo, hi = A.boot(pooled, a, b_, b)
            cells.append(f"{100 * e:+.1f} [{100 * lo:+.1f}, {100 * hi:+.1f}]")
        print(f"| {lab[a]} - {lab[b_]} | " + " | ".join(cells) + " |")
