#!/usr/bin/env python3
"""VDB-default on the replay set.  usage: python -I vdb_replay.py <repo> <s1.pkl> <replay_clone> <out.pkl>
Per evaluation commit: build a fresh default Chroma collection holding the tests at the parent,
query with (A) the raw unified diff of the code files and (B) the rung's per-file pieces.  Keeps the full scores."""
import os
import pickle
import sys
import time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np  # noqa: E402

from vdb_common import build_fresh, new_collection, pieces_B, query_scores, raw_diff, tokenizer  # noqa: E402

REPO, S1, CLONE, OUT = sys.argv[1:5]
s1 = pickle.load(open(S1, "rb"))
texts = s1["texts"]
client, col = new_collection()
tk = tokenizer(col)
state = {}
res = dict(repo=REPO, commits=[])
T0 = time.perf_counter()
for ci, c in enumerate(s1["commits"]):
    uni = {p: (k, texts[k]) for p, k in zip(c["paths"], c["keys"])}
    col, t_emb, nup, t_bld = build_fresh(client, uni, col)
    dt = t_emb + t_bld
    assert col.count() == len(c["paths"]), (col.count(), len(c["paths"]))
    qa = raw_diff(CLONE, c["parent"], c["c"], c["code"]) or "changed files:\n" + "\n".join(sorted(c["code"]))
    pb = pieces_B(c["diff"], c["code"], tk)
    sa, ma, ta = query_scores(col, [qa], c["paths"])
    sb, mb, tb = query_scores(col, pb, c["paths"])
    res["commits"].append(dict(c=c["c"], sA=sa.astype(np.float64), sB=sb.astype(np.float64), missA=ma, missB=mb,
                               t_sync=dt, t_emb=t_emb, t_bld=t_bld, n_up=nup, t_qA=ta, t_qB=tb, n_pieces=len(pb), qa_chars=len(qa)))
    if ci == 0:
        print(f"[{REPO}] corpus {nup} docs in {dt:.1f}s", flush=True)
    if ci % 25 == 0:
        print(f"[{REPO}] {ci}/{len(s1['commits'])} sync {dt:.1f}s ({nup}) qA {ta:.2f}s qB {tb:.2f}s missA {ma} missB {mb}",
              flush=True)
res["total_s"] = time.perf_counter() - T0
pickle.dump(res, open(OUT, "wb"), protocol=4)
print(f"[{REPO}] done {res['total_s']:.0f}s", flush=True)
