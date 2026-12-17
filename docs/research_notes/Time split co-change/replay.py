#!/usr/bin/env python3
"""Time-split (online replay) experiment: rank a repo's expensive tests for each evaluation commit
using only earlier history (co-change) or the parent tree (search), and store the rank of every
link pair.  Read-only on git; never runs anything from a clone.

usage: python3 -I replay.py <key> <hist_clone> <replay_clone> <out_json> <histcheck_dir> [bulk=50]

hist_clone  : full-blob shallow clone from the history check (evaluation commits, test contents, diffs)
replay_clone: bare blobless deeper clone (file names per commit only), training history
histcheck_dir: directory holding histcheck.py (its repo config, code-file rules and tokenisers are reused)
"""
import json
import math
import re
import subprocess
import sys
import time
from collections import Counter, defaultdict, deque

import numpy as np

KEY, HIST, RPL, OUT, HCDIR = sys.argv[1:6]
BULK_TRAIN = int(sys.argv[6]) if len(sys.argv) > 6 else 50
sys.argv = ["histcheck", KEY, HIST, "/dev/null"]
sys.path.insert(0, HCDIR)
import histcheck as H  # noqa: E402  (config, is_code, tokenisers; H.git reads the HIST clone)

HS = [100, 1000, None]          # half-lives in commits (None = infinite)
ALPHAS = [0.0, 0.5, 1.0]
DEF_H, DEF_A = 1000, 0.5
WINDOWS = [1, 3, 6, 12, 24]     # months, learning curve
RRF_K = 60
MONTH = 30.4375 * 86400


def rgit(*a):
    return subprocess.run(["git", "-C", RPL, "-c", "core.quotepath=false", *a], capture_output=True,
                          check=True).stdout


# ------------------------------------------------------------------ training log
def read_log(tip):
    args = ["log", "--first-parent", "--reverse", "-M100%", "--name-status", "--format=%x01%H|%P|%ct"]
    args += ["-m"] if KEY == "rust" else ["--no-merges"]
    out = rgit(*args, tip).decode("utf-8", "replace")
    recs = []
    for blk in out.split("\x01")[1:]:
        lines = blk.split("\n")
        sha, par, ts = lines[0].split("|")
        ents = []
        for ln in lines[1:]:
            if not ln.strip():
                continue
            parts = ln.split("\t")
            st = parts[0][0]
            if st in "RC" and len(parts) >= 3:
                ents.append((st, parts[2], parts[1]))
            elif len(parts) >= 2:
                ents.append((st, parts[1], None))
        recs.append(dict(sha=sha, root=(par.strip() == ""), ts=int(ts), ents=ents))
    return recs


def test_targets(p):
    if H.is_expensive_base(p):
        return [p]
    if KEY == "rust":
        return H.rust_bases(p)
    return []


def ancestors(path):
    segs = path.split("/")[:-1]
    return ["/".join(segs[:i]) for i in range(len(segs), 0, -1)]  # immediate dir first, root excluded


# ------------------------------------------------------------------ co-change state
class State:
    def __init__(self, hl, months=None):
        self.hl, self.months = hl, months
        self.base = 0
        self.ch = defaultdict(float)
        self.co = {}
        self.cosum = defaultdict(float)
        self.dch = defaultdict(float)
        self.dco = {}
        self.q = deque()
        self.add_time = 0.0
        self.adds = 0

    def weight(self, i):
        return 1.0 if self.hl is None else 2.0 ** ((i - self.base) / self.hl)

    def _rescale(self, i):
        f = 2.0 ** (-(i - self.base) / self.hl)
        for d in (self.ch, self.cosum, self.dch):
            for k in d:
                d[k] *= f
        for tab in (self.co, self.dco):
            for row in tab.values():
                for k in row:
                    row[k] *= f
        self.base = i

    def _apply(self, rec, w):
        _, _, F, T, D = rec
        for f in F:
            self.ch[f] += w
        for d in D:
            self.dch[d] += w
        if T:
            for f in F:
                row = self.co.setdefault(f, {})
                for t in T:
                    row[t] = row.get(t, 0.0) + w
                self.cosum[f] += w * len(T)
            for d in D:
                row = self.dco.setdefault(d, {})
                for t in T:
                    row[t] = row.get(t, 0.0) + w

    def expire(self, ts):
        if self.months is None:
            return
        lim = ts - self.months * MONTH
        while self.q and self.q[0][0][0] < lim:
            rec, w = self.q.popleft()
            self._apply(rec, -w)

    def add(self, rec, i):
        t0 = time.perf_counter()
        self.expire(rec[0])
        if self.hl is not None and self.months is None and (i - self.base) / self.hl > 600:
            self._rescale(i)
        w = self.weight(i)
        self._apply(rec, w)
        if self.months is not None:
            self.q.append((rec, w))
        self.add_time += time.perf_counter() - t0
        self.adds += 1

    def cur(self, i):
        return self.weight(i)

    def query(self, fids, fpaths, pos, N, alphas, i):
        """returns ({a: c1 vector}, {a: c2 vector}, n_cold_files, n_files)"""
        c1 = {a: np.zeros(N) for a in alphas}
        eps = 1e-9 * self.cur(i)
        cold = []
        seen = set()
        for fid, fp in zip(fids, fpaths):
            if fid is not None and fid in seen:
                continue
            seen.add(fid)
            row = self.co.get(fid) if fid is not None else None
            if row and self.cosum.get(fid, 0.0) > eps:
                ch = self.ch[fid]
                coefs = [(a, ch ** -a) for a in alphas]
                for t, v in row.items():
                    p = pos.get(t)
                    if p is not None and v > eps:
                        for a, cf in coefs:
                            c1[a][p] += v * cf
            else:
                cold.append(fp)
        c2 = {a: c1[a].copy() for a in alphas}
        for fp in cold:
            for lvl, d in enumerate(ancestors(fp)):
                row = self.dco.get(d)
                if not row:
                    continue
                dch = self.dch[d]
                if dch <= eps:
                    continue
                wl = 0.5 ** lvl
                coefs = [(a, wl * dch ** -a) for a in alphas]
                for t, v in row.items():
                    p = pos.get(t)
                    if p is not None and v > eps:
                        for a, cf in coefs:
                            c2[a][p] += v * cf
        return c1, c2, len(cold), len(seen)


# ------------------------------------------------------------------ ranking helpers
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


def rrf(*rank_arrays):
    return sum(1.0 / (RRF_K + r) for r in rank_arrays)


def final_ranks(score, tiekey):
    order = np.lexsort((tiekey, -score))
    r = np.empty(len(score), dtype=np.int32)
    r[order] = np.arange(1, len(score) + 1)
    return r


# ------------------------------------------------------------------ BM25 index over test contents
IDENT_RE, LIT_RE, KEYWORDS = H.IDENT_RE, H.LIT_RE, H.KEYWORDS


def subwords(w):
    return [x for x in H.split_words(w) if len(x) >= 3 and x not in KEYWORDS]


def doc_terms(text, sw):
    c = Counter()
    for ln in text.split("\n"):
        if len(ln) > 2000:
            continue
        for m in LIT_RE.finditer(ln):
            lit = m.group(1) or m.group(2) or m.group(3)
            if lit and len(lit.strip()) >= 4:
                c["L:" + lit] += 1
        for m in IDENT_RE.finditer(ln):
            w = m.group(0)
            if w.lower() in KEYWORDS:
                continue
            c[w] += 1
            if sw:
                for x in subwords(w):
                    c["s:" + x] += 1
    return c


class BM25:
    def __init__(self, contents, sw, k1=1.2, b=0.75):
        self.sw, self.k1, self.b = sw, k1, b
        post = defaultdict(lambda: ([], []))
        self.dl = np.zeros(len(contents))
        for cid, text in enumerate(contents):
            c = doc_terms(text, sw)
            self.dl[cid] = max(1, sum(c.values()))
            for t, n in c.items():
                a = post[t]
                a[0].append(cid)
                a[1].append(n)
        self.post = {t: (np.array(a[0], dtype=np.int32), np.array(a[1], dtype=np.float32))
                     for t, a in post.items()}

    def query_terms(self, idents, lits):
        q = set()
        for w in idents:
            q.add(w)
            if self.sw:
                for x in subwords(w):
                    q.add("s:" + x)
        for lt in lits:
            q.add("L:" + lt)
        return q

    def score(self, terms, mask):
        n = int(mask.sum())
        avg = self.dl[mask].mean()
        s = np.zeros(len(self.dl))
        for t in terms:
            p = self.post.get(t)
            if p is None:
                continue
            ci, tf = p
            m = mask[ci]
            ci, tf = ci[m], tf[m]
            df = len(ci)
            if df == 0:
                continue
            idf = math.log(1 + (n - df + 0.5) / (df + 0.5))
            s[ci] += idf * tf * (self.k1 + 1) / (tf + self.k1 * (1 - self.b + self.b * self.dl[ci] / avg))
        return s


# ------------------------------------------------------------------ main
def main():
    T0 = time.perf_counter()
    # ---- evaluation commits (same selection as histcheck phase 1)
    allc = H.commits()
    qual, scanned = [], 0
    for c, parent in allc:
        if subprocess.run(["git", "-C", HIST, "cat-file", "-e", parent + "^{tree}"],
                          capture_output=True).returncode != 0:
            continue
        scanned += 1
        ch = H.changes(parent, c)
        code = [p for s, p in ch if H.is_code(p)]
        mod, added = set(), set()
        for s, p in ch:
            if KEY == "rust":
                b = H.rust_base(p)
                if H.is_expensive_base(p):
                    (mod if s == "M" else added if s == "A" else set()).add(p)
                elif b and s == "M":
                    mod.update(H.rust_bases(p))
            elif H.is_expensive_base(p):
                if s == "M":
                    mod.add(p)
                elif s == "A":
                    added.add(p)
        mod = {m for m in mod if m not in added}
        if code and mod:
            qual.append(dict(c=c, parent=parent, code=code, mod=sorted(mod)))
    qual = qual[:400]
    if KEY == "rust" and qual:
        empty = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
        for old in (qual[-1]["parent"], qual[0]["parent"]):
            H.git("diff", "--numstat", "--no-renames", empty, old, "--", "tests/ui", check=False)
        for q in qual:
            H.git("diff", "--numstat", "--no-renames", q["parent"], q["c"], "--", "tests/ui", check=False)
    univ = []
    all_keys = {}
    for q in qual:
        t = H.tree_tests(q["parent"])
        q["mod"] = [m for m in q["mod"] if m in t]
        univ.append(t)
        for p, k in t.items():
            all_keys[k] = None
    keep = [i for i, q in enumerate(qual) if q["mod"]]
    qual = [qual[i] for i in keep]
    univ = [univ[i] for i in keep]
    shas = set()
    for k in all_keys:
        shas.update(x for x in k if x)
    bl = H.Blobs()
    bl.fetch(sorted(shas))
    cid_of, contents = {}, []
    for k in all_keys:
        cid_of[k] = len(contents)
        contents.append("\n".join(bl.cache.get(x, "") for x in k if x))
    print(f"[{KEY}] eval commits={len(qual)} pairs={sum(len(q['mod']) for q in qual)} "
          f"unique contents={len(contents)}", flush=True)

    tb = time.perf_counter()
    bm = {False: BM25(contents, False), True: BM25(contents, True)}
    bm_build = time.perf_counter() - tb
    print(f"[{KEY}] bm25 built in {bm_build:.1f}s", flush=True)

    # ---- training log
    tip = H.git("rev-parse", "HEAD").decode().strip()
    tl = time.perf_counter()
    log = read_log(tip)
    log_time = time.perf_counter() - tl
    idx_of = {r["sha"]: i for i, r in enumerate(log)}
    evalrec = {}
    missing = 0
    for q in qual:
        i = idx_of.get(q["c"])
        if i is None:
            missing += 1
            continue
        evalrec[q["c"]] = q
    print(f"[{KEY}] training log commits={len(log)} first={time.strftime('%F', time.gmtime(log[0]['ts']))} "
          f"missing eval commits={missing}", flush=True)
    first_eval_ts = min(log[idx_of[c]]["ts"] for c in evalrec)

    states = {("all", h): State(h) for h in HS}
    wstates = {m: State(DEF_H, months=m) for m in WINDOWS}
    allstates = list(states.values()) + list(wstates.values())

    pid = {}
    nid = [0]

    def getid(p):
        v = pid.get(p)
        if v is None:
            v = nid[0]
            nid[0] += 1
            pid[p] = v
        return v

    qmap = {q["c"]: q for q in qual}
    out_commits = []
    stat = dict(log_commits=len(log), roots_skipped=0, bulk_skipped=0, trained=0, trained_before_eval=0,
                trained_with_tests=0, renames_applied=0, test_renames_by_name=0)
    t_update_before = None
    t_upd0 = time.perf_counter()
    for i, r in enumerate(log):
        if r["sha"] in qmap and r["sha"] in evalrec:
            if t_update_before is None:
                t_update_before = time.perf_counter() - t_upd0
                stat["trained_before_eval"] = stat["trained"]
                build_times = {h: states[("all", h)].add_time for h in HS}
            out_commits.append(evaluate(qmap[r["sha"]], r, i, states, wstates, pid, bm, univ_of(qual, univ, r["sha"]),
                                        cid_of, log))
        if r["root"]:
            stat["roots_skipped"] += 1
            continue
        # renames always applied to the id map
        ents = r["ents"]
        renames = {}
        for st, p, old in ents:
            if st == "R" and old is not None:
                renames[p] = old
                if old in pid:
                    pid[p] = pid.pop(old)
                    stat["renames_applied"] += 1
        # basename heuristic for expensive tests deleted+added in the same commit
        dels = [p for st, p, _ in ents if st == "D" and H.is_expensive_base(p)]
        adds = [p for st, p, _ in ents if st == "A" and H.is_expensive_base(p)]
        if dels and adds:
            bd, ba = defaultdict(list), defaultdict(list)
            for p in dels:
                bd[p.rsplit("/", 1)[-1]].append(p)
            for p in adds:
                ba[p.rsplit("/", 1)[-1]].append(p)
            for bn, dl_ in bd.items():
                if len(dl_) == 1 and len(ba.get(bn, [])) == 1 and dl_[0] in pid:
                    pid[ba[bn][0]] = pid.pop(dl_[0])
                    stat["test_renames_by_name"] += 1
        if len(ents) > BULK_TRAIN:
            stat["bulk_skipped"] += 1
            continue
        F, Tt, D = set(), set(), set()
        for st, p, old in ents:
            if st not in "AMR":
                continue
            tg = test_targets(p)
            if tg:
                Tt.update(getid(x) for x in tg)
            elif H.is_code(p):
                F.add(getid(p))
                D.update(ancestors(p))
        if not F and not Tt:
            continue
        if not F:
            continue  # tests only: no code file to link
        rec = (r["ts"], i, tuple(F), tuple(Tt), tuple(D))
        for s in allstates:
            s.add(rec, i)
        stat["trained"] += 1
        if Tt:
            stat["trained_with_tests"] += 1
    total_train = time.perf_counter() - t_upd0
    st1000 = states[("all", 1000)]
    meta = dict(key=KEY, eval_commits=len(out_commits), pairs=sum(len(c["pairs"]) for c in out_commits),
                bulk_train=BULK_TRAIN, window_first_eval=time.strftime("%F", time.gmtime(first_eval_ts)),
                log_first=time.strftime("%F", time.gmtime(log[0]["ts"])), stat=stat,
                cost=dict(log_read_s=log_time, bm25_build_s=bm_build, bm25_docs=len(contents),
                          train_loop_total_s=total_train,
                          build_before_first_eval_s={str(h): build_times[h] for h in HS},
                          add_time_s={str(h): states[("all", h)].add_time for h in HS},
                          adds_H1000=st1000.adds,
                          per_update_ms_H1000=1000 * st1000.add_time / max(1, st1000.adds),
                          per_update_ms_window12=1000 * wstates[12].add_time / max(1, wstates[12].adds),
                          total_s=time.perf_counter() - T0))
    json.dump(dict(meta=meta, commits=out_commits), open(OUT, "w"))
    print(f"[{KEY}] done in {time.perf_counter() - T0:.0f}s stat={stat}", flush=True)


_UNIV = {}


def univ_of(qual, univ, sha):
    if not _UNIV:
        for q, u in zip(qual, univ):
            _UNIV[q["c"]] = u
    return _UNIV[sha]


def tokens_cache():
    return None


def evaluate(q, rec, i, states, wstates, pid, bm, t, cid_of, log):
    tq0 = time.perf_counter()
    N = len(t)
    paths = sorted(t)
    pos_path = {p: k for k, p in enumerate(paths)}
    rng = np.random.default_rng(int(q["c"][:8], 16))
    tiekey = rng.random(N)
    ranks = {}
    ranks_f = {}  # fractional ranks (for fusion)

    def put(name, score):
        ranks[name] = final_ranks(score, tiekey)
        ranks_f[name] = avg_ranks(score)

    # ---- P2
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
    # ---- S1 (BM25) with/without sub-words
    ts0 = time.perf_counter()
    lines = H.code_diff_lines(q["parent"], q["c"], q["code"])
    idents, lits = H.extract_tokens(lines)
    cids = np.array([cid_of[t[p]] for p in paths])
    for sw, name in ((False, "S1"), (True, "S1sw")):
        mask = np.zeros(len(bm[sw].dl), dtype=bool)
        mask[cids] = True
        s = bm[sw].score(bm[sw].query_terms(idents, lits), mask)[cids]
        put(name, s)
    t_s1 = time.perf_counter() - ts0
    put("SP", rrf(ranks_f["P2"], ranks_f["S1"]))
    put("SPsw", rrf(ranks_f["P2"], ranks_f["S1sw"]))

    # ---- co-change
    tc0 = time.perf_counter()
    fp = list(q["code"])
    renamed = {p: old for st, p, old in rec["ents"] if st == "R" and old}
    fids = [pid.get(renamed[f]) if renamed.get(f) in pid else pid.get(f) for f in fp]
    pos = {}
    for k, p in enumerate(paths):
        v = pid.get(p)
        if v is not None:
            pos[v] = k
    names = {None: "inf"}
    cold_files = {}
    for h in HS:
        c1, c2, ncold, nf = states[("all", h)].query(fids, fp, pos, N, ALPHAS, i)
        cold_files[h] = (ncold, nf)
        for a in ALPHAS:
            hn = names.get(h, str(h))
            put(f"C1_{hn}_{a}", c1[a])
            put(f"C2_{hn}_{a}", c2[a])
            put(f"F_{hn}_{a}", rrf(ranks_f[f"C2_{hn}_{a}"], ranks_f["SP"]))
        if h is None:
            c1inf = c1[0.0]
    dn = str(DEF_H)
    put("FALLsw", rrf(ranks_f[f"C2_{dn}_{DEF_A}"], ranks_f["SPsw"]))
    for m, st in wstates.items():
        st.expire(rec["ts"])
        c1, c2, _, _ = st.query(fids, fp, pos, N, [DEF_A], i)
        put(f"C2_w{m}", c2[DEF_A])
        put(f"F_w{m}", rrf(ranks_f[f"C2_w{m}"], ranks_f["SP"]))
        put(f"Fsw_w{m}", rrf(ranks_f[f"C2_w{m}"], ranks_f["SPsw"]))
    t_c = time.perf_counter() - tc0
    # separately timed single default C2 query
    tq1 = time.perf_counter()
    states[("all", DEF_H)].query(fids, fp, pos, N, [DEF_A], i)
    t_c2_single = time.perf_counter() - tq1

    pairs = {}
    rnd = np.array([rng.permutation(N) for _ in range(20)])  # rnd[d][k] = rank-1 of test k in draw d
    for tp in q["mod"]:
        k = pos_path[tp]
        d = {name: int(r[k]) for name, r in ranks.items()}
        d["RANDOM"] = [int(x) + 1 for x in rnd[:, k]]
        d["_unlinked"] = bool(c1inf[k] == 0.0)  # no prior co-change between any changed code file and this test
        pairs[tp] = d
    cold_commit = cold_files[None][0] == cold_files[None][1]
    return dict(c=q["c"], N=N, n_code=len(q["code"]), cold=bool(cold_commit),
                cold_files=cold_files[None], pairs=pairs,
                t=dict(c_all=t_c, c2_single=t_c2_single, s1=t_s1, total=time.perf_counter() - tq0))


if __name__ == "__main__":
    main()
