"""Fetch jobs (all attempts) for candidate runs (failure or attempt>1). Read-only.
usage: python -I list_jobs.py <scriptdir> <owner/repo> <runs.jsonl> <out.jsonl> [branch_filter] [since YYYY-MM-DD]
"""
import json
import os
import sys

sys.path.insert(0, sys.argv[1])
import ghc  # noqa: E402

REPO, RUNS, OUT = sys.argv[2:5]
BR = sys.argv[5] if len(sys.argv) > 5 and sys.argv[5] != "-" else None
SINCE = sys.argv[6] if len(sys.argv) > 6 else ""

done = set()
if os.path.exists(OUT):
    for ln in open(OUT):
        done.add(json.loads(ln)["run"])
rs = [json.loads(ln) for ln in open(RUNS)]
cand = [r for r in rs if (r["conclusion"] == "failure" or (r["attempt"] or 1) > 1)
        and (BR is None or r["branch"] == BR) and r["created"] >= SINCE]
cand.sort(key=lambda r: r["created"], reverse=True)
print(f"{REPO}: {len(cand)} candidate runs", file=sys.stderr, flush=True)
from concurrent.futures import ThreadPoolExecutor


def pages(r, per):
    jobs, page = [], 1
    while True:
        d = ghc.get(f"repos/{REPO}/actions/runs/{r['id']}/jobs?per_page={per}&filter=all&page={page}", tries=3)
        if not d:
            break
        js = d.get("jobs", [])
        jobs.extend(js)
        if len(js) < per or page * per >= d.get("total_count", 0):
            break
        page += 1
    return jobs


def work(r):
    jobs = None
    for per in (100, 30, 10):
        try:
            jobs = pages(r, per)
            break
        except RuntimeError:
            continue
    if jobs is None:
        return dict(run=r["id"], jobs=[], error=True)
    comp = [dict(id=j["id"], name=j["name"], att=j.get("run_attempt"), concl=j.get("conclusion"),
                 started=j.get("started_at"), completed=j.get("completed_at"),
                 steps=[(s["name"], s.get("conclusion")) for s in j.get("steps") or []
                        if s.get("conclusion") not in ("skipped", "success")])
            for j in jobs]
    return dict(run=r["id"], jobs=comp)


todo = [r for r in cand if r["id"] not in done]
with open(OUT, "a") as f, ThreadPoolExecutor(int(os.environ.get("RF_THREADS", "4"))) as ex:
    for k, res in enumerate(ex.map(work, todo)):
        f.write(json.dumps(res) + "\n")
        f.flush()
        if k % 100 == 0:
            print(f"{REPO}: {k}/{len(todo)} calls={ghc.CALLS[0]}", file=sys.stderr, flush=True)
print(f"{REPO}: done calls={ghc.CALLS[0]}", file=sys.stderr)
