#!/usr/bin/env python3
"""VDB-default on the real-failure cases.  usage: python -I vdb_real.py <key> <replay_clone> <scored.json> <out.json>
Adds ranks VDB (naive raw-diff query), VDBb (per-file pieces), F_VDB_SP and F_VDBb_SP (RRF k=60 with SP) to every test,
as emb_score.py does for the embedding rankers.  <scored.json>.full.pkl must sit next to the input."""
import json
import os
import pickle
import subprocess
import sys
import threading
import time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np  # noqa: E402

from vdb_common import build_fresh, new_collection, pieces_B, query_scores, raw_diff, tokenizer  # noqa: E402

KEY, RPL, SCORED, OUT = sys.argv[1:5]
RRF_K = 60


def diff_files(parent, c, code):      # identical to emb_score.py
    out = {}
    cf = sorted(code)
    for i in range(0, len(cf), 300):
        raw = subprocess.run(["git", "-C", RPL, "diff", "-U0", "--no-color", "--no-renames", "--no-ext-diff", parent, c,
                              "--", *cf[i:i + 300]], capture_output=True).stdout.decode("utf-8", "replace")
        cur = None
        for ln in raw.split("\n"):
            if ln.startswith("diff --git "):
                cur = None
                continue
            if ln.startswith("+++ ") or ln.startswith("--- "):
                p = ln[4:]
                if p != "/dev/null" and p[:2] in ("a/", "b/"):
                    cur = p[2:]
                    out.setdefault(cur, [])
                continue
            if cur is not None and ln[:1] in ("+", "-"):
                out[cur].append(ln[0] + " " + ln[1:].strip()[:300])
    return out


def blobs(shas):                       # identical to emb_score.py
    res = {}
    p = subprocess.Popen(["git", "-C", RPL, "cat-file", "--batch"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def feed():
        for s in shas:
            p.stdin.write((s + "\n").encode())
        p.stdin.close()
    t = threading.Thread(target=feed)
    t.start()
    for s in shas:
        hdr = p.stdout.readline().split()
        if len(hdr) < 3:
            res[s] = ""
            continue
        n = int(hdr[2])
        res[s] = p.stdout.read(n).decode("utf-8", "replace")
        p.stdout.read(1)
    t.join()
    p.wait()
    return res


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


def finite(sc):
    f = np.isfinite(sc)
    return np.where(f, sc, (sc[f].min() - 1.0) if f.any() else 0.0)


data = json.load(open(SCORED))
full = pickle.load(open(SCORED + ".full.pkl", "rb"))
texts = blobs(sorted({k[0] for c in data["cases"] for k in full[c["sha"]]["keys"]}))
client, col = new_collection()
tk = tokenizer(col)
state = {}
stats = dict(t_sync=[], n_up=[], t_qA=[], t_qB=[], missA=[], missB=[])
T0 = time.perf_counter()
for ci, c in enumerate(data["cases"]):
    F = full[c["sha"]]
    paths, keys = F["paths"], [k[0] for k in F["keys"]]
    col, t_emb, nup, t_bld = build_fresh(client, {p: (k, texts[k]) for p, k in zip(paths, keys)}, col)
    dt = t_emb + t_bld
    assert col.count() == len(paths)
    stats["t_sync"].append(dt)
    stats["n_up"].append(nup)
    tie = F["tiekey"]
    if not c["code"]:
        sa = sb = np.zeros(len(paths))
    else:
        qa = raw_diff(RPL, c["mb"], c["sha"], c["code"]) or "changed files:\n" + "\n".join(sorted(c["code"]))
        pb = pieces_B(diff_files(c["mb"], c["sha"], c["code"]), c["code"], tk)
        sa, ma, ta = query_scores(col, [qa], paths)
        sb, mb, tb = query_scores(col, pb, paths)
        sa, sb = finite(sa), finite(sb)
        stats["t_qA"].append(ta)
        stats["t_qB"].append(tb)
        stats["missA"].append(ma)
        stats["missB"].append(mb)
    rk = {}
    for tag, sc in (("VDB", sa), ("VDBb", sb)):
        fe = avg_ranks(sc.astype(np.float64))
        rk[tag] = final_ranks(sc.astype(np.float64), tie)
        rk[f"F_{tag}_SP"] = final_ranks(1 / (RRF_K + fe) + 1 / (RRF_K + F["f_SP"]), tie)
    pos = {p: i for i, p in enumerate(paths)}
    for t in c["tests"]:
        for m, r in rk.items():
            t["ranks"][m] = int(r[pos[t["t"]]])
    if ci % 20 == 0:
        print(f"[{KEY}] {ci}/{len(data['cases'])} sync {dt:.1f}s ({nup})", flush=True)
data["meta"].setdefault("vdb", {}).update(stats=stats, seconds=time.perf_counter() - T0)
json.dump(data, open(OUT, "w"))
print(f"[{KEY}] done {time.perf_counter() - T0:.0f}s; docs embedded {sum(stats['n_up'])}", flush=True)
