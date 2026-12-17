"""Flaky-test side experiment on the cached real-CI-failure data.  No network, no test runs.
usage: python -I flaky.py <cases_dir> <scored_dir> <content.json>   (prints markdown tables)"""
import json, math, pickle, sys, datetime as dt
from collections import Counter, defaultdict
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score

CD, SD, CONTENT = sys.argv[1:4]
REPOS = ["nextjs", "grafana", "discourse"]
DAY = 86400.0
HALF = 14 * DAY      # decay half-life
M = 2.0              # prior strength (pseudo-events)
rng = np.random.default_rng(0)

# ------------------------------------------------------------------ events
EV = {}
for k in REPOS:
    P = json.load(open(f"{CD}/{k}.cases.json"))["pairs"]
    rows = []
    for p in P:
        rows.append(dict(repo=k, t=p["t"], ts=p["tfirst"], sha=p["sha"], b=tuple(p["b"]),
                         rerun=bool(p["flaky"]),
                         broad=bool(p["flaky"] or p["mainb"] or p["crosspr"] or p.get("later") == "pass_unchanged")))
    rows.sort(key=lambda r: r["ts"])
    EV[k] = rows

def hdr(s): print(f"\n{s}\n")
def pct(x): return f"{100*x:.1f}%"

def auc(y, s):
    y = np.asarray(y); s = np.asarray(s)
    if y.min() == y.max(): return float("nan")
    return roc_auc_score(y, s)

def cluster_auc(y, s, groups, n=400):
    """AUC with a bootstrap over distinct test files (clusters)"""
    y = np.asarray(y); s = np.asarray(s); g = np.asarray(groups)
    a = auc(y, s)
    ug = np.unique(g)
    idx = {u: np.flatnonzero(g == u) for u in ug}
    bs = []
    for _ in range(n):
        pick = rng.choice(ug, len(ug))
        ii = np.concatenate([idx[u] for u in pick])
        if y[ii].min() != y[ii].max(): bs.append(roc_auc_score(y[ii], s[ii]))
    lo, hi = (np.percentile(bs, [2.5, 97.5]) if bs else (float("nan"),) * 2)
    return a, lo, hi

def prec_top(y, s, frac):
    y = np.asarray(y); s = np.asarray(s)
    k = max(1, int(round(frac * len(y))))
    o = np.argsort(-s, kind="stable")[:k]
    return y[o].mean()

# ------------------------------------------------------------------ Q0: counts
hdr("## Event counts")
print("| repo | failure events (sha,test) | distinct tests | window | rerun-flaky | broad-flaky | filter-survivors |")
print("|---|---|---|---|---|---|---|")
for k in REPOS:
    r = EV[k]
    w = f"{dt.datetime.fromtimestamp(r[0]['ts']):%m-%d} to {dt.datetime.fromtimestamp(r[-1]['ts']):%m-%d}"
    print(f"| {k} | {len(r)} | {len({x['t'] for x in r})} | {w} | {sum(x['rerun'] for x in r)} ({pct(np.mean([x['rerun'] for x in r]))}) | {sum(x['broad'] for x in r)} ({pct(np.mean([x['broad'] for x in r]))}) | {sum(not x['broad'] for x in r)} |")

# ------------------------------------------------------------------ Q1
def hist_scores(train, queries, label, tref=None):
    """decayed per-test flake rate from `train` events.  tref None: decay to each query's own time, using only
    train events at least 1 day before it (online); else decay to tref (static split)."""
    by = defaultdict(list)
    for e in train: by[e["t"]].append(e)
    out = []
    for q in queries:
        tr = q["ts"] - DAY if tref is None else tref
        ev = [e for e in train if e["ts"] <= tr] if tref is None else train
        # prior = global rate among usable events
        prior = np.mean([e[label] for e in ev]) if ev else 0.5
        hs = [e for e in by.get(q["t"], []) if (tref is not None or e["ts"] <= tr)]
        w = [0.5 ** ((tr - e["ts"]) / HALF) for e in hs]
        f = sum(wi * e[label] for wi, e in zip(w, hs)); n = sum(w)
        out.append(((f + M * prior) / (n + M), n, len(hs)))
    return out

def q1(label):
    hdr(f"### Label = {label}")
    print("| setting | repo | N test events (tests) | base rate | AUC rate [95% CI] | AUC rate, seen tests only (N) | prec@top10% rate | prec@top10% failure-count | base rate seen |")
    print("|---|---|---|---|---|---|---|---|---|")
    pooled = {"split": [], "online": []}
    for k in REPOS + ["pooled"]:
        for mode in ("split", "online"):
            if k == "pooled":
                y, s, g, n_, seen = zip(*pooled[mode]) if pooled[mode] else ([],) * 5
                y, s, g, n_, seen = map(np.array, (y, s, g, n_, seen))
                nm = "pooled"
            else:
                R = EV[k]
                cut = R[int(0.6 * len(R))]["ts"]
                train = [e for e in R if e["ts"] < cut]; test = [e for e in R if e["ts"] >= cut]
                if mode == "split":
                    hs = hist_scores(train, test, label, tref=cut)
                else:
                    hs = hist_scores(R, test, label)
                y = np.array([e[label] for e in test]); s = np.array([h[0] for h in hs])
                n_ = np.array([h[1] for h in hs]); seen = np.array([h[2] > 0 for h in hs])
                g = np.array([k + e["t"] for e in test])
                pooled[mode] += list(zip(y, s, g, n_, seen))
                nm = k
            a, lo, hi = cluster_auc(y, s, g)
            a2 = auc(y[seen], s[seen]) if seen.sum() > 5 else float("nan")
            # failure-count baseline (decayed count only)
            pc = prec_top(y, s, 0.1); pn = prec_top(y, n_, 0.1)
            print(f"| {mode} | {nm} | {len(y)} ({len(set(g))}) | {pct(y.mean())} | {a:.3f} [{lo:.3f}, {hi:.3f}] | {a2:.3f} ({int(seen.sum())}) | {pct(pc)} | {pct(pn)} | {pct(y[seen].mean()) if seen.sum() else 'n/a'} |")
    # count-only AUC for context
q1("rerun"); q1("broad")

# ------------------------------------------------------------------ Q2
CT = json.load(open(CONTENT))
FN = ["sleep", "timeout", "retry", "anim", "net", "clock", "random", "shared", "order", "skip", "browser", "lines", "ntests"]
def fvec(k, t):
    c = CT[k].get(t)
    if c is None: return None
    return [math.log1p(c[f]) for f in FN]
def dataset(label):
    X, y, rep, tt, ts = [], [], [], [], []
    for k in REPOS:
        R = EV[k]; cut = R[int(0.6 * len(R))]["ts"]
        for e in R:
            v = fvec(k, e["t"])
            if v is None: continue
            X.append(v); y.append(e[label]); rep.append(k); tt.append(k + e["t"]); ts.append(e["ts"] >= cut)
    return np.array(X), np.array(y, int), np.array(rep), np.array(tt), np.array(ts)
def fit(X, y, C=0.3):
    mu, sd = X.mean(0), X.std(0) + 1e-9
    m = LogisticRegression(C=C, max_iter=2000, class_weight=None).fit((X - mu) / sd, y)
    return lambda Z: m.predict_proba((Z - mu) / sd)[:, 1], m, mu, sd
def kw(X): return X[:, :4].sum(1)   # keyword score: sleep+timeout+retry+anim (log counts)

hdr("## Q2 code features")
for label in ("rerun", "broad"):
    X, y, rep, tt, late = dataset(label)
    hdr(f"### Label = {label} (events with test content: N={len(y)}, tests={len(set(tt))}, base {pct(y.mean())})")
    print("| evaluation | train N | test N (tests) | test base rate | AUC LR [95% CI] | AUC keyword score |")
    print("|---|---|---|---|---|---|")
    def row(name, tr, te):
        f, *_ = fit(X[tr], y[tr]); s = f(X[te])
        a, lo, hi = cluster_auc(y[te], s, tt[te])
        print(f"| {name} | {tr.sum()} | {te.sum()} ({len(set(tt[te]))}) | {pct(y[te].mean())} | {a:.3f} [{lo:.3f}, {hi:.3f}] | {auc(y[te], kw(X[te])):.3f} |")
    row("time split (first 60% to last 40%), all repos pooled", ~late, late)
    seen = set(tt[~late]); unseen = late & np.array([t not in seen for t in tt])
    row("time split, last-40% events of tests never seen in first 60%", ~late, unseen)
    for k in REPOS:
        row(f"leave-one-repo-out: train on others, test on {k}", rep != k, rep == k)
    # grouped CV by test
    ug = np.unique(tt); fold = {u: i % 5 for i, u in enumerate(rng.permutation(ug))}
    fo = np.array([fold[t] for t in tt]); s = np.zeros(len(y))
    for i in range(5):
        f, *_ = fit(X[fo != i], y[fo != i]); s[fo == i] = f(X[fo == i])
    a, lo, hi = cluster_auc(y, s, tt)
    print(f"| 5-fold CV grouped by test file (all events) | ~{int(0.8*len(y))} | {len(y)} ({len(ug)}) | {pct(y.mean())} | {a:.3f} [{lo:.3f}, {hi:.3f}] | {auc(y, kw(X)):.3f} |")
    # per-feature AUC and pooled coefficients
    f, m, mu, sd = fit(X, y)
    print("\nStandardized LR coefficients (all data) and single-feature AUC:\n")
    print("| feature | coef | single-feature AUC |\n|---|---|---|")
    for i in np.argsort(-np.abs(m.coef_[0])):
        print(f"| {FN[i]} | {m.coef_[0][i]:+.2f} | {auc(y, X[:, i]):.3f} |")
    print("\nLOO-repo coefficient sign agreement (coef per fit):\n")
    print("| feature | " + " | ".join(f"w/o {k}" for k in REPOS) + " |\n|---|" + "---|" * 3)
    cs = [fit(X[rep != k], y[rep != k])[1].coef_[0] for k in REPOS]
    for i in np.argsort(-np.abs(m.coef_[0]))[:6]:
        print(f"| {FN[i]} | " + " | ".join(f"{c[i]:+.2f}" for c in cs) + " |")

# ------------------------------------------------------------------ Q3
hdr("## Q3 re-ranking")
BUD = [("1%", ("pct", 1)), ("5%", ("pct", 5)), ("10%", ("pct", 10)), ("@25", ("abs", 25))]
def kof(b, N): return b[1] if b[0] == "abs" else max(1, math.ceil(b[1] / 100 * N))
# code-model priors, leave-one-repo-out (broad label), fitted on the other two repos' events
Xb, yb, repb, ttb, _ = dataset("broad")
codeprior = {}
for k in REPOS:
    f, *_ = fit(Xb[repb != k], yb[repb != k])
    for t in CT[k]:
        codeprior[(k, t)] = float(f(np.array([fvec(k, t)]))[0])
allcases = {}
for k in REPOS:
    d = json.load(open(f"{SD}/{k}.scored.json"))["cases"]
    full = pickle.load(open(f"{SD}/{k}.scored.json.full.pkl", "rb"))
    allcases[k] = (d, full)
flakyset = {k: defaultdict(lambda: defaultdict(set)) for k in REPOS}   # sha -> label -> tests
for k in REPOS:
    for e in EV[k]:
        if e["broad"]: flakyset[k][e["sha"]]["broad"].add(e["t"])
        if e["rerun"]: flakyset[k][e["sha"]]["rerun"].add(e["t"])

def hist_p(k, D, paths, mode, label="broad"):
    """P(flaky) per path using only events at least 1 day before the merge-base date D"""
    ev = [e for e in EV[k] if e["ts"] <= D - DAY]
    by = defaultdict(list)
    for e in ev: by[e["t"]].append(e)
    prior = np.mean([e[label] for e in ev]) if ev else 0.5
    p = np.empty(len(paths)); nh = 0
    for i, t in enumerate(paths):
        pr = prior if mode in ("hist", "hist1s") else codeprior.get((k, t), prior)
        if mode == "code": p[i] = pr; continue
        hs = by.get(t, [])
        if hs: nh += 1
        w = [0.5 ** ((D - DAY - e["ts"]) / HALF) for e in hs]
        f = sum(wi * e[label] for wi, e in zip(w, hs)); n = sum(w)
        p[i] = (f + M * pr) / (n + M)
    if mode == "hist1s": p = np.maximum(p, prior)   # one-sided: only penalize tests flakier than the base rate
    return p, len(ev), nh

def final_ranks(score, tie):
    o = np.lexsort((tie, -score)); r = np.empty(len(score), int); r[o] = np.arange(1, len(score) + 1); return r

VAR = [("SP", "f_SP"), ("F-ALL", "f_FALL")]
MODES = [("hist", "history"), ("hist1s", "history, one-sided"), ("hist+code", "history, code prior"), ("code", "code only")]
GAMMA = [0.5, 1, 3]
res = []   # per case
check = 0
for k in REPOS:
    d, full = allcases[k]
    for c in d:
        F = full[c["sha"]]; paths = F["paths"]; N = len(paths); pos = {p: i for i, p in enumerate(paths)}
        D = dt.datetime.fromisoformat(c["mb_date"]).timestamp()
        rec = dict(k=k, c=c, N=N, rk={}, flk={})
        fl = {lab: {pos[t] for t in flakyset[k][c["sha"]][lab] if t in pos} for lab in ("broad", "rerun")}
        rec["flaky_idx"] = fl
        for vn, vk in VAR:
            base = F[vk]; rel = 1.0 / (60.0 + base)
            r0 = final_ranks(rel, F["tiekey"])
            if vn == "SP":
                check += sum(1 for t in c["tests"] if r0[pos[t["t"]]] == t["ranks"]["SP"]) ; rec.setdefault("chk", 0)
            rec["rk"][(vn, "before")] = r0
            for mk, mn in MODES:
                p, nev, nh = hist_p(k, D, paths, mk)
                rec["nev"] = nev
                for g in GAMMA:
                    rec["rk"][(vn, mk, g)] = final_ranks(rel * (1 - p) ** g, F["tiekey"])
        res.append(rec)
ntest_sp = sum(len(r["c"]["tests"]) for r in res)
print(f"(sanity: recomputed SP ranks equal the stored SP ranks for {check} of {ntest_sp} failing tests)")

def view(rs, confirmed):
    out = []
    for r in rs:
        ts = [t for t in r["c"]["tests"] if (t["confirm"] if confirmed else True)]
        if ts: out.append((r, ts))
    return out
def hit(r, ts, key, b):
    k = kof(b, r["N"]); pos = {t: i for i, t in enumerate(allcases[r["k"]][1][r["c"]["sha"]]["paths"])}
    return 1.0 if min(r["rk"][key][pos[t["t"]]] for t in ts) <= k else 0.0
def bootdiff(v, ka, kb, b, n=1000):
    d = np.array([hit(r, ts, ka, b) - hit(r, ts, kb, b) for r, ts in v])
    bs = [d[rng.integers(0, len(d), len(d))].mean() for _ in range(n)]
    return d.mean(), np.percentile(bs, 2.5), np.percentile(bs, 97.5)

def recall_tables(rs, name):
    for confirmed in (True, False):
        v = view(rs, confirmed)
        hdr(f"### {name}: change-level recall, {'confirmed' if confirmed else 'all filtered'} cases (N={len(v)} cases)")
        for vn, _ in VAR:
            keys = [(vn, "before")] + [(vn, m, g) for m, _ in MODES for g in GAMMA]
            lab = lambda kk: "before" if len(kk) == 2 else f"{dict(MODES)[kk[1]]}, g={kk[2]}"
            print(f"\n{vn} base ranking; cells: recall (paired diff vs before [95% CI])\n")
            print("| variant | " + " | ".join(b[0] for b in BUD) + " |\n|---|" + "---|" * len(BUD))
            for kk in keys:
                cells = []
                for bn, b in BUD:
                    rec = np.mean([hit(r, ts, kk, b) for r, ts in v])
                    if len(kk) == 2: cells.append(pct(rec))
                    else:
                        e, lo, hi = bootdiff(v, kk, (vn, "before"), b)
                        cells.append(f"{pct(rec)} ({100*e:+.1f} [{100*lo:+.1f}, {100*hi:+.1f}])")
                print(f"| {lab(kk)} | " + " | ".join(cells) + " |")
recall_tables(res, "all cases")
late = [r for r in res if r["nev"] >= 100]
hdr(f"Cases whose history (events >=1 day before merge base) has at least 100 events: {len(late)} of {len(res)}")
recall_tables(late, "cases with history >=100 events")

hdr("### Known-flaky failures inside the top of the ranking")
print("Known-flaky pairs = this case's failing commit's (sha,test) pairs removed by the flake filters (broad) or only the re-run-pass subset (strict), restricted to tests in the case universe. Cells: total known-flaky pairs in the top k over all cases, before -> after (gamma=3).\n")
for lab, ln in (("broad", "broad filters"), ("rerun", "re-run pass only")):
    tot = sum(len(r["flaky_idx"][lab]) for r in res)
    ncase = sum(1 for r in res if r["flaky_idx"][lab])
    print(f"\n{ln}: {tot} pairs in {ncase} of {len(res)} cases\n")
    print("| ranking | variant | " + " | ".join(b[0] for b in BUD) + " |\n|---|---|" + "---|" * len(BUD))
    for vn, _ in VAR:
        for kk, nm in [((vn, "before"), "before")] + [((vn, m, 3), f"{mn}, g=3") for m, mn in MODES]:
            cells = []
            for bn, b in BUD:
                cells.append(str(sum(sum(1 for i in r["flaky_idx"][lab] if r["rk"][kk][i] <= kof(b, r["N"])) for r in res)))
            print(f"| {vn} | {nm} | " + " | ".join(cells) + " |")
