"""Keyword ranking: BM25 over identifiers and literals (S1), path words (P2), and their reciprocal
rank fusion (SP). The formulas, constants and word lists are the research's, restated here;
corpus statistics (N, average length, df) are computed per query over the current documents.
"""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

from doodlebug.cache import Cache

RRF_K = 60
BM25_K1, BM25_B = 1.2, 0.75
MAX_LINE = 2000
BINARY_SNIFF = 8192

IDENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]{4,}")
LIT_RE = re.compile(r"""'([^'\n\\]{4,200})'|"([^"\n\\]{4,200})"|`([^`\n\\]{4,200})`""")

KEYWORDS = frozenset(
    """
abstract about after again alias begin break catch class const continue default defer delete
double else elsif ensure enum export extends extern false final finally float for from function
global goto if implements import include inline instanceof interface lambda let loop match
module mut new next nil none null object override package private protected public raise
require rescue return self static struct super switch then this throw trait true try type
typeof undefined union unless unsafe until use using var void when where while with yield async
await boolean string number symbol console length value values index items item data error
errors props state event return returns param params args kwargs options option result results
false true other which their there these those would should could
""".split()
)

# Words too common in paths to say anything. The research list, minus two words that named one
# repository (the project's own name and its compiler's).
STOP_PATH = frozenset(
    """
src app apps lib libs test tests spec specs e2e components component pkg packages package
public internal core utils util index main mod common shared base helpers types web the and for
with browser system plugins plugin playwright suite ui js ts tsx jsx py rb rs css scss html hbs
gjs gts erb javascripts compiler library crates assets default data server client production
development page pages view views model models service services tools tool config next
""".split()
)

CODE_EXT = frozenset(
    ".py .js .jsx .ts .tsx .mjs .cjs .rb .rs .go .css .scss .erb .hbs .gjs .gts .vue .java .kt "
    ".svelte .html .sh".split()
)
# Directory names that mark a file as not product code. The research list minus names that came
# from one project's own layout.
NONCODE_SEG = frozenset(
    """
test tests spec specs __tests__ __mocks__ __mock__ e2e e2e-playwright playwright cypress fixtures
fixture testdata __snapshots__ snapshots mocks docs doc node_modules generated vendor .github
test-utils testing benches ui-tests
""".split()
)
NONCODE_NAME = re.compile(
    r"(\.test\.|\.spec\.|\.e2e\.|_test\.|_spec\.|(^|/)test_[^/]*\.py$|\.stories\.|\.snap$|\.d\.ts$|"
    r"\.gen\.|\.generated\.|\.min\.js$|(^|/)conftest\.py$|_gen\.go$|\.pb\.go$)"
)


# --- tokenizing --------------------------------------------------------------------------------
def normalize(data: bytes) -> str | None:
    """Text of a file, or None for a binary one (a NUL byte in the first 8 KB)."""
    if b"\0" in data[:BINARY_SNIFF]:
        return None
    return data.decode("utf-8", "replace").replace("\r\n", "\n")


def _usable(text: str) -> str:
    """Drop lines too long to be code; identifiers and literals never span lines."""
    if "\n" not in text and len(text) <= MAX_LINE:
        return text
    return "\n".join(ln for ln in text.split("\n") if len(ln) <= MAX_LINE)


def count_terms(text: str | None) -> Counter:
    """Term counts of one blob: identifiers, and ``"L:"``-prefixed string literals."""
    counts: Counter = Counter()
    if text is None:
        return counts
    text = _usable(text)
    for m in LIT_RE.finditer(text):
        lit = m.group(1) or m.group(2) or m.group(3)
        if lit and len(lit.strip()) >= 4:
            counts["L:" + lit] += 1
    for w in IDENT_RE.findall(text):
        if w.lower() not in KEYWORDS:
            counts[w] += 1
    return counts


def extract_tokens(lines: Iterable[str]) -> tuple[set[str], set[str]]:
    idents: set[str] = set()
    lits: set[str] = set()
    for ln in lines:
        if len(ln) > MAX_LINE:
            continue
        for m in LIT_RE.finditer(ln):
            lit = m.group(1) or m.group(2) or m.group(3)
            if lit and len(lit.strip()) >= 4:
                lits.add(lit)
        for m in IDENT_RE.finditer(ln):
            if m.group(0).lower() not in KEYWORDS:
                idents.add(m.group(0))
    return idents, lits


def split_words(s: str) -> list[str]:
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", s)
    s = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", s)
    return [w for w in re.split(r"[^A-Za-z0-9]+", s.lower()) if w]


def path_tokens(path: str) -> list[str]:
    out: list[str] = []
    segs = path.split("/")
    for i, seg in enumerate(segs):
        if i == len(segs) - 1:
            seg = re.sub(r"\.[A-Za-z0-9]+$", "", seg)
        out.extend(split_words(seg))
    return out


def is_code(path: str) -> bool:
    name = path.rsplit("/", 1)[-1]
    ext = "." + name.rsplit(".", 1)[-1] if "." in name else ""
    if ext not in CODE_EXT:
        return False
    if any(seg in NONCODE_SEG for seg in path.split("/")[:-1]):
        return False
    return NONCODE_NAME.search(path) is None


# --- the query ---------------------------------------------------------------------------------
@dataclass
class Query:
    kind: str  # "diff" | "text"
    chars: int
    idents: set[str] = field(default_factory=set)
    lits: set[str] = field(default_factory=set)
    words: list[str] = field(default_factory=list)  # path words (P2), before the corpus filter
    files: list[str] = field(default_factory=list)  # code files of a diff
    diff_lines: dict[str, list[str]] = field(default_factory=dict)  # code file -> signed lines
    no_query: str | None = None

    @property
    def terms(self) -> list[str]:
        return sorted({*self.idents, *("L:" + lit for lit in self.lits)})


_PREFIX = re.compile(r"^[abciwo]/")
_HUNK = re.compile(r"^@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@")


def is_diff_shaped(text: str) -> bool:
    lines = text.split("\n")
    return any(
        ln.startswith("diff --git ")
        or (ln.startswith("--- ") and i + 1 < len(lines) and lines[i + 1].startswith("+++ "))
        for i, ln in enumerate(lines)
    )


def _diff_path(raw: str) -> str | None:
    path = raw.split("\t")[0]
    return None if path == "/dev/null" else _PREFIX.sub("", path, count=1)


def parse_diff(text: str) -> dict[str, list[str]]:
    """Changed lines per file, parsed hunk by hunk so a removed line starting ``-- `` is content,
    not a header. Both sides of a rename are registered; a one-letter prefix is stripped."""
    return parse_diff_signed(text)[0]


def parse_diff_signed(text: str) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    """``parse_diff``'s result, plus the same changed lines with their sign (``+x``, ``-x``)."""
    lines = text.split("\n")
    files: dict[str, list[str]] = {}
    signed: dict[str, list[str]] = {}
    n, i = len(lines), 0
    while i < n:
        ln = lines[i]
        if ln.startswith("diff --git "):
            rest = ln[len("diff --git ") :]
            half = len(rest) // 2
            if len(rest) % 2 == 1 and rest[:half] == rest[half + 1 :]:
                p = _diff_path(rest[:half])
                if p:
                    files.setdefault(p, [])
            i += 1
        elif ln.startswith("--- ") and i + 1 < n and lines[i + 1].startswith("+++ "):
            old, new = _diff_path(ln[4:]), _diff_path(lines[i + 1][4:])
            for p in (old, new):
                if p:
                    files.setdefault(p, [])
            key = new or old
            current = files[key] if key else []
            current_signed = signed.setdefault(key, []) if key else []
            i += 2
            while i < n and (m := _HUNK.match(lines[i])):
                old_left = int(m.group(1)) if m.group(1) is not None else 1
                new_left = int(m.group(2)) if m.group(2) is not None else 1
                i += 1
                while (old_left > 0 or new_left > 0) and i < n:
                    c = lines[i][:1]
                    if c == "+":
                        new_left -= 1
                        current.append(lines[i][1:])
                        current_signed.append(lines[i])
                    elif c == "-":
                        old_left -= 1
                        current.append(lines[i][1:])
                        current_signed.append(lines[i])
                    elif c in (" ", ""):
                        old_left -= 1
                        new_left -= 1
                    elif c != "\\":
                        break
                    i += 1
                while i < n and lines[i].startswith("\\"):
                    i += 1
        else:
            i += 1
    return files, signed


def _static_words(words: Iterable[str]) -> set[str]:
    return {w for w in words if w not in STOP_PATH and len(w) >= 3 and not w.isdigit()}


def json_text(s: str) -> str:
    """Paths are carried as surrogate-escaped text; make them printable for JSON."""
    return s.encode("utf-8", "backslashreplace").decode("utf-8")


def analyze(text: str, test_ids: Iterable[str]) -> Query:
    """Turn the agent's text into keyword features, or say why there is nothing to search for."""
    if is_diff_shaped(text):
        q = Query("diff", len(text))
        files, signed = parse_diff_signed(text)
        if not files:
            q.no_query = "diff-shaped text with no file that could be parsed"
            return q
        tests = set(test_ids)
        q.files = [p for p in files if is_code(p) and p not in tests]
        if not q.files:
            q.no_query = "the diff changes no code files (only tests, docs or support files)"
            return q
        for p in q.files:
            if signed.get(p):
                q.diff_lines[p] = signed[p]
            idents, lits = extract_tokens(files[p])
            q.idents |= idents
            q.lits |= lits
            q.words.extend(path_tokens(p))
        return q
    q = Query("text", len(text))
    q.idents, q.lits = extract_tokens(text.split("\n"))
    q.words = split_words(text)
    if not q.idents and not q.lits and not _static_words(q.words):
        q.no_query = "the text has no usable words"
    return q


# --- scoring -----------------------------------------------------------------------------------
def bm25(
    cache: Cache, docs: Sequence[Sequence[str]], terms: Sequence[str]
) -> tuple[list[float], dict[int, list[tuple[str, float]]]]:
    """BM25 per document, plus each document's per-term contributions.

    ``docs`` are the distinct member-blob tuples of the tests in scope; N, the average length and
    df count distinct documents. Terms are summed in sorted order, in float64.
    """
    n = len(docs)
    scores = [0.0] * n
    contrib: dict[int, list[tuple[str, float]]] = defaultdict(list)
    if n == 0 or not terms:
        return scores, contrib
    cache.load_documents(docs)
    dl = cache.document_lengths(n)
    avg = sum(dl) / n
    rows = cache.postings(list(terms))
    by_term: dict[str, list[tuple[int, int]]] = defaultdict(list)
    for term, doc, tf in rows:
        by_term[term].append((doc, tf))
    for term in sorted(by_term):
        hits = by_term[term]
        df = len(hits)
        idf = math.log(1 + (n - df + 0.5) / (df + 0.5))
        for doc, tf in hits:
            delta = (
                idf * tf * (BM25_K1 + 1) / (tf + BM25_K1 * (1 - BM25_B + BM25_B * dl[doc] / avg))
            )
            scores[doc] += delta
            contrib[doc].append((term, delta))
    return scores, contrib


def path_scores(ids: Sequence[str], words: Iterable[str]) -> tuple[list[float], list[dict]]:
    """P2: the sum of ln(N/df) over the query's path words that appear in a test's path.
    Words in more than 20% of the test paths are dropped."""
    n = len(ids)
    tokens = [path_tokens(p) for p in ids]
    df: Counter = Counter()
    for tt in tokens:
        df.update(set(tt))
    too_common = {w for w, c in df.items() if c > 0.20 * n}
    keep = _static_words(words) - too_common
    scores = [0.0] * n
    matched: list[dict[str, float]] = [{} for _ in ids]
    for k, tt in enumerate(tokens):
        for w in sorted(set(tt) & keep):
            weight = math.log(n / df[w])
            scores[k] += weight
            matched[k][w] = weight
    return scores, matched


def unmatched_terms(
    query: Query, contrib: dict, matched: Sequence[dict]
) -> tuple[int, list[str], bool]:
    """Query terms that matched no test: ``(term_count, unmatched, nothing_matched)``.

    A term is matched when some test in scope contains it (it has a BM25 contribution; case
    sensitive; literals ``L:``-prefixed). An identifier no test contains is still matched when one
    of its words is a path word that scored for some test. ``unmatched`` is sorted by raw term;
    ``nothing_matched`` means no term matched and no path word scored (also when there are no
    terms)."""
    present = {t for hits in contrib.values() for t, _ in hits}
    scored = {w for m in matched for w in m}
    unmatched = []
    for t in query.terms:
        if t in present or (not t.startswith("L:") and scored & set(split_words(t))):
            continue
        unmatched.append(t)
    return len(query.terms), unmatched, not present and not scored


def average_ranks(scores: Sequence[float]) -> list[float]:
    """Rank 1 is the highest score; tied scores share the mean of their ranks."""
    order = sorted(range(len(scores)), key=lambda i: -scores[i])
    ranks = [0.0] * len(scores)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and scores[order[j + 1]] == scores[order[i]]:
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + 1 + j + 1) / 2
        i = j + 1
    return ranks


def fuse(
    p2: Sequence[float], s1: Sequence[float], ids: Sequence[str]
) -> tuple[list[float], list[int]]:
    """SP = 1/(60 + rank_P2) + 1/(60 + rank_S1) over average ranks. Returns the SP scores and
    the final 1-based rank of each test (SP descending, ties by test id)."""
    r2, r1 = average_ranks(p2), average_ranks(s1)
    sp = [1.0 / (RRF_K + a) + 1.0 / (RRF_K + b) for a, b in zip(r2, r1, strict=True)]
    order = sorted(range(len(ids)), key=lambda i: (-sp[i], ids[i]))
    final = [0] * len(ids)
    for pos, i in enumerate(order, 1):
        final[i] = pos
    return sp, final


def fuse_semantic(
    f_sp: Sequence[float], sem: Sequence[float | None], ids: Sequence[str]
) -> tuple[list[float], list[int], list[int | None]]:
    """The research's ``fuse_emb``: RRF (k = 60) of the semantic fractional rank and the SP
    fractional rank ``f_sp``. A test whose score is None (no vectors) is neither favoured nor
    penalised: its semantic rank is its SP rank. The embedded tests' fractional ranks are computed
    among themselves and rescaled to the full set, ``(r - 0.5) * N/M + 0.5``, which is the
    identity when every test is embedded. Returns the fused scores, the final 1-based rank
    (fused descending, ties by id) and the semantic rank among the embedded tests (None
    without vectors; ties by id)."""
    n = len(ids)
    embedded = [i for i in range(n) if sem[i] is not None]
    m = len(embedded)
    r = list(f_sp)
    if m:
        fe = average_ranks([sem[i] for i in embedded])
        for k, i in enumerate(embedded):
            r[i] = fe[k] if m == n else (fe[k] - 0.5) * n / m + 0.5
    fused = [1.0 / (RRF_K + r[i]) + 1.0 / (RRF_K + f_sp[i]) for i in range(n)]
    final = [0] * n
    for pos, i in enumerate(sorted(range(n), key=lambda i: (-fused[i], ids[i])), 1):
        final[i] = pos
    sem_rank: list[int | None] = [None] * n
    for pos, i in enumerate(sorted(embedded, key=lambda i: (-sem[i], ids[i])), 1):
        sem_rank[i] = pos
    return fused, final, sem_rank


# --- passages ----------------------------------------------------------------------------------
def best_passage(
    texts: Sequence[tuple[str, str]], idents: set[str], lits: set[str], limit: int = 300
) -> dict | None:
    """The line, across a test's (path, text) members, with the most distinct query terms, with
    up to two lines of context either side, at most ``limit`` characters."""
    best: tuple[int, str, list[str], int] | None = None
    for path, text in texts:
        lines = text.split("\n")
        for idx, line in enumerate(lines):
            if not line.strip():
                continue
            li, ll = extract_tokens([line])
            hit = len(li & idents) + len(ll & lits)
            if hit and (best is None or hit > best[0]):
                best = (hit, path, lines, idx)
    if best is None:
        return None
    _, path, lines, idx = best
    for context in (2, 1, 0):
        lo, hi = max(0, idx - context), min(len(lines), idx + context + 1)
        passage = "\n".join(lines[lo:hi])
        if len(passage) <= limit or context == 0:
            return {
                "path": path,
                "start_line": lo + 1,
                "end_line": hi,
                "text": passage[:limit],
            }
    return None  # unreachable
