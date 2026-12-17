#!/usr/bin/env python3
"""CPU query latency: one diff query (variant A, up to 2,048 tokens) encoded on CPU plus scoring against a
precomputed chunk matrix of the size of the repo's last evaluation universe (random vectors: only the shape matters
for time).  10 commits per repo, fixed sample.  usage: python lat_cpu.py <model> [threads]"""
import json
import pickle
import random
import sys
import time

import numpy as np
import torch

from common import MODELS, OUTD, REPOS, Encoder, Q_MAX_A, query_text_A

model = sys.argv[1]
if len(sys.argv) > 2:
    torch.set_num_threads(int(sys.argv[2]))
enc = Encoder(model, device="cpu", dtype=torch.float32)
cfg = MODELS[model]
res = dict(model=model, threads=torch.get_num_threads(), repos={})
for repo in REPOS:
    s1 = pickle.load(open(f"{OUTD}/s1_{repo}.pkl", "rb"))
    e = pickle.load(open(f"{OUTD}/emb_{repo}_e0_{model}.pkl", "rb"))
    nch = e["commits"][-1]["n_chunks_universe"]
    ntest = s1["commits"][-1]["N"]
    dim = enc.model.config.hidden_size
    M = np.random.default_rng(0).standard_normal((nch, dim)).astype(np.float32)
    starts = np.sort(np.random.default_rng(1).choice(np.arange(1, nch), ntest - 1, replace=False)) if ntest > 1 else []
    starts = np.concatenate(([0], starts)).astype(np.int64)
    sample = random.Random(1).sample(s1["commits"], min(10, len(s1["commits"])))
    enc.encode(["warm up"], max_len=16, prefix=cfg["qprefix"])
    ts, te, ntok = [], [], []
    for c in sample:
        q = query_text_A(c["diff"], c["code"])
        ntok.append(min(Q_MAX_A, len(enc.tok(cfg["qprefix"] + q)["input_ids"])))
        t0 = time.perf_counter()
        qe = enc.encode([q], max_len=Q_MAX_A, prefix=cfg["qprefix"]).astype(np.float32)
        t1 = time.perf_counter()
        s = np.maximum.reduceat((qe @ M.T)[0], starts)
        t2 = time.perf_counter()
        assert len(s) == ntest
        te.append(t1 - t0)
        ts.append(t2 - t1)
    res["repos"][repo] = dict(n_chunks=nch, n_tests=ntest, encode_s=te, score_s=ts, q_tokens=ntok)
    print(f"[{model} cpu] {repo}: encode mean {np.mean(te):.2f}s max {np.max(te):.2f}s (tokens mean "
          f"{np.mean(ntok):.0f}); scoring {nch} chunks mean {1000 * np.mean(ts):.1f} ms", flush=True)
json.dump(res, open(f"{OUTD}/latcpu_{model}.json", "w"), indent=1)
