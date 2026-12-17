import sys, importlib.util
key, path = sys.argv[2], sys.argv[3]
sys.argv = ["x", sys.argv[1], key, "o/r", "/dev/null", "/dev/null"]
src = open(sys.argv[1] + "/fetch_logs.py").read().split("done = set()")[0]
exec(compile(src, "fl", "exec"))
P = Parser()
for ln in open(path, encoding="utf-8", errors="replace"):
    P.line(ln)
print(P.final(), P.n_distinct())
