#!/usr/bin/env python3
"""Stage 4: fine-tune an embedding model on a repo's own pre-window history (E1).

Training examples (anchor, positive, hard negative):
  anchor   = code-diff query text of a pre-window commit (variant A text, trained at <=1024 tokens)
  positive = the chunk (of the modified test's text at the commit's parent) that the base model scores highest
  negative = the best-scoring chunk (base model) of a BM25 top-20 snapshot test the commit did not modify (stage 2b)
Loss: CachedMultipleNegativesRankingLoss (in-batch negatives + the hard negative), batch 32, no duplicate texts
in a batch.  Validation = the latest 10% of the pre-window training commits (never evaluation commits): recall at 5%
of a validation corpus (the val positives' tests plus random snapshot tests, 600 in all), after every epoch; the best
epoch (>=1) is kept.  granite: full fine-tune.  qwen: LoRA (PEFT).

usage: python stage4_train.py <repo> <model> --epochs E --lr LR [--max-pairs N] [--mb M]
writes out/ft_<repo>_<model>/ (model or adapter) and out/train_<repo>_<model>.json
"""
import argparse
import json
import math
import os
import pickle
import random
import shutil
import time

import numpy as np
import torch

from common import MODELS, OUTD, Encoder, chunk_doc, now, query_text_A

ap = argparse.ArgumentParser()
ap.add_argument("repo")
ap.add_argument("model")
ap.add_argument("--epochs", type=int, default=3)
ap.add_argument("--lr", type=float, default=3e-5)
ap.add_argument("--max-pairs", type=int, default=0)
ap.add_argument("--mb", type=int, default=8)
ap.add_argument("--bs", type=int, default=32)
ap.add_argument("--qlen", type=int, default=1024)
ap.add_argument("--gc", action="store_true")
a = ap.parse_args()
cfg = MODELS[a.model]
T0 = time.perf_counter()
rng = random.Random(3)

s1 = pickle.load(open(f"{OUTD}/s1_{a.repo}.pkl", "rb"))
s2 = pickle.load(open(f"{OUTD}/s2_{a.repo}.pkl", "rb"))
hn = pickle.load(open(f"{OUTD}/hn_{a.repo}.pkl", "rb"))["neg"]
cache = pickle.load(open(f"{OUTD}/cache_{a.repo}_e0_{a.model}.pkl", "rb"))
c0 = s1["commits"][0]
snap = dict(zip(c0["paths"], c0["keys"]))


def snap_chunks(p):
    s, n = cache["idx_of"][(p, snap[p])]
    return list(range(s, s + n))


commits = sorted(s2["commits"], key=lambda c: c["ts"])
nval = max(1, math.ceil(0.1 * len(commits)))
train_c, val_c = commits[:-nval], commits[-nval:]
info = dict(repo=a.repo, model=a.model, n_commits=len(commits), n_train_commits=len(train_c), n_val_commits=nval,
            n_pairs_all=sum(len(c["tests"]) for c in commits),
            train_window=[time.strftime("%F", time.gmtime(commits[0]["ts"])),
                          time.strftime("%F", time.gmtime(train_c[-1]["ts"]))],
            val_window=[time.strftime("%F", time.gmtime(val_c[0]["ts"])),
                        time.strftime("%F", time.gmtime(val_c[-1]["ts"]))],
            window_start=time.strftime("%F", time.gmtime(c0["ts"])), args=vars(a))
assert commits[-1]["ts"] <= c0["ts"]

# ---------------------------------------------------------------- build triplets with the base model
tp = now()
enc = Encoder(a.model)
pairs = [(c, t) for c in train_c for t in c["tests"]]
if a.max_pairs and len(pairs) > a.max_pairs:
    pairs = pairs[-a.max_pairs:]          # the most recent ones
info["n_train_pairs"] = len(pairs)
qtext = {c["c"]: query_text_A(c["diff"], c["code"]) for c in commits}
qids = sorted({c["c"] for c, _ in pairs})
qe = dict(zip(qids, enc.encode([qtext[q] for q in qids], max_len=a.qlen, prefix=cfg["qprefix"])))
pos_chunks = {}
flat, owner = [], []
for c, t in pairs:
    ch = chunk_doc(t, c["tests"][t], enc.tok)
    pos_chunks[(c["c"], t)] = ch
    flat += ch
    owner += [(c["c"], t)] * len(ch)
pe = enc.encode(flat, max_len=512)
best_pos = {}
for i, (k, ch) in enumerate(zip(owner, flat)):
    s = float(pe[i].astype(np.float32) @ qe[k[0]].astype(np.float32))
    if k not in best_pos or s > best_pos[k][0]:
        best_pos[k] = (s, ch)
emb = cache["emb"]
anchors, positives, negatives = [], [], []
for c, t in pairs:
    negp = hn[(c["c"], t)]
    rows = snap_chunks(negp)
    sims = emb[rows].astype(np.float32) @ qe[c["c"]].astype(np.float32)
    anchors.append(qtext[c["c"]])
    positives.append(best_pos[(c["c"], t)][1])
    negatives.append(cache["chunks"][rows[int(np.argmax(sims))]])
del enc
torch.cuda.empty_cache()
info["prep_s"] = now() - tp

# ---------------------------------------------------------------- validation set
# Each validation pair's positive is its test's text at the commit's PARENT (as at evaluation time); the competing
# tests are the window-start snapshot versions of up to 600 tests (all val tests present there plus random others).
from transformers import AutoTokenizer  # noqa: E402

_vtok = AutoTokenizer.from_pretrained(cfg["rid"], revision=cfg["rev"])
val_pairs = [(c["c"], t) for c in val_c for t in c["tests"]]
val_paths = sorted({t for _, t in val_pairs if t in snap})
others = [p for p in c0["paths"] if p not in set(val_paths)]
rng.shuffle(others)
vcorpus = sorted(val_paths + others[:max(0, 600 - len(val_paths))])
vidx = {p: i for i, p in enumerate(vcorpus)}
vk = max(1, math.ceil(0.05 * len(vcorpus)))
vrows, vstarts = [], []
for p in vcorpus:
    vstarts.append(len(vrows))
    vrows += snap_chunks(p)
vtexts = [cache["chunks"][r] for r in vrows]
ptexts, pown = [], []
for i, (q, t) in enumerate(val_pairs):
    c = next(x for x in val_c if x["c"] == q)
    ch = chunk_doc(t, c["tests"][t], _vtok)
    ptexts += ch
    pown += [i] * len(ch)
pown = np.array(pown)
vq = sorted({q for q, _ in val_pairs})
vqi = {q: i for i, q in enumerate(vq)}
info.update(n_val_pairs=len(val_pairs), val_corpus=len(vcorpus), val_k=vk)


def validate(st):
    st.eval()
    with torch.inference_mode():
        ce = st.encode(vtexts, batch_size=32, normalize_embeddings=True, convert_to_numpy=True)
        pe_ = st.encode(ptexts, batch_size=32, normalize_embeddings=True, convert_to_numpy=True)
        qq = st.encode([qtext[q] for q in vq], batch_size=8, normalize_embeddings=True, convert_to_numpy=True,
                       prompt=cfg["qprefix"] or None)
    sc = np.maximum.reduceat((qq @ ce.T), np.array(vstarts), axis=1)
    hits, mrr = [], []
    for i, (q, t) in enumerate(val_pairs):
        qi = vqi[q]
        sp = float((pe_[pown == i] @ qq[qi]).max())
        comp = sc[qi].copy()
        if t in vidx:
            comp[vidx[t]] = -9.0
        r = 1 + int((comp > sp).sum())
        hits.append(r <= vk)
        mrr.append(1.0 / r)
    st.train()
    return (float(np.mean(hits)), float(np.mean(mrr))) if hits else (float("nan"), float("nan"))


# ---------------------------------------------------------------- model and training
from datasets import Dataset  # noqa: E402
from sentence_transformers import SentenceTransformer, SentenceTransformerTrainer  # noqa: E402
from sentence_transformers import SentenceTransformerTrainingArguments  # noqa: E402
from sentence_transformers.losses import CachedMultipleNegativesRankingLoss  # noqa: E402
from sentence_transformers.training_args import BatchSamplers  # noqa: E402
from transformers import TrainerCallback  # noqa: E402

torch.cuda.reset_peak_memory_stats()
if a.model == "qwen":
    st = SentenceTransformer(cfg["rid"], revision=cfg["rev"], device="cuda", model_kwargs={"dtype": torch.bfloat16})
    from peft import LoraConfig, TaskType
    st.add_adapter(LoraConfig(task_type=TaskType.FEATURE_EXTRACTION, r=16, lora_alpha=32, lora_dropout=0.05,
                              target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj",
                                              "down_proj"]))
else:
    st = SentenceTransformer(cfg["rid"], revision=cfg["rev"], device="cuda", model_kwargs={"dtype": torch.float32})
st.max_seq_length = a.qlen
if a.gc:
    st[0].auto_model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
ntrain = sum(p.numel() for p in st.parameters() if p.requires_grad)
info["trainable_params"] = ntrain
outdir = f"{OUTD}/ft_{a.repo}_{a.model}"
shutil.rmtree(outdir, ignore_errors=True)
_r0 = validate(st)
val_hist = [dict(epoch=0, val_recall5=_r0[0], val_mrr=_r0[1])]
print(f"[{a.repo} {a.model}] pairs train={len(pairs)} val={len(val_pairs)} corpus={len(vcorpus)} "
      f"epoch0 val recall5={_r0[0]:.3f} mrr={_r0[1]:.3f} trainable={ntrain}", flush=True)
best = dict(score=(-1.0, -1.0), epoch=None)


def save(st):
    if a.model == "qwen":
        st[0].auto_model.save_pretrained(outdir)       # adapter weights + adapter_config.json only
    else:
        st.save_pretrained(outdir)


class Val(TrainerCallback):
    def on_epoch_end(self, args, state, control, **kw):
        r = validate(st)
        ep = round(state.epoch)
        val_hist.append(dict(epoch=ep, val_recall5=r[0], val_mrr=r[1], loss=[x.get("loss") for x in state.log_history if "loss" in x][-1:]))
        print(f"[{a.repo} {a.model}] epoch {ep} val recall5={r[0]:.3f} mrr={r[1]:.3f}", flush=True)
        if r > best["score"]:
            best.update(score=r, epoch=ep)
            save(st)


ds = Dataset.from_dict(dict(anchor=anchors, positive=positives, negative=negatives))
args = SentenceTransformerTrainingArguments(
    output_dir=f"{OUTD}/tmp_{a.repo}_{a.model}", num_train_epochs=a.epochs, per_device_train_batch_size=a.bs,
    learning_rate=a.lr, warmup_steps=0.1, bf16=True, batch_sampler=BatchSamplers.NO_DUPLICATES,
    prompts={"anchor": cfg["qprefix"]} if cfg["qprefix"] else None, save_strategy="no", logging_steps=5,
    report_to="none", seed=42, lr_scheduler_type="linear")
loss = CachedMultipleNegativesRankingLoss(st, mini_batch_size=a.mb)
tt = now()
SentenceTransformerTrainer(model=st, args=args, train_dataset=ds, loss=loss, callbacks=[Val()]).train()
info["train_s"] = now() - tt
info["vram_peak_train_GB"] = torch.cuda.max_memory_allocated() / 1e9
info["val"] = val_hist
info["best_epoch"] = best["epoch"]
info["artifact_bytes"] = sum(os.path.getsize(os.path.join(dp, f)) for dp, _, fs in os.walk(outdir) for f in fs)
info["artifact_files"] = sorted(os.listdir(outdir))
info["total_s"] = time.perf_counter() - T0
shutil.rmtree(f"{OUTD}/tmp_{a.repo}_{a.model}", ignore_errors=True)
json.dump(info, open(f"{OUTD}/train_{a.repo}_{a.model}.json", "w"), indent=1)
print(f"[{a.repo} {a.model}] best epoch {best['epoch']} val {best['score']} train {info['train_s']:.0f}s "
      f"vram {info['vram_peak_train_GB']:.2f}GB artifact {info['artifact_bytes'] / 1e6:.1f}MB", flush=True)
