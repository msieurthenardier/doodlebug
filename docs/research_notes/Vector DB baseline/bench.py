#!/usr/bin/env python3
"""Idle-machine CPU timing: corpus build (first evaluation commit's universe) and query latency (naive A, pieces B,
n_results = all tests).  usage: python -I bench.py <s1.pkl> <repo> <out.json>  (diff text rebuilt from the stored +/- lines;
only its length matters for the time, the model reads 256 tokens)"""
import json
import os
import pickle
import statistics
import sys
import time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from vdb_common import build_fresh, new_collection, pieces_B, query_scores, tokenizer  # noqa: E402

S1, REPO, OUT = sys.argv[1:4]
s1 = pickle.load(open(S1, "rb"))
c0 = s1["commits"][0]
client, col = new_collection()
tk = tokenizer(col)
state = {}
col, t_emb, n, t_bld = build_fresh(client, {p: (k, s1["texts"][k]) for p, k in zip(c0["paths"], c0["keys"])}, col)
t_build = t_emb + t_bld
col.query(query_texts=["warm up"], n_results=5)
qa, qb = [], []
for c in s1["commits"][1:31]:
    q = "\n".join("diff " + p + "\n" + "\n".join(ls) for p, ls in sorted(c["diff"].items())) or "x"
    t = time.perf_counter()
    query_scores(col, [q], c0["paths"])
    qa.append(time.perf_counter() - t)
    pb = pieces_B(c["diff"], c["code"], tk)
    t = time.perf_counter()
    query_scores(col, pb, c0["paths"])
    qb.append(time.perf_counter() - t)
r = dict(repo=REPO, tests=len(c0["paths"]), build_s=t_build, embed_s=t_emb, index_s=t_bld, docs_per_s=n / t_build, qA_median=statistics.median(qa),
         qA_max=max(qa), qB_median=statistics.median(qb), qB_max=max(qb), n=len(qa), threads=os.cpu_count())
json.dump(r, open(OUT, "w"))
print(r)
