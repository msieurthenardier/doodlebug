#!/usr/bin/env python3
"""Git-history co-change experiment: do path rules or string rules link a code change to the
expensive tests edited alongside it?  Read-only on git; never runs anything from a clone.

usage: python3 -I histcheck.py <repo_key> <clone_dir> <out_json> [max_commits]
repo_key in: the-one calcom grafana discourse nextjs rust
"""
import bisect
import json
import random
import re
import statistics
import subprocess
import sys
from collections import Counter, defaultdict

KEY, REPO, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
MAXC = int(sys.argv[4]) if len(sys.argv) > 4 else 400
BULK = 30  # sensitivity: commits touching more than this many code files


def git(*a, check=True):
    r = subprocess.run(["git", "-C", REPO, *a], capture_output=True, check=check)
    return r.stdout


# ---------------------------------------------------------------- repo configuration
def is_expensive_base(p):
    if KEY == "the-one":
        return re.fullmatch(r"tests/browser/(.*/)?test_[^/]*\.py", p) is not None
    if KEY == "calcom":
        return p.endswith(".e2e.ts")
    if KEY == "grafana":
        return p.startswith("e2e-playwright/") and p.endswith(".spec.ts")
    if KEY == "discourse":
        return re.fullmatch(r"(plugins/[^/]+/)?spec/system/.*_spec\.rb", p) is not None
    if KEY == "nextjs":
        return re.match(r"test/(e2e|production|development)/", p) is not None and \
            re.search(r"\.test\.(ts|js|tsx|jsx)$", p) is not None
    if KEY == "rust":
        return p.startswith("tests/ui/") and p.endswith(".rs") and "/auxiliary/" not in p
    return False


def rust_base(p):
    """tests/ui sibling files (.stderr/.stdout) -> owning .rs path, else None"""
    if KEY == "rust" and p.startswith("tests/ui/") and "/auxiliary/" not in p:
        m = re.fullmatch(r"(.*)\.(stderr|stdout)", p)
        if m:
            return m.group(1) + ".rs"
    return None


def rust_bases(p):
    """candidate owning .rs paths for a .stderr/.stdout (foo.bar.stderr -> foo.bar.rs and foo.rs)"""
    b = rust_base(p)
    if not b:
        return []
    out = [b]
    m = re.fullmatch(r"(.*)\.\w+\.rs", b)
    if m:
        out.append(m.group(1) + ".rs")
    return out


CODE_EXT = {".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".rb", ".rs", ".go", ".css", ".scss",
            ".erb", ".hbs", ".gjs", ".gts", ".vue", ".java", ".kt", ".svelte", ".html", ".sh"}
NONCODE_SEG = {"test", "tests", "spec", "specs", "__tests__", "__mocks__", "__mock__", "e2e", "e2e-playwright",
               "playwright", "cypress", "fixtures", "fixture", "testdata", "__snapshots__", "snapshots",
               "mocks", "docs", "doc", "node_modules", "generated", "vendor", "missions", "evals", "sorties",
               "squawks", "maintenance", ".github", "test-utils", "testing", "benches", "ui-tests"}
NONCODE_NAME = re.compile(
    r"(\.test\.|\.spec\.|\.e2e\.|_test\.|_spec\.|(^|/)test_[^/]*\.py$|\.stories\.|\.snap$|\.d\.ts$|\.gen\.|"
    r"\.generated\.|\.min\.js$|(^|/)conftest\.py$|_gen\.go$|\.pb\.go$)")


def is_code(p):
    if is_expensive_base(p):
        return False
    ext = "." + p.rsplit(".", 1)[-1] if "." in p.rsplit("/", 1)[-1] else ""
    if ext not in CODE_EXT:
        return False
    segs = p.split("/")[:-1]
    if any(s in NONCODE_SEG for s in segs):
        return False
    if NONCODE_NAME.search(p):
        return False
    return True


# ---------------------------------------------------------------- tokenisation helpers
GENERIC_STEM = {"test", "tests", "spec", "specs", "e2e", "index", "utils", "util", "helpers", "helper", "types",
                "type", "main", "mod", "lib", "common", "base", "default", "constants", "config", "setup", "init",
                "api", "ts", "js", "tsx", "py", "rb", "rs", "browser", "system", "ui"}
STOP_PATH = {"src", "app", "apps", "lib", "libs", "test", "tests", "spec", "specs", "e2e", "components",
             "component", "pkg", "packages", "package", "public", "internal", "core", "utils", "util", "index",
             "main", "mod", "common", "shared", "base", "helpers", "types", "web", "the", "and", "for", "with",
             "browser", "system", "plugins", "plugin", "playwright", "suite", "ui", "js", "ts", "tsx", "jsx",
             "py", "rb", "rs", "css", "scss", "html", "hbs", "gjs", "gts", "erb", "javascripts", "discourse",
             "compiler", "library", "crates", "rustc", "assets", "default", "data", "server", "client",
             "production", "development", "page", "pages", "view", "views", "model", "models", "service",
             "services", "tools", "tool", "config", "next", "test"}


def split_words(s):
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", s)
    s = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", s)
    return [w for w in re.split(r"[^A-Za-z0-9]+", s.lower()) if w]


def path_tokens(p):
    out = []
    segs = p.split("/")
    for i, seg in enumerate(segs):
        if i == len(segs) - 1:
            seg = re.sub(r"\.[A-Za-z0-9]+$", "", seg)
        out.extend(split_words(seg))
    return out


def stem_tokens(p):
    name = p.rsplit("/", 1)[-1]
    name = re.sub(r"\.(test|spec|e2e)(?=\.)", "", name)
    name = re.sub(r"\.[A-Za-z0-9]+$", "", name)
    return [w for w in split_words(name) if w not in GENERIC_STEM]


KEYWORDS = set("""
abstract about after again alias begin break catch class const continue default defer delete double
else elsif ensure enum export extends extern false final finally float for from function global goto
if implements import include inline instanceof interface lambda let loop match module mut new next nil
none null object override package private protected public raise require rescue return self static
struct super switch then this throw trait true try type typeof undefined union unless unsafe until use
using var void when where while with yield async await boolean string number symbol console length
value values index items item data error errors props state event return returns param params args
kwargs options option result results false true other which their there these those would should could
""".split())

IDENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]{4,}")
LIT_RE = re.compile(r"""'([^'\n\\]{4,200})'|"([^"\n\\]{4,200})"|`([^`\n\\]{4,200})`""")


def extract_tokens(lines):
    idents, lits = set(), set()
    for ln in lines:
        if len(ln) > 2000:
            continue
        for m in LIT_RE.finditer(ln):
            lit = m.group(1) or m.group(2) or m.group(3)
            if lit and lit.strip() and len(lit.strip()) >= 4:
                lits.add(lit)
        for m in IDENT_RE.finditer(ln):
            w = m.group(0)
            if w.lower() not in KEYWORDS:
                idents.add(w)
    return idents, lits


IMPORT_RES = [
    re.compile(r"""(?:from|import)\s*\(?\s*['"]([^'"\n]+)['"]"""),
    re.compile(r"""require(?:_relative)?\s*\(?\s*['"]([^'"\n]+)['"]"""),
    re.compile(r"""import\(\s*['"]([^'"\n]+)['"]"""),
    re.compile(r"""^\s*from\s+([A-Za-z_][\w.]*)\s+import""", re.M),
    re.compile(r"""^\s*import\s+([A-Za-z_][\w.]*)""", re.M),
]


def norm_noext(p):
    p = re.sub(r"\.(py|js|jsx|ts|tsx|mjs|cjs|rb|rs|go|css|scss|hbs|gjs|gts|vue|erb|html)$", "", p)
    if p.endswith("/index"):
        p = p[:-6]
    return p


def import_specs(content, testpath):
    """normalised import specifiers: ('rel', resolved_path) or ('abs', spec)"""
    out = set()
    tdir = testpath.rsplit("/", 1)[0] if "/" in testpath else ""
    for rx in IMPORT_RES:
        for m in rx.finditer(content):
            s = m.group(1).strip()
            if s.startswith("."):
                if re.match(r"^\.+[A-Za-z_]", s) and "/" not in s and rx is not IMPORT_RES[0]:
                    pass
                parts = (tdir.split("/") if tdir else [])
                for seg in s.split("/"):
                    if seg == "..":
                        if parts:
                            parts.pop()
                    elif seg not in (".", ""):
                        parts.append(seg)
                out.add(("rel", norm_noext("/".join(parts))))
            else:
                s = s.replace(".", "/") if re.fullmatch(r"[A-Za-z_][\w.]*", s) and "/" not in s else s
                s = re.sub(r"^(@[^/]+/|~/|#)", "", s)
                s = norm_noext(s.lstrip("/"))
                if "/" in s or rx in IMPORT_RES[3:]:
                    out.add(("abs", s))
    return out


# ---------------------------------------------------------------- git reading
def commits():
    args = ["log", "--first-parent", "--format=%H %P"]
    if KEY != "rust":  # rust uses bors merge commits (diff vs first parent = whole PR)
        args.append("--no-merges")
    res = []
    for ln in git(*args).decode().splitlines():
        parts = ln.split()
        if len(parts) >= 2:
            res.append((parts[0], parts[1]))
    return res


def changes(parent, c):
    out = git("diff-tree", "-r", "--no-renames", "--name-status", "-z", parent, c).split(b"\0")
    res = []
    i = 0
    while i + 1 < len(out):
        st = out[i].decode()
        if not st:
            break
        res.append((st[0], out[i + 1].decode("utf-8", "replace")))
        i += 2
    return res


def tree_tests(parent):
    """path -> key for expensive tests at parent (blob shas)."""
    out = git("ls-tree", "-r", "-z", parent).split(b"\0")
    files = {}
    for e in out:
        if not e:
            continue
        meta, path = e.split(b"\t", 1)
        files[path.decode("utf-8", "replace")] = meta.split()[2].decode()
    tests = {}
    for p, sha in files.items():
        if is_expensive_base(p):
            if KEY == "rust":
                base = p[:-3]
                sib = [files.get(base + ".stderr"), files.get(base + ".stdout")]
                tests[p] = (sha, sib[0], sib[1])
            else:
                tests[p] = (sha,)
    return tests


class Blobs:
    def __init__(self):
        self.cache = {}

    def fetch(self, shas):
        need = [s for s in shas if s and s not in self.cache]
        if not need:
            return
        p = subprocess.Popen(["git", "-C", REPO, "cat-file", "--batch"], stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE)
        # stream requests/responses to avoid deadlock
        import threading

        def feed():
            for s in need:
                p.stdin.write((s + "\n").encode())
            p.stdin.close()
        t = threading.Thread(target=feed)
        t.start()
        for s in need:
            hdr = p.stdout.readline().split()
            if len(hdr) < 3:
                self.cache[s] = ""
                continue
            n = int(hdr[2])
            data = p.stdout.read(n)
            p.stdout.read(1)
            self.cache[s] = data.decode("utf-8", "replace")
        t.join()
        p.wait()


def code_diff_lines(parent, c, code_files):
    lines = []
    cf = sorted(code_files)
    for i in range(0, len(cf), 300):
        out = git("diff", "-U0", "--no-color", "--no-renames", "--no-ext-diff", parent, c, "--", *cf[i:i + 300],
                  check=False)
        for ln in out.decode("utf-8", "replace").splitlines():
            if ln[:1] in "+-" and not ln.startswith("+++") and not ln.startswith("---"):
                lines.append(ln[1:])
    return lines


# ---------------------------------------------------------------- phase 1: choose commits
def main():
    allc = commits()
    qual = []
    scanned = 0
    for c, parent in allc:
        # skip shallow-boundary commits (parent object absent)
        if subprocess.run(["git", "-C", REPO, "cat-file", "-e", parent + "^{tree}"],
                          capture_output=True).returncode != 0:
            continue
        scanned += 1
        ch = changes(parent, c)
        code = [p for s, p in ch if is_code(p)]
        mod, added = set(), set()
        for s, p in ch:
            if KEY == "rust":
                b = rust_base(p)
                if is_expensive_base(p):
                    if s == "M":
                        mod.add(p)
                    elif s == "A":
                        added.add(p)
                elif b and s == "M":
                    mod.update(rust_bases(p))
            elif is_expensive_base(p):
                if s == "M":
                    mod.add(p)
                elif s == "A":
                    added.add(p)
        # a .rs that was also added is not a modification
        mod = {m for m in mod if m not in added}
        if code and mod:
            qual.append(dict(c=c, parent=parent, code=code, mod=sorted(mod), added=sorted(added)))
        # count added tests only within qualifying commits (reported below)
    qual_all = len(qual)
    # allc is newest-first; keep newest MAXC
    qual = qual[:MAXC]
    dates = []
    for q in qual:
        dates.append(git("show", "-s", "--format=%cs", q["c"]).decode().strip())
    window = (min(dates), max(dates)) if dates else None
    print(f"[{KEY}] commits scanned={scanned} qualifying={qual_all} used={len(qual)} window={window}", flush=True)

    # ------------------------------------------------------------ phase 2: load test contents
    bl = Blobs()
    if KEY == "rust" and qual:  # blobless clone: batch-prefetch blobs via diff (cat-file would fetch one by one)
        empty = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
        for old in (qual[-1]["parent"], qual[0]["parent"]):
            git("diff", "--numstat", "--no-renames", empty, old, "--", "tests/ui", check=False)
        for q in qual:
            git("diff", "--numstat", "--no-renames", q["parent"], q["c"], "--", "tests/ui", check=False)
    univ = []
    all_keys = {}
    for q in qual:
        t = tree_tests(q["parent"])
        q["mod"] = [m for m in q["mod"] if m in t]
        univ.append(t)
        for p, k in t.items():
            all_keys[k] = None
    shas = set()
    for k in all_keys:
        shas.update(x for x in k if x)
    print(f"[{KEY}] unique test blobs to read: {len(shas)}", flush=True)
    bl.fetch(sorted(shas))
    cid_of = {}
    contents = []
    for k in all_keys:
        cid_of[k] = len(contents)
        contents.append("\n".join(bl.cache.get(x, "") for x in k if x))
    # postings for identifiers
    post = defaultdict(set)
    imports = {}
    for k, cid in cid_of.items():
        for w in set(IDENT_RE.findall(contents[cid])):
            post[w].add(cid)
    hay_parts, offs = [], []
    pos = 0
    for s in contents:
        offs.append(pos)
        hay_parts.append(s)
        pos += len(s) + 1
    hay = "\0".join(hay_parts)
    lit_cache = {}
    grams = set()
    for s_ in contents:
        for i in range(len(s_) - 3):
            grams.add(s_[i:i + 4])

    def lit_postings(lit):
        r = lit_cache.get(lit)
        if r is not None:
            return r
        r = set()
        if any(lit[j:j + 4] not in grams for j in range(len(lit) - 3)):
            lit_cache[lit] = r
            return r
        i = hay.find(lit)
        while i != -1:
            cid = bisect.bisect_right(offs, i) - 1
            r.add(cid)
            i = hay.find(lit, offs[cid] + len(contents[cid]) + 1) if cid + 1 < len(offs) else -1
        lit_cache[lit] = r
        return r

    keep = [i for i, q in enumerate(qual) if q["mod"]]
    qual = [qual[i] for i in keep]
    univ = [univ[i] for i in keep]
    # ------------------------------------------------------------ phase 3: rules
    ptok_cache = {}

    def ptoks(p):
        r = ptok_cache.get(p)
        if r is None:
            r = path_tokens(p)
            ptok_cache[p] = r
        return r

    imp_cache = {}
    rng = random.Random(12345)
    commits_out = []
    for q, t in zip(qual, univ):
        N = len(t)
        paths = sorted(t)
        pid = {p: i for i, p in enumerate(paths)}
        ucids = {}
        for p in paths:
            ucids.setdefault(cid_of[t[p]], []).append(p)
        # --- P1
        sel_p1 = set()
        tt_list = [(p, ptoks(p)) for p in paths]
        stems = [st for st in (stem_tokens(f) for f in q["code"]) if st and len("".join(st)) >= 3]
        for st in {tuple(s) for s in stems}:
            L = len(st)
            for p, tt in tt_list:
                for i in range(len(tt) - L + 1):
                    if tuple(tt[i:i + L]) == st:
                        sel_p1.add(p)
                        break
        # --- P2
        df = Counter()
        for p, tt in tt_list:
            for w in set(tt):
                df[w] += 1
        stopdyn = {w for w, n in df.items() if n > 0.20 * N}

        def good(w):
            return w not in STOP_PATH and w not in stopdyn and len(w) >= 3 and not w.isdigit()
        code_toks = set()
        for f in q["code"]:
            code_toks.update(w for w in ptoks(f) if good(w))
        sel_p2 = {p for p, tt in tt_list if any(w in code_toks for w in set(tt))}
        # --- I1
        code_norm = [norm_noext(f) for f in q["code"]]
        sel_i1 = set()
        for cid, ps in ucids.items():
            for p in ps[:1]:
                pass
        specs_by_cid = {}
        for cid, ps in ucids.items():
            key = (cid, ps[0].rsplit("/", 1)[0])
            sp = imp_cache.get(key)
            if sp is None:
                sp = import_specs(contents[cid], ps[0]) if KEY != "rust" else set()
                imp_cache[key] = sp
            specs_by_cid[cid] = sp
        for cid, ps in ucids.items():
            hit = False
            for kind, s in specs_by_cid[cid]:
                if not s:
                    continue
                for cn in code_norm:
                    if cn == s or (kind == "abs" and cn.endswith("/" + s)):
                        hit = True
                        break
                if hit:
                    break
            if hit:
                sel_i1.update(ps)
        # --- S1
        lines = code_diff_lines(q["parent"], q["c"], q["code"])
        idents, lits = extract_tokens(lines)
        ucid_set = set(ucids)
        thr = 0.05 * N
        kept_i, kept_l = [], []
        sel_cids = set()
        for w in idents:
            ps_ = post.get(w)
            if not ps_:
                continue
            inu = ps_ & ucid_set
            dfc = sum(len(ucids[x]) for x in inu)
            if 0 < dfc <= thr:
                kept_i.append(w)
                sel_cids |= inu
        for lt in lits:
            inu = lit_postings(lt) & ucid_set
            dfc = sum(len(ucids[x]) for x in inu)
            if 0 < dfc <= thr:
                kept_l.append(lt)
                sel_cids |= inu
        # token attribution for examples
        sel_s1 = set()
        for x in sel_cids:
            sel_s1.update(ucids[x])
        tok_for = {}
        for p in q["mod"]:
            cid = cid_of[t[p]]
            hits = [w for w in kept_i if cid in post.get(w, ())] + [lt for lt in kept_l if cid in lit_postings(lt)]
            if hits:
                tok_for[p] = sorted(hits, key=lambda s: (-len(s), s))[:3]
        sel_any = sel_p1 | sel_p2 | sel_i1 | sel_s1
        # RANDOM
        k = len(sel_s1)
        rnd_hits = {p: 0 for p in q["mod"]}
        for _ in range(20):
            samp = set(rng.sample(paths, k)) if k else set()
            for p in q["mod"]:
                if p in samp:
                    rnd_hits[p] += 1
        commits_out.append(dict(
            c=q["c"], n_code=len(q["code"]), N=N, mod=q["mod"], n_added=len(q["added"]),
            code_sample=q["code"][:4], n_idents=len(kept_i), n_lits=len(kept_l),
            sizes=dict(P1=len(sel_p1), P2=len(sel_p2), I1=len(sel_i1), S1=len(sel_s1), ANY=len(sel_any), RANDOM=k),
            hit={p: dict(P1=p in sel_p1, P2=p in sel_p2, I1=p in sel_i1, S1=p in sel_s1, ANY=p in sel_any,
                         RANDOM=rnd_hits[p] / 20) for p in q["mod"]},
            tok=tok_for))
    meta = dict(key=KEY, scanned=scanned, qualifying_total=qual_all, used=len(qual), window=window)
    json.dump(dict(meta=meta, commits=commits_out), open(OUT, "w"))
    print(f"[{KEY}] done", flush=True)


if __name__ == "__main__":
    main()
