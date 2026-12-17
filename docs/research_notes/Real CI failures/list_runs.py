"""List workflow runs per day (read-only) and write compact records.
usage: python -I list_runs.py <scriptdir> <owner/repo> <workflow_id> <event> <from YYYY-MM-DD> <to YYYY-MM-DD> <out.jsonl>
"""
import datetime as dt
import json
import sys

sys.path.insert(0, sys.argv[1])
import ghc  # noqa: E402

REPO, WF, EV, D0, D1, OUT = sys.argv[2:8]


def compact(r):
    return dict(id=r["id"], event=r["event"], branch=r.get("head_branch"), sha=r["head_sha"],
                head_repo=(r.get("head_repository") or {}).get("full_name"), attempt=r.get("run_attempt"),
                conclusion=r.get("conclusion"), status=r.get("status"), created=r["created_at"],
                started=r.get("run_started_at"), updated=r.get("updated_at"),
                prs=[p["number"] for p in r.get("pull_requests") or []
                     if p.get("base", {}).get("repo", {}).get("name") == REPO.split("/")[1]],
                run_number=r.get("run_number"))


def fetch_range(q):
    out, page = [], 1
    while True:
        d = ghc.get(f"repos/{REPO}/actions/workflows/{WF}/runs?per_page=100&event={EV}&created={q}&page={page}")
        if d is None:
            break
        rs = d.get("workflow_runs", [])
        out.extend(rs)
        if len(rs) < 100 or page * 100 >= min(1000, d.get("total_count", 0)):
            return out, d.get("total_count", 0)
        page += 1
    return out, 0


day = dt.date.fromisoformat(D0)
end = dt.date.fromisoformat(D1)
n = 0
with open(OUT, "w") as f:
    while day <= end:
        rs, tot = fetch_range(day.isoformat())
        if tot > 1000:  # split the day into 4 slices
            rs = []
            for h0, h1 in ((0, 5), (6, 11), (12, 17), (18, 23)):
                q = f"{day}T{h0:02d}:00:00Z..{day}T{h1:02d}:59:59Z"
                part, t2 = fetch_range(q)
                if t2 > 1000:
                    sys.stderr.write(f"WARNING {q}: {t2} > 1000, truncated\n")
                rs.extend(part)
        for r in rs:
            f.write(json.dumps(compact(r)) + "\n")
            n += 1
        day += dt.timedelta(days=1)
print(f"{REPO} {EV}: {n} runs, api calls {ghc.CALLS[0]}", file=sys.stderr)
