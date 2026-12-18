"""Map a JUnit test case to a doodlebug test id by unique path suffix.

The index holds, for every discovered test and its members, the member's path and the path without
its final extension (its *stem*), each under every suffix at a ``/`` boundary. A key reached from
two different owners is ambiguous and never maps. A case offers candidate strings (its file, the
suite name, the classname, dotted names read as paths); a candidate's suffixes are tried longest
first against the keys its kind allows.
"""

from __future__ import annotations

import posixpath
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, NamedTuple

from doodlebug import discover as discover_mod
from doodlebug import git
from doodlebug.config import Config
from doodlebug.discover import Discovery, Member
from doodlebug.results import Execution

_AMBIGUOUS = object()
_DOTTED = re.compile(r"[A-Za-z0-9_$-]+(?:(?:\.|::)[A-Za-z0-9_$-]+)+")
_PROJECT_PREFIX = re.compile(r"^\[[^\]]*\]\s*(?:›\s*)?")
_DRIVE = re.compile(r"^[A-Za-z]:$")


@dataclass
class Index:
    full: dict[str, object] = field(default_factory=dict)  # path suffix -> test id | _AMBIGUOUS
    stem: dict[str, object] = field(default_factory=dict)  # same, minus the final extension
    expensive: dict[str, bool] = field(default_factory=dict)


class Mapped(NamedTuple):
    id: str | None
    expensive: bool | None
    ambiguous: bool


def _segments(path: str) -> list[str] | None:
    """Normalized segments of a path, or None when it has a ``..`` segment."""
    segs = [s for s in path.replace("\\", "/").split("/") if s and s != "."]
    if segs and _DRIVE.match(segs[0]):
        segs = segs[1:]
    if ".." in segs:
        return None
    return segs


def _add(table: dict[str, object], segs: list[str], owner: str) -> None:
    for i in range(len(segs)):
        key = "/".join(segs[i:])
        old = table.get(key)
        if old is None:
            table[key] = owner
        elif old != owner:
            table[key] = _AMBIGUOUS


def build_index(discovery: Discovery) -> Index:
    """O(tests x path depth): every member's path and stem under every suffix."""
    index = Index()
    for found in discovery.tests.values():
        index.expensive[found.id] = found.expensive
        for member in found.members:
            segs = _segments(member.path)
            if not segs:
                continue
            _add(index.full, segs, found.id)
            last = segs[-1]
            stem = posixpath.splitext(last)[0]
            if stem:
                _add(index.stem, [*segs[:-1], stem], found.id)
    return index


def _lookup(table: dict[str, object], segs: list[str], min_segs: int) -> object | None:
    """The first hit over the suffixes, longest first; None when nothing matched."""
    for i in range(len(segs)):
        if len(segs) - i < min_segs:
            break
        hit = table.get("/".join(segs[i:]))
        if hit is not None:
            return hit
    return None


def _dotted_variants(name: str | None) -> list[tuple[list[str], int]]:
    """Paths (as segments) to try for a dotted name, each with the fewest segments it may match."""
    if not name or "/" in name or "\\" in name or not _DOTTED.fullmatch(name):
        return []
    colons = "::" in name
    parts = [p.split("$", 1)[0] for p in re.split(r"::|\.", name)]
    if any(not p for p in parts):
        return []
    out: list[tuple[list[str], int]] = []
    if colons and len(parts) == 2:
        out.append(([parts[0], "tests", parts[1]], 2))  # nextest: crate::name in tests/name.rs
    n = len(parts)
    out.append((parts, 1 if n == 2 else 2))
    for drop in (1, 2):
        if n - drop >= 2:
            out.append((parts[: n - drop], 2))
    return out


def classify(index: Index, x: Execution) -> Mapped:
    """Map an execution; ``ambiguous`` is set when it did not map but some key was ambiguous."""
    ambiguous = False
    tried: set[tuple] = set()

    def attempt(path: str | None, tables: tuple[dict, ...], min_segs: int = 1, segs=None):
        nonlocal ambiguous
        if segs is None:
            if not path:
                return None
            segs = _segments(path)
        if not segs:
            return None
        key = (tuple(segs), id(tables[0]), len(tables), min_segs)
        if key in tried:
            return None
        tried.add(key)
        for table in tables:
            hit = _lookup(table, segs, min_segs)
            if hit is _AMBIGUOUS:
                ambiguous = True
                return None
            if hit is not None:
                return hit
        return None

    def done(hit) -> Mapped:
        return Mapped(hit, index.expensive.get(hit), False)

    file = x.file
    tables: tuple[dict, ...] = (index.full,)
    if file and not posixpath.splitext(file.replace("\\", "/").rsplit("/", 1)[-1])[1]:
        tables = (index.full, index.stem)
    hit = attempt(file, tables)
    if hit is None:
        hit = attempt(x.suite, (index.full,))
    classname = _PROJECT_PREFIX.sub("", x.classname, count=1) if x.classname else None
    if hit is None:
        hit = attempt(classname, (index.full,))
    for name in (x.classname, x.suite):
        if hit is not None:
            break
        for segs, min_segs in _dotted_variants(name):
            hit = attempt(None, (index.stem,), min_segs, segs)
            if hit is not None:
                break
    if hit is not None:
        return done(hit)
    return Mapped(None, None, ambiguous)


def map_execution(index: Index, x: Execution) -> tuple[str | None, bool | None]:
    """``(test id, expensive)`` for an execution, or ``(None, None)``."""
    m = classify(index, x)
    return m.id, m.expensive


def _discovery_of(tests: Mapping[str, Mapping[str, Any]]) -> Discovery:
    """A Discovery rebuilt from a ``RunState.tests`` map (blob ids are not needed to map)."""
    found = Discovery()
    for test_id, t in tests.items():
        members = [Member(path, "", "disk") for path in t["members"]]
        found.tests[test_id] = discover_mod.FoundTest(test_id, bool(t["expensive"]), members)
    return found


def mapper_for(
    tests: Mapping[str, Mapping[str, Any]],
) -> tuple[Callable[[Execution], tuple[str | None, bool | None]], Callable[[], int]]:
    """A mapper for ``record_run`` over a stored test set, and a function giving how many
    identities it found ambiguous."""
    index = build_index(_discovery_of(tests))
    ambiguous = [0]

    def mapper(x: Execution) -> tuple[str | None, bool | None]:
        m = classify(index, x)
        ambiguous[0] += m.ambiguous
        return m.id, m.expensive

    return mapper, lambda: ambiguous[0]


def universe_for(tests: Mapping[str, Mapping[str, Any]]) -> dict[str, frozenset[str]]:
    """The tiers (``all``, ``expensive``, ``cheap``) of a stored test set, as sets of test ids."""
    return {
        "all": frozenset(tests),
        "expensive": frozenset(t for t, v in tests.items() if v["expensive"]),
        "cheap": frozenset(t for t, v in tests.items() if not v["expensive"]),
    }


def lazy_mapper(
    repo: git.Repo, config: Config, commit: str
) -> tuple[
    Callable[[Execution], tuple[str | None, bool | None]],
    Callable[[], int],
    Callable[[], dict[str, frozenset[str]]],
]:
    """A mapper for ``record_run`` that discovers the tests at ``commit`` on its first call, a
    function giving how many identities it found ambiguous, and a function giving the tiers
    (``all``, ``expensive``, ``cheap``) as sets of test ids from the same discovery (it runs the
    discovery, once, if the mapper never did)."""
    state: dict = {}
    ambiguous = [0]

    def ensure() -> None:
        if "index" not in state:
            rev = git.resolve_commit(repo, commit)
            found = discover_mod.discover(repo, config, rev=rev)
            state["found"] = found
            state["index"] = build_index(found)

    def mapper(x: Execution) -> tuple[str | None, bool | None]:
        ensure()
        m = classify(state["index"], x)
        ambiguous[0] += m.ambiguous
        return m.id, m.expensive

    def universe() -> dict[str, frozenset[str]]:
        ensure()
        tests = state["found"].tests.values()
        return {
            "all": frozenset(t.id for t in tests),
            "expensive": frozenset(t.id for t in tests if t.expensive),
            "cheap": frozenset(t.id for t in tests if not t.expensive),
        }

    return mapper, lambda: ambiguous[0], universe
