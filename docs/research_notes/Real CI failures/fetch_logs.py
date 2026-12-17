"""Stream logs of failed expensive-test jobs and extract failing test files.  Read-only; logs are
untrusted text: only matched by regex, never executed or followed.

usage: python -I fetch_logs.py <scriptdir> <key> <owner/repo> <jobs.jsonl> <out.jsonl> [max_jobs]
key: nextjs | grafana | discourse
Output, one line per job: {job, run, name, att, status: ok|mass|missing|empty, tests: [...], n_lines}
"""
import gzip
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, sys.argv[1])
import ghc  # noqa: E402

KEY, REPO, JOBS, OUT = sys.argv[2:6]
MAXJ = int(sys.argv[6]) if len(sys.argv) > 6 else 10 ** 9
MASS = int(os.environ.get("RF_MASS", "50"))
KEEP_DIR = os.path.join(ghc.ROOT, "joblogs", KEY)
os.makedirs(KEEP_DIR, exist_ok=True)

TS = re.compile(r"^\d{4}-\d\d-\d\dT[\d:.]+Z ?")
ANSI = re.compile(r"\x1b\[[0-9;]*m|\[[0-9;]+m")
NX_FAIL = re.compile(r"^(test/\S+?\.test\.(?:ts|tsx|js|jsx|mts|mjs|cjs)) failed to pass within \d+ retries")
PW_COUNT = re.compile(r"^\s*(\d+) (failed|flaky|passed|skipped|interrupted|did not run)\b")
PW_ITEM = re.compile(r"^\s*\[[^\]]*\] › (\S+?\.spec\.tsx?):\d+")
RS_ITEM = re.compile(r"^rspec (\./)?(\S+?_spec\.rb)(:\d+|\[[\d:]+\])")


def is_job(name):
    if KEY == "grafana":
        return name.startswith("Playwright E2E tests")
    if KEY == "discourse":
        return name.endswith(" system")
    if KEY == "nextjs":
        if not name.startswith("test "):
            return False
        bad = ("unit", "cargo", "wasm", "wasi", "bench", "devlow", "NFT", "integration", "types")
        return not any(b in name for b in bad)
    return False


class Parser:
    def __init__(self):
        self.tests = []          # final failing tests (ordered, unique)
        self.seen = set()
        self.section = None      # grafana: inside 'N failed' block
        self.rs_sections = [[]]  # discourse: failed examples per rspec pass

    def line(self, raw):
        s = ANSI.sub("", TS.sub("", raw.rstrip("\r\n")))
        if KEY == "nextjs":
            m = NX_FAIL.match(s.strip())
            if m:
                self._add(m.group(1))
        elif KEY == "grafana":
            m = PW_COUNT.match(s)
            if m:
                self.section = m.group(2)
                return
            if self.section == "failed":
                m = PW_ITEM.match(s)
                if m:
                    self._add(m.group(1))
                elif s.strip():
                    self.section = None
        elif KEY == "discourse":
            if "Retrying failed examples" in s:
                self.rs_sections.append([])
                return
            m = RS_ITEM.match(s.strip())
            if m:
                self.rs_sections[-1].append(m.group(2))
                if len(self.rs_sections) == 1:
                    self._add(m.group(2), count_only=True)

    def _add(self, t, count_only=False):
        if t not in self.seen:
            self.seen.add(t)
            if not count_only:
                self.tests.append(t)

    def final(self):
        if KEY == "discourse":
            # after a retry pass, only examples failing again count; without retry pass, the first list
            last = [s for s in self.rs_sections if s]
            out = []
            src = self.rs_sections[-1] if len(self.rs_sections) > 1 else self.rs_sections[0]
            for t in src:
                if t not in out:
                    out.append(t)
            return out, len(last)
        return self.tests, None

    def n_distinct(self):
        return len(self.seen)


def stream(job_id):
    url = f"repos/{REPO}/actions/jobs/{job_id}/logs"
    if ghc.CALLS[0] % 100 == 0:
        ghc.wait_rate()
    for attempt in range(4):
        p = subprocess.Popen(["gh", "api", url], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        ghc.CALLS[0] += 1
        P = Parser()
        n = 0
        keep = [] if KEY != "nextjs" else None
        status = "ok"
        for raw in p.stdout:
            n += 1
            ln = raw.decode("utf-8", "replace")
            if keep is not None:
                keep.append(raw)
            P.line(ln)
            if P.n_distinct() > MASS and KEY == "nextjs":
                status = "mass"
                p.kill()
                break
        p.wait()
        err = p.stderr.read().decode("utf-8", "replace")
        if status == "ok" and p.returncode != 0:
            if "HTTP 404" in err or "HTTP 410" in err:
                return dict(status="missing", tests=[], n_lines=0)
            if "rate limit" in err.lower() or "HTTP 403" in err or "HTTP 429" in err:
                ghc.wait_rate()
                continue
            sys.stderr.write(f"log error {job_id}: {err[:200]}\n")
            continue
        tests, npass = P.final()
        if keep is not None:
            with gzip.open(os.path.join(KEEP_DIR, f"{job_id}.log.gz"), "wb") as f:
                f.writelines(keep)
        if status == "ok" and len(tests) > MASS:
            status = "mass"
        if status == "ok" and not tests:
            status = "empty"
        return dict(status=status, tests=tests if status != "mass" else tests[:200], n_lines=n,
                    n_distinct=P.n_distinct(), rspec_passes=npass)
    return dict(status="error", tests=[], n_lines=0)


done = set()
if os.path.exists(OUT):
    for ln in open(OUT):
        done.add(json.loads(ln)["job"])
todo = []
for ln in open(JOBS):
    d = json.loads(ln)
    for j in d["jobs"]:
        if j["concl"] == "failure" and is_job(j["name"]) and j["id"] not in done:
            todo.append((d["run"], j))
print(f"{KEY}: {len(todo)} failed expensive-test jobs to fetch (cap {MAXJ})", file=sys.stderr, flush=True)
RUNCAP = int(os.environ.get("RF_RUNCAP", "0"))  # next.js: stop fetching a run's jobs once its union exceeds this
union = {}
with open(OUT, "a") as f:
    if os.path.exists(OUT):
        for ln in open(OUT):
            d = json.loads(ln)
            union.setdefault(d["run"], set()).update(d["tests"])
    for k, (run, j) in enumerate(todo[:MAXJ]):
        u = union.setdefault(run, set())
        if RUNCAP and len(u) > RUNCAP:
            r = dict(status="skipped_mass_run", tests=[], n_lines=0)
        else:
            r = stream(j["id"])
            u.update(r["tests"])
        r.update(job=j["id"], run=run, name=j["name"], att=j["att"])
        f.write(json.dumps(r) + "\n")
        f.flush()
        if k % 50 == 0:
            print(f"{KEY}: {k}/{len(todo)} calls={ghc.CALLS[0]}", file=sys.stderr, flush=True)
print(f"{KEY}: done", file=sys.stderr)
