#!/usr/bin/env python3
"""Stage 1 of the embedding rung: re-run the time-split replay (replay.py, unchanged, imported) and keep,
for every evaluation commit, the FULL rankings of the reference rankers (P2, S1, SP, C2 default, F-ALL default),
the universe (test path -> content key), the link pairs with the replay's own pair ranks (incl. RANDOM), and the
code-diff query text.  Also keeps every test text the replay read, keyed by content key.

usage: python -I stage1_replay.py <key> <hist_clone> <replay_clone> <out.pkl> <replay_dir> <histcheck_dir>
Read-only on git.  Nothing from a clone is executed.
"""
import pickle
import sys
import time

KEY, HIST, RPL, OUT, RDIR, HCDIR = sys.argv[1:7]
sys.argv = ["replay", KEY, HIST, RPL, "/dev/null", HCDIR]
sys.dont_write_bytecode = True
sys.path.insert(0, RDIR)
import numpy as np  # noqa: E402

import replay as R  # noqa: E402

H = R.H
_BLOBS = []


class KeepBlobs(H.Blobs):
    def __init__(self):
        super().__init__()
        _BLOBS.append(self)


H.Blobs = KeepBlobs

STASH = []
_orig_eval = R.evaluate


def diff_files(parent, c, code):
    """per code file: list of '+'/'-' lines (same files the replay's S1 query uses)."""
    out = {}
    cf = sorted(code)
    for i in range(0, len(cf), 300):
        raw = H.git("diff", "-U0", "--no-color", "--no-renames", "--no-ext-diff", parent, c, "--", *cf[i:i + 300],
                    check=False).decode("utf-8", "replace")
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


def my_evaluate(q, rec, i, states, wstates, pid, bm, t, cid_of, log):
    res = _orig_eval(q, rec, i, states, wstates, pid, bm, t, cid_of, log)
    # recompute the full rankings needed for fusion (same code path as replay.evaluate)
    N = len(t)
    paths = sorted(t)
    rng = np.random.default_rng(int(q["c"][:8], 16))
    tiekey = rng.random(N)
    rf, rk = {}, {}

    def put(name, score):
        rk[name] = R.final_ranks(score, tiekey)
        rf[name] = R.avg_ranks(score)

    import math
    from collections import Counter
    tt_list = [(p, H.path_tokens(p)) for p in paths]
    df = Counter()
    for p, tt in tt_list:
        for w in set(tt):
            df[w] += 1
    stopdyn = {w for w, n in df.items() if n > 0.20 * N}
    code_toks = set()
    for f in q["code"]:
        code_toks.update(w for w in H.path_tokens(f)
                         if w not in H.STOP_PATH and w not in stopdyn and len(w) >= 3 and not w.isdigit())
    sc = np.zeros(N)
    for k, (p, tt) in enumerate(tt_list):
        for w in set(tt) & code_toks:
            sc[k] += math.log(N / df[w])
    put("P2", sc)
    lines = H.code_diff_lines(q["parent"], q["c"], q["code"])
    idents, lits = H.extract_tokens(lines)
    cids = np.array([cid_of[t[p]] for p in paths])
    mask = np.zeros(len(bm[False].dl), dtype=bool)
    mask[cids] = True
    put("S1", bm[False].score(bm[False].query_terms(idents, lits), mask)[cids])
    put("SP", R.rrf(rf["P2"], rf["S1"]))
    fp = list(q["code"])
    renamed = {p: old for st, p, old in rec["ents"] if st == "R" and old}
    fids = [pid.get(renamed[f]) if renamed.get(f) in pid else pid.get(f) for f in fp]
    pos = {}
    for k, p in enumerate(paths):
        v = pid.get(p)
        if v is not None:
            pos[v] = k
    _, c2, _, _ = states[("all", R.DEF_H)].query(fids, fp, pos, N, [R.DEF_A], i)
    put("C2", c2[R.DEF_A])
    put("FALL", R.rrf(rf["C2"], rf["SP"]))
    # verify against the replay's own pair ranks
    pos_path = {p: k for k, p in enumerate(paths)}
    for tp, d in res["pairs"].items():
        k = pos_path[tp]
        assert d["SP"] == rk["SP"][k] and d["F_1000_0.5"] == rk["FALL"][k] and d["C2_1000_0.5"] == rk["C2"][k], tp
    STASH.append(dict(c=q["c"], parent=q["parent"], ts=rec["ts"], code=list(q["code"]), paths=paths,
                      keys=[t[p] for p in paths], tiekey=tiekey,
                      rf={k: v.astype(np.float32) for k, v in rf.items()},
                      rk={k: v for k, v in rk.items()},
                      pairs=res["pairs"], N=N, cold=res["cold"],
                      diff=diff_files(q["parent"], q["c"], q["code"])))
    return res


R.evaluate = my_evaluate
T0 = time.perf_counter()
R.main()
bl = _BLOBS[0]
keys = {}
for s in STASH:
    for k in s["keys"]:
        keys[k] = None
texts = {k: "\n".join(bl.cache.get(x, "") for x in k if x) for k in keys}
pickle.dump(dict(key=KEY, commits=STASH, texts=texts), open(OUT, "wb"), protocol=4)
print(f"[{KEY}] stage1 commits={len(STASH)} texts={len(texts)} in {time.perf_counter() - T0:.0f}s", flush=True)
