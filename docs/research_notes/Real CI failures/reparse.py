"""Re-parse stored job logs (grafana, discourse) with the current fetch_logs.Parser.  usage: python -I reparse.py <scriptdir> <key> <logs.jsonl>"""
import gzip, json, os, sys
SD, key, path = sys.argv[1:4]
sys.argv = ["x", SD, key, "o/r", "/dev/null", "/dev/null"]
src = open(SD + "/fetch_logs.py").read().split("done = set()")[0]
exec(compile(src, "fl", "exec"))
out, ch = [], 0
for ln in open(path):
    d = json.loads(ln)
    p = os.path.join(KEEP_DIR, f"{d['job']}.log.gz")
    if os.path.exists(p) and d["status"] in ("ok", "empty", "mass"):
        P = Parser()
        n = 0
        for raw in gzip.open(p):
            P.line(raw.decode("utf-8", "replace")); n += 1
        tests, npass = P.final()
        st = "mass" if len(tests) > MASS else ("ok" if tests else "empty")
        if st != d["status"] or tests[:200] != d["tests"]:
            ch += 1
        d.update(status=st, tests=tests[:200] if st == "mass" else tests, n_distinct=P.n_distinct(), rspec_passes=npass)
    out.append(d)
with open(path, "w") as f:
    for d in out:
        f.write(json.dumps(d) + "\n")
print(key, path, "changed", ch, "of", len(out))
