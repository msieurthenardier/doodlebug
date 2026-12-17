#!/usr/bin/env python3
"""Replay-set table: VDB-default next to SP, E0 Qwen (B), E0 granite (B), RANDOM from the embedding rung's own data.
usage: python -I agg_replay.py <embed_out_dir> <vdb_out_dir>   (markdown on stdout)"""
import math
import os
import pickle
import random
import statistics
import sys

ED, VD = sys.argv[1:3]
REPOS = ["the-one", "calcom", "grafana", "discourse", "nextjs", "rust"]
LABEL = {"the-one": "the-one", "calcom": "cal.com", "grafana": "grafana", "discourse": "discourse", "nextjs": "next.js",
         "rust": "rust"}
BUD = [("5%", ("pct", 5)), ("10%", ("pct", 10)), ("@25", ("abs", 25)), ("@100", ("abs", 100))]
RRF_K = 60


def avg_ranks(s):
    n = len(s)
    order = __import__("numpy").argsort(-s, kind="stable")
    np = __import__("numpy")
    ss = s[order]
    chg = np.flatnonzero(ss[1:] != ss[:-1]) + 1
    starts = np.concatenate(([0], chg))
    ends = np.concatenate((chg, [n]))
    r = np.empty(n)
    r[order] = np.repeat((starts + 1 + ends) / 2.0, ends - starts)
    return r


def final_ranks(score, tiekey):
    np = __import__("numpy")
    order = np.lexsort((tiekey, -score))
    r = np.empty(len(score), dtype=np.int32)
    r[order] = np.arange(1, len(score) + 1)
    return r


def finite(sc):
    np = __import__("numpy")
    f = np.isfinite(sc)
    return np.where(f, sc, (sc[f].min() - 1.0) if f.any() else 0.0)


def kof(b, N):
    kind, v = b
    return v if kind == "abs" else max(1, math.ceil(v / 100 * N))


def hit(N, r, b):
    k = kof(b, N)
    if isinstance(r, list):
        return sum(1 for x in r if x <= k) / len(r)
    return 1.0 if r <= k else 0.0


NAMES = [("SP", "SP"), ("E0q", "E0 Qwen"), ("E0g", "E0 granite"), ("VDB", "VDB-default"), ("VDBb", "VDB-B"),
         ("VDB+SP", "RRF(VDB-default,SP)"), ("VDBb+SP", "RRF(VDB-B,SP)"), ("E0q+SP", "RRF(Qwen,SP)"),
         ("E0g+SP", "RRF(granite,SP)"), ("RANDOM", "RANDOM")]
data = {}
for repo in REPOS:
    s1 = pickle.load(open(f"{ED}/s1_{repo}.pkl", "rb"))
    v = pickle.load(open(f"{VD}/vdb_{repo}.pkl", "rb"))
    q = pickle.load(open(f"{ED}/emb_{repo}_e0_qwen.pkl", "rb"))
    g = pickle.load(open(f"{ED}/emb_{repo}_e0_granite.pkl", "rb"))
    cms = []
    for i, c in enumerate(s1["commits"]):
        assert v["commits"][i]["c"] == c["c"] == q["commits"][i]["c"]
        pos = {p: k for k, p in enumerate(c["paths"])}
        rfSP = c["rf"]["SP"].astype(float)
        tie = c["tiekey"]
        sc = dict(E0q=q["commits"][i]["sB"].astype(float), E0g=g["commits"][i]["sB"].astype(float),
                  VDB=finite(v["commits"][i]["sA"]), VDBb=finite(v["commits"][i]["sB"]))
        rk = {}
        for k, s in sc.items():
            rk[k] = final_ranks(s, tie)
            rk[k + "+SP"] = final_ranks(1 / (RRF_K + avg_ranks(s)) + 1 / (RRF_K + rfSP), tie)
        prs = []
        for tp, d in c["pairs"].items():
            j = pos[tp]
            r = {k: int(x[j]) for k, x in rk.items()}
            r["SP"] = d["SP"]
            r["RANDOM"] = d["RANDOM"]
            prs.append(r)
        cms.append(dict(N=c["N"], pairs=prs))
    data[repo] = dict(commits=cms, vdb=v)


def recall(cms, m, b):
    n = h = 0
    for c in cms:
        for r in c["pairs"]:
            n += 1
            h += hit(c["N"], r[m], b)
    return h / n


def pct(x):
    return "%.1f%%" % (100 * x)


def boot(cms, a, bb, b, n=2000, seed=7):
    """commit-level bootstrap of the pooled pair-recall difference (as the rung)"""
    rng = random.Random(seed)
    v = [(sum(hit(c["N"], r[a], b) - hit(c["N"], r[bb], b) for r in c["pairs"]), len(c["pairs"])) for c in cms]
    est = sum(x for x, _ in v) / sum(y for _, y in v)
    bs = []
    for _ in range(n):
        s = [rng.choice(v) for _ in v]
        bs.append(sum(x for x, _ in s) / sum(y for _, y in s))
    bs.sort()
    return est, bs[int(0.025 * n)], bs[int(0.975 * n) - 1]


for bn, b in BUD:
    print(f"\n### Recall of link pairs at {bn} of the suite\n" if bn[0] != "@" else f"\n### Recall of link pairs at {bn} tests\n")
    print("| repo | commits | pairs | " + " | ".join(n for _, n in NAMES) + " |")
    print("|---" * (len(NAMES) + 3) + "|")
    means = {m: [] for m, _ in NAMES}
    for repo in REPOS:
        cms = data[repo]["commits"]
        row = []
        for m, _ in NAMES:
            x = recall(cms, m, b)
            means[m].append(x)
            row.append(pct(x))
        print(f"| {LABEL[repo]} | {len(cms)} | {sum(len(c['pairs']) for c in cms)} | " + " | ".join(row) + " |")
    print("| **mean of 6 repos** | | | " + " | ".join(pct(statistics.mean(means[m])) for m, _ in NAMES) + " |")
print("\n### Paired differences in pair recall at 5% of suite, percentage points, 95% commit-level bootstrap interval\n")
pairs = [("VDB", "SP"), ("VDB", "E0g"), ("VDBb", "VDB"), ("VDB+SP", "SP"), ("VDBb+SP", "SP"), ("E0q+SP", "SP")]
lab = dict(NAMES)
print("| A - B | " + " | ".join(LABEL[r] for r in REPOS) + " |")
print("|---" * (len(REPOS) + 1) + "|")
for a, bb in pairs:
    cells = []
    for repo in REPOS:
        e, lo, hi = boot(data[repo]["commits"], a, bb, ("pct", 5))
        cells.append(f"{100 * e:+.1f} [{100 * lo:+.1f}, {100 * hi:+.1f}]")
    print(f"| {lab[a]} - {lab[bb]} | " + " | ".join(cells) + " |")
print("\n### Index build and query time (CPU, Chroma default model, onnxruntime)\n")
print("| repo | tests (first commit) | corpus build | incremental sync per commit (mean, docs) | query A (median, mean) | "
      "query B (median, mean; pieces) | tests not returned by Chroma (A / B, all queries) |")
print("|---|---|---|---|---|---|---|")
for repo in REPOS:
    cm = data[repo]["vdb"]["commits"]
    n0 = len(pickle.load(open(f"{ED}/s1_{repo}.pkl", "rb"))["commits"][0]["paths"])
    inc = cm[1:]
    print(f"| {LABEL[repo]} | {n0} | {cm[0]['t_sync']:.1f} s ({cm[0]['n_up']} docs) | "
          f"{statistics.mean(x['t_sync'] for x in inc):.2f} s ({statistics.mean(x['n_up'] for x in inc):.1f}) | "
          f"{1000 * statistics.median(x['t_qA'] for x in cm):.0f} ms, {1000 * statistics.mean(x['t_qA'] for x in cm):.0f} ms | "
          f"{1000 * statistics.median(x['t_qB'] for x in cm):.0f} ms, {1000 * statistics.mean(x['t_qB'] for x in cm):.0f} ms ({statistics.mean(x['n_pieces'] for x in cm):.1f}) | "
          f"{sum(x['missA'] for x in cm)} / {sum(x['missB'] for x in cm)} |")
