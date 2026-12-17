#!/usr/bin/env python3
"""Turn replay.py JSON outputs into markdown tables.  usage: python3 -I aggregate_replay.py <outdir> > tables.md"""
import json
import math
import os
import statistics
import sys

OUT = sys.argv[1]
REPOS = [("the-one", "the-one"), ("calcom", "cal.com"), ("grafana", "grafana"), ("discourse", "discourse"),
         ("nextjs", "next.js"), ("rust", "rust")]
ABS = [10, 25, 50, 100]
PCT = [1, 5, 10, 25]
BUD = [("@%d" % a, ("abs", a)) for a in ABS] + [("%d%%" % p, ("pct", p)) for p in PCT]
HS = ["100", "1000", "inf"]
AS = ["0.0", "0.5", "1.0"]
DEF = "1000_0.5"
MAIN = [("P2", "R-P2"), ("S1", "R-S1"), ("S1sw", "R-S1 +subwords"), ("SP", "R-SP (P2+S1)"),
        ("SPsw", "R-SP +subwords"), ("C1_" + DEF, "C1 (H=1000,a=0.5)"), ("C2_" + DEF, "C2 (H=1000,a=0.5)"),
        ("F_" + DEF, "F-ALL (C2+SP)"), ("FALLsw", "F-ALL +subwords"), ("RANDOM", "RANDOM (20 draws)")]


def kof(b, N):
    kind, v = b
    return v if kind == "abs" else max(1, math.ceil(v / 100 * N))


def hit(c, pair, name, b):
    k = kof(b, c["N"])
    r = pair[name]
    if name == "RANDOM":
        return sum(1 for x in r if x <= k) / len(r)
    return 1.0 if r <= k else 0.0


def recall(commits, name, b, pairfilter=None):
    n = h = 0
    for c in commits:
        for p in c["pairs"].values():
            if pairfilter and not pairfilter(c, p):
                continue
            n += 1
            h += hit(c, p, name, b)
    return (h / n if n else float("nan")), n


def pct(x):
    return "n/a" if x != x else "%.1f%%" % (100 * x)


def first_rank(c, name):
    rs = [(sum(p[name]) / len(p[name])) if name == "RANDOM" else p[name] for p in c["pairs"].values()]
    return min(rs)


def mrr(commits, name):
    v = []
    for c in commits:
        if name == "RANDOM":
            v.append(statistics.mean(1.0 / min(p["RANDOM"][d] for p in c["pairs"].values()) for d in range(20)))
        else:
            v.append(1.0 / min(p[name] for p in c["pairs"].values()))
    return statistics.mean(v)


def mean_first_pct(commits, name):
    v = []
    for c in commits:
        if name == "RANDOM":
            f = statistics.mean(min(p["RANDOM"][d] for p in c["pairs"].values()) for d in range(20))
        else:
            f = first_rank(c, name)
        v.append(f / c["N"])
    return statistics.mean(v)


def table(commits, rows, budgets=BUD):
    s = "| ranker | " + " | ".join(b[0] for b in budgets) + " |\n|---|" + "---|" * len(budgets) + "\n"
    for name, label in rows:
        s += "| %s | " % label + " | ".join(pct(recall(commits, name, b[1])[0]) for b in budgets) + " |\n"
    return s


data = {}
for k, _ in REPOS:
    f = os.path.join(OUT, k + ".json")
    if os.path.exists(f):
        data[k] = json.load(open(f))

print("## Per-repo results\n")
summary = {}
best = {}
for k, label in REPOS:
    if k not in data:
        continue
    d = data[k]
    cm = d["commits"]
    meta = d["meta"]
    npairs = sum(len(c["pairs"]) for c in cm)
    Ns = [c["N"] for c in cm]
    print("### %s\n" % label)
    print("- N commits = %d, link pairs = %d%s; expensive tests at parent: mean %.0f (min %d, max %d)" % (
        len(cm), npairs, " (SMALL set, N<100 commits or <300 pairs)" if len(cm) <= 100 or npairs < 300 else "",
        statistics.mean(Ns), min(Ns), max(Ns)))
    st = meta["stat"]
    print("- Training log: first-parent commits from %s (%s%d commits to tip); evaluation window starts %s. "
          "Trained on %d commits with code (%d of them with an expensive test); %d bulk commits (>%d changed files) "
          "excluded, %d shallow-root commits skipped, %d renames tracked by git (exact), %d test renames by basename." % (
              meta["log_first"], "", st["log_commits"], meta["window_first_eval"], st["trained"],
              st["trained_with_tests"], st["bulk_skipped"], meta["bulk_train"], st["roots_skipped"],
              st["renames_applied"], st["test_renames_by_name"]))
    print()
    print("Main rankers (defaults; recall of link pairs):\n")
    print(table(cm, MAIN))
    # grid
    print("Co-change grid (this is tuning on the evaluation set; recall at 5% of suite / at 25 tests; "
          "C2 / F-ALL with that C2):\n")
    print("| H | alpha | C1 5% | C2 5% | F-ALL 5% | C1 @25 | C2 @25 | F-ALL @25 |\n|---|---|---|---|---|---|---|---|")
    b5, b25 = ("pct", 5), ("abs", 25)
    bestc = None
    for h in HS:
        for a in AS:
            key = "%s_%s" % (h, a)
            vals = [recall(cm, pre + key, b)[0] for b in (b5, b25) for pre in ("C1_", "C2_", "F_")]
            print("| %s | %s | " % (h, a) + " | ".join(pct(v) for v in vals) + " |")
            if bestc is None or vals[1] > bestc[0]:
                bestc = (vals[1], key)
    best[k] = bestc[1]
    print("\nBest C2 config at 5%% on this repo (tuned on the evaluation set): H=%s, alpha=%s (C2 %s; "
          "fixed default H=1000, a=0.5 gives %s).\n" % (bestc[1].split("_")[0], bestc[1].split("_")[1], pct(bestc[0]),
                                                      pct(recall(cm, "C2_" + DEF, b5)[0])))
    bk = best[k]
    print(table(cm, [("C2_" + bk, "C2 best config (tuned)"), ("F_" + bk, "F-ALL with best C2 (tuned)")]))
    # sensitivity
    sub = [c for c in cm if c["n_code"] <= 30]
    sp = sum(len(c["pairs"]) for c in sub)
    print("Sensitivity, excluding commits that touch more than 30 code files: N commits = %d, pairs = %d\n" % (
        len(sub), sp))
    print(table(sub, MAIN))
    # learning curve
    print("Learning curve (default C2 / F-ALL with training restricted to the last M months before each commit; "
          "recall at 5% of suite / @25 tests; 'all' = full available history, H=1000):\n")
    print("| history | C2 5% | F-ALL 5% | C2 @25 | F-ALL @25 |\n|---|---|---|---|---|")
    for m in ["1", "3", "6", "12", "24", "all"]:
        c2 = "C2_w%s" % m if m != "all" else "C2_" + DEF
        ff = "F_w%s" % m if m != "all" else "F_" + DEF
        print("| %s | " % (m + " mo" if m != "all" else "all") + " | ".join(
            pct(recall(cm, nm, b)[0]) for b in (b5, b25) for nm in (c2, ff)).replace(" | ", " | ") + " |"
            if False else "| %s | %s | %s | %s | %s |" % (m + " mo" if m != "all" else "all",
                                                       pct(recall(cm, c2, b5)[0]), pct(recall(cm, ff, b5)[0]),
                                                       pct(recall(cm, c2, b25)[0]), pct(recall(cm, ff, b25)[0])))
    print()
    # cold / warm
    cold_pairs = sum(len(c["pairs"]) for c in cm if c["cold"])
    unl = sum(1 for c in cm for p in c["pairs"].values() if p["_unlinked"])
    print("Cold share: commits whose changed code files ALL have no prior co-change with any expensive test: "
          "%d of %d commits, %d of %d pairs (%s). Pairs where no changed code file ever co-changed with that "
          "specific test before ('unlinked'): %d of %d (%s).\n" % (
              sum(1 for c in cm if c["cold"]), len(cm), cold_pairs, npairs, pct(cold_pairs / npairs), unl, npairs,
              pct(unl / npairs)))
    rows = [("P2", "R-P2"), ("S1", "R-S1"), ("SP", "R-SP"), ("C1_" + DEF, "C1"), ("C2_" + DEF, "C2"),
            ("F_" + DEF, "F-ALL"), ("RANDOM", "RANDOM")]
    print("Recall at 5% of suite / @25 by group (cold = commit-cold; warm = other; unlinked = pair never linked):\n")
    print("| ranker | cold 5% | warm 5% | unlinked 5% | linked 5% | cold @25 | warm @25 | unlinked @25 | linked @25 |")
    print("|---|---|---|---|---|---|---|---|---|")
    fl = [lambda c, p: c["cold"], lambda c, p: not c["cold"], lambda c, p: p["_unlinked"],
          lambda c, p: not p["_unlinked"]]
    for nm, lb in rows:
        cells = []
        for b in (b5, b25):
            for f in fl:
                v, n = recall(cm, nm, b, f)
                cells.append(pct(v))
        print("| %s | " % lb + " | ".join(cells) + " |")
    ns = [sum(1 for c in cm for p in c["pairs"].values() if f(c, p)) for f in fl]
    print("\nPairs per group: cold %d, warm %d, unlinked %d, linked %d.\n" % tuple(ns))
    # secondary
    print("Secondary: first link per commit (N=%d commits). MRR of the best-ranked link, and mean position of it "
          "as a share of the suite (lower is better):\n" % len(cm))
    print("| ranker | MRR | mean first rank / N |\n|---|---|---|")
    for nm, lb in MAIN:
        print("| %s | %.3f | %.1f%% |" % (lb, mrr(cm, nm), 100 * mean_first_pct(cm, nm)))
    print()
    # cost
    cs = meta["cost"]
    tq = [c["t"] for c in cm]
    print("Cost: log read %.1fs; co-change state built from the pre-window history in %.2fs (H=1000, %d training "
          "commits before the first evaluation commit) ; update %.3f ms/commit (H=1000), %.3f ms/commit (12-month "
          "window); one default C2 query mean %.2f ms (max %.1f ms); BM25 query (both variants, incl. git diff) mean "
          "%.0f ms; BM25 index build %.1fs for %d test texts; whole online replay incl. all 8 states %.0fs.\n" % (
              cs["log_read_s"], cs["build_before_first_eval_s"]["1000"], st["trained_before_eval"],
              cs["per_update_ms_H1000"], cs["per_update_ms_window12"], 1000 * statistics.mean(t["c2_single"] for t in tq),
              1000 * max(t["c2_single"] for t in tq), 1000 * statistics.mean(t["s1"] for t in tq),
              cs["bm25_build_s"], cs["bm25_docs"], cs["train_loop_total_s"]))
    summary[k] = cm

print("## Cross-repo summary (default configs: H=1000, alpha=0.5; no tuning)\n")
cols = [("P2", "P2"), ("S1", "S1"), ("S1sw", "S1+sw"), ("SP", "SP"), ("C2_" + DEF, "C2"), ("F_" + DEF, "F-ALL"),
        ("FALLsw", "F-ALL+sw"), ("RANDOM", "RANDOM")]
for bl, b in [("5% of suite", ("pct", 5)), ("10% of suite", ("pct", 10)), ("25 tests", ("abs", 25)),
              ("100 tests", ("abs", 100))]:
    print("Recall at %s:\n" % bl)
    print("| repo | commits | pairs | " + " | ".join(c[1] for c in cols) + " | C2 best-tuned | F-ALL best-tuned |")
    print("|---|---|---|" + "---|" * (len(cols) + 2))
    for k, label in REPOS:
        if k not in summary:
            continue
        cm = summary[k]
        n = sum(len(c["pairs"]) for c in cm)
        print("| %s | %d | %d | " % (label, len(cm), n) + " | ".join(pct(recall(cm, c[0], b)[0]) for c in cols)
              + " | %s | %s |" % (pct(recall(cm, "C2_" + best[k], b)[0]), pct(recall(cm, "F_" + best[k], b)[0])))
    print()
print("Best C2 config per repo at 5% (tuned): " + "; ".join(
    "%s H=%s a=%s" % (dict(REPOS)[k], best[k].split("_")[0], best[k].split("_")[1]) for k in best) + "\n")

print("## Learning curve summary (F-ALL / C2 recall at 5% of suite, default config)\n")
print("| repo | 1 mo | 3 mo | 6 mo | 12 mo | 24 mo | all available | history available before first eval commit |")
print("|---|---|---|---|---|---|---|---|")
for k, label in REPOS:
    if k not in summary:
        continue
    cm = summary[k]
    meta = data[k]["meta"]
    cells = []
    for m in ["1", "3", "6", "12", "24"]:
        cells.append("%s / %s" % (pct(recall(cm, "F_w" + m, ("pct", 5))[0]), pct(recall(cm, "C2_w" + m, ("pct", 5))[0])))
    cells.append("%s / %s" % (pct(recall(cm, "F_" + DEF, ("pct", 5))[0]), pct(recall(cm, "C2_" + DEF, ("pct", 5))[0])))
    print("| %s | " % label + " | ".join(cells) + " | log from %s, eval window from %s |" % (
        meta["log_first"], meta["window_first_eval"]))

# ---------------------------------------------------------------- paired bootstrap over commits
import random as _random  # noqa: E402

print("\n## Paired comparisons at 5% of suite (default configs), 95% interval from 2000 commit-level bootstrap resamples\n")
print("Difference in pooled pair recall, percentage points (A minus B). Resampling is over commits, so pairs of the "
      "same commit stay together; it ignores that commits are not independent (overlapping code, rollups).\n")
comps = [("C2_" + DEF, "SP", "C2 - SP"), ("F_" + DEF, "SP", "F-ALL - SP"), ("F_" + DEF, "S1", "F-ALL - S1"),
         ("F_" + DEF, "C2_" + DEF, "F-ALL - C2"), ("SPsw", "SP", "SP+sw - SP")]
print("| repo | " + " | ".join(c[2] for c in comps) + " |")
print("|---|" + "---|" * len(comps))
for k, label in REPOS:
    if k not in summary:
        continue
    cm = summary[k]
    rng = _random.Random(7)
    per = {}
    for a, b, _ in comps:
        per[(a, b)] = [(sum(hit(c, p, a, ("pct", 5)) - hit(c, p, b, ("pct", 5)) for p in c["pairs"].values()),
                        len(c["pairs"])) for c in cm]
    cells = []
    for a, b, _ in comps:
        v = per[(a, b)]
        tot = 100 * sum(x for x, _ in v) / sum(n for _, n in v)
        bs = []
        for _ in range(2000):
            smp = [v[rng.randrange(len(v))] for _ in v]
            bs.append(100 * sum(x for x, _ in smp) / sum(n for _, n in smp))
        bs.sort()
        cells.append("%+.1f [%+.1f, %+.1f]" % (tot, bs[50], bs[1949]))
    print("| %s | " % label + " | ".join(cells) + " |")
