#!/usr/bin/env python3
"""Aggregate histcheck JSON outputs into markdown. usage: aggregate.py <outdir> <hist_workspace_dir>"""
import json, statistics, subprocess, sys, os
OUT, WS = sys.argv[1], sys.argv[2]
REPOS = [("the-one", "the-one", "tests/browser/**/test_*.py"),
         ("calcom", "cal.com", "*.e2e.ts (apps/web/playwright etc.)"),
         ("grafana", "grafana", "e2e-playwright/**/*.spec.ts"),
         ("discourse", "discourse", "spec/system/**/*_spec.rb + plugins/*/spec/system/**/*_spec.rb"),
         ("nextjs", "next.js", "test/{e2e,production,development}/**/*.test.{ts,js,tsx,jsx}"),
         ("rust", "rust", "tests/ui/**/*.rs (not auxiliary/), content = .rs + .stderr/.stdout siblings")]
RULES = ["P1", "P2", "I1", "S1", "ANY", "RANDOM"]

def subj(key, c):
    try:
        return subprocess.run(["git", "-C", f"{WS}/{key}", "show", "-s", "--format=%s", c], capture_output=True).stdout.decode().strip()[:90]
    except Exception:
        return ""

def stats(commits):
    pairs = [(cm, p, h) for cm in commits for p, h in cm["hit"].items()]
    r = {}
    for rule in RULES:
        r[rule] = sum(h[rule] for _, _, h in pairs) / len(pairs) if pairs else 0
    r["_rnd"] = {rule: sum(cm["sizes"][rule] / cm["N"] for cm, _, _ in pairs) / len(pairs) if pairs else 0 for rule in RULES}
    sz = {}
    for rule in RULES:
        n = [cm["sizes"][rule] for cm in commits]
        pc = [100 * cm["sizes"][rule] / cm["N"] for cm in commits]
        sz[rule] = (statistics.mean(n), statistics.median(n), statistics.mean(pc), statistics.median(pc))
    npth = [(cm, p, h) for cm, p, h in pairs if not (h["P1"] or h["P2"])]
    pth_only = sum(h["S1"] for _, _, h in npth) / len(npth) if npth else 0
    ns = [(cm, p, h) for cm, p, h in pairs if not h["S1"]]
    s_only = sum(h["P1"] or h["P2"] for _, _, h in ns) / len(ns) if ns else 0
    return pairs, r, sz, (len(npth), pth_only), (len(ns), s_only)

def table(commits):
    pairs, r, sz, a, b = stats(commits)
    L = ["| rule | recall | random recall at same size (expected) | mean sel. (tests) | median sel. | mean % of all | median % of all |", "|---|---|---|---|---|---|---|"]
    for rule in RULES:
        m, md, pm, pmd = sz[rule]
        L.append(f"| {rule} | {100*r[rule]:.1f}% | {100*r['_rnd'][rule]:.1f}% | {m:.1f} | {md:.0f} | {pm:.1f}% | {pmd:.1f}% |")
    L.append("")
    L.append(f"- S1 recall on the {a[0]} pairs NOT found by P1 or P2: **{100*a[1]:.1f}%**")
    L.append(f"- P1|P2 recall on the {b[0]} pairs NOT found by S1: **{100*b[1]:.1f}%**")
    return L, pairs, r, sz, a, b

def short(p):
    return p if len(p) < 70 else "..." + p[-67:]

def examples(key, commits):
    pairs = [(cm, p, h) for cm in commits for p, h in cm["hit"].items()]
    cats = [("Found only by strings (S1; none of P1/P2/I1)", lambda h: h["S1"] and not (h["P1"] or h["P2"] or h["I1"])),
            ("Found only by paths/imports (P1/P2/I1; not S1)", lambda h: (h["P1"] or h["P2"] or h["I1"]) and not h["S1"]),
            ("Found by nothing (ANY missed)", lambda h: not h["ANY"])]
    L = []
    for title, f in cats:
        sel = [x for x in pairs if f(x[2])]
        L.append(f"**{title}** ({len(sel)} pairs)")
        step = max(1, len(sel) // 5)
        seen_c = set()
        out = []
        for cm, p, h in sel[::step]:
            if cm["c"] in seen_c:
                continue
            seen_c.add(cm["c"])
            out.append((cm, p, h))
            if len(out) == 5:
                break
        for cm, p, h in out:
            tok = cm["tok"].get(p)
            t = f", token `{'`, `'.join(x[:50] for x in tok)}`" if tok and "strings" in title else ""
            code = ", ".join(short(x) for x in cm["code_sample"][:2])
            extra = ""
            if "nothing" in title:
                extra = f" [{cm['n_code']} code files; {cm['n_idents']} ident / {cm['n_lits']} literal tokens survived the frequency filter, none present in this test]"
            L.append(f"- `{cm['c'][:9]}` {subj(key, cm['c'])!r}: test `{short(p)}` <- code `{code}`{t}{extra}")
        L.append("")
    return L

def main():
    md = []
    cross = []
    for key, name, glob in REPOS:
        fn = f"{OUT}/{key}.json"
        if not os.path.exists(fn):
            continue
        d = json.load(open(fn))
        cm = d["commits"]; meta = d["meta"]
        L, pairs, r, sz, a, b = table(cm)
        added = sum(c["n_added"] for c in cm)
        meanN = statistics.mean(c["N"] for c in cm)
        md += [f"## {name}", "",
               f"- Glob: `{glob}`", f"- Window of used commits: {meta['window'][0]} .. {meta['window'][1]}; commits scanned {meta['scanned']}, qualifying {meta['qualifying_total']}, used {meta['used']} (newest first, cap)",
               f"- **N commits = {len(cm)}**, **link pairs = {len(pairs)}**, added expensive tests excluded = {added}, expensive tests at parent: mean {meanN:.0f} (min {min(c['N'] for c in cm)}, max {max(c['N'] for c in cm)})",
               f"- Small-N flag: {'YES, small set (N<100 commits)' if len(cm) < 100 else 'no'}", ""] + L + [""]
        bulk = [c for c in cm if c["n_code"] <= 30]
        L2, pairs2, r2, sz2, a2, b2 = table(bulk)
        md += [f"Sensitivity, excluding bulk commits (>30 code files): {len(bulk)} commits, {len(pairs2)} pairs; recall P1 {100*r2['P1']:.1f}%, P2 {100*r2['P2']:.1f}% (mean sel {sz2['P2'][2]:.1f}%), I1 {100*r2['I1']:.1f}%, S1 {100*r2['S1']:.1f}% (mean sel {sz2['S1'][2]:.1f}%), ANY {100*r2['ANY']:.1f}% (mean sel {sz2['ANY'][2]:.1f}%), RANDOM {100*r2['RANDOM']:.1f}%.", ""]
        md += ["### Examples", ""] + examples(key, cm)
        cross.append((name, len(cm), len(pairs), r, sz, a, b))
    ct = ["| repo | commits | pairs | P1 | P2 | I1 | S1 | ANY | RANDOM (S1 size) | mean sel% P1/P2/I1/S1/ANY | rnd@P2 size | rnd@S1 size | S1 on not-P1/P2 | P1/P2 on not-S1 |", "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for name, n, np_, r, sz, a, b in cross:
        sel = "/".join(f"{sz[x][2]:.0f}" for x in ["P1", "P2", "I1", "S1", "ANY"])
        ct.append(f"| {name} | {n} | {np_} | " + " | ".join(f"{100*r[x]:.0f}%" for x in RULES) + f" | {sel} | {100*r['_rnd']['P2']:.0f}% | {100*r['_rnd']['S1']:.0f}% | {100*a[1]:.0f}% (n={a[0]}) | {100*b[1]:.0f}% (n={b[0]}) |")
    print("\n".join(["# CROSS", ""] + ct + [""] + md))
main()
