#!/usr/bin/env python3
"""Stage 3: embedding ranking (E0 off the shelf, or E1 with a fine-tuned model) over the replay's evaluation commits.

Incremental index: the tests at the first evaluation commit's parent are embedded once (corpus time); at each later
evaluation commit only (path, content) pairs not yet in the index are embedded (per-commit incremental time).
Test score = max cosine over its chunks (and, for query variant B, over query pieces).

usage: python stage3_embed.py <repo> <model> <tag> [--path DIR | --adapter DIR]
writes out/emb_<repo>_<tag>.pkl  (tag e.g. e0_qwen, e1_granite)
"""
import argparse
import os
import pickle
import time

import numpy as np
import torch

from common import OUTD, MODELS, Encoder, Q_MAX_A, chunk_doc, now, query_pieces_B, query_text_A

ap = argparse.ArgumentParser()
ap.add_argument("repo")
ap.add_argument("model")
ap.add_argument("tag")
ap.add_argument("--path")
ap.add_argument("--adapter")
ap.add_argument("--keep-cache", action="store_true")
a = ap.parse_args()

T0 = time.perf_counter()
s1 = pickle.load(open(os.path.join(OUTD, f"s1_{a.repo}.pkl"), "rb"))
texts = s1["texts"]
torch.cuda.reset_peak_memory_stats()
tl = time.perf_counter()
enc = Encoder(a.model, path=a.path, adapter=a.adapter)
t_load = time.perf_counter() - tl
cfg = MODELS[a.model]

idx_of = {}          # (path, key) -> (start, n)
chunks_txt = []
embs = []            # list of arrays
n_rows = 0
res = dict(repo=a.repo, model=a.model, tag=a.tag, commits=[], load_s=t_load)


def add_docs(pks):
    global n_rows
    new_chunks, spans = [], []
    for pk in pks:
        ch = chunk_doc(pk[0], texts[pk[1]], enc.tok)
        spans.append((pk, len(new_chunks), len(ch)))
        new_chunks += ch
    t = now()
    e = enc.encode(new_chunks, max_len=512)
    dt = now() - t
    for pk, s, n in spans:
        idx_of[pk] = (n_rows + s, n)
    chunks_txt.extend(new_chunks)
    if len(new_chunks):
        embs.append(e)
    n_rows += len(new_chunks)
    return dt, len(new_chunks)


allemb = None
for ci, c in enumerate(s1["commits"]):
    pks = list(zip(c["paths"], c["keys"]))
    new = [pk for pk in dict.fromkeys(pks) if pk not in idx_of]
    dt, nch = add_docs(new)
    if new:
        allemb = np.concatenate(embs) if len(embs) > 1 else embs[0]
        embs = [allemb]
    # contiguous universe matrix (what a prebuilt index would hold)
    rows, starts = [], []
    for pk in pks:
        s, n = idx_of[pk]
        starts.append(len(rows))
        rows.extend(range(s, s + n))
    starts = np.array(starts)
    U = torch.from_numpy(allemb[np.array(rows)]).to("cuda")
    st_gpu = torch.from_numpy(starts).to("cuda")
    seg = torch.repeat_interleave(torch.arange(len(pks), device="cuda"),
                                  torch.diff(torch.cat([st_gpu, torch.tensor([len(rows)], device="cuda")])))
    qa = query_text_A(c["diff"], c["code"])
    qb = query_pieces_B(c["diff"], c["code"], enc.tok)
    # timed: one query (variant A) encode + scoring against the precomputed universe matrix
    t = now()
    ea = enc.encode([qa], max_len=Q_MAX_A, prefix=cfg["qprefix"])
    sims = (torch.from_numpy(ea).to("cuda") @ U.T)[0].float()
    sa = torch.full((len(pks),), -2.0, device="cuda").scatter_reduce(0, seg, sims, reduce="amax")
    sa = sa.cpu().numpy()
    t_query = now() - t
    t = now()
    eb = enc.encode(qb, max_len=512, prefix=cfg["qprefix"])
    simb = (torch.from_numpy(eb).to("cuda") @ U.T).float().max(dim=0).values
    sb = torch.full((len(pks),), -2.0, device="cuda").scatter_reduce(0, seg, simb, reduce="amax").cpu().numpy()
    t_query_b = now() - t
    res["commits"].append(dict(c=c["c"], sA=sa.astype(np.float32), sB=sb.astype(np.float32), n_new_docs=len(new),
                               n_new_chunks=nch, t_embed_new=dt, t_query_A=t_query, t_query_B=t_query_b,
                               n_pieces=len(qb), n_chunks_universe=len(rows)))
    if ci == 0:
        print(f"[{a.repo} {a.tag}] corpus: {len(new)} tests, {nch} chunks in {dt:.1f}s", flush=True)
    del U, seg, st_gpu

res["vram_peak_GB"] = torch.cuda.max_memory_allocated() / 1e9
res["total_s"] = time.perf_counter() - T0
res["n_chunks_total"] = n_rows
pickle.dump(res, open(os.path.join(OUTD, f"emb_{a.repo}_{a.tag}.pkl"), "wb"), protocol=4)
if a.keep_cache:
    pickle.dump(dict(idx_of=idx_of, chunks=chunks_txt, emb=allemb),
                open(os.path.join(OUTD, f"cache_{a.repo}_{a.tag}.pkl"), "wb"), protocol=4)
cm = res["commits"]
print(f"[{a.repo} {a.tag}] done {len(cm)} commits, chunks={n_rows}, corpus {cm[0]['t_embed_new']:.1f}s, "
      f"incr mean {np.mean([x['t_embed_new'] for x in cm[1:]] or [0]):.2f}s, qA {np.mean([x['t_query_A'] for x in cm]):.3f}s, "
      f"vram {res['vram_peak_GB']:.2f}GB total {res['total_s']:.0f}s", flush=True)
