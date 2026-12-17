#!/usr/bin/env python3
"""Co-change proxy (time-split replay, link-pair recall) vs real failures (test-level recall, filtered set).
Proxy numbers are copied from ../Time split co-change/results.md (per-repo 'Main rankers' tables).
usage: python -I compare.py <aggregate_dir> <scored_dir>"""
import json
import os
import sys

sys.path.insert(0, sys.argv[1])
import aggregate as A  # noqa: E402

COLS = ["@10", "@25", "@50", "@100", "1%", "5%", "10%", "25%"]
PROXY = {
    "grafana": {"P2": [28.0, 37.2, 48.6, 63.4, 14.8, 28.3, 34.8, 51.1], "S1": [34.5, 50.8, 67.1, 82.2, 20.0, 36.9, 48.9, 71.1],
                "SP": [39.1, 53.8, 64.3, 82.5, 22.5, 42.2, 52.6, 67.7], "C2": [30.2, 36.6, 53.5, 71.4, 21.5, 30.5, 36.0, 57.2],
                "FALL": [35.1, 48.3, 67.1, 86.8, 24.3, 37.8, 47.1, 70.8], "RANDOM": [4.3, 11.2, 22.3, 44.5, 1.5, 5.2, 10.3, 25.1]},
    "discourse": {"P2": [33.4, 43.0, 51.5, 60.8, 29.5, 45.8, 55.1, 69.7], "S1": [36.9, 45.9, 53.2, 62.1, 33.4, 49.5, 56.7, 71.3],
                  "SP": [43.3, 55.1, 61.8, 69.2, 38.4, 58.4, 65.0, 76.4], "C2": [35.6, 42.7, 48.7, 56.8, 32.0, 44.7, 52.4, 65.3],
                  "FALL": [41.5, 53.6, 63.9, 71.9, 38.6, 58.0, 67.3, 77.8], "RANDOM": [1.7, 4.0, 7.8, 16.0, 1.1, 5.2, 10.3, 25.5]},
    "nextjs": {"P2": [13.9, 20.6, 26.1, 31.4, 19.2, 31.4, 38.1, 50.6], "S1": [33.5, 41.7, 49.0, 54.8, 40.0, 55.2, 62.7, 75.2],
               "SP": [32.8, 41.6, 47.6, 54.7, 38.7, 54.8, 63.7, 76.1], "C2": [29.9, 34.6, 39.0, 43.6, 33.8, 43.5, 48.5, 58.8],
               "FALL": [35.5, 42.7, 51.6, 57.3, 40.8, 57.3, 64.5, 76.4], "RANDOM": [0.5, 1.2, 2.4, 4.8, 1.0, 4.9, 10.0, 25.3]},
}
NAMES = {"P2": "P2", "S1": "S1", "SP": "SP", "C2": "C2", "FALL": "F-ALL", "RANDOM": "RANDOM"}
A.D = sys.argv[2]
data = A.load()
show = ["5%", "10%", "25%", "@25", "@100"]
for key, name, _ in A.REPOS:
    if key not in data or key not in PROXY:
        continue
    v = A.view(data[key], False)
    print(f"\n{name} (proxy: link pairs from the replay; real: failing tests, filtered set, N = {len(v)} cases / "
          f"{sum(len(t) for _, t in v)} tests)\n")
    print("| method | " + " | ".join(f"{b} proxy | {b} real" for b in show) + " |")
    print("|---" * (2 * len(show) + 1) + "|")
    order_p, order_r = {}, {}
    for m in ["P2", "S1", "SP", "C2", "FALL", "RANDOM"]:
        cells = []
        for b in show:
            p = PROXY[key][m][COLS.index(b)]
            r = 100 * A.test_recall(v, m, dict(A.BUD)[b])
            cells.append(f"{p:.1f}% | {r:.1f}%")
            if b == "10%":
                order_p[m], order_r[m] = p, r
        print(f"| {NAMES[m]} | " + " | ".join(cells) + " |")
    op = " > ".join(NAMES[m] for m in sorted(order_p, key=lambda m: -order_p[m]))
    orr = " > ".join(NAMES[m] for m in sorted(order_r, key=lambda m: -order_r[m]))
    print(f"\nOrder at 10% of suite: proxy {op}; real {orr}.")
