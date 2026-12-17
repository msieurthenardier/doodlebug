#!/usr/bin/env python3
"""Tables for the real-CI-failure evaluation.  usage: python -I aggregate.py <scored_dir> > tables.md
Reads <scored_dir>/<key>.scored.json (score.py output, optionally merged with embedding ranks)."""
import json
import math
import os
import random
import statistics
import sys

D = sys.argv[1]
REPOS = [("nextjs", "next.js", "vercel/next.js"), ("grafana", "grafana", "grafana/grafana"),
         ("discourse", "discourse", "discourse/discourse"), ("calcom", "cal.com", "calcom/cal.com")]
BUD = [("1%", ("pct", 1)), ("5%", ("pct", 5)), ("10%", ("pct", 10)), ("25%", ("pct", 25)),
       ("@10", ("abs", 10)), ("@25", ("abs", 25)), ("@50", ("abs", 50)), ("@100", ("abs", 100))]
BASE = [("P2", "P2"), ("S1", "S1"), ("SP", "SP"), ("C2", "C2"), ("FALL", "F-ALL"), ("RANDOM", "RANDOM")]
# embedding rankers (emb_score.py tags), in column order: off-the-shelf Qwen3-Embedding-0.6B (variant B),
# off-the-shelf granite-small-r2 (B), fine-tuned granite-small-r2 (E1, B; trained on pre-window history only)
EMBS = [("EMB", "Qwen"), ("EMBg", "granite"), ("EMBg1", "granite-FT")]


def extra_for(tags):
    out = []
    for t, n in EMBS:
        if t in tags:
            out += [(t, n), (f"F_{t}_SP", f"RRF({n},SP)"), (f"F_{t}_ALL", f"RRF({n},F-ALL)")]
    return out


LBL = dict(BASE + extra_for([e for e, _ in EMBS]))


def kof(b, N):
    kind, v = b
    return v if kind == "abs" else max(1, math.ceil(v / 100 * N))


def load():
    out = {}
    for key, _, _ in REPOS:
        p = os.path.join(D, f"{key}.scored.json")
        if os.path.exists(p):
            out[key] = json.load(open(p))["cases"]
    return out


def view(cases, confirmed):
    """list of (case, tests) for the 'filtered' or the 'confirmed' set"""
    res = []
    for c in cases:
        ts = [t for t in c["tests"] if (t["confirm"] if confirmed else True)]
        if ts:
            res.append((c, ts))
    return res


def case_hit(c, ts, m, b):
    k = kof(b, c["N"])
    if m == "RANDOM":
        return statistics.mean(1.0 if min(t["ranks"]["RANDOM"][d] for t in ts) <= k else 0.0 for d in range(20))
    return 1.0 if min(t["ranks"][m] for t in ts) <= k else 0.0


def test_hits(c, ts, m, b):
    k = kof(b, c["N"])
    if m == "RANDOM":
        return [sum(1 for x in t["ranks"]["RANDOM"] if x <= k) / 20 for t in ts]
    return [1.0 if t["ranks"][m] <= k else 0.0 for t in ts]


def change_recall(v, m, b):
    return statistics.mean(case_hit(c, ts, m, b) for c, ts in v) if v else float("nan")


def test_recall(v, m, b):
    h = [x for c, ts in v for x in test_hits(c, ts, m, b)]
    return statistics.mean(h) if h else float("nan")


def pct(x):
    return "n/a" if x != x else "%.0f%%" % (100 * x) if False else "%.1f%%" % (100 * x)


def methods(v):
    ms = list(BASE)
    tags = {e for e, _ in EMBS if v and all(e in t["ranks"] for c, ts in v for t in ts)}
    if tags:
        ms = ms[:-1] + extra_for(tags) + ms[-1:]
    return ms


def table(title, v, fn):
    ms = methods(v)
    print(f"\n{title}\n")
    print("| budget | " + " | ".join(n for _, n in ms) + " |")
    print("|---" * (len(ms) + 1) + "|")
    for bn, b in BUD:
        print(f"| {bn} | " + " | ".join(pct(fn(v, m, b)) for m, _ in ms) + " |")


def boot(v, ma, mb_, b, n=2000, seed=7):
    rng = random.Random(seed)
    d = [case_hit(c, ts, ma, b) - case_hit(c, ts, mb_, b) for c, ts in v]
    est = statistics.mean(d)
    bs = sorted(statistics.mean(rng.choice(d) for _ in d) for _ in range(n))
    return est, bs[int(0.025 * n)], bs[int(0.975 * n) - 1]


def first_rank_share(v, m):
    vals = []
    for c, ts in v:
        if m == "RANDOM":
            vals.append(statistics.mean(min(t["ranks"]["RANDOM"][d] for t in ts) for d in range(20)) / c["N"])
        else:
            vals.append(min(t["ranks"][m] for t in ts) / c["N"])
    return statistics.median(vals)


def main():
    data = load()
    pooled = {"filtered": [], "confirmed": []}
    for key, name, repo in REPOS:
        if key not in data:
            continue
        cases = data[key]
        for setname, conf in (("filtered", False), ("confirmed", True)):
            v = view(cases, conf)
            pooled[setname] += v
            nt = sum(len(ts) for _, ts in v)
            Ns = [c["N"] for c, _ in v]
            print(f"\n### {name}: {setname} set, N = {len(v)} cases, {nt} failing tests"
                  + (f", suite size at merge base {min(Ns)} to {max(Ns)} (median {statistics.median(Ns):.0f})" if Ns else ""))
            if not v:
                continue
            table("Change-level recall (share of cases with at least one failing test selected):", v, change_recall)
            table("Test-level recall (share of failing tests selected):", v, test_recall)
            ms = methods(v)
            print("\nMedian rank of the best-ranked failing test as a share of the suite: " +
                  ", ".join(f"{n} {100 * first_rank_share(v, m):.1f}%" for m, n in ms))
    for setname in ("filtered", "confirmed"):
        v = pooled[setname]
        nt = sum(len(ts) for _, ts in v)
        print(f"\n### Pooled ({', '.join(n for k, n, _ in REPOS if k in data)}): {setname} set, N = {len(v)} cases, {nt} failing tests")
        if not v:
            continue
        table("Change-level recall:", v, change_recall)
        table("Test-level recall:", v, test_recall)
        ms = methods(v)
        print("\nPaired differences in change-level recall, percentage points, 95% case-bootstrap interval:\n")
        pairs = [("SP", "P2"), ("S1", "P2"), ("FALL", "SP"), ("C2", "SP"), ("FALL", "C2"), ("SP", "RANDOM")]
        for e, _ in EMBS:
            if any(m == e for m, _ in ms):
                pairs += [(e, "SP"), (f"F_{e}_SP", "SP"), (f"F_{e}_ALL", "SP"), (f"F_{e}_ALL", "FALL")]
        print("| A - B | 1% | 5% | 10% | 25% | @25 | @100 |")
        print("|---|---|---|---|---|---|---|")
        for a, b_ in pairs:
            cells = []
            for bn in ("1%", "5%", "10%", "25%", "@25", "@100"):
                b = dict(BUD)[bn]
                e, lo, hi = boot(v, a, b_, b)
                cells.append(f"{100 * e:+.1f} [{100 * lo:+.1f}, {100 * hi:+.1f}]")
            print(f"| {LBL.get(a, a)} - {LBL.get(b_, b_)} | " + " | ".join(cells) + " |")
    # sensitivity subsets (pooled, filtered set)
    allv = pooled["filtered"]
    subsets = [("cases with at least one changed code file", [(c, ts) for c, ts in allv if c["n_code"] > 0]),
               ("failing tests the PR did not modify", [(c, [t for t in ts if not t.get("pr_status")]) for c, ts in allv]),
               ("cases whose commit is not cold for co-change", [(c, ts) for c, ts in allv if not c.get("cold")])]
    for nm, v in subsets:
        v = [(c, ts) for c, ts in v if ts]
        if not v:
            continue
        ms = methods(v)
        print(f"\nPooled filtered set, {nm}: N = {len(v)} cases, {sum(len(ts) for _, ts in v)} tests. Change-level recall:\n")
        print("| budget | " + " | ".join(n for _, n in ms) + " |")
        print("|---" * (len(ms) + 1) + "|")
        for bn in ("5%", "10%", "25%", "@25", "@100"):
            b = dict(BUD)[bn]
            print(f"| {bn} | " + " | ".join(pct(change_recall(v, m, b)) for m, _ in ms) + " |")
    # examples
    print("\n## Examples\n")
    for key, name, repo in REPOS:
        if key not in data:
            continue
        v = [(c, ts) for c, ts in view(data[key], False) if c["n_code"] > 0]
        rng = random.Random(42)
        pick = sorted(rng.sample(v, min(5, len(v))), key=lambda x: x[0].get("pr") or 0)
        ms = [m for m in methods(v) if m[0] != "RANDOM"]
        print(f"\n{name} (5 random cases with a code change, seed 42):\n")
        print("| PR | failing test (rank under each method; N = suite size) | conf. | " + " | ".join(n for _, n in ms) + " |")
        print("|---|---|---|" + "---|" * len(ms))
        for c, ts in pick:
            t = min(ts, key=lambda t: t["ranks"]["SP"])
            link = f"https://github.com/{repo}/pull/{c['pr']}" if c.get("pr") else c["run_url"]
            more = f" (+{len(ts) - 1} more)" if len(ts) > 1 else ""
            print(f"| {link} | `{t['t']}`{more}, N={c['N']} | {'yes' if t['confirm'] else 'no'} | "
                  + " | ".join(str(t["ranks"][m]) for m, _ in ms) + " |")


if __name__ == "__main__":
    main()
