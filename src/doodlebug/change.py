"""The stored change's fill and manifest: pure functions over parsed diff sections.

Input is a change's eligible files, each with its diff sections, status, kind and recency; output
is the kept diff text and one manifest entry per file. The fill depends only on the change, never
on test outcomes. This module imports only the standard library, runs no process and reads no
repository: ``runstate`` builds the sections, this module decides what is kept.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from pathlib import PurePosixPath

# Size limits: see the table "The size limits" in docs/interface.md (their reasons and ties).
CAP = 64 * 1024
PER_FILE = 8 * 1024
TEST_RESERVE = 0.20
MANIFEST_SCHEMA = "doodlebug.manifest/1"
FILL = "tiers-shares/1"
WIDEN_TO = 32 * 1024
WHOLE_FILE = 1 << 20  # a level of this many lines of context is the whole file
WIDEN_LEVELS = (10, 25, 50, WHOLE_FILE)  # lines of context
MAX_MANIFEST = 128 * 1024
MAX_MANIFEST_ENTRIES = 5000
MAX_PATH = 4096

SOURCE_EXTS = frozenset(
    (
        ".py .pyi .js .mjs .cjs .jsx .ts .tsx .html .htm .css .scss .sass .less .vue .svelte "
        ".go .rs .java .kt .kts .scala .c .h .cc .cpp .cxx .hpp .hh .cs .rb .php .swift .m .mm "
        ".sql .sh .bash .zsh .ps1 .lua .pl .r .jl .ex .exs .erl .hs .ml .clj .dart .groovy .tf "
        ".proto .graphql .j2 .jinja .jinja2 .tmpl .tpl .hbs .mustache .ejs .erb"
    ).split()
)

STATUSES = ("A", "M", "D", "T")
KINDS = ("test", "source", "other")
RECENCIES = ("uncommitted", "committed")
KEPT = ("whole", "truncated", "cut")

_TIERS = {
    ("source", "uncommitted"): 0,
    ("source", "committed"): 1,
    ("test", "uncommitted"): 2,
    ("test", "committed"): 3,
    ("other", "uncommitted"): 4,
    ("other", "committed"): 5,
}
_HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(.*)$")


def kind_of(path: str, test_paths: Iterable[str]) -> str:
    """``test`` for a discovered test path, else ``source`` by extension, else ``other``."""
    if path in test_paths:
        return "test"
    if PurePosixPath(path).suffix.lower() in SOURCE_EXTS:
        return "source"
    return "other"


def tier_of(kind: str, recency: str) -> int:
    """The fill order's single definition: 0 uncommitted source, 1 committed source, 2 and 3
    tests, 4 and 5 other."""
    try:
        return _TIERS[(kind, recency)]
    except KeyError:
        raise ValueError(f"unknown kind/recency: {kind!r}/{recency!r}") from None


@dataclass(frozen=True)
class Unit:
    """One file of the change; ``sections`` is one diff section, or two for a type change."""

    path: str
    status: str
    kind: str
    recency: str
    sections: tuple[str, ...]


@dataclass(frozen=True)
class Entry:
    """One manifest entry; ``added`` and ``removed`` are both None for a binary file."""

    path: str
    status: str
    kind: str
    recency: str
    added: int | None
    removed: int | None
    kept: str
    kept_lines: int | None = None


@dataclass(frozen=True)
class Filled:
    text: str | None
    hash: str | None
    bytes: int
    files: int
    truncated: int
    cut: int
    entries: tuple[Entry, ...]
    # each kept file's text in text order, for ``widen``; never stored
    parts: tuple[tuple[str, str], ...] = ()
    # (path, context level) of each file ``widen`` widened; never stored
    widened: tuple[tuple[str, int], ...] = ()


@dataclass(frozen=True)
class Manifest:
    diff: str
    fill: str
    entries: tuple[Entry, ...]
    unlisted: int


class ManifestError(ValueError):
    """A manifest that fails the strict parser; the message names the reason."""


# --- parsing a section ---------------------------------------------------------------------------
def _u8(s: str) -> int:
    return len(s.encode("utf-8", "replace"))


@dataclass(frozen=True)
class _Op:
    tag: str  # " ", "-" or "+"
    text: str  # the line and its no-newline marker lines, each ending in "\n"
    size: int


@dataclass(frozen=True)
class _Hunk:
    header: str  # the header line as written, without its "\n"
    old_start: int
    old_count: int
    new_start: int
    tail: str
    ops: tuple[_Op, ...]

    @property
    def header_size(self) -> int:
        return _u8(self.header) + 1

    def text(self, k: int | None = None) -> str:
        """The hunk with its first ``k`` lines (all when None); a cut hunk gets new counts."""
        k = len(self.ops) if k is None else k
        return self.header_for(k) + "\n" + "".join(op.text for op in self.ops[:k])

    def header_for(self, k: int) -> str:
        if k == len(self.ops):
            return self.header
        kept = self.ops[:k]
        return self.header_counts(
            sum(op.tag != "+" for op in kept), sum(op.tag != "-" for op in kept)
        )

    def header_counts(self, old: int, new: int) -> str:
        return f"@@ -{self.old_start},{old} +{self.new_start},{new} @@{self.tail}"


@dataclass(frozen=True)
class _Sec:
    text: str
    size: int
    head: str
    head_size: int
    hunks: tuple[_Hunk, ...]
    kind: str  # mod, new, del or plain (kept whole or cut)
    binary: bool
    lines: int
    added: int
    removed: int


def _is_binary_line(line: str) -> bool:
    return line == "GIT binary patch" or (
        line.startswith("Binary files ") and line.endswith(" differ")
    )


def _parse(text: str) -> _Sec:
    """Split a section into header, hunks and body lines. Hunk bodies end by the header's counts,
    never by a line's prefix. A section that does not parse cleanly is ``plain``."""
    if not text.endswith("\n"):
        text += "\n"
    lines = text.split("\n")[:-1]
    n = len(lines)
    i = 0
    while i < n and not _HUNK.match(lines[i]):
        i += 1
    head_lines = lines[:i]
    head = "".join(f"{ln}\n" for ln in head_lines)
    binary = any(_is_binary_line(ln) for ln in head_lines)
    hunks: list[_Hunk] = []
    clean = not binary
    while clean and i < n:
        m = _HUNK.match(lines[i])
        if not m:
            clean = False
            break
        old = int(m[2]) if m[2] is not None else 1
        new = int(m[4]) if m[4] is not None else 1
        header = lines[i]
        want_old = old
        i += 1
        ops: list[_Op] = []
        while (old > 0 or new > 0) and i < n:
            ln = lines[i]
            c = ln[:1]
            if c == " " or ln == "":
                tag = " "
                old -= 1
                new -= 1
            elif c == "-":
                tag = "-"
                old -= 1
            elif c == "+":
                tag = "+"
                new -= 1
            else:
                break
            i += 1
            chunk = [ln]
            while i < n and lines[i].startswith("\\"):
                chunk.append(lines[i])
                i += 1
            body = "".join(f"{x}\n" for x in chunk)
            ops.append(_Op(tag, body, _u8(body)))
        if old != 0 or new != 0:
            clean = False
            break
        hunks.append(_Hunk(header, int(m[1]), want_old, int(m[3]), m[5], tuple(ops)))
    if not clean or not hunks:
        hunks = []
    if binary:
        kind = "plain"
    elif not hunks:
        kind = "plain"
    elif any(ln.startswith("deleted file mode") for ln in head_lines):
        kind = "del"
    elif len(hunks) == 1 and (
        any(ln.startswith("new file mode") for ln in head_lines)
        or (hunks[0].old_start == 0 and hunks[0].old_count == 0)
    ):
        kind = "new"
    else:
        kind = "mod"
    ops_all = [op for h in hunks for op in h.ops]
    return _Sec(
        text=text,
        size=_u8(text),
        head=head,
        head_size=_u8(head),
        hunks=tuple(hunks),
        kind=kind,
        binary=binary,
        lines=len(ops_all),
        added=sum(op.tag == "+" for op in ops_all),
        removed=sum(op.tag == "-" for op in ops_all),
    )


def _points(sec: _Sec) -> list[tuple[int, int, tuple[int, int] | None]]:
    """Every legal prefix of a section as ``(bytes, body lines kept, plan)``; the plan is
    ``(hunk index, lines of that hunk)``, and None for the whole section. This one function is the
    single source of truth for where a cut may fall."""
    if sec.kind in ("plain", "del"):
        return [(sec.size, sec.lines, None)]
    out: list[tuple[int, int, tuple[int, int] | None]] = []
    size = sec.head_size
    lines = 0
    for h, hunk in enumerate(sec.hunks):
        total = len(hunk.ops)
        body = 0
        seen_change = False
        old = new = 0  # the lines kept so far, counted once (a cut point is then O(1))
        for k, op in enumerate(hunk.ops, 1):
            body += op.size
            old += op.tag != "+"
            new += op.tag != "-"
            if op.tag == " ":
                allowed = seen_change
            else:
                seen_change = True
                allowed = sec.kind == "new"
            if k == total:
                out.append((size + hunk.header_size + body, lines + k, (h, k)))
            elif allowed:
                head = _u8(hunk.header_counts(old, new)) + 1
                out.append((size + head + body, lines + k, (h, k)))
        size += hunk.header_size + body
        lines += total
    return out


def _render(sec: _Sec, plan: tuple[int, int] | None) -> str:
    if plan is None:
        return sec.text
    h, k = plan
    return sec.head + "".join(x.text() for x in sec.hunks[:h]) + sec.hunks[h].text(k)


@dataclass(frozen=True)
class _Parsed:
    secs: tuple[_Sec, ...]  # the deletion first for a type change; only the last may be cut
    size: int
    minimum: int
    added: int | None
    removed: int | None


def _parse_unit(unit: Unit) -> _Parsed:
    if not unit.sections:
        raise ValueError(f"no sections for {unit.path!r}")
    if len(unit.sections) > 1 and unit.status != "T":
        raise ValueError(
            f"{unit.path!r} has {len(unit.sections)} sections but is not a type change"
        )
    secs = sorted((_parse(s) for s in unit.sections), key=lambda s: s.kind != "del")
    base = sum(s.size for s in secs[:-1])
    mn = base + min(p[0] for p in _points(secs[-1]))
    binary = any(s.binary for s in secs)
    return _Parsed(
        tuple(secs),
        sum(s.size for s in secs),
        mn,
        None if binary else sum(s.added for s in secs),
        None if binary else sum(s.removed for s in secs),
    )


def _truncate(parsed: _Parsed, budget: int) -> tuple[str, int, int] | None:
    """The largest legal prefix within ``budget``: ``(text, kept lines, bytes)``, or None."""
    *early, last = parsed.secs
    base = sum(s.size for s in early)
    base_lines = sum(s.lines for s in early)
    best = None
    for size, lines, plan in _points(last):
        if base + size <= budget and (best is None or size >= best[0]):
            best = (size, lines, plan)
    if best is None:
        return None
    size, lines, plan = best
    text = "".join(s.text for s in early) + _render(last, plan)
    return text, base_lines + lines, base + size


def minimum(unit: Unit) -> int:
    """The bytes of the unit's smallest legal content."""
    return _parse_unit(unit).minimum


def truncate(unit: Unit, budget: int) -> tuple[str, int] | None:
    """The largest legal prefix of the unit within ``budget`` bytes as ``(text, kept_lines)``, or
    None when even the minimum does not fit."""
    got = _truncate(_parse_unit(unit), budget)
    return None if got is None else (got[0], got[1])


# --- the fill ------------------------------------------------------------------------------------
@dataclass(frozen=True)
class _Item:
    unit: Unit
    parsed: _Parsed
    tier: int


def _shares(ceilings: list[int], budget: int) -> list[int]:
    """Equal shares: each ceiling, or the largest level whose total fits the budget."""
    if sum(ceilings) <= budget:
        return list(ceilings)
    order = sorted(ceilings)
    remaining = budget
    level = 0
    for idx, c in enumerate(order):
        per = remaining // (len(order) - idx)
        if c <= per:
            remaining -= c
        else:
            level = per
            break
    return [min(c, level) for c in ceilings]


# A fill result for one unit: (kept, text, kept lines, bytes).
_Result = tuple[str, str, int, int]


def _fill_tier(
    items: list[_Item], budget: int, per_file: int
) -> tuple[dict[str, _Result], int, bool]:
    """Fill one tier. Returns the results by path, the bytes used, and whether a unit was cut for
    lack of budget (its minimum fits ``per_file`` but not its share)."""
    out: dict[str, _Result] = {}
    active = sorted(items, key=lambda it: it.unit.path)
    lack = False
    while True:
        shares = _shares([min(it.parsed.size, per_file) for it in active], budget)
        cuts = [
            it
            for it, s in zip(active, shares, strict=True)
            if s < it.parsed.size and it.parsed.minimum > s
        ]
        if not cuts:
            break
        victim = max(cuts, key=lambda it: (it.parsed.minimum, it.unit.path))
        active.remove(victim)
        out[victim.unit.path] = ("cut", "", 0, 0)
        lack = lack or victim.parsed.minimum <= per_file
    used = 0
    for it, share in zip(active, shares, strict=True):
        p = it.parsed
        if p.size <= share:
            text = "".join(s.text for s in p.secs)
            out[it.unit.path] = ("whole", text, sum(s.lines for s in p.secs), p.size)
            used += p.size
        else:
            got = _truncate(p, share)
            assert got is not None  # its minimum fits the share
            out[it.unit.path] = ("truncated", got[0], got[1], got[2])
            used += got[2]
    return out, used, lack


def fill(
    units: Iterable[Unit],
    *,
    cap: int = CAP,
    per_file: int = PER_FILE,
    test_reserve: float = TEST_RESERVE,
) -> Filled:
    """Fill the cap by tier with a test reserve and equal shares (see DD2). Deterministic: the
    result does not depend on the order of ``units``."""
    if cap < 0 or per_file < 0 or not 0 <= test_reserve <= 1:
        raise ValueError("cap and per_file must be >= 0 and test_reserve within 0..1")
    items: list[_Item] = []
    seen: set[str] = set()
    for u in units:
        if u.status not in STATUSES:
            raise ValueError(f"unknown status {u.status!r} for {u.path!r}")
        if u.path in seen:
            raise ValueError(f"duplicate unit for {u.path!r}")
        seen.add(u.path)
        items.append(_Item(u, _parse_unit(u), tier_of(u.kind, u.recency)))
    by_tier: list[list[_Item]] = [[] for _ in range(6)]
    for it in items:
        by_tier[it.tier].append(it)
    has_test = any(it.unit.kind == "test" for it in items)
    reserve = cap * round(test_reserve * 1000) // 1000 if has_test else 0

    def run(tiers: tuple[int, ...], budget: int) -> tuple[dict[str, _Result], int, bool]:
        res: dict[str, _Result] = {}
        used = 0
        lack = False
        for t in tiers:
            r, u, lk = _fill_tier(by_tier[t], budget - used, per_file)
            res.update(r)
            used += u
            lack = lack or lk
        return res, used, lack

    _, t_need, _ = run((2, 3), reserve)
    src, used_src, lack = run((0, 1), cap - t_need)
    tst, used_tst, _ = run((2, 3), cap - used_src)
    if lack:
        oth = {it.unit.path: ("cut", "", 0, 0) for t in (4, 5) for it in by_tier[t]}
    else:
        oth, _, _ = run((4, 5), cap - used_src - used_tst)
    got = {**src, **tst, **oth}

    ordered = sorted(items, key=lambda it: (it.tier, it.unit.path))
    text = "".join(got[it.unit.path][1] for it in ordered)
    entries = []
    for it in sorted(items, key=lambda it: it.unit.path):
        u = it.unit
        kept, _, lines, _ = got[u.path]
        entries.append(
            Entry(
                u.path,
                u.status,
                u.kind,
                u.recency,
                it.parsed.added,
                it.parsed.removed,
                kept,
                lines if kept == "truncated" else None,
            )
        )
    files = sum(e.kept != "cut" for e in entries)
    raw = text.encode("utf-8", "replace")
    return Filled(
        text or None,
        hashlib.sha256(raw).hexdigest() if text else None,
        len(raw),
        files,
        sum(e.kept == "truncated" for e in entries),
        len(entries) - files,
        tuple(entries),
        tuple((it.unit.path, got[it.unit.path][1]) for it in ordered if got[it.unit.path][1]),
    )


# --- widening (DD14) -----------------------------------------------------------------------------
# ``fetch(level, paths, limits)`` returns each requested path's patch text with ``level`` lines of
# context, or None when it has none to give (unchanged, withheld, over its limit, not fetched).
Fetch = Callable[[int, list[str], dict[str, int]], dict[str, str | None]]


def widen(
    filled: Filled,
    units: Iterable[Unit],
    fetch: Fetch,
    *,
    target: int,
    levels: tuple[int, ...] | None = None,
) -> Filled:
    """Widen the files kept whole through ``levels`` while the total stays within ``target`` (see
    DD14): source files first, level by level among themselves in fill order, then test files the
    same way; ``other`` files are never widened. Only a modification kept whole is a candidate. A
    text is taken only when it fits, parses as one section with the entry's added and removed
    counts; otherwise the file keeps its last level and leaves the candidates. Entries, counts and
    the manifest are unchanged; no call to ``fetch`` is made when nothing can grow."""
    if filled.bytes >= target:
        return filled
    kept = {e.path: e for e in filled.entries if e.kept == "whole"}
    by_path = {u.path: u for u in units}
    texts = dict(filled.parts)
    cand_all: dict[str, list[str]] = {"source": [], "test": []}
    for path, text in filled.parts:  # fill order
        e, u = kept.get(path), by_path.get(path)
        if e is None or u is None or u.status != "M" or len(u.sections) != 1:
            continue
        if e.kind not in cand_all:
            continue  # other (docs, config, data) is never widened
        sec = _parse(text)
        if sec.kind == "mod" and not sec.binary and sec.hunks:
            cand_all[e.kind].append(path)
    total = filled.bytes
    level_of: dict[str, int] = {}
    # tier by tier: every source file goes through all the levels before any test file
    for kind in ("source", "test"):
        cand = cand_all[kind]
        for level in WIDEN_LEVELS if levels is None else levels:
            if not cand or total >= target:
                break
            limits = {p: target - total + _u8(texts[p]) for p in cand}
            got = fetch(level, list(cand), limits)
            stay: list[str] = []
            for path in cand:
                new = got.get(path)
                if new is None:
                    continue
                old = texts[path]
                if _u8(new) == _u8(old):
                    # a wider text of the same size means the context already reaches both
                    # ends of the file, so there is no growth
                    continue  # nothing more to show
                sec = _parse(new)
                e = kept[path]
                same = (
                    sec.kind == "mod"
                    and len(sec.hunks) > 0
                    and sec.added == e.added
                    and sec.removed == e.removed
                )
                if same and total - _u8(old) + sec.size <= target:
                    total += sec.size - _u8(old)
                    texts[path] = sec.text
                    level_of[path] = level
                    stay.append(path)
            cand = stay
    if not level_of:
        return filled
    parts = tuple((p, texts[p]) for p, _ in filled.parts)
    text = "".join(t for _, t in parts)
    raw = text.encode("utf-8", "replace")
    return replace(
        filled,
        text=text,
        hash=hashlib.sha256(raw).hexdigest(),
        bytes=len(raw),
        parts=parts,
        widened=tuple(sorted(level_of.items())),
    )


# --- the manifest --------------------------------------------------------------------------------
def _entry_obj(e: Entry) -> dict[str, object]:
    obj: dict[str, object] = {
        "path": e.path,
        "status": e.status,
        "kind": e.kind,
        "recency": e.recency,
        "added": e.added,
        "removed": e.removed,
        "kept": e.kept,
    }
    if e.kept == "truncated":
        obj["kept_lines"] = e.kept_lines
    return obj


def _dump(obj: object) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=True, separators=(",", ":")) + "\n"


def _manifest_obj(diff_hash: str, entries: list[Entry], unlisted: int) -> dict[str, object]:
    return {
        "schema": MANIFEST_SCHEMA,
        "diff": diff_hash,
        "fill": FILL,
        "entries": [_entry_obj(e) for e in entries],
        "unlisted": unlisted,
    }


def manifest_bytes(
    entries: Iterable[Entry],
    diff_hash: str | None,
    *,
    max_bytes: int = MAX_MANIFEST,
    max_entries: int = MAX_MANIFEST_ENTRIES,
    unlisted_extra: int = 0,
) -> bytes:
    """The manifest's canonical bytes, with the cap applied. Past the cap, entries are chosen in
    fill order (whole, then truncated, then cut, each by tier then path) and selection stops at the
    first one that does not fit; the rest are counted in ``unlisted``, plus ``unlisted_extra``
    (files already unlisted in the manifest this one is rebuilt from)."""
    if not _is_int(unlisted_extra) or unlisted_extra < 0:
        raise ValueError("unlisted_extra must be a non-negative int")
    if not isinstance(diff_hash, str) or not re.fullmatch(r"[0-9a-f]{64}", diff_hash):
        raise ValueError("a manifest names its diff: diff_hash must be a sha256 hex string")
    if not 0 <= max_entries <= MAX_MANIFEST_ENTRIES:
        raise ValueError(f"max_entries must be within 0..{MAX_MANIFEST_ENTRIES}")
    if max_bytes > MAX_MANIFEST:
        raise ValueError(f"max_bytes must be at most {MAX_MANIFEST}")
    every = list(entries)
    empty = len(_dump(_manifest_obj(diff_hash, [], 0)))
    if empty - 1 + len(str(len(every) + unlisted_extra)) > max_bytes:
        raise ValueError("max_bytes is too small for a manifest with no entries")
    order = sorted(every, key=lambda e: (KEPT.index(e.kept), tier_of(e.kind, e.recency), e.path))
    chosen: list[Entry] = []
    total = 0  # the serialised entries, plus one comma between each pair
    for e in order:
        if len(chosen) >= max_entries:
            break
        add = len(
            json.dumps(_entry_obj(e), sort_keys=True, ensure_ascii=True, separators=(",", ":"))
        )
        left = len(every) - len(chosen) - 1 + unlisted_extra
        size = empty - 1 + len(str(left)) + total + add + len(chosen)
        if size > max_bytes:
            break
        chosen.append(e)
        total += add
    chosen.sort(key=lambda e: e.path)
    out = _dump(_manifest_obj(diff_hash, chosen, len(every) - len(chosen) + unlisted_extra)).encode(
        "ascii"
    )
    assert len(out) <= max_bytes
    return out


def _no_constant(name: str) -> object:
    raise ManifestError(f"the manifest holds the JSON constant {name}")


def _no_duplicates(pairs: list[tuple[str, object]]) -> dict[str, object]:
    out: dict[str, object] = {}
    for k, v in pairs:
        if k in out:
            raise ManifestError(f"the manifest repeats the key {k!r}")
        out[k] = v
    return out


def _is_int(v: object) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _clean_path(path: object) -> str | None:
    """None for a clean relative path, else the reason."""
    if not isinstance(path, str):
        return "is not a string"
    if not path:
        return "is empty"
    if len(path) > MAX_PATH:
        return f"is over {MAX_PATH} characters"
    if any(c in path for c in ("\0", "\n", "\r")):
        return "holds a NUL, newline or carriage return"
    if path.startswith("/"):
        return "is absolute"
    for seg in path.split("/"):
        if not seg:
            return "has an empty segment"
        if seg in (".", ".."):
            return "has a . or .. segment"
    return None


def _parse_entry(raw: object, idx: int) -> Entry:
    where = f"entry {idx}"
    if not isinstance(raw, dict):
        raise ManifestError(f"{where} is not an object")
    need = {"path", "status", "kind", "recency", "added", "removed", "kept"}
    keys = set(raw)
    if raw.get("kept") == "truncated":
        need = need | {"kept_lines"}
    if raw.get("kept") not in KEPT:
        raise ManifestError(f"{where} has a bad kept: {raw.get('kept')!r}")
    if keys != need:
        miss, extra = sorted(need - keys), sorted(keys - need)
        raise ManifestError(f"{where} has missing keys {miss} and unknown keys {extra}")
    for key, allowed in (
        ("status", STATUSES),
        ("kind", KINDS),
        ("recency", RECENCIES),
        ("kept", KEPT),
    ):
        if raw[key] not in allowed:
            raise ManifestError(f"{where} has a bad {key}: {raw[key]!r}")
    added, removed = raw["added"], raw["removed"]
    if not (added is None and removed is None) and not (
        _is_int(added) and _is_int(removed) and added >= 0 and removed >= 0
    ):
        raise ManifestError(f"{where}: added and removed must be both null or both counts")
    lines = raw.get("kept_lines")
    if raw["kept"] == "truncated" and not (_is_int(lines) and lines >= 1):
        raise ManifestError(f"{where}: kept_lines must be an int of at least 1")
    return Entry(
        raw["path"],
        raw["status"],
        raw["kind"],
        raw["recency"],
        added,
        removed,
        raw["kept"],
        lines,
    )


def parse_manifest(
    data: bytes,
    diff_hash: str | None,
    path_ok: Callable[[str], bool],
    *,
    max_entries: int = MAX_MANIFEST_ENTRIES,
) -> Manifest:
    """Read a manifest strictly: exactly what ``manifest_bytes`` writes, bound to ``diff_hash``.
    Raises ``ManifestError`` with the reason."""
    if not 0 <= max_entries <= MAX_MANIFEST_ENTRIES:
        raise ValueError(f"max_entries must be within 0..{MAX_MANIFEST_ENTRIES}")
    if not isinstance(data, bytes):
        raise ManifestError("the manifest is not bytes")
    if len(data) > MAX_MANIFEST:
        raise ManifestError(f"the manifest is larger than {MAX_MANIFEST} bytes")
    try:
        raw = json.loads(
            data.decode("utf-8"), parse_constant=_no_constant, object_pairs_hook=_no_duplicates
        )
    except ManifestError:
        raise
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise ManifestError(
            f"the manifest is not valid UTF-8 JSON ({type(exc).__name__})"
        ) from None
    if not isinstance(raw, dict):
        raise ManifestError("the manifest is not an object")
    top = {"schema", "diff", "fill", "entries", "unlisted"}
    if set(raw) != top:
        raise ManifestError(
            f"the manifest has missing keys {sorted(top - set(raw))} "
            f"and unknown keys {sorted(set(raw) - top)}"
        )
    if raw["schema"] != MANIFEST_SCHEMA:
        raise ManifestError(f"wrong schema: {raw['schema']!r}")
    if raw["fill"] != FILL:
        raise ManifestError(f"wrong fill marker: {raw['fill']!r}")
    if diff_hash is None or raw["diff"] != diff_hash:
        raise ManifestError("the manifest names a different diff")
    listed = raw["entries"]
    if not isinstance(listed, list):
        raise ManifestError("entries is not a list")
    if len(listed) > max_entries:
        raise ManifestError(f"more than {max_entries} entries")
    unlisted = raw["unlisted"]
    if not _is_int(unlisted) or unlisted < 0:
        raise ManifestError("unlisted is not a non-negative int")
    entries: list[Entry] = []
    for idx, item in enumerate(listed):
        e = _parse_entry(item, idx)
        bad = _clean_path(e.path)
        if bad:
            raise ManifestError(f"entry {idx} path {bad}")
        if not path_ok(e.path):
            raise ManifestError(f"entry {idx} path is not allowed")
        if entries and not entries[-1].path < e.path:
            raise ManifestError(f"entry {idx} path is not strictly after the one before")
        entries.append(e)
    if _dump(_manifest_obj(raw["diff"], entries, unlisted)).encode("ascii") != data:
        raise ManifestError("the bytes are not canonical")
    return Manifest(raw["diff"], raw["fill"], tuple(entries), unlisted)


def check_against_diff(manifest: Manifest, sections: Iterable[tuple[str, str]]) -> str | None:
    """None when the manifest's whole and truncated paths are exactly the diff's paths, else the
    reason."""
    kept = {e.path for e in manifest.entries if e.kept != "cut"}
    paths = {p for p, _ in sections}
    if kept == paths:
        return None
    parts = []
    if paths - kept:
        parts.append(f"in the diff but not kept in the manifest: {sorted(paths - kept)[:5]}")
    if kept - paths:
        parts.append(f"kept in the manifest but not in the diff: {sorted(kept - paths)[:5]}")
    return "; ".join(parts)
