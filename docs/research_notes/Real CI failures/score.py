#!/usr/bin/env python3
"""Rank every expensive test at each real-failure case's merge base and record the rank of each failing
test.  Rankers as in the time-split replay (replay.py): P2, S1 (BM25), S1sw, SP, SPsw, C2 (H=1000,
alpha=0.5, trained on the default branch's first-parent history up to the merge base), F-ALL, RANDOM.
Read-only on git (blobs are fetched lazily into the doodlebug-owned blobless clone); never runs
anything from a clone.

usage: python -I score.py <key> <replay_clone> <cases.json> <out.json> <histcheck_dir> <replay_dir> <default_branch> [bulk=50]
"""
import json
import sys
import time

import numpy as np

KEY, RPL, CASES, OUT, HCDIR, RDIR, DEF = sys.argv[1:8]
BULK = int(sys.argv[8]) if len(sys.argv) > 8 else 50
sys.argv = ["replay", KEY, RPL, RPL, "/dev/null", HCDIR, str(BULK)]
sys.path.insert(0, RDIR)
import replay as R  # noqa: E402  (imports histcheck as R.H with the same KEY and git dir)

H = R.H
FULL = {}
DEF_H, DEF_A = 1000, 0.5
EMPTY = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"


def prefetch(mb, paths):
    """batch-fetch test blobs at mb into the blobless clone (git diff fetches missing blobs in one go)"""
    for i in range(0, len(paths), 2000):
        H.git("diff", "--numstat", "--no-renames", EMPTY, mb, "--", *paths[i:i + 2000], check=False)


def main():
    T0 = time.perf_counter()
    data = json.load(open(CASES))
    cases = data["cases"]
    tip = H.git("rev-parse", "refs/heads/" + DEF).decode().strip()
    log = R.read_log(tip)
    idx_of = {r["sha"]: i for i, r in enumerate(log)}
    for c in cases:
        i = idx_of.get(c["mb"])
        if i is None:  # merge base not on the first-parent line: last first-parent commit not after it
            mts = int(H.git("show", "-s", "--format=%ct", c["mb"]).decode().strip())
            i = max([k for k, r in enumerate(log) if r["ts"] <= mts], default=-1)
            c["mb_on_fp"] = False
        else:
            c["mb_on_fp"] = True
        c["pos"] = i
    cases.sort(key=lambda c: c["pos"])
    # universes and contents
    all_keys, univ = {}, []
    for c in cases:
        t = H.tree_tests(c["mb"])
        prefetch(c["mb"], sorted(t))
        univ.append(t)
        for k in t.values():
            all_keys[k] = None
    shas = {x for k in all_keys for x in k if x}
    bl = H.Blobs()
    bl.fetch(sorted(shas))
    cid_of, contents = {}, []
    for k in all_keys:
        cid_of[k] = len(contents)
        contents.append("\n".join(bl.cache.get(x, "") for x in k if x))
    print(f"[{KEY}] cases={len(cases)} unique test contents={len(contents)}", flush=True)
    bm = {False: R.BM25(contents, False), True: R.BM25(contents, True)}
    st = R.State(DEF_H)
    pid = {}
    nid = [0]

    def getid(p):
        v = pid.get(p)
        if v is None:
            v = nid[0]
            nid[0] += 1
            pid[p] = v
        return v

    out = []
    ci = 0
    stat = dict(trained=0, bulk_skipped=0)
    for i, r in enumerate(log):
        while ci < len(cases) and cases[ci]["pos"] < i:
            out.append(evaluate(cases[ci], univ[ci], st, pid, bm, cid_of, i))
            ci += 1
        if r["root"]:
            continue
        ents = r["ents"]
        for s_, p, old in ents:
            if s_ == "R" and old is not None and old in pid:
                pid[p] = pid.pop(old)
        if len(ents) > BULK:
            stat["bulk_skipped"] += 1
            continue
        F, Tt, D = set(), set(), set()
        for s_, p, old in ents:
            if s_ not in "AMR":
                continue
            tg = R.test_targets(p)
            if tg:
                Tt.update(getid(x) for x in tg)
            elif H.is_code(p):
                F.add(getid(p))
                D.update(R.ancestors(p))
        if not F:
            continue
        st.add((r["ts"], i, tuple(F), tuple(Tt), tuple(D)), i)
        stat["trained"] += 1
    while ci < len(cases):
        out.append(evaluate(cases[ci], univ[ci], st, pid, bm, cid_of, len(log)))
        ci += 1
    json.dump(dict(meta=dict(key=KEY, cases=len(out), log_first=log[0]["ts"], stat=stat,
                             total_s=time.perf_counter() - T0), cases=out), open(OUT, "w"))
    import pickle
    pickle.dump(FULL, open(OUT + ".full.pkl", "wb"), protocol=4)
    print(f"[{KEY}] done {time.perf_counter() - T0:.0f}s", flush=True)


def evaluate(c, t, st, pid, bm, cid_of, i):
    N = len(t)
    paths = sorted(t)
    pos_path = {p: k for k, p in enumerate(paths)}
    rng = np.random.default_rng(int(c["sha"][:8], 16))
    tiekey = rng.random(N)
    ranks, ranks_f = {}, {}

    def put(name, score):
        ranks[name] = R.final_ranks(score, tiekey)
        ranks_f[name] = R.avg_ranks(score)

    # P2
    tt_list = [(p, H.path_tokens(p)) for p in paths]
    df = R.Counter()
    for p, tt in tt_list:
        for w in set(tt):
            df[w] += 1
    stopdyn = {w for w, n in df.items() if n > 0.20 * N}
    code_toks = set()
    for f in c["code"]:
        code_toks.update(w for w in H.path_tokens(f)
                         if w not in H.STOP_PATH and w not in stopdyn and len(w) >= 3 and not w.isdigit())
    sc = np.zeros(N)
    for k, (p, tt) in enumerate(tt_list):
        for w in set(tt) & code_toks:
            sc[k] += R.math.log(N / df[w])
    put("P2", sc)
    lines = H.code_diff_lines(c["mb"], c["sha"], c["code"]) if c["code"] else []
    idents, lits = H.extract_tokens(lines)
    cids = np.array([cid_of[t[p]] for p in paths])
    for sw, name in ((False, "S1"), (True, "S1sw")):
        mask = np.zeros(len(bm[sw].dl), dtype=bool)
        mask[cids] = True
        put(name, bm[sw].score(bm[sw].query_terms(idents, lits), mask)[cids])
    put("SP", R.rrf(ranks_f["P2"], ranks_f["S1"]))
    put("SPsw", R.rrf(ranks_f["P2"], ranks_f["S1sw"]))
    # C2 (renames inside the PR: use the old path's history)
    ren = {}
    for ln in H.git("diff", "--name-status", "-M", c["mb"], c["sha"], check=False).decode("utf-8", "replace").splitlines():
        parts = ln.split("\t")
        if parts and parts[0].startswith("R") and len(parts) >= 3:
            ren[parts[2]] = parts[1]
    fp = list(c["code"])
    fids = [pid.get(ren.get(f, f)) for f in fp]
    pos = {}
    for k, p in enumerate(paths):
        v = pid.get(p)
        if v is not None:
            pos[v] = k
    c1, c2, ncold, nf = st.query(fids, fp, pos, N, [DEF_A], i)
    put("C1", c1[DEF_A])
    put("C2", c2[DEF_A])
    put("FALL", R.rrf(ranks_f["C2"], ranks_f["SP"]))
    put("FALLsw", R.rrf(ranks_f["C2"], ranks_f["SPsw"]))
    rnd = np.array([rng.permutation(N) for _ in range(20)])
    res = []
    for x in c["tests"]:
        k = pos_path[x["t"]]
        d = {name: int(r[k]) for name, r in ranks.items()}
        d["RANDOM"] = [int(v) + 1 for v in rnd[:, k]]
        d["_c1zero"] = bool(c1[DEF_A][k] == 0.0)
        res.append(dict(x, ranks=d))
    FULL[c["sha"]] = dict(paths=paths, keys=[list(t[p]) for p in paths], tiekey=tiekey,
                          **{"f_" + m: ranks_f[m] for m in ("P2", "S1", "SP", "C2", "FALL")})
    o = {k: v for k, v in c.items() if k not in ("tests", "code", "pr_tests")}
    o["code"] = c["code"]
    o.update(N=N, n_code=len(c["code"]), cold=(ncold == nf), tests=res, n_idents=len(idents), n_lits=len(lits))
    return o


if __name__ == "__main__":
    main()
