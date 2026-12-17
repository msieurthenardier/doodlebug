"""Turn CI runs/jobs/parsed logs into real-failure cases with flake filtering.  Read-only on GitHub
(GET only) and on git (fetch of PR commits into a doodlebug-owned blobless clone only).

usage: python -I build_cases.py <scriptdir> <histcheck_dir> <key> <owner/repo> <default_branch> <replay_clone> <workdir> <out_dir>
workdir holds runs/<key>.<event>.jsonl, jobs/<key>.{pr,push}.jsonl, logs/<key>.{pr,push}.jsonl
"""
import datetime as dt
import json
import os
import subprocess
import sys
from collections import Counter, defaultdict

SD, HCDIR, KEY, REPO, DEF, RPL, WD, OUTD = sys.argv[1:9]
sys.path.insert(0, SD)
import ghc  # noqa: E402

sys.argv = ["histcheck", KEY, RPL, "/dev/null"]
sys.path.insert(0, HCDIR)
import histcheck as H  # noqa: E402

MASS = 50
DAY = 86400
EV = "pull_request_target" if KEY == "calcom" else "pull_request"
os.makedirs(OUTD, exist_ok=True)
C = Counter()   # counts reported in results


def ts(s):
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp() if s else None


def jl(p):
    return [json.loads(x) for x in open(p)] if os.path.exists(p) else []


def is_job(name):
    if KEY == "grafana":
        return name.startswith("Playwright E2E tests")
    if KEY == "discourse":
        return name.endswith(" system")
    if KEY == "nextjs":
        bad = ("unit", "cargo", "wasm", "wasi", "bench", "devlow", "NFT", "integration", "types")
        return name.startswith("test ") and not any(b in name for b in bad)
    return False


def git(*a, check=True):
    r = subprocess.run(["git", "-C", RPL, "-c", "core.quotepath=false", *a], capture_output=True, check=check)
    return r.stdout.decode("utf-8", "replace")


FETCHED = os.path.join(OUTD, f"{KEY}.fetched.json")


def fetch(shas):
    """fetch PR commits into the blobless clone.  Never probes objects first: in a partial clone a
    probe of a missing object triggers a lazy fetch of its whole history."""
    st = json.load(open(FETCHED)) if os.path.exists(FETCHED) else {}
    need = [s for s in dict.fromkeys(shas) if s not in st]
    for i in range(0, len(need), 40):
        b = need[i:i + 40]
        r = subprocess.run(["git", "-C", RPL, "fetch", "-q", "--no-tags", "origin", *b], capture_output=True)
        if r.returncode == 0:
            st.update({s: True for s in b})
        else:
            for s in b:
                r = subprocess.run(["git", "-C", RPL, "fetch", "-q", "--no-tags", "origin", s], capture_output=True)
                st[s] = r.returncode == 0
        json.dump(st, open(FETCHED, "w"))
    return {s: st.get(s, False) for s in shas}


# ------------------------------------------------------------------ load
SINCE = os.environ.get("RF_SINCE", "")
SINCE_M = (dt.datetime.fromisoformat(SINCE) - dt.timedelta(days=1)).date().isoformat() if SINCE else ""
runs = {r["id"]: r for r in jl(f"{WD}/runs/{KEY}.{EV}.jsonl") if r["created"] >= SINCE}
pruns = {r["id"]: r for r in jl(f"{WD}/runs/{KEY}.push.jsonl") if r["branch"] == DEF and r["created"] >= SINCE_M}
C["window_since"] = SINCE or "all listed"
jobs = {d["run"]: d["jobs"] for d in jl(f"{WD}/jobs/{KEY}.pr.jsonl")}
pjobs = {d["run"]: d["jobs"] for d in jl(f"{WD}/jobs/{KEY}.push.jsonl")}
logs = {d["job"]: d for d in jl(f"{WD}/logs/{KEY}.pr.jsonl")}
plogs = {d["job"]: d for d in jl(f"{WD}/logs/{KEY}.push.jsonl")}
C["pr_runs_listed"] = len(runs)
C["pr_runs_failed"] = sum(1 for r in runs.values() if r["conclusion"] == "failure")
C["pr_runs_jobs_fetched"] = sum(1 for r in jobs if r in runs)


def bkey(r):
    return (r["head_repo"], r["branch"])


def exp_tests(lst):
    return [t for t in lst if H.is_expensive_base(t)]


# executions: one per expensive-test job (any attempt) in PR runs whose jobs we have
EX = []  # dict(run, job, name, att, sha, b, t, concl, status, tests)
for rid, js in jobs.items():
    r = runs.get(rid)
    if not r:
        continue
    for j in js:
        if not is_job(j["name"]):
            continue
        e = dict(run=rid, job=j["id"], name=j["name"], att=j["att"], sha=r["sha"], b=bkey(r),
                 t=ts(j["started"]) or ts(r["created"]), concl=j["concl"], status=None, tests=[])
        if j["concl"] == "failure":
            lg = logs.get(j["id"])
            if lg is None:
                e["status"] = "nolog"
            else:
                e["status"] = lg["status"]
                e["tests"] = exp_tests(lg["tests"])
                e["n_other"] = len(lg["tests"]) - len(e["tests"])
        EX.append(e)
failed = [e for e in EX if e["concl"] == "failure"]
C["exp_jobs_failed"] = len(failed)
for e in failed:
    C["exp_jobs_failed_log_" + e["status"]] += 1
C["exp_jobs_failed_ok_but_no_glob_test"] = sum(1 for e in failed if e["status"] == "ok" and not e["tests"])

# main-branch failures (test, time)
main_fail = defaultdict(list)
for rid, js in pjobs.items():
    r = pruns.get(rid)
    if not r:
        continue
    for j in js:
        if j["concl"] == "failure" and is_job(j["name"]):
            lg = plogs.get(j["id"])
            C["main_exp_jobs_failed"] += 1
            if lg is None:
                C["main_exp_jobs_nolog"] += 1
                continue
            C["main_exp_jobs_log_" + lg["status"]] += 1
            for t in exp_tests(lg["tests"]):
                main_fail[t].append(ts(j["started"]) or ts(r["created"]))

# PR failures by sha
by_sha = defaultdict(list)
for e in EX:
    by_sha[e["sha"]].append(e)
fail_by_test_branch = defaultdict(list)  # test -> [(time, branch)]
for e in failed:
    for t in e["tests"]:
        fail_by_test_branch[t].append((e["t"], e["b"]))

sha_info = {}
pair_rows = []
for sha, es in by_sha.items():
    fes = [e for e in es if e["concl"] == "failure"]
    if not fes:
        continue
    T = sorted({t for e in fes for t in e["tests"]})
    mass = any(e["status"] in ("mass", "skipped_mass_run") for e in fes) or len(T) > MASS
    b = fes[0]["b"]
    sha_info[sha] = dict(b=b, mass=mass, T=T, t0=min(e["t"] for e in fes))
    if not T and not mass:
        continue
    C["shas_with_failing_tests"] += 1
    if mass:
        C["shas_dropped_mass"] += 1
        C["pairs_in_mass_shas"] += len(T)
        continue
    for t in T:
        fx = [e for e in fes if t in e["tests"]]
        execs = {(e["run"], e["att"]) for e in fx}
        tfirst = min(e["t"] for e in fx)
        # flaky: a later execution of the same job name on the same sha where t did not fail
        flaky = False
        for e in fx:
            for o in es:
                if o["name"] != e["name"] or o["job"] == e["job"] or o["t"] is None or o["t"] <= e["t"]:
                    continue
                if o["concl"] == "success" or (o["concl"] == "failure" and o["status"] == "ok" and t not in o["tests"]):
                    flaky = True
        mainb = any(abs(x - tfirst) <= DAY for x in main_fail.get(t, []))
        crosspr = any(abs(x - tfirst) <= DAY and bb != b for x, bb in fail_by_test_branch.get(t, []))
        pair_rows.append(dict(sha=sha, b=b, t=t, tfirst=tfirst, n_exec=len(execs), flaky=flaky, mainb=mainb,
                              crosspr=crosspr, jobs=[e["job"] for e in fx], runs=sorted({e["run"] for e in fx})))

C["pairs_total"] = len(pair_rows)
surv = []
for p in pair_rows:
    if p["flaky"]:
        C["pairs_drop_flaky_rerun"] += 1
    elif p["mainb"]:
        C["pairs_drop_main_pm1d"] += 1
    elif p["crosspr"]:
        C["pairs_drop_other_pr_pm1d"] += 1
    else:
        surv.append(p)
C["pairs_after_filters"] = len(surv)

# ------------------------------------------------------------------ later-push confirmation
runs_by_b = defaultdict(list)
for r in runs.values():
    runs_by_b[bkey(r)].append(r)
for v in runs_by_b.values():
    v.sort(key=lambda r: r["created"])


def later_run_status(r, t):
    """'pass' if every expensive job of the run's latest attempt completed and t did not fail; 'fail' if t
    failed; None if unknown (cancelled, skipped, missing logs, no expensive job)."""
    js = jobs.get(r["id"])
    if js is None:
        if r["conclusion"] != "success":
            return None
        d = ghc.get(f"repos/{REPO}/actions/runs/{r['id']}/jobs?per_page=100&filter=latest")
        js = [dict(id=j["id"], name=j["name"], att=j.get("run_attempt"), concl=j.get("conclusion")) for j in
              (d or {}).get("jobs", [])]
        if d and d.get("total_count", 0) > 100:
            d2 = ghc.get(f"repos/{REPO}/actions/runs/{r['id']}/jobs?per_page=100&filter=latest&page=2")
            js += [dict(id=j["id"], name=j["name"], att=j.get("run_attempt"), concl=j.get("conclusion"))
                   for j in (d2 or {}).get("jobs", [])]
    else:
        mx = max((j["att"] or 1) for j in js) if js else 1
        js = [j for j in js if (j["att"] or 1) == mx] or js
    ex = [j for j in js if is_job(j["name"]) and j["concl"] != "skipped"]  # skipped = not configured to run
    if not ex:
        return None
    for j in ex:
        if j["concl"] not in ("success", "failure"):
            return None
    for j in ex:
        if j["concl"] == "failure":
            lg = logs.get(j["id"])
            if lg is None or lg["status"] != "ok":
                return None
            if t in lg["tests"]:
                return "fail"
    return "pass"


def pr_own(mb, sha):
    out = git("diff-tree", "-r", "--no-renames", mb, sha)
    res = {}
    for ln in out.splitlines():
        if not ln.startswith(":"):
            continue
        meta, path = ln.split("\t", 1)
        res[path] = meta.split()[3]
    return res


def mergebase(sha):
    out = git("merge-base", sha, "refs/heads/" + DEF, check=False).strip()
    return out or None


need = set()
for p in surv:
    need.add(p["sha"])
    for r in runs_by_b[p["b"]]:
        if r["sha"] != p["sha"] and ts(r["created"]) > p["tfirst"]:
            need.add(r["sha"])
print(f"[{KEY}] fetching {len(need)} PR commits", file=sys.stderr, flush=True)
got = fetch(sorted(need))
C["pr_commits_fetch_failed"] = sum(1 for v in got.values() if not v)
mb_cache = {}


def mb_of(s):
    if s not in mb_cache:
        mb_cache[s] = mergebase(s) if got.get(s) else None
    return mb_cache[s]


for p in surv:
    p["confirm"] = []
    if p["n_exec"] >= 2:
        p["confirm"].append("repeat")
    p["later"] = None
    for r in runs_by_b[p["b"]]:
        if r["sha"] == p["sha"] or ts(r["created"]) <= p["tfirst"]:
            continue
        st = later_run_status(r, p["t"])
        if st is None:
            continue
        if st == "fail":
            continue
        # passed on a later push: did the PR's own changes to code (or to this test) change?
        m1, m2 = mb_of(p["sha"]), mb_of(r["sha"])
        if not (m1 and m2):
            p["later"] = "pass_git_unknown"
            break
        a, b2 = pr_own(m1, p["sha"]), pr_own(m2, r["sha"])
        main_changed = set(pr_own(m1, m2)) if m1 != m2 else set()
        changed = False
        for path in set(a) | set(b2):
            if a.get(path) == b2.get(path):
                continue
            if path in main_changed:
                continue  # main also changed it between the two merge bases: not evidence of a PR fix
            if H.is_code(path) or path == p["t"]:
                changed = True
                break
        p["later"] = "pass_changed" if changed else "pass_unchanged"
        p["later_sha"] = r["sha"]
        p["later_run"] = r["id"]
        break
    if p["later"] == "pass_changed":
        p["confirm"].append("fixed_later")

final = []
for p in surv:
    if p["later"] == "pass_unchanged":
        C["pairs_drop_passed_later_without_change"] += 1
        continue
    final.append(p)
C["pairs_filtered"] = len(final)
C["pairs_confirmed"] = sum(1 for p in final if p["confirm"])
C["pairs_confirmed_repeat"] = sum(1 for p in final if "repeat" in p["confirm"])
C["pairs_confirmed_fixed_later"] = sum(1 for p in final if "fixed_later" in p["confirm"])

# ------------------------------------------------------------------ cases: one per PR branch
byb = defaultdict(lambda: defaultdict(list))
for p in final:
    byb[p["b"]][p["sha"]].append(p)
cases = []
for b, shas in byb.items():
    order = sorted(shas, key=lambda s: min(x["tfirst"] for x in shas[s]))
    conf = [s for s in order if any(x["confirm"] for x in shas[s])]
    pick = conf[0] if conf else order[0]
    ps = shas[pick]
    mb = mb_of(pick)
    if not mb:
        C["cases_drop_no_mergebase"] += 1
        continue
    # PR number and base
    run0 = runs[ps[0]["runs"][0]]
    prn = run0["prs"][0] if run0["prs"] else None
    base = None
    pr = None
    owner = (b[0] or "").split("/")[0]
    if prn:
        pr = ghc.get(f"repos/{REPO}/pulls/{prn}")
    else:
        lst = ghc.get(f"repos/{REPO}/pulls?state=all&head={owner}:{b[1]}&per_page=10") or []
        lst = [x for x in lst if x["head"]["sha"] == pick] or lst
        if not lst:
            lst = ghc.get(f"repos/{REPO}/commits/{pick}/pulls") or []
        pr = lst[0] if lst else None
    if pr:
        prn, base = pr["number"], pr["base"]["ref"]
    if base is not None and base != DEF:
        C["cases_drop_base_not_default"] += 1
        continue
    if prn is None:
        C["cases_pr_number_unknown"] += 1
    univ = H.tree_tests(mb)
    ch = H.changes(mb, pick)
    code = [path for s, path in ch if H.is_code(path)]
    pr_tests = {path: s for s, path in ch if H.is_expensive_base(path)}
    tests, new = [], []
    for x in ps:
        if x["t"] in univ:
            tests.append(dict(t=x["t"], confirm=x["confirm"], n_exec=x["n_exec"], pr_status=pr_tests.get(x["t"]),
                              later=x["later"], runs=x["runs"]))
        elif pr_tests.get(x["t"]) == "A":
            new.append(x["t"])
        else:
            C["case_tests_not_in_repo_dropped"] += 1
    C["case_tests_new_in_pr_dropped"] += len(new)
    if not tests:
        C["cases_drop_no_rankable_test"] += 1
        continue
    cases.append(dict(key=KEY, b=list(b), pr=prn, base=base, sha=pick, mb=mb,
                      mb_date=git("show", "-s", "--format=%cI", mb).strip(), N=len(univ), n_code=len(code),
                      code=code, pr_tests=pr_tests, tests=tests, new_tests_dropped=new,
                      confirmed=any(x["confirm"] for x in tests),
                      run_url=f"https://github.com/{REPO}/actions/runs/{ps[0]['runs'][0]}"))
C["cases"] = len(cases)
C["cases_confirmed"] = sum(1 for c in cases if c["confirmed"])
C["case_tests"] = sum(len(c["tests"]) for c in cases)
C["case_tests_confirmed"] = sum(1 for c in cases for x in c["tests"] if x["confirm"])
C["cases_no_code_change"] = sum(1 for c in cases if c["n_code"] == 0)
C["case_tests_modified_by_pr"] = sum(1 for c in cases for x in c["tests"] if x["pr_status"])
C["branches_with_filtered_pairs"] = len(byb)
json.dump(dict(counts=C, cases=cases, pairs=pair_rows), open(os.path.join(OUTD, f"{KEY}.cases.json"), "w"),
          indent=1, default=list)
print(json.dumps(C, indent=1), file=sys.stderr)
