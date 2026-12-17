#!/usr/bin/env python3
"""Stage 2b: hard negatives for fine-tuning.  For every training commit (stage 2, pre-window), rank the tests of the
window-start snapshot (the first evaluation commit's parent: the newest tree available before the window) with the
replay's BM25 (R-S1, no sub-words) on the commit's code diff, drop the tests the commit modified (by path), and pick
one of the top 20 at random per training pair.  CPU only.

usage: python -I stage2b_hardneg.py <key> <hist_clone> <replay_clone> <replay_dir> <histcheck_dir>
"""
import pickle
import random
import sys

KEY, HIST, RPL, RDIR, HCDIR = sys.argv[1:6]
sys.argv = ["replay", KEY, HIST, RPL, "/dev/null", HCDIR]
sys.dont_write_bytecode = True
sys.path.insert(0, RDIR)
import numpy as np  # noqa: E402

import replay as R  # noqa: E402

H = R.H
OUT = "/tmp/claude-1000/s/311121325945/scratchpad/embed/out"
s1 = pickle.load(open(f"{OUT}/s1_{KEY}.pkl", "rb"))
s2 = pickle.load(open(f"{OUT}/s2_{KEY}.pkl", "rb"))
c0 = s1["commits"][0]
paths, keys = c0["paths"], c0["keys"]
bm = R.BM25([s1["texts"][k] for k in keys], False)
mask = np.ones(len(paths), dtype=bool)
rng = random.Random(5)
neg = {}
nz = 0
for c in s2["commits"]:
    lines = [ln[2:] for f in c["diff"].values() for ln in f]
    idents, lits = H.extract_tokens(lines)
    s = bm.score(bm.query_terms(idents, lits), mask)
    order = np.argsort(-s, kind="stable")
    pos = set(c["tests"])
    top = [paths[i] for i in order[:60] if paths[i] not in pos][:20]
    nz += int(s.max() > 0)
    for t in c["tests"]:
        neg[(c["c"], t)] = rng.choice(top)
pickle.dump(dict(neg=neg, snapshot_commit=c0["c"]), open(f"{OUT}/hn_{KEY}.pkl", "wb"))
print(f"[{KEY}] hard negatives for {len(neg)} pairs; commits with any BM25 hit {nz}/{len(s2['commits'])}")
