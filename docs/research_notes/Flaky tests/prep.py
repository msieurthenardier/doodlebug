"""Extract text-only flake features from each test file as it was at the earliest locally available merge base.
Read-only git (lazy fetch disabled by pointing the remote at a nonexistent URL); nothing from the repos is executed.
usage: python -I prep.py <cases_dir> <replay_dir> <out.json>"""
import json, re, subprocess, sys
CD, RD, OUT = sys.argv[1:4]
FEAT = {
 "sleep":  r"sleep|waitForTimeout|setTimeout|wait\(\s*\d|\bdelay\b|\bpause\b",
 "timeout": r"timeout",
 "retry":  r"retry|retries|eventually|\bpoll|waitFor|wait_for|toPass",
 "anim":   r"animat|transition|scroll|hover|drag|resiz|viewport",
 "net":    r"fetch|https?:|request|route\(|intercept|websocket|network|\bapi\b|ajax|xhr|stub_request|webmock",
 "clock":  r"Date\.now|new Date|Time\.|freeze_time|travel_to|clock|timezone|moment|dayjs",
 "random": r"random|\brand\(|shuffle|faker|uuid|\bsample\b",
 "shared": r"beforeAll|before\(:all|before_all|\bglobal|process\.env|localStorage|sessionStorage|cookie|let!|@@|Rails\.cache|Redis|SiteSetting",
 "order":  r"serial|\.only|configure\(|\border\b|sequence",
 "skip":   r"\bskip|fixme|pending|\bxit\b|flaky|flake",
 "browser": r"page\.|visit|click|\bfind\(|capybara|playwright|selenium|browser",
}
RX = {k: re.compile(v, re.I) for k, v in FEAT.items()}
NT = re.compile(r"\b(it|test|scenario|specify)\b\s*[(\"'`]")
out = {}
for key in ("discourse", "grafana", "nextjs"):
    c = json.load(open(f"{CD}/{key}.cases.json"))
    tests = sorted({p["t"] for p in c["pairs"]})
    mbs = sorted({(x["mb_date"], x["mb"]) for x in c["cases"]})
    G = ["git", "-C", f"{RD}/{key}", "-c", "remote.origin.url=/nonexistent", "-c", "core.quotepath=false"]
    have = {}
    for d, mb in mbs:
        todo = [t for t in tests if t not in have]
        if not todo:
            break
        r = subprocess.run(G + ["cat-file", "--batch-check"], input="".join(f"{mb}:{t}\n" for t in todo).encode(), capture_output=True)
        for t, l in zip(todo, r.stdout.decode().splitlines()):
            if not l.endswith("missing"):
                have[t] = (mb, d)
    byc = {}
    for t, (mb, d) in have.items():
        byc.setdefault(mb, []).append(t)
    res = {}
    for mb, ts in byc.items():
        r = subprocess.run(G + ["cat-file", "--batch"], input="".join(f"{mb}:{t}\n" for t in ts).encode(), capture_output=True)
        buf, pos = r.stdout, 0
        for t in ts:
            nl = buf.index(b"\n", pos)
            hdr = buf[pos:nl].split()
            n = int(hdr[2])
            txt = buf[nl + 1:nl + 1 + n].decode("utf-8", "replace")
            pos = nl + 1 + n + 1
            f = {k: len(rx.findall(txt)) for k, rx in RX.items()}
            f["lines"] = txt.count("\n") + 1
            f["ntests"] = len(NT.findall(txt))
            f["date"] = have[t][1]
            res[t] = f
    out[key] = res
    print(key, len(tests), "tests", len(res), "with content")
json.dump(out, open(OUT, "w"))
