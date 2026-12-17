#!/usr/bin/env python3
"""Size on disk of each fine-tuned artifact as saved (granite: full model, fp32; qwen: LoRA adapter) and of a
half-precision copy (what one would commit).  Also the size of the chunk-vector index per repo/model (fp16)."""
import json
import os
import pickle
import tempfile

import torch
from safetensors.torch import load_file, save_file

from common import OUTD, REPOS


def dsize(d):
    return sum(os.path.getsize(os.path.join(p, f)) for p, _, fs in os.walk(d) for f in fs)


res = {}
for repo in REPOS:
    for m in ("granite", "qwen"):
        d = f"{OUTD}/ft_{repo}_{m}"
        if not os.path.isdir(d):
            continue
        wf = [f for f in os.listdir(d) if f.endswith(".safetensors")]
        r = dict(saved_bytes=dsize(d), weight_files={f: os.path.getsize(os.path.join(d, f)) for f in wf})
        with tempfile.TemporaryDirectory() as t:
            for f in wf:
                sd = load_file(os.path.join(d, f))
                save_file({k: v.to(torch.float16) if v.is_floating_point() else v for k, v in sd.items()},
                          os.path.join(t, f))
            r["fp16_weight_bytes"] = dsize(t)
        res[f"{repo}/{m}"] = r
    for tag in ("e0_granite", "e0_coderank", "e0_qwen"):
        f = f"{OUTD}/emb_{repo}_{tag}.pkl"
        if os.path.exists(f):
            e = pickle.load(open(f, "rb"))
            dim = {"e0_granite": 384, "e0_coderank": 768, "e0_qwen": 1024}[tag]
            res[f"{repo}/{tag}/index"] = dict(chunks_last_universe=e["commits"][-1]["n_chunks_universe"],
                                              fp16_bytes_last_universe=e["commits"][-1]["n_chunks_universe"] * dim * 2)
json.dump(res, open(f"{OUTD}/artifact_sizes.json", "w"), indent=1)
for k, v in res.items():
    print(k, v)
