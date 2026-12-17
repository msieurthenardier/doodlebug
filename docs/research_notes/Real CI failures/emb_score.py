#!/usr/bin/env python3
"""Add an off-the-shelf embedding ranker (and its RRF fusions with SP and F-ALL) to scored real-failure cases.
Reuses the embedding rung's encoder, chunking and query builders (common.py) unchanged.  Read-only on git.

usage: python -B emb_score.py <embed_dir> <key> <replay_clone> <scored.json> <out.json> <model> <A|B> <tag> [ft_path]
Ranks are stored as <tag>, F_<tag>_SP = RRF(<tag>, SP), F_<tag>_ALL = RRF(<tag>, F-ALL).
ft_path: a fine-tuned full model directory (granite E1); omitted = off-the-shelf model at the pinned revision.
A case whose PR changed no code file gets no query: all scores tie and the case's random tie key orders them,
as for the other rankers."""
import json
import pickle
import subprocess
import sys

EMBD, KEY, RPL, SCORED, OUT, MODEL, VAR, TAG = sys.argv[1:9]
FT = sys.argv[9] if len(sys.argv) > 9 else None
sys.path.insert(0, EMBD)
import numpy as np  # noqa: E402
import torch  # noqa: E402

from common import MODELS, Encoder, Q_MAX_A, chunk_doc, now, query_pieces_B, query_text_A  # noqa: E402

RRF_K = 60


def diff_files(parent, c, code):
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


def blobs(shas):
    res = {}
    p = subprocess.Popen(["git", "-C", RPL, "cat-file", "--batch"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    import threading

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


data = json.load(open(SCORED))
full = pickle.load(open(SCORED + ".full.pkl", "rb"))
allsha = sorted({k[0] for c in data["cases"] for k in full[c["sha"]]["keys"]})
texts = blobs(allsha)
enc = Encoder(MODEL, path=FT)
cfg = MODELS[MODEL]
cache = {}  # (path, blob) -> (embeddings)
t_all = now()
for c in data["cases"]:
    F = full[c["sha"]]
    paths, keys = F["paths"], [k[0] for k in F["keys"]]
    new = [(p, k) for p, k in zip(paths, keys) if (p, k) not in cache]
    chunks, spans = [], []
    for p, k in new:
        ch = chunk_doc(p, texts[k], enc.tok)
        spans.append(((p, k), len(chunks), len(ch)))
        chunks += ch
    if chunks:
        E = enc.encode(chunks, max_len=512)
        for pk, s, n in spans:
            cache[pk] = E[s:s + n]
    diff = diff_files(c["mb"], c["sha"], c["code"])
    if not c["code"]:
        q = None
    elif VAR == "A":
        q = enc.encode([query_text_A(diff, c["code"])], max_len=Q_MAX_A, prefix=cfg["qprefix"])
    else:
        q = enc.encode(query_pieces_B(diff, c["code"], enc.tok), max_len=512, prefix=cfg["qprefix"])
    sc = np.zeros(len(paths), dtype=np.float32)
    if q is not None:
        q = torch.from_numpy(q.astype(np.float32)).cuda()
    for i, pk in enumerate(zip(paths, keys) if q is not None else []):
        M = torch.from_numpy(cache[pk].astype(np.float32)).cuda()
        sc[i] = float((q @ M.T).max())
    fe = avg_ranks(sc.astype(np.float64))
    tie = F["tiekey"]
    rk = {TAG: final_ranks(sc.astype(np.float64), tie),
          f"F_{TAG}_SP": final_ranks(1 / (RRF_K + fe) + 1 / (RRF_K + F["f_SP"]), tie),
          f"F_{TAG}_ALL": final_ranks(1 / (RRF_K + fe) + 1 / (RRF_K + F["f_FALL"]), tie)}
    pos = {p: i for i, p in enumerate(paths)}
    for t in c["tests"]:
        for m, r in rk.items():
            t["ranks"][m] = int(r[pos[t["t"]]])
data["meta"].setdefault("emb", {})[TAG] = dict(model=MODEL, variant=VAR, rev=cfg["rev"], ft=FT, seconds=now() - t_all)
json.dump(data, open(OUT, "w"))
print(f"[{KEY} {TAG}] embedded {len(cache)} test versions, {now() - t_all:.0f}s", flush=True)
