#!/usr/bin/env python3
"""Stage 2: training pairs for fine-tuning (E1), from commits strictly before the evaluation window.

For every first-parent commit before the first evaluation commit (same log, same bulk filter <=50 paths as the
replay's training), that changed code files and modified (status M) expensive tests (rust: a modified .rs or a
modified .stderr/.stdout sibling, as in the evaluation pairs), keep: the code diff (same per-file +/- line format as
the evaluation queries) and the text of each modified test at the PARENT commit (as at evaluation time).
Blobs come from the replay clone (blobless): needed blob ids are listed with diff-tree/ls-tree (no blob reads) and
fetched in batches from the clone's own origin (the same request a lazy fetch makes).

usage: python -I stage2_train_pairs.py <key> <hist_clone> <replay_clone> <stage1.pkl> <out.pkl> <replay_dir> <histcheck_dir> [dry]
"""
import pickle
import random
import subprocess
import sys
import time

KEY, HIST, RPL, S1, OUT, RDIR, HCDIR = sys.argv[1:8]
DRY = len(sys.argv) > 8 and sys.argv[8] == "dry"
sys.argv = ["replay", KEY, HIST, RPL, "/dev/null", HCDIR]
sys.dont_write_bytecode = True
sys.path.insert(0, RDIR)
import replay as R  # noqa: E402

H = R.H
MAX_TESTS_PER_COMMIT = 20


def g(*a, inp=None, check=True):
    return subprocess.run(["git", "-C", RPL, "-c", "core.quotepath=false", *a], input=inp, capture_output=True,
                          check=check).stdout


def main():
    T0 = time.perf_counter()
    s1 = pickle.load(open(S1, "rb"))
    eval_shas = {c["c"] for c in s1["commits"]}
    tip = H.git("rev-parse", "HEAD").decode().strip()
    log = R.read_log(tip)
    idx0 = min(i for i, r in enumerate(log) if r["sha"] in eval_shas)
    pre = log[:idx0]
    parents = {}
    for ln in g("log", "--first-parent", "--format=%H %P", tip).decode().splitlines():
        p = ln.split()
        if len(p) >= 2:
            parents[p[0]] = p[1]
    cand = []
    for r in pre:
        if r["root"] or len(r["ents"]) > R.BULK_TRAIN:
            continue
        code = [p for st, p, _ in r["ents"] if st in "AMR" and H.is_code(p)]
        if not code:
            continue
        mod, added = set(), set()
        for st, p, _ in r["ents"]:
            if KEY == "rust":
                if H.is_expensive_base(p):
                    (mod if st == "M" else added if st == "A" else set()).add(p)
                elif H.rust_base(p) and st == "M":
                    mod.update(H.rust_bases(p))
            elif H.is_expensive_base(p) and st == "M":
                mod.add(p)
        mod = sorted(m for m in mod if m not in added)
        if mod:
            cand.append(dict(c=r["sha"], parent=parents.get(r["sha"]), ts=r["ts"], mod=mod))
    cand = [c for c in cand if c["parent"]]
    print(f"[{KEY}] pre-window log commits={len(pre)} candidate commits={len(cand)} "
          f"pairs(before cap)={sum(len(c['mod']) for c in cand)}", flush=True)
    if DRY:
        return
    rng = random.Random(11)
    # ---- list blob ids
    need = set()
    for c in cand:
        raw = g("diff-tree", "-r", "--no-renames", "--raw", "-z", c["parent"], c["c"]).split(b"\0")
        code_files, i = [], 0
        while i + 1 < len(raw):
            meta = raw[i].decode()
            if not meta:
                break
            path = raw[i + 1].decode("utf-8", "replace")
            f = meta.split()
            if H.is_code(path):
                code_files.append(path)
                for o in (f[2], f[3]):
                    if set(o) != {"0"}:
                        need.add(o)
            i += 2
        c["code"] = code_files
        if len(c["mod"]) > MAX_TESTS_PER_COMMIT:
            c["mod"] = sorted(rng.sample(c["mod"], MAX_TESTS_PER_COMMIT))
        want = []
        for m in c["mod"]:
            want.append(m)
            if KEY == "rust":
                want += [m[:-3] + ".stderr", m[:-3] + ".stdout"]
        files = {}
        for j in range(0, len(want), 200):
            for e in g("ls-tree", "-z", c["parent"], "--", *want[j:j + 200]).split(b"\0"):
                if e:
                    meta, path = e.split(b"\t", 1)
                    files[path.decode("utf-8", "replace")] = meta.split()[2].decode()
        c["tkeys"] = {}
        for m in c["mod"]:
            if m not in files:
                continue
            k = (files[m], files.get(m[:-3] + ".stderr"), files.get(m[:-3] + ".stdout")) if KEY == "rust" \
                else (files[m],)
            c["tkeys"][m] = k
            need.update(x for x in k if x)
    print(f"[{KEY}] blobs needed={len(need)} (listing {time.perf_counter() - T0:.0f}s)", flush=True)
    # ---- fetch blobs (blobless clones only)
    tf = time.perf_counter()
    if g("config", "--get", "remote.origin.partialclonefilter", check=False).strip():
        need_l = sorted(need)
        for j in range(0, len(need_l), 4000):
            subprocess.run(["git", "-C", RPL, "-c", "fetch.negotiationAlgorithm=noop", "fetch", "origin", "--no-tags",
                            "--no-write-fetch-head", "--recurse-submodules=no", "--filter=blob:none", "--stdin"],
                           input=("\n".join(need_l[j:j + 4000]) + "\n").encode(), check=True, capture_output=True)
            print(f"[{KEY}] fetched {min(j + 4000, len(need_l))}/{len(need_l)}", flush=True)
    t_fetch = time.perf_counter() - tf
    # ---- read diffs and test texts locally
    H.REPO = RPL  # histcheck's git() and Blobs read this clone from here on
    bl = H.Blobs()
    bl.fetch(sorted({x for c in cand for k in c["tkeys"].values() for x in k if x}))
    out = []
    for c in cand:
        if not c["tkeys"] or not c["code"]:
            continue
        diff = {}
        raw = g("diff", "-U0", "--no-color", "--no-renames", "--no-ext-diff", c["parent"], c["c"], "--",
                *sorted(c["code"])[:300], check=False).decode("utf-8", "replace")
        cur = None
        for ln in raw.split("\n"):
            if ln.startswith("diff --git "):
                cur = None
                continue
            if ln.startswith("+++ ") or ln.startswith("--- "):
                p = ln[4:]
                if p != "/dev/null" and p[:2] in ("a/", "b/"):
                    cur = p[2:]
                    diff.setdefault(cur, [])
                continue
            if cur is not None and ln[:1] in ("+", "-"):
                diff[cur].append(ln[0] + " " + ln[1:].strip()[:300])
        tests = {m: "\n".join(bl.cache.get(x, "") for x in k if x) for m, k in c["tkeys"].items()}
        out.append(dict(c=c["c"], parent=c["parent"], ts=c["ts"], code=c["code"], diff=diff, tests=tests))
    pickle.dump(dict(key=KEY, n_pre_log=len(pre), commits=out, fetch_s=t_fetch, n_blobs=len(need)),
                open(OUT, "wb"), protocol=4)
    print(f"[{KEY}] stage2 commits={len(out)} pairs={sum(len(c['tests']) for c in out)} "
          f"fetch={t_fetch:.0f}s total={time.perf_counter() - T0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
