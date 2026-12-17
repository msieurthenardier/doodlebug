#!/usr/bin/env python3
"""Aggregate the embedding rung: recall tables, fusions with the replay's SP and F-ALL, what meaning adds,
paired bootstrap against SP, costs.  usage: python aggregate.py > tables.md"""
import json
import math
import os
import pickle
import random
import statistics

import numpy as np

from common import LABEL, OUTD, REPOS

RRF_K = 60
ABS = [10, 25, 50, 100]
PCT = [1, 5, 10, 25]
BUD = [("@%d" % a, ("abs", a)) for a in ABS] + [("%d%%" % p, ("pct", p)) for p in PCT]
B5, B10 = ("pct", 5), ("pct", 10)
E0M = ["granite", "coderank", "qwen"]
E1M = ["granite", "qwen"]
MNAME = {"granite": "granite-small-r2", "coderank": "CodeRankEmbed", "qwen": "Qwen3-Emb-0.6B"}


def avg_ranks(s):
    n = len(s)
    order = np.argsort(-s, kind="stable")
    ss = s[order]
    chg = np.flatnonzero(ss[1:] != ss[:-1]) + 1
    starts = np.concatenate(([0], chg))
    ends = np.concatenate((chg, [n]))
    r = np.empty(n)
    r[order] = np.repeat((starts + 1 + ends) / 2.0, ends - starts)
    return r


def final_ranks(score, tiekey):
    order = np.lexsort((tiekey, -score))
    r = np.empty(len(score), dtype=np.int32)
    r[order] = np.arange(1, len(score) + 1)
    return r


def rrf(*rs):
    return sum(1.0 / (RRF_K + r) for r in rs)


def kof(b, N):
    kind, v = b
    return v if kind == "abs" else max(1, math.ceil(v / 100 * N))


def hit(N, r, b):
    k = kof(b, N)
    if isinstance(r, list):
        return sum(1 for x in r if x <= k) / len(r)
    return 1.0 if r <= k else 0.0


def pct(x):
    return "n/a" if x != x else "%.1f%%" % (100 * x)


# ---------------------------------------------------------------- load
data = {}
for repo in REPOS:
    f = f"{OUTD}/s1_{repo}.pkl"
    if not os.path.exists(f):
        continue
    s1 = pickle.load(open(f, "rb"))
    commits = []
    for c in s1["commits"]:
        pos = {p: k for k, p in enumerate(c["paths"])}
        prs = []
        for tp, d in c["pairs"].items():
            prs.append(dict(test=tp, k=pos[tp], r=dict(SP=d["SP"], S1=d["S1"], P2=d["P2"], C2=d["C2_1000_0.5"],
                                                         FALL=d["F_1000_0.5"], RANDOM=d["RANDOM"])))
        commits.append(dict(c=c["c"], N=c["N"], pairs=prs, tiekey=c["tiekey"], rfSP=c["rf"]["SP"].astype(float),
                            rfFALL=c["rf"]["FALL"].astype(float), n_code=len(c["code"])))
    emb = {}
    for tag in [f"e0_{m}" for m in E0M] + [f"e1_{m}" for m in E1M]:
        ef = f"{OUTD}/emb_{repo}_{tag}.pkl"
        if os.path.exists(ef):
            e = pickle.load(open(ef, "rb"))
            assert [x["c"] for x in e["commits"]] == [c["c"] for c in commits]
            emb[tag] = e
    for c_i, c in enumerate(commits):
        for tag, e in emb.items():
            for v in ("A", "B"):
                s = e["commits"][c_i]["s" + v].astype(float)
                af = avg_ranks(s)
                name = f"{tag}{v}"
                rk = final_ranks(s, c["tiekey"])
                rsp = final_ranks(rrf(af, c["rfSP"]), c["tiekey"])
                rfa = final_ranks(rrf(af, c["rfFALL"]), c["tiekey"])
                for p in c["pairs"]:
                    p["r"][name] = int(rk[p["k"]])
                    p["r"][name + "+SP"] = int(rsp[p["k"]])
                    p["r"][name + "+FALL"] = int(rfa[p["k"]])
        del c["rfSP"], c["rfFALL"], c["tiekey"]
    data[repo] = dict(commits=commits, emb=emb)


def recall(commits, name, b, filt=None):
    n = h = 0
    for c in commits:
        for p in c["pairs"]:
            if filt and not filt(c, p):
                continue
            if name not in p["r"]:
                return float("nan"), 0
            n += 1
            h += hit(c["N"], p["r"][name], b)
    return (h / n if n else float("nan")), n


def avail(name):
    return [r for r in data if all(name in p["r"] for c in data[r]["commits"] for p in c["pairs"])]


# ---------------------------------------------------------------- choose variants (on the evaluation set: flagged)
def mean5(name):
    rs = avail(name)
    return statistics.mean(recall(data[r]["commits"], name, B5)[0] for r in rs) if rs else float("nan"), len(rs)


choice = {}
for stage, ms in (("e0", E0M), ("e1", E1M)):
    for m in ms:
        cands = [(mean5(f"{stage}_{m}{v}")[0], v) for v in ("A", "B") if mean5(f"{stage}_{m}{v}")[1]]
        if cands:
            choice[f"{stage}_{m}"] = max(cands)[1]
best = {}
for stage, ms in (("e0", E0M), ("e1", E1M)):
    cands = [(mean5(f"{stage}_{m}{choice[f'{stage}_{m}']}")[0], f"{stage}_{m}{choice[f'{stage}_{m}']}")
             for m in ms if f"{stage}_{m}" in choice]
    if cands:
        best[stage] = max(cands)[1]


def lab(name):
    base = name.split("+")[0]
    st, rest = base.split("_", 1)
    m, v = rest[:-1], rest[-1]
    s = f"{st.upper()}-{MNAME[m]}-{v}"
    if name.endswith("+SP"):
        s += " + SP"
    elif name.endswith("+FALL"):
        s += " + F-ALL"
    return s


REF = [("SP", "SP (P2+S1)"), ("S1", "S1 (BM25)"), ("C2", "C2"), ("FALL", "F-ALL (C2+SP)"),
       ("RANDOM", "RANDOM (20 draws)")]


def table(commits, rows, budgets=BUD):
    s = "| ranker | " + " | ".join(b[0] for b in budgets) + " |\n|---|" + "---|" * len(budgets) + "\n"
    for name, label in rows:
        s += "| %s | " % label + " | ".join(pct(recall(commits, name, b[1])[0]) for b in budgets) + " |\n"
    return s


out = []
P = out.append
P("Variant chosen per model (higher mean recall at 5% of suite over the repos it ran on; chosen on the evaluation "
  "set): " + ", ".join(f"{k} -> {v}" for k, v in choice.items()) + ". Best E0: %s; best E1: %s.\n" % (
      lab(best["e0"]) if "e0" in best else "n/a", lab(best["e1"]) if "e1" in best else "n/a"))

# ---------------------------------------------------------------- cross-repo summary
summary_cols = [("SP", "SP"), ("FALL", "F-ALL"), ("C2", "C2"), ("RANDOM", "RANDOM")]
for m in E0M:
    if f"e0_{m}" in choice:
        summary_cols.append((f"e0_{m}{choice[f'e0_{m}']}", f"E0 {MNAME[m]}"))
if "e0" in best:
    summary_cols += [(best["e0"] + "+SP", "E0best+SP"), (best["e0"] + "+FALL", "E0best+F-ALL")]
for m in E1M:
    if f"e1_{m}" in choice:
        summary_cols.append((f"e1_{m}{choice[f'e1_{m}']}", f"E1 {MNAME[m]}"))
if "e1" in best:
    summary_cols += [(best["e1"] + "+SP", "E1best+SP"), (best["e1"] + "+FALL", "E1best+F-ALL")]
SUMMARY = {}
for b, bl in ((B5, "5%"), (B10, "10%")):
    P(f"\n### Recall at {bl} of suite\n")
    P("| repo | commits | pairs | " + " | ".join(c[1] for c in summary_cols) + " |")
    P("|---|---|---|" + "---|" * len(summary_cols))
    for repo in data:
        cm = data[repo]["commits"]
        npairs = sum(len(c["pairs"]) for c in cm)
        cells = []
        for name, cl in summary_cols:
            v = recall(cm, name, b)[0]
            cells.append(pct(v))
            SUMMARY.setdefault(bl, {}).setdefault(repo, {})[cl] = v
        P(f"| {LABEL[repo]} | {len(cm)} | {npairs} | " + " | ".join(cells) + " |")

# ---------------------------------------------------------------- query variants
P("\n### Query variant A (one query, first 2,048 tokens) vs B (per-file pieces, max over up to 16), recall at 5%\n")
vcols = [(f"{st}_{m}", f"{st.upper()} {MNAME[m]}") for st, ms in (("e0", E0M), ("e1", E1M)) for m in ms
         if f"{st}_{m}" in choice]
P("| repo | " + " | ".join(f"{c[1]} A / B" for c in vcols) + " |")
P("|---|" + "---|" * len(vcols))
for repo in data:
    cm = data[repo]["commits"]
    P(f"| {LABEL[repo]} | " + " | ".join(
        f"{pct(recall(cm, c[0] + 'A', B5)[0])} / {pct(recall(cm, c[0] + 'B', B5)[0])}" for c in vcols) + " |")

# ---------------------------------------------------------------- what meaning adds
P("\n### What meaning adds: pairs SP missed at 5% of suite\n")
P("Recall at 5% of suite restricted to link pairs that SP did NOT rank within 5% of the suite (RANDOM would get "
  "about 5%). 'Found only by E' share = of all pairs, those E recalls at 5% and SP does not; 'found only by SP' "
  "the reverse.\n")
mcols = [(n, l) for n, l in summary_cols if n not in ("SP",)]
P("| repo | SP-missed pairs | " + " | ".join(l for _, l in mcols) + " |")
P("|---|---|" + "---|" * len(mcols))
MISSED = {}
for repo in data:
    cm = data[repo]["commits"]

    def missed(c, p):
        return p["r"]["SP"] > kof(B5, c["N"])
    n = recall(cm, "SP", B5, missed)[1]
    cells = []
    for name, l in mcols:
        v = recall(cm, name, B5, missed)[0]
        cells.append(pct(v))
        MISSED.setdefault(repo, {})[l] = v
    MISSED[repo]["n"] = n
    P(f"| {LABEL[repo]} | {n} | " + " | ".join(cells) + " |")
P("\nComplementarity at 5% of suite (share of all pairs): found by E only / by SP only / by both\n")
ecols = [(n, l) for n, l in summary_cols if n.startswith("e") and "+" not in n]
P("| repo | " + " | ".join(l for _, l in ecols) + " |")
P("|---|" + "---|" * len(ecols))
for repo in data:
    cm = data[repo]["commits"]
    cells = []
    for name, l in ecols:
        eo = so = bo = n = 0
        for c in cm:
            k = kof(B5, c["N"])
            for p in c["pairs"]:
                if name not in p["r"]:
                    continue
                n += 1
                e, s = p["r"][name] <= k, p["r"]["SP"] <= k
                eo += e and not s
                so += s and not e
                bo += e and s
        cells.append("n/a" if not n else f"{100 * eo / n:.1f} / {100 * so / n:.1f} / {100 * bo / n:.1f}")
    P(f"| {LABEL[repo]} | " + " | ".join(cells) + " |")

# ---------------------------------------------------------------- paired bootstrap vs SP
P("\n### Paired difference against SP at 5% of suite, percentage points, 95% interval from 2000 commit-level "
  "bootstrap resamples\n")
comps = [("FALL", "F-ALL")] + [(n, l) for n, l in summary_cols if n.startswith("e")]
P("| repo | " + " | ".join(f"{l} - SP" for _, l in comps) + " |")
P("|---|" + "---|" * len(comps))
BOOT = {}
for repo in data:
    cm = data[repo]["commits"]
    cells = []
    for name, l in comps:
        if name not in cm[0]["pairs"][0]["r"]:
            cells.append("n/a")
            continue
        v = [(sum(hit(c["N"], p["r"][name], B5) - hit(c["N"], p["r"]["SP"], B5) for p in c["pairs"]), len(c["pairs"]))
             for c in cm]
        tot = 100 * sum(x for x, _ in v) / sum(n for _, n in v)
        rng = random.Random(7)
        bs = []
        for _ in range(2000):
            smp = [v[rng.randrange(len(v))] for _ in range(len(v))]
            bs.append(100 * sum(x for x, _ in smp) / sum(n for _, n in smp))
        bs.sort()
        lo, hi = bs[49], bs[1949]
        cells.append(f"{tot:+.1f} [{lo:+.1f}, {hi:+.1f}]")
        BOOT.setdefault(repo, {})[l] = (tot, lo, hi)
    P(f"| {LABEL[repo]} | " + " | ".join(cells) + " |")

# ---------------------------------------------------------------- fine-tuning effect (same model, same variant)
P("\n### Fine-tuning effect: E1 minus E0 of the same model (variant chosen for E1), recall at 5% of suite, "
  "percentage points, 95% commit-level bootstrap interval\n")
fcomps = []
for m in E1M:
    if f"e1_{m}" in choice:
        v = choice[f"e1_{m}"]
        fcomps += [(f"e1_{m}{v}", f"e0_{m}{v}", f"{MNAME[m]}-{v}"), (f"e1_{m}{v}+SP", f"e0_{m}{v}+SP", f"{MNAME[m]}-{v} +SP"),
                   (f"e1_{m}{v}+FALL", f"e0_{m}{v}+FALL", f"{MNAME[m]}-{v} +F-ALL")]
P("| repo | " + " | ".join(c[2] for c in fcomps) + " |")
P("|---|" + "---|" * len(fcomps))
FT = {}
for repo in data:
    cm = data[repo]["commits"]
    cells = []
    for a_, b_, l in fcomps:
        if a_ not in cm[0]["pairs"][0]["r"]:
            cells.append("n/a")
            continue
        v = [(sum(hit(c["N"], p["r"][a_], B5) - hit(c["N"], p["r"][b_], B5) for p in c["pairs"]), len(c["pairs"]))
             for c in cm]
        tot = 100 * sum(x for x, _ in v) / sum(n for _, n in v)
        rng = random.Random(7)
        bs = sorted(100 * sum(x for x, _ in smp) / sum(n for _, n in smp)
                    for smp in ([v[rng.randrange(len(v))] for _ in range(len(v))] for _ in range(2000)))
        cells.append(f"{tot:+.1f} [{bs[49]:+.1f}, {bs[1949]:+.1f}]")
        FT.setdefault(repo, {})[l] = tot
    P(f"| {LABEL[repo]} | " + " | ".join(cells) + " |")

# ---------------------------------------------------------------- per repo
P("\n## Per-repo tables\n")
for repo in data:
    cm = data[repo]["commits"]
    npairs = sum(len(c["pairs"]) for c in cm)
    Ns = [c["N"] for c in cm]
    P(f"### {LABEL[repo]}\n")
    P(f"N commits = {len(cm)}, link pairs = {npairs}; tests per commit mean {statistics.mean(Ns):.0f} "
      f"(min {min(Ns)}, max {max(Ns)}).\n")
    rows = list(REF)
    for st, ms in (("e0", E0M), ("e1", E1M)):
        for m in ms:
            for v in ("A", "B"):
                nm = f"{st}_{m}{v}"
                if nm in cm[0]["pairs"][0]["r"]:
                    rows.append((nm, lab(nm)))
            if f"{st}_{m}" in choice:
                nm = f"{st}_{m}{choice[f'{st}_{m}']}"
                if nm in cm[0]["pairs"][0]["r"]:
                    rows += [(nm + "+SP", lab(nm + "+SP")), (nm + "+FALL", lab(nm + "+FALL"))]
    P(table(cm, rows))

json.dump(dict(choice=choice, best=best, summary=SUMMARY, missed=MISSED, boot=BOOT, ft=FT),
          open(f"{OUTD}/summary.json", "w"), indent=1, default=float)
print("\n".join(out))

# ---------------------------------------------------------------- costs
C = []
C.append("\n## Costs\n")
C.append("Embedding (GPU, RTX 4060 Laptop 8 GB, bf16). Corpus = the tests at the first evaluation commit's parent; "
         "incremental = new (path, content) pairs embedded at each later evaluation commit; query = one variant-A "
         "query encoded + scored against the precomputed universe matrix (GPU); query times exclude the first commit "
         "(GPU warm-up).\n")
C.append("| repo | model | corpus tests / chunks | corpus time | incremental per commit: mean new tests, mean / max time "
         "| chunks embedded over window | query A GPU median / p95 | query B GPU median | VRAM peak |")
C.append("|---|---|---|---|---|---|---|---|---|")
for repo in data:
    for tag, e in data[repo]["emb"].items():
        cm = e["commits"]
        inc = cm[1:]
        C.append(f"| {LABEL[repo]} | {tag} | {cm[0]['n_new_docs']} / {cm[0]['n_new_chunks']} | {cm[0]['t_embed_new']:.1f}s | "
                 f"{np.mean([x['n_new_docs'] for x in inc]):.1f}, {np.mean([x['t_embed_new'] for x in inc]):.2f}s / "
                 f"{np.max([x['t_embed_new'] for x in inc]):.1f}s | {e['n_chunks_total']} | "
                 f"{1000 * np.median([x['t_query_A'] for x in inc]):.0f} / {1000 * np.percentile([x['t_query_A'] for x in inc], 95):.0f} ms | "
                 f"{1000 * np.median([x['t_query_B'] for x in inc]):.0f} ms | {e['vram_peak_GB']:.2f} GB |")
C.append("\nCPU query latency (one variant-A query, fp32, 10 sampled commits per repo; scoring against a matrix of the "
         "last universe's size):\n")
C.append("| model | threads | " + " | ".join(LABEL[r] for r in REPOS) + " |")
C.append("|---|---|" + "---|" * len(REPOS))
for m in E0M:
    f = f"{OUTD}/latcpu_{m}.json"
    if not os.path.exists(f):
        continue
    L = json.load(open(f))
    cells = []
    for r in REPOS:
        x = L["repos"].get(r)
        cells.append("n/a" if not x else f"{np.mean(x['encode_s']):.1f}s (max {np.max(x['encode_s']):.1f}s) + "
                     f"{1000 * np.mean(x['score_s']):.0f} ms")
    C.append(f"| {MNAME[m]} | {L['threads']} | " + " | ".join(cells) + " |")
C.append("\nFine-tuning (E1):\n")
C.append("| repo | model | train commits / pairs used | val commits / pairs | val recall@5% by epoch (0 = base) | best epoch "
         "| trainable params | train time | prep time | VRAM peak | artifact as saved | fp16 weights |")
C.append("|---|---|---|---|---|---|---|---|---|---|---|---|")
AS = json.load(open(f"{OUTD}/artifact_sizes.json")) if os.path.exists(f"{OUTD}/artifact_sizes.json") else {}
for repo in REPOS:
    for m in E1M:
        f = f"{OUTD}/train_{repo}_{m}.json"
        if not os.path.exists(f):
            continue
        t = json.load(open(f))
        a = AS.get(f"{repo}/{m}", {})
        C.append(f"| {LABEL[repo]} | {m} | {t['n_train_commits']} / {t['n_train_pairs']} | {t['n_val_commits']} / "
                 f"{t['n_val_pairs']} | " + ", ".join(f"{v['val_recall5']:.2f}" for v in t["val"]) +
                 f" | {t['best_epoch']} | {t['trainable_params'] / 1e6:.1f}M | {t['train_s'] / 60:.1f} min | "
                 f"{t['prep_s']:.0f}s | {t['vram_peak_train_GB']:.1f} GB | {t['artifact_bytes'] / 1e6:.1f} MB | "
                 + (f"{a['fp16_weight_bytes'] / 1e6:.1f} MB" if a else "n/a") + " |")
print("\n".join(C))
