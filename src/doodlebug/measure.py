"""Evaluation cases from a project's results records, their queries, the metric, and the run
that ranks them (Mission 02, Flight 3).

A case is one failing tested state under one key, with the usable labels (failing test ids) it
carries, the stored change or trace that belongs to that state, and the tree it is ranked at.
Usability is decided by ``results.usable``, the check ``dbug status`` uses, over the facts
``results.collect`` reads. This module imports only ``results``, ``git``, ``config``,
``keyword``, ``discover``, ``errors`` and, for the ranking run (``measure``), ``engine``
(never ``runstate``, ``change``, the pipeline or ``report``). It writes nothing into any
repository; only the engine's calls write the per-user cache, and only ``measure`` makes them.
"""

from __future__ import annotations

import html
import json
import math
import random
import re
import time
from collections.abc import Mapping
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any

from doodlebug import discover, engine, git, keyword, results, versions
from doodlebug.config import Budget, Config
from doodlebug.errors import DoodlebugError, GitError, UsageError

GROUPS = ("new", "existing", "unknown")


def _group(new: bool | None) -> str:
    return "unknown" if new is None else ("new" if new else "existing")


@dataclass(frozen=True)
class Label:
    id: str
    group: str  # "new" | "existing" | "unknown"


@dataclass(frozen=True)
class Case:
    key: Mapping[str, Any]
    key_text: str
    state: str
    created: str  # the earliest `created` of its records
    records: int
    labels: tuple[Label, ...]
    source: str | None  # the file name of the record that supplies the change or trace
    commit: str
    base: str | None
    against: str | None
    change_hash: str | None
    manifest_hash: str | None
    trace: results.Trace | None
    stored: str  # "diff" | "over_budget" | "trace" | "none"
    tree: str | None = None
    tree_from: str | None = None  # "commit" | "base" | None
    change_files: int | None = None  # the paired change's `files`, `cut` and `bytes`
    change_cut: int | None = None
    change_bytes: int | None = None


@dataclass(frozen=True)
class CaseSet:
    cases: tuple[Case, ...]
    counts: Mapping[str, Any]
    notes: tuple[str, ...]
    partial: bool


def key_text(key: Mapping[str, Any]) -> str:
    """Canonical JSON of a record key, as status writes it."""
    return json.dumps(dict(key), sort_keys=True, separators=(",", ":"))


def _newest(rec: results.RecordFacts) -> tuple[str, str]:
    return (rec.created, rec.name)


class _Acc:
    """One case while records are folded in."""

    def __init__(self) -> None:
        self.recs: dict[str, results.RecordFacts] = {}
        self.labels: dict[str, tuple[tuple[str, str], bool | None]] = {}

    def add(self, rec: results.RecordFacts, i: str, new: bool | None) -> None:
        self.recs[rec.name] = rec
        order = _newest(rec)
        have = self.labels.get(i)
        if have is None or order > have[0]:
            self.labels[i] = (order, new)


def cases(
    repo: git.Repo | None,
    directory: Path | str,
    *,
    max_files: int = results.MAX_FILES,
    max_bytes: int = results.MAX_READ,
) -> CaseSet:
    """The cases of the records in ``directory``; ``repo`` (or None) resolves each case's tree."""
    col = results.collect(directory, max_files=max_files, max_bytes=max_bytes)
    counts: dict[str, Any] = {
        "usable_entries": 0,
        "unmapped": 0,
        "unpaired": 0,
        "change_unreadable": 0,
        "manifest_unreadable": 0,
        "no_tree": 0,
        "records": len(col.records),
        "stored": {"diff": 0, "over_budget": 0, "trace": 0, "none": 0},
    }
    ok = [results.usable(f.id, f.tag, f.states, col.flakes) for f in col.failing]
    counts["usable_entries"] = sum(ok)
    counts["unmapped"] = sum(1 for f, u in zip(col.failing, ok, strict=True) if u and f.id is None)

    accs: dict[tuple[str, str], _Acc] = {}
    texts: dict[str, Mapping[str, Any]] = {}
    for rec in col.records:
        kt = key_text(rec.key)
        texts[kt] = rec.key
        states = dict(rec.attempts)
        for idx in rec.failing:
            f = col.failing[idx]
            if f.id is None or not ok[idx]:
                continue
            for n in f.attempts:
                st = states.get(n, f"~{rec.name}")
                accs.setdefault((kt, st), _Acc()).add(rec, f.id, f.new)

    def failing_states(rec: results.RecordFacts) -> set[str]:
        out: set[str] = set()
        for idx in rec.failing:
            out |= col.failing[idx].states
        return out

    trees: dict[str, str | None] = {}

    def resolve(rev: str | None) -> str | None:
        if rev is None or repo is None:
            return None
        if rev not in trees:
            try:
                trees[rev] = git.resolve_commit(repo, rev)
            except (GitError, UsageError):
                trees[rev] = None
        return trees[rev]

    built: list[Case] = []
    for (kt, st), acc in accs.items():
        members = sorted(acc.recs.values(), key=_newest)
        newest = members[-1]
        supplying: list[results.RecordFacts] = []
        for rec in members:
            if rec.change is None and rec.trace is None:
                continue
            fp = rec.change.fingerprint if rec.change is not None else None
            if fp == st or (fp is None and len(failing_states(rec)) == 1):
                supplying.append(rec)
            else:
                counts["unpaired"] += 1
        # a stored diff before a trace, then the newest
        supplying.sort(key=lambda r: (bool(r.change is not None and r.change.hash), _newest(r)))
        winner = supplying[-1] if supplying else None
        source = against = change_hash = manifest_hash = trace = None
        c_files = c_cut = c_bytes = None
        stored = "none"
        commit, base = newest.commit, newest.base
        if winner is not None:
            source, commit, base = winner.name, winner.commit, winner.base
            ch = winner.change
            trace = winner.trace
            if ch is not None:
                against = ch.against
                c_files, c_cut, c_bytes = ch.files, ch.cut, ch.bytes
            if ch is not None and ch.hash:
                _, why = results.read_change(directory, ch.hash)
                if why is None:
                    stored, change_hash = "diff", ch.hash
                    if ch.manifest:
                        _, mwhy = results.read_manifest(directory, ch.manifest, ch.hash)
                        if mwhy is None:
                            manifest_hash = ch.manifest
                        else:
                            counts["manifest_unreadable"] += 1
                else:
                    counts["change_unreadable"] += 1
                    stored = "trace" if trace is not None else "none"
            elif ch is not None and ch.stored == "over_budget":
                stored = "over_budget"
            elif trace is not None:
                stored = "trace"
        counts["stored"][stored] += 1
        tree, tree_from = resolve(commit), "commit"
        if tree is None:
            tree, tree_from = resolve(base), "base"
        if tree is None:
            tree_from = None
            counts["no_tree"] += 1
        labels = tuple(Label(i, _group(new)) for i, (_, new) in sorted(acc.labels.items()))
        built.append(
            Case(
                key=texts[kt],
                key_text=kt,
                state=st,
                created=members[0].created,
                records=len(members),
                labels=labels,
                source=source,
                commit=commit,
                base=base,
                against=against,
                change_hash=change_hash,
                manifest_hash=manifest_hash,
                trace=trace,
                stored=stored,
                tree=tree,
                tree_from=tree_from,
                change_files=c_files,
                change_cut=c_cut,
                change_bytes=c_bytes,
            )
        )
    built.sort(key=lambda c: (c.created, c.key_text, c.state))
    by_group = dict.fromkeys(GROUPS, 0)
    for c in built:
        for lb in c.labels:
            by_group[lb.group] += 1
    counts["cases"] = len(built)
    counts["keys"] = len({c.key_text for c in built})
    counts["labels"] = by_group
    notes = list(col.notes)
    for name, text in (
        ("unpaired", "record(s) did not pair their change to the case's state"),
        ("change_unreadable", "stored diff(s) could not be read"),
        ("manifest_unreadable", "manifest(s) could not be read"),
        ("no_tree", "case(s) have no tree to rank at"),
    ):
        if counts[name]:
            notes.append(f"{counts[name]} {text}")
    return CaseSet(tuple(built), counts, tuple(sorted(notes)), col.partial)


def effective_scope(config: Config, scope: str | None = None) -> str:
    """``"all"`` or ``"expensive"``: what the engine ranks (``prepare._prepare``'s rule): the
    expensive tier when the config marks one, unless ``scope == "all"``."""
    has_expensive = any(e.expensive for e in config.tests)
    return "all" if scope == "all" or not has_expensive else "expensive"


def test_ids_at(
    repo: git.Repo, config: Config, tree: str, scope: str | None = None
) -> tuple[frozenset[str], frozenset[str]]:
    """``(all_ids, in_scope_ids)`` of one discovery at ``tree``: every id discovery finds, and
    those the engine ranks under ``scope`` (``prepare._prepare``'s rule, replicated here: the
    expensive tier when the config marks one, unless ``scope == "all"``). The config is the
    working tree's, as the engine reads it. The caller caches this per tree."""
    tests = discover.discover(repo, config, rev=tree).tests
    effective = effective_scope(config, scope)
    in_scope = frozenset(i for i, t in tests.items() if effective == "all" or t.expensive)
    return frozenset(tests), in_scope


# a test directory or a test file name, for a path no tree or label names as a test
TEST_SHAPE = re.compile(
    r"(?:^|/)(?:test|tests|spec|specs|__tests__|e2e)/"
    r"|(?:^|/)(?:test_[^/]*\.py|[^/]*_test\.[^/]*|[^/]*\.test\.[^/]*|[^/]*\.spec\.[^/]*"
    r"|[^/]*_spec\.[^/]*|conftest\.py)$"
)
DROP_RULES = ("test_id", "manifest_kind", "label", "test_shape")


@dataclass(frozen=True)
class Coverage:
    content_share: float | None  # files / (files + cut), or None
    source_present: bool | None  # a source file has stored content, or None when unknown
    stored_bytes: int | None
    over_budget: bool
    unlisted: int
    unparsed: int


@dataclass(frozen=True)
class Queries:
    diff: str | None
    diff_no_query: str | None
    paths: str | None
    paths_no_query: str | None
    paths_from: str | None  # "manifest" | "trace" | "headers" | None
    source: str | None  # "diff" | "paths" | None (no_query)
    paths_rescue: bool
    labels_in_change: tuple[str, ...]
    dropped: Mapping[str, int]
    unparsed: int
    unlisted: int
    coverage: Coverage


def _count(v: object) -> int:
    return v if isinstance(v, int) and not isinstance(v, bool) and v > 0 else 0


def queries_for(case: Case, directory: Path | str, test_ids: frozenset[str] | set[str]) -> Queries:
    """The diff and paths queries of ``case`` and what each could see. Reads at most one diff and
    one manifest; ranks nothing, writes nothing."""
    text: str | None = None
    diff_no_query: str | None = None
    if case.stored == "diff" and case.change_hash:
        text, _ = results.read_change(directory, case.change_hash)
        if text is None:
            diff_no_query = "change unreadable"
    elif case.stored == "over_budget":
        diff_no_query = "change over the key's budget"
    else:
        diff_no_query = "no stored diff"
    if text is not None:
        diff_no_query = keyword.analyze(text, test_ids).no_query

    manifest = None
    if case.manifest_hash and case.change_hash:
        manifest, _ = results.read_manifest(directory, case.manifest_hash, case.change_hash)

    labels = {lb.id for lb in case.labels}
    kinds: dict[str, str] = {}
    unparsed = unlisted = 0
    paths_from: str | None = None
    raw: list[str] = []
    header_paths: list[str] | None = None
    if text is not None and manifest is None:
        header_paths = list(keyword.parse_diff_signed(text)[0])

    def checked(items: list[object]) -> list[str]:
        nonlocal unparsed
        strs = [p for p in items if isinstance(p, str)]
        unparsed += len(items) - len(strs)
        out = list(dict.fromkeys(strs))
        good = [p for p in out if results.clean_path(p)]
        unparsed += len(out) - len(good)
        return good

    if manifest is not None:
        paths_from = "manifest"
        raw = list(dict.fromkeys(e.path for e in manifest.entries))
        kinds = {e.path: e.kind for e in manifest.entries}
        unlisted = _count(manifest.unlisted)
    elif case.trace is not None:
        paths_from = "trace"
        raw = checked(list(case.trace.paths))
        unlisted = _count(case.trace.unlisted)
    elif header_paths is not None:
        paths_from = "headers"
        raw = checked(list(header_paths))

    dropped = dict.fromkeys(DROP_RULES, 0)
    kept: list[str] = []
    for p in raw:
        if p in test_ids:
            dropped["test_id"] += 1
        elif kinds.get(p) == "test":
            dropped["manifest_kind"] += 1
        elif p in labels:
            dropped["label"] += 1
        elif TEST_SHAPE.search(p):
            dropped["test_shape"] += 1
        else:
            kept.append(p)
    in_change = tuple(sorted(labels.intersection(raw)))

    paths: str | None = None
    paths_no_query: str | None = None
    if kept:
        paths = "\n".join(sorted(kept))
    else:
        paths_no_query = "test-only change" if raw else "no stored change"
    if diff_no_query is None and text is not None:
        source: str | None = "diff"
    else:
        source = "paths" if paths is not None else None

    source_present: bool | None = None
    if manifest is not None:
        source_present = any(e.kind == "source" and e.kept != "cut" for e in manifest.entries)
    elif header_paths is not None:
        hp = [p for p in dict.fromkeys(header_paths) if results.clean_path(p)]
        if hp:
            source_present = any(
                keyword.is_code(p)
                and p not in test_ids
                and p not in labels
                and not TEST_SHAPE.search(p)
                for p in hp
            )
    share: float | None = None
    if case.change_files is not None and case.change_cut is not None:
        total = case.change_files + case.change_cut
        share = case.change_files / total if total else None
    cov = Coverage(
        content_share=share,
        source_present=source_present,
        stored_bytes=case.change_bytes,
        over_budget=case.stored == "over_budget",
        unlisted=unlisted,
        unparsed=unparsed,
    )
    return Queries(
        diff=text,
        diff_no_query=diff_no_query,
        paths=paths,
        paths_no_query=paths_no_query,
        paths_from=paths_from,
        source=source,
        paths_rescue=diff_no_query is not None and paths is not None,
        labels_in_change=in_change,
        dropped=dropped,
        unparsed=unparsed,
        unlisted=unlisted,
        coverage=cov,
    )


__all__ = [
    "Case",
    "CaseSet",
    "Coverage",
    "Label",
    "Queries",
    "TEST_SHAPE",
    "cases",
    "key_text",
    "queries_for",
    "test_ids_at",
]


# --- the metric (flight DD5, DD7): pure, nothing here ranks, reads a file or runs git ---------

BUDGET_PCTS = (1, 5, 10, 25)  # DD5: k as a share of the ranked suite
BUDGET_COUNTS = (10, 25)  # DD5: k as a test count
RANK_FLOOR = 25  # DD5: each call asks for max(RANK_FLOOR, ceil(N x RANK_PCT / 100)) results
RANK_PCT = 25  # DD5
RESAMPLES = 2000  # DD5: key bootstrap resamples
CONFIDENCE = 0.95  # DD5: the interval's coverage
SEED = 20261220  # DD5: the bootstrap's random.Random seed
MIN_KEYS = 8  # DD5: fewer scored keys than this gets no interval
EVAL_SHARE = (1, 3)  # DD7: the eval side holds at least this share of the cases (kept exact)
VERDICT_EVAL_CASES = 20  # DD7: "supported" needs this many eval cases...
VERDICT_EVAL_KEYS = 5  # DD7: ...from this many keys...
VERDICT_TRAIN_LABELS = 20  # DD7: ...and this many usable labels on the train side

UNRANKABLE = ("absent at tree", "outside scope")
METRIC_GROUPS = ("new", "existing", "unknown", None)  # None: all labels


@dataclass(frozen=True)
class Ranked:
    """One case as ranked: the input of every scoring function."""

    case_id: tuple[str, str]  # (key_text, state)
    key_text: str
    created: str
    suite: int  # N, the ranked suite's size
    # (id, group, rank, unrankable): rank is 1-based, or None when not returned (it then counts
    # as greater than every k); unrankable is None, "absent at tree" or "outside scope" (rank None)
    labels: tuple[tuple[str, str, int | None, str | None], ...]


def budgets(n: int) -> tuple[tuple[str, int], ...]:
    """All six budgets in a fixed order, each k from ``Budget.resolve`` (so at most n)."""
    out = [(f"{p}%", Budget("fraction", p).resolve(n)) for p in BUDGET_PCTS]
    out += [(f"@{c}", Budget("count", c).resolve(n)) for c in BUDGET_COUNTS]
    return tuple(out)


def rank_budget(n: int) -> int:
    """The result size to ask for: at least every k of ``budgets(n)``."""
    return min(n, max(RANK_FLOOR, math.ceil(n * RANK_PCT / 100)))


def _tests(k: int) -> str:
    return f"{k} test" + ("" if k == 1 else "s")


def budget_notes(n: int) -> tuple[str, ...]:
    """Notes for budgets that coincide or are capped at n; no budget is ever dropped."""
    bs = budgets(n)
    notes = []
    seen: dict[int, list[str]] = {}
    for name, k in bs:
        seen.setdefault(k, []).append(name)
    for k, names in seen.items():
        if len(names) > 1:
            joined = ", ".join(names[:-1]) + " and " + names[-1]
            both = "both" if len(names) == 2 else "all"
            notes.append(f"N = {n}: {joined} are {both} {_tests(k)}")
    for c in BUDGET_COUNTS:
        if c > n:
            notes.append(f"N = {n}: @{c} is capped at {n}")
    return tuple(notes)


def _in_group(label: tuple, group: str | None) -> bool:
    return group is None or label[1] == group


def unrankable_counts(ranked: Ranked, group: str | None = None) -> dict[str, int]:
    """The case's unrankable labels in the group, counted by reason."""
    out: dict[str, int] = {}
    for lab in ranked.labels:
        if _in_group(lab, group) and lab[3] is not None:
            out[lab[3]] = out.get(lab[3], 0) + 1
    return out


def case_scores(ranked: Ranked, group: str | None = None) -> dict[str, dict[str, float]] | None:
    """Per budget name: recall, hit, random_recall, random_hit over the rankable labels in the
    group (all when None); None when the case has none there (it is not scored)."""
    own = [lab for lab in ranked.labels if _in_group(lab, group) and lab[3] is None]
    if not own or ranked.suite <= 0:
        return None
    n, m = ranked.suite, len(own)
    out = {}
    for name, k in budgets(n):
        within = sum(1 for lab in own if lab[2] is not None and lab[2] <= k)
        out[name] = {
            "recall": within / m,
            "hit": 1.0 if within else 0.0,
            "random_recall": k / n,
            "random_hit": 1.0 - math.comb(n - m, k) / math.comb(n, k) if n - m >= k else 1.0,
        }
    return out


def _scored(rankeds: list[Ranked], group: str | None):
    for rk in rankeds:
        sc = case_scores(rk, group)
        if sc is not None:
            yield rk, sc


_BUDGET_NAMES = tuple(f"{p}%" for p in BUDGET_PCTS) + tuple(f"@{c}" for c in BUDGET_COUNTS)
_STATS = ("recall", "hit", "random_recall", "random_hit")


def group_summary(rankeds: list[Ranked], group: str | None) -> dict:
    """Scored cases and keys, rankable labels, unrankable by reason, and the mean of each
    statistic per budget over the scored cases (None where nothing is scored)."""
    scored = list(_scored(rankeds, group))
    unrank: dict[str, int] = {}
    for rk in rankeds:
        for reason, c in unrankable_counts(rk, group).items():
            unrank[reason] = unrank.get(reason, 0) + c
    labels = sum(
        1 for rk, _ in scored for lab in rk.labels if _in_group(lab, group) and lab[3] is None
    )
    means = {}
    for b in _BUDGET_NAMES:
        means[b] = {
            st: (sum(sc[b][st] for _, sc in scored) / len(scored) if scored else None)
            for st in _STATS
        }
    return {
        "cases": len(scored),
        "keys": len({rk.key_text for rk, _ in scored}),
        "labels": labels,
        "unrankable": unrank,
        "budgets": means,
    }


def per_key(rankeds: list[Ranked], group: str | None) -> list[dict]:
    """One row per key with a scored case, sorted by earliest created."""
    by_key: dict[str, list[tuple[Ranked, dict]]] = {}
    for rk, sc in _scored(rankeds, group):
        by_key.setdefault(rk.key_text, []).append((rk, sc))
    rows = []
    for kt, items in by_key.items():
        created = [rk.created for rk, _ in items]
        rows.append(
            {
                "key_text": kt,
                "first": min(created),
                "last": max(created),
                "cases": len(items),
                "budgets": {
                    b: {
                        st: sum(sc[b][st] for _, sc in items) / len(items)
                        for st in ("recall", "hit")
                    }
                    for b in _BUDGET_NAMES
                },
            }
        )
    rows.sort(key=lambda r: (r["first"], r["key_text"]))
    return rows


def _percentile(sorted_values: list[float], q: float) -> float:
    """Nearest-rank percentile: the value at 1-based rank ceil(q x len)."""
    rank = max(1, math.ceil(round(q * len(sorted_values), 9)))
    return sorted_values[rank - 1]


def _bootstrap(by_key: dict[str, list[dict[str, float]]]) -> dict:
    """Resample keys with replacement (all of a drawn key's cases together), RESAMPLES times with
    ``random.Random(SEED)``; the interval is the nearest-rank (1-CONFIDENCE)/2 and
    1-(1-CONFIDENCE)/2 percentiles of the pooled per-case mean, per budget."""
    n = len(by_key)
    if n < MIN_KEYS:
        return {"computed": False, "keys": n}
    keys = sorted(by_key)
    sums = {k: {b: sum(c[b] for c in by_key[k]) for b in _BUDGET_NAMES} for k in keys}
    counts = {k: len(by_key[k]) for k in keys}
    rng = random.Random(SEED)
    draws: dict[str, list[float]] = {b: [] for b in _BUDGET_NAMES}
    for _ in range(RESAMPLES):
        pick = [keys[rng.randrange(n)] for _ in range(n)]
        total = sum(counts[k] for k in pick)
        for b in _BUDGET_NAMES:
            draws[b].append(sum(sums[k][b] for k in pick) / total)
    alpha = (1 - CONFIDENCE) / 2
    low, high = {}, {}
    for b in _BUDGET_NAMES:
        ordered = sorted(draws[b])
        low[b] = _percentile(ordered, alpha)
        high[b] = _percentile(ordered, 1 - alpha)
    return {"computed": True, "keys": n, "low": low, "high": high}


def bootstrap(rankeds: list[Ranked], group: str | None, statistic: str = "recall") -> dict:
    """The key bootstrap of a statistic ("recall" or "hit") per budget; see ``_bootstrap``."""
    by_key: dict[str, list[dict[str, float]]] = {}
    for rk, sc in _scored(rankeds, group):
        by_key.setdefault(rk.key_text, []).append({b: sc[b][statistic] for b in _BUDGET_NAMES})
    return _bootstrap(by_key)


def paired(a: list[Ranked], b: list[Ranked], group: str | None) -> dict:
    """Compare two rankings of the same cases (paired by case_id, scored in both): the mean of
    a - b for recall and hit per budget, and a key bootstrap of each mean."""
    sb = {rk.case_id: (rk, sc) for rk, sc in _scored(b, group)}
    diffs: list[tuple[str, dict[str, float], dict[str, float]]] = []
    for rk, sc in _scored(a, group):
        other = sb.get(rk.case_id)
        if other is None:
            continue
        diffs.append(
            (
                rk.key_text,
                {x: sc[x]["recall"] - other[1][x]["recall"] for x in _BUDGET_NAMES},
                {x: sc[x]["hit"] - other[1][x]["hit"] for x in _BUDGET_NAMES},
            )
        )
    out: dict = {"pairs": len(diffs), "keys": len({d[0] for d in diffs})}
    for i, st in ((1, "recall"), (2, "hit")):
        out[st] = {
            x: (sum(d[i][x] for d in diffs) / len(diffs) if diffs else None) for x in _BUDGET_NAMES
        }
    boots = {}
    for i, st in ((1, "recall"), (2, "hit")):
        by_key: dict[str, list[dict[str, float]]] = {}
        for d in diffs:
            by_key.setdefault(d[0], []).append(d[i])
        boots[st] = _bootstrap(by_key)
    out["bootstrap"] = boots
    return out


def _side(groups: list[tuple[str, list]]) -> dict:
    """keys (with date ranges), cases, labels and the date range of one side of the split."""
    keys = []
    for kt, cs in groups:
        created = [c.created for c in cs]
        keys.append({"key_text": kt, "first": min(created), "last": max(created), "cases": len(cs)})
    every = [c.created for _, cs in groups for c in cs]
    return {
        "keys": keys,
        "cases": sum(len(cs) for _, cs in groups),
        "labels": sum(len(c.labels) for _, cs in groups for c in cs),
        "first": min(every) if every else None,
        "last": max(every) if every else None,
    }


def split(cases) -> dict:
    """The time split (DD7): keys ordered by earliest created (ties by key_text); from the
    newest, whole keys go to the eval side until it holds at least ceil(total x EVAL_SHARE)
    cases; the rest is train. Returns {"train": side, "eval": side}."""
    by_key: dict[str, list] = {}
    for c in cases:
        by_key.setdefault(c.key_text, []).append(c)
    ordered = sorted(by_key.items(), key=lambda kv: (min(c.created for c in kv[1]), kv[0]))
    total = sum(len(cs) for _, cs in ordered)
    share = Fraction(*EVAL_SHARE)
    target = math.ceil(total * share)
    eval_groups: list[tuple[str, list]] = []
    held = 0
    while ordered and held < target:
        kt, cs = ordered.pop()
        eval_groups.insert(0, (kt, cs))
        held += len(cs)
    return {"train": _side(ordered), "eval": _side(eval_groups)}


def verdict(sp: dict) -> dict:
    """ "supported" when the eval side has at least VERDICT_EVAL_CASES cases from at least
    VERDICT_EVAL_KEYS keys and the train side at least VERDICT_TRAIN_LABELS labels; otherwise
    "small", with ``missing`` naming every minimum that is short and by how much."""
    missing = []
    ev, tr = sp["eval"], sp["train"]
    if ev["cases"] < VERDICT_EVAL_CASES:
        missing.append(f"eval side: {ev['cases']} cases of the {VERDICT_EVAL_CASES} needed")
    if len(ev["keys"]) < VERDICT_EVAL_KEYS:
        missing.append(f"eval side: {len(ev['keys'])} keys of the {VERDICT_EVAL_KEYS} needed")
    if tr["labels"] < VERDICT_TRAIN_LABELS:
        missing.append(f"train side: {tr['labels']} labels of the {VERDICT_TRAIN_LABELS} needed")
    return {"verdict": "small" if missing else "supported", "missing": missing}


# --- the run (flight DD4, DD6, DD11): the only code here that calls the engine --------------------

MAX_CASES = 1000  # the default cap on cases, taken by whole keys, newest first
RANKERS = ("stock", "keyword")
SOURCES = ("primary", "diff", "paths")
GROUP_NAMES = ("all", "new", "existing", "unknown")
MAX_OUT_NOTES = 5  # engine notes kept per result


@dataclass
class _Out:
    """One search of one case: a ranker over one query kind."""

    ranks: dict[str, int] | None = None  # label id -> rank, for a result that counts
    excluded: str | None = None  # why it does not count (stock only, plus an error)
    no_query: str | None = None  # the engine's own no_query (a disagreement with leg 2)
    called: bool = False
    mode: str | None = None
    vectors: str | None = None
    with_vectors: int | None = None
    without_vectors: int | None = None
    pieces: int | None = None
    notes: tuple[str, ...] = ()


@dataclass
class _Tree:
    tree: str
    n: int  # tests in scope, after any skipped for missing blobs
    vectors: str
    all_ids: frozenset[str]
    in_scope: frozenset[str]
    index_notes: tuple[str, ...]


def _cap(all_cases: tuple[Case, ...], max_cases: int) -> tuple[list[Case], list[str]]:
    """Whole keys, newest first, while the total stays within ``max_cases`` (the newest key is
    always taken); the cases in ``created`` order, and the notes about what was left out."""
    if not isinstance(max_cases, int) or isinstance(max_cases, bool) or max_cases < 1:
        raise UsageError(f"bad --max-cases {max_cases!r}: use a whole number of at least 1")
    by_key: dict[str, list[Case]] = {}
    for c in all_cases:
        by_key.setdefault(c.key_text, []).append(c)
    ordered = sorted(by_key.items(), key=lambda kv: (max(c.created for c in kv[1]), kv[0]))
    taken: list[Case] = []
    kept_keys = 0
    for _, cs in reversed(ordered):
        if taken and len(taken) + len(cs) > max_cases:
            break
        taken.extend(cs)
        kept_keys += 1
    notes = []
    if len(taken) < len(all_cases):
        notes.append(
            f"--max-cases {max_cases}: {len(all_cases) - len(taken)} case(s) of "
            f"{len(ordered) - kept_keys} older key(s) were left out"
        )
    taken.sort(key=lambda c: (c.created, c.key_text, c.state))
    return taken, notes


def _short(notes: object) -> tuple[str, ...]:
    return tuple(str(n) for n in list(notes or [])[:MAX_OUT_NOTES])


def _search(
    text: str, kind: str, ranker: str, tr: _Tree, repo: git.Repo, config: Config, scope: str | None
) -> _Out:
    """One engine search at the tree, classified as DD6 says (no_query, keyword mode, partial
    vectors, error, in that order)."""
    stock = ranker == "stock"
    if stock and tr.vectors == "none":
        return _Out(excluded="keyword mode (no vectors)", vectors="none", notes=tr.index_notes)
    try:
        res = engine.search(
            text,
            repo=repo.root,
            config=config,
            rev=tr.tree,
            budget=rank_budget(tr.n),
            scope=scope,
            compact=True,
            keyword_only=not stock,
            refresh_budget=0,
            background=None,
        )
        d = res.to_dict()
    except DoodlebugError as exc:
        return _Out(excluded="error", called=True, notes=(str(exc),))
    q, ix = d["query"], d["index"]
    out = _Out(
        called=True,
        mode=q["mode"],
        vectors=ix["vectors"],
        with_vectors=ix["with_vectors"],
        without_vectors=ix["without_vectors"],
        pieces=q.get("pieces"),
        notes=_short(d["notes"]),
    )
    if d["no_query"]:
        out.no_query = str(d["no_query"].get("reason"))
        return out
    if stock and q["mode"] == "keyword":
        out.excluded = "keyword mode"
        return out
    if stock and ix["without_vectors"] > 0:
        out.excluded = "partial vectors"
        return out
    out.ranks = {}
    for row in d["tests"]:
        out.ranks.setdefault(row["id"]["path"], row["rank"])
    return out


def _group_names(case: Case) -> set[str]:
    return {"all"} | {lb.group for lb in case.labels}


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _coverage(items: list[tuple[Case, Queries, dict[str, _Out]]], stock: bool) -> dict:
    qs = [q for _, q, _ in items]
    diff_qs = [q for q in qs if q.source == "diff"]
    shares = [q.coverage.content_share for q in qs if q.coverage.content_share is not None]
    dshares = [q.coverage.content_share for q in diff_qs if q.coverage.content_share is not None]
    out: dict = {
        "cases": len(items),
        "content_share_mean": _mean(shares),
        "content_share_mean_diff_cases": _mean(dshares),
        "source_present": {
            "yes": sum(1 for q in qs if q.coverage.source_present is True),
            "no": sum(1 for q in qs if q.coverage.source_present is False),
            "unknown": sum(1 for q in qs if q.coverage.source_present is None),
        },
        "over_budget": sum(1 for q in qs if q.coverage.over_budget),
        "unparsed": sum(q.coverage.unparsed for q in qs),
        "unlisted": sum(q.coverage.unlisted for q in qs),
    }
    if stock:
        pieces = [
            o.pieces
            for _, _, outs in items
            for k, o in outs.items()
            if k == "stock/diff" and o.excluded is None and o.pieces is not None
        ]
        out["pieces"] = {
            "queries": len(pieces),
            "mean": _mean([float(p) for p in pieces]),
            "max": max(pieces) if pieces else None,
        }
        out["at_cap"] = sum(1 for p in pieces if p == versions.Q_MAXPIECES)
    return out


def measure(
    repo: git.Repo,
    config: Config,
    *,
    scope: str | None = None,
    keyword_only: bool = False,
    max_cases: int = MAX_CASES,
    directory: Path | str | None = None,
) -> dict:
    """Rank every case's labels with the stock and keyword searches and score them: the
    ``doodlebug.measure/1`` report. Writes nothing into the repository."""
    started = time.perf_counter()
    if not isinstance(max_cases, int) or isinstance(max_cases, bool) or max_cases < 1:
        raise UsageError(f"bad --max-cases {max_cases!r}: use a whole number of at least 1")
    directory = results.results_dir(repo, config, None) if directory is None else directory
    cs = cases(repo, directory)
    taken, notes = _cap(cs.cases, max_cases)
    notes = list(cs.notes) + notes
    if cs.partial:
        notes.append("the records directory was read only in part (a read limit was reached)")
    counts: dict[str, Any] = {
        "cases": len(taken),
        "keys": len({c.key_text for c in taken}),
        "cases_total": len(cs.cases),
        "usable_entries": cs.counts["usable_entries"],
        "no_query": {},
        "unrankable": {},
        "excluded_from_stock": {},
        "keyword_failed": {},
        "skipped_no_tree": 0,
        "skipped_tree_error": 0,
        "skipped_empty_tree": 0,
        "unparsed": 0,
        "no_query_mismatch": {"diff": 0, "paths": 0},
        "paths_rescue": 0,
        "scored": 0,
        "ranked_unscored": 0,
    }

    def bump(name: str, reason: str, by: int = 1) -> None:
        counts[name][reason] = counts[name].get(reason, 0) + by

    by_tree: dict[str, list[Case]] = {}
    for c in taken:
        if c.tree is None:
            counts["skipped_no_tree"] += 1
        else:
            by_tree.setdefault(c.tree, []).append(c)
    order = sorted(by_tree, key=lambda t: (min(c.created for c in by_tree[t]), t))

    trees_out: list[dict] = []
    done: list[tuple[Case, Queries, _Tree, dict[str, _Out]]] = []
    searches = model_loads = stock_calls = fused = 0
    n_values: set[int] = set()
    for tree in order:
        tcs = by_tree[tree]
        row: dict[str, Any] = {"tree": tree, "cases": len(tcs)}
        trees_out.append(row)
        try:
            all_ids, in_scope = test_ids_at(repo, config, tree, scope)
            ix = engine.index(
                repo=repo.root,
                config=config,
                rev=tree,
                scope=scope,
                keyword_only=keyword_only,
                background=False,
            )
        except DoodlebugError as exc:
            counts["skipped_tree_error"] += len(tcs)
            row["error"] = str(exc)
            notes.append(f"tree {tree[:12]}: {len(tcs)} case(s) skipped: {exc}")
            continue
        n = ix["tests_in_scope"]
        tnotes = list(ix["notes"])
        skipped_blobs = ix["skipped_missing_blobs"]
        if len(in_scope) - skipped_blobs != n:
            tnotes.append(
                f"discovery found {len(in_scope)} in-scope test(s) and {skipped_blobs} had no "
                f"blob, but the index counted {n}"
            )
        if skipped_blobs:
            tnotes.append(
                f"{skipped_blobs} in-scope test(s) have no blob here; a label among them is "
                "counted as not returned"
            )
        if ix["blobs_embedded"] > 0:
            model_loads += 1
        row.update(
            tests_in_scope=n,
            vectors=ix["vectors"],
            with_vectors=ix["with_vectors"],
            without_vectors=ix["without_vectors"],
            blobs_embedded=ix["blobs_embedded"],
            index_seconds=ix["seconds"],
            notes=tnotes,
        )
        if n < 1:
            counts["skipped_empty_tree"] += len(tcs)
            notes.append(f"tree {tree[:12]}: no tests in scope; {len(tcs)} case(s) skipped")
            continue
        n_values.add(n)
        tr = _Tree(tree, n, ix["vectors"], all_ids, in_scope, tuple(ix["notes"][:MAX_OUT_NOTES]))
        for c in tcs:
            q = queries_for(c, directory, all_ids)
            wanted: list[tuple[str, str]] = []
            if q.diff is not None and q.diff_no_query is None:
                wanted.append(("diff", q.diff))
            if q.paths is not None:
                wanted.append(("paths", q.paths))
            if not wanted:
                bump(
                    "no_query",
                    (q.paths_no_query if q.diff is None else q.diff_no_query) or "no query",
                )
                continue
            outs: dict[str, _Out] = {}
            for kind, text in wanted:
                for ranker in RANKERS:
                    if ranker == "stock" and keyword_only:
                        continue
                    o = _search(text, kind, ranker, tr, repo, config, scope)
                    outs[f"{ranker}/{kind}"] = o
                    if o.called:
                        searches += 1
                    if ranker == "stock":
                        stock_calls += 1
                    if o.no_query is not None:
                        counts["no_query_mismatch"][kind] += 1
                    elif ranker == "stock" and o.mode == "fused":
                        fused += 1
                        model_loads += 1
                    if ranker == "stock" and o.excluded is not None:
                        bump("excluded_from_stock", o.excluded)
                    if ranker == "keyword" and o.excluded is not None:
                        bump("keyword_failed", o.excluded)
            done.append((c, q, tr, outs))

    # ranked inputs, per ranker and query source
    rankeds: dict[str, dict[str, list[Ranked]]] = {r: {s: [] for s in SOURCES} for r in RANKERS}
    by_case: dict[tuple[str, str], dict[str, Ranked]] = {}

    def build(c: Case, tr: _Tree, o: _Out) -> Ranked:
        labels = []
        for lb in c.labels:
            if lb.id not in tr.all_ids:
                labels.append((lb.id, lb.group, None, "absent at tree"))
            elif lb.id not in tr.in_scope:
                labels.append((lb.id, lb.group, None, "outside scope"))
            else:
                labels.append((lb.id, lb.group, (o.ranks or {}).get(lb.id), None))
        return Ranked((c.key_text, c.state), c.key_text, c.created, tr.n, tuple(labels))

    for c, q, tr, outs in done:
        for key, o in outs.items():
            if o.excluded is not None or o.no_query is not None or o.ranks is None:
                continue
            ranker, kind = key.split("/")
            rk = build(c, tr, o)
            rankeds[ranker][kind].append(rk)
            by_case.setdefault((c.key_text, c.state), {})[key] = rk
            if q.source == kind:
                rankeds[ranker]["primary"].append(rk)
                by_case[(c.key_text, c.state)][f"{ranker}/primary"] = rk

    scored_cases: list[tuple[Case, Queries, _Tree, dict[str, _Out]]] = []
    not_scored: dict[tuple[str, str], str] = {}
    for item in done:
        c, _, tr_, _ = item
        # unrankable failing tests are counted over every ranked case, scored or not
        for lb in c.labels:
            if lb.id not in tr_.all_ids:
                bump("unrankable", "absent at tree")
            elif lb.id not in tr_.in_scope:
                bump("unrankable", "outside scope")
        prim = by_case.get((c.key_text, c.state), {}).get("keyword/primary")
        if prim is not None and case_scores(prim, None) is not None:
            scored_cases.append(item)
            counts["unparsed"] += item[1].unparsed
            counts["paths_rescue"] += 1 if item[1].paths_rescue else 0
        else:
            counts["ranked_unscored"] += 1
            if prim is None:
                not_scored[(c.key_text, c.state)] = (
                    "no keyword ranking of the primary query (it returned none)"
                )
            else:
                why = sorted({lab[3] for lab in prim.labels if lab[3] is not None})
                not_scored[(c.key_text, c.state)] = (
                    "every failing test unrankable: " + ", ".join(why)
                    if why
                    else "no rankable failing test"
                )
    counts["scored"] = len(scored_cases)

    sp = split([it[0] for it in scored_cases])
    rankers_out: dict[str, Any] = {}
    for ranker in RANKERS:
        if ranker == "stock" and keyword_only:
            continue
        rankers_out[ranker] = {}
        for source in SOURCES:
            lst = rankeds[ranker][source]
            per: dict[str, Any] = {}
            for gname in GROUP_NAMES:
                g = None if gname == "all" else gname
                e: dict[str, Any] = {
                    "summary": group_summary(lst, g),
                    "bootstrap": {st: bootstrap(lst, g, st) for st in ("recall", "hit")},
                }
                if not all(b["computed"] for b in e["bootstrap"].values()):
                    e["per_key"] = per_key(lst, g)
                per[gname] = e
            rankers_out[ranker][source] = per

    paired_out: dict[str, Any] = {}
    diff_ranker = "keyword" if keyword_only else "stock"
    paired_out["diff_minus_paths"] = {
        "ranker": diff_ranker,
        **{
            gname: paired(
                rankeds[diff_ranker]["diff"],
                rankeds[diff_ranker]["paths"],
                None if gname == "all" else gname,
            )
            for gname in GROUP_NAMES
        },
    }
    if not keyword_only:
        paired_out["stock_minus_keyword"] = {
            gname: paired(
                rankeds["stock"]["primary"],
                rankeds["keyword"]["primary"],
                None if gname == "all" else gname,
            )
            for gname in GROUP_NAMES
        }

    coverage_out: dict[str, Any] = {}
    for gname in GROUP_NAMES:
        items = [(c, q, outs) for c, q, _, outs in scored_cases if gname in _group_names(c)]
        cov = _coverage(items, not keyword_only)
        cov["labels_in_change"] = sum(
            1
            for c, q, _ in items
            for lb in c.labels
            if (gname == "all" or lb.group == gname) and lb.id in q.labels_in_change
        )
        coverage_out[gname] = cov

    case_rows = []
    for c, q, tr, outs in done:
        ranks_of = by_case.get((c.key_text, c.state), {})
        labels = []
        unrank: dict[str, int] = {}
        for lb in c.labels:
            ranks: dict[str, Any] = {}
            reason = None
            for key, o in outs.items():
                if o.excluded is not None or o.no_query is not None or o.ranks is None:
                    continue
                rk = ranks_of[key]
                lab = next(x for x in rk.labels if x[0] == lb.id)
                reason = lab[3]
                ranks.setdefault(key.split("/")[0], {})[key.split("/")[1]] = lab[2]
            if reason is None:
                reason = (
                    "absent at tree"
                    if lb.id not in tr.all_ids
                    else "outside scope"
                    if lb.id not in tr.in_scope
                    else None
                )
            if reason:
                unrank[reason] = unrank.get(reason, 0) + 1
            labels.append({"id": lb.id, "group": lb.group, "ranks": ranks, "unrankable": reason})
        runs = {
            key: {
                "mode": o.mode,
                "vectors": o.vectors,
                "with_vectors": o.with_vectors,
                "without_vectors": o.without_vectors,
                "pieces": o.pieces,
                "excluded": o.excluded,
                "no_query_mismatch": o.no_query is not None,
                "notes": list(o.notes),
            }
            for key, o in outs.items()
        }
        excl = {
            key.split("/")[1]: {"reason": o.excluded, "notes": list(o.notes)}
            for key, o in outs.items()
            if key.startswith("stock/") and o.excluded is not None
        }
        diff_stock = outs.get("stock/diff")
        pieces = diff_stock.pieces if diff_stock and diff_stock.excluded is None else None
        cov = q.coverage
        case_rows.append(
            {
                "key": dict(c.key),
                "key_text": c.key_text,
                "state": c.state,
                "created": c.created,
                "tree": c.tree,
                "tree_from": c.tree_from,
                "commit": c.commit,
                "base": c.base,
                "against": c.against,
                "stored": c.stored,
                "groups": sorted({lb.group for lb in c.labels}),
                "scored": (c.key_text, c.state) not in not_scored,
                "not_scored": not_scored.get((c.key_text, c.state)),
                "labels": labels,
                "unrankable": unrank,
                "query_source": q.source,
                "paths_from": q.paths_from,
                "paths_rescue": q.paths_rescue,
                "no_query": {"diff": q.diff_no_query, "paths": q.paths_no_query},
                "suite": tr.n,
                "runs": runs,
                "excluded_from_stock": excl or None,
                "pieces": pieces,
                "at_cap": (pieces == versions.Q_MAXPIECES) if pieces is not None else None,
                "trace_unlisted": q.unlisted,
                "labels_in_change": list(q.labels_in_change),
                "coverage": {
                    "content_share": cov.content_share,
                    "source_present": cov.source_present,
                    "stored_bytes": cov.stored_bytes,
                    "over_budget": cov.over_budget,
                    "unlisted": cov.unlisted,
                    "unparsed": cov.unparsed,
                },
            }
        )

    report: dict[str, Any] = {
        "schema": versions.MEASURE_SCHEMA,
        "verdict": verdict(sp),
        "metric": {
            "budget_pcts": list(BUDGET_PCTS),
            "budget_counts": list(BUDGET_COUNTS),
            "rank_floor": RANK_FLOOR,
            "rank_pct": RANK_PCT,
            "resamples": RESAMPLES,
            "confidence": CONFIDENCE,
            "seed": SEED,
            "min_keys": MIN_KEYS,
            "eval_share": list(EVAL_SHARE),
            "verdict_eval_cases": VERDICT_EVAL_CASES,
            "verdict_eval_keys": VERDICT_EVAL_KEYS,
            "verdict_train_labels": VERDICT_TRAIN_LABELS,
        },
        "split": sp,
        "rankers": rankers_out,
        "paired": paired_out,
        "coverage": coverage_out,
        "counts": counts,
        "trees": trees_out,
        "cases": case_rows,
    }
    if not keyword_only:
        report["fused_share"] = fused / stock_calls if stock_calls else None
        counts["stock_calls"] = stock_calls
    for n in sorted(n_values):
        notes.extend(budget_notes(n))
    if keyword_only:
        notes.append(
            "--keyword-only: this report has no stock row, fused_share, at_cap or "
            "stock-minus-keyword"
        )
    report["run"] = {
        "seconds": round(time.perf_counter() - started, 3),
        "index_seconds": {t["tree"]: t.get("index_seconds") for t in trees_out},
        "searches": searches,
        "model_loads": model_loads,
        "scope": scope or "default",
        "effective_scope": effective_scope(config, scope),
        "keyword_only": keyword_only,
    }
    report["notes"] = sorted(dict.fromkeys(notes))
    return report


# --- the page (flight DD9): a pure function of the report ----------------------------------------

_CSS = """
body{font:15px/1.45 system-ui,sans-serif;margin:1.5rem auto;max-width:72rem}
body{padding:0 1rem;color:#222}
h1{font-size:1.5rem}h2{font-size:1.2rem;margin-top:2rem;border-bottom:1px solid #ccc}
h3{font-size:1rem;margin:1.2rem 0 .3rem}
.scroll{overflow-x:auto;margin:.3rem 0 .8rem}
table{border-collapse:collapse;font-size:.9rem}
th,td{border:1px solid #ccc;padding:.2rem .5rem;text-align:left;vertical-align:top}
th{background:#f2f2f2}td.n{text-align:right;white-space:nowrap}
.small{background:#fff4d6;border:1px solid #e0b84a;padding:.5rem .8rem}
.ok{background:#e4f4e4;border:1px solid #7bb87b;padding:.5rem .8rem}
.muted{color:#666}code{font-size:.85rem}
dl.defs{display:grid;grid-template-columns:max-content 1fr;gap:.5rem 1.2rem;margin:.6rem 0 1rem;
padding:.7rem 1rem;background:#f7f8fa;border:1px solid #d5d8de;border-radius:4px}
dl.defs dt{font-weight:700}dl.defs dd{margin:0}
"""


def _e(value: object) -> str:
    return html.escape(str(value))


def _r2(x: float | None) -> str:
    return "-" if x is None else f"{x:.2f}"


def _pct(x: float | None) -> str:
    return "-" if x is None else f"{round(x * 100)}%"


def _sr2(x: float | None) -> str:
    return "-" if x is None else f"{x:+.2f}"


def _spct(x: float | None) -> str:
    return "-" if x is None else f"{round(x * 100):+d}%"


def _kv(d: Mapping[str, Any] | None) -> str:
    if not d:
        return "none"
    return ", ".join(f"{_e(k)}: {_e(v)}" for k, v in d.items())


def _table(head: list[str], rows: list[list[str]], numeric: bool = False) -> str:
    """A table whose cells are already escaped HTML; wrapped so it scrolls sideways."""
    out = ["<div class=scroll><table><thead><tr>"]
    out += [f"<th>{h}</th>" for h in head]
    out.append("</tr></thead><tbody>")
    for row in rows:
        out.append("<tr>")
        for i, cell in enumerate(row):
            cls = " class=n" if numeric and i > 0 else ""
            out.append(f"<td{cls}>{cell}</td>")
        out.append("</tr>")
    out.append("</tbody></table></div>")
    return "".join(out)


def _columns(report: Mapping[str, Any]) -> tuple[list[list[str]], list[int], bool]:
    """The budget columns: groups of budget names, each group titled with every name in it.
    Two budgets share a column only when they have the same k for every scored tree's size.
    Returns (groups, the sizes seen, whether any budgets were merged)."""
    sizes = sorted(
        {c["suite"] for c in report.get("cases", []) if c.get("suite") and c.get("scored", True)}
    )
    if not sizes:
        sizes = sorted(
            {t["tests_in_scope"] for t in report.get("trees", []) if t.get("tests_in_scope")}
        )
    names = [name for name, _ in budgets(1)]
    if not sizes:
        return [[n] for n in names], sizes, False
    ks = {n: tuple(dict(budgets(s))[n] for s in sizes) for n in names}
    groups: list[list[str]] = []
    for n in names:
        for g in groups:
            if ks[g[0]] == ks[n]:
                g.append(n)
                break
        else:
            groups.append([n])
    return groups, sizes, any(len(g) > 1 for g in groups)


def _bname(name: str) -> str:
    """A budget's column title: the short name with a gloss, "1% (top 1% of suite)" or
    "@10 (top 10 tests)". The JSON keeps the short names."""
    if name.startswith("@"):
        return f"{name} (top {name[1:]} tests)"
    return f"{name} (top {name} of suite)"


_DEFS = (
    (
        "Ranker",
        "A method that orders the suite's tests for a change, best guess first. This page "
        "compares two rankers on the same cases.",
    ),
    (
        "stock",
        "doodlebug's default ranker: keyword (BM25) plus semantic (embedding) scores, fused.",
    ),
    ("keyword", "The same ranker with keyword scores only, no model."),
    (
        "Random expectation (baseline)",
        "What a ranker ordering tests by chance would score, on average.",
    ),
    ("@k (top k)", "@K"),
    (
        "Recall@k",
        "Of a case's failing tests (its labels), the share ranked within the top k, averaged "
        "over cases.",
    ),
    ("Hit@k", "The share of cases with at least one label within the top k."),
    (
        "Label",
        "A test that failed in the case: what the ranker should have put near the top.",
    ),
    (
        "Primary query",
        "What the ranker was given: the change's stored diff when usable, else the list of "
        "changed paths.",
    ),
    (
        "95% bootstrap confidence interval",
        "The range the mean would plausibly take on other samples, estimated by resampling "
        f"whole changes {RESAMPLES:,} times. Shown only with at least {MIN_KEYS} "
        "changes.",
    ),
    (
        "Training set / evaluation set",
        "An older and a newer slice of the records, split by date with whole changes on one "
        "side, so a trained ranker can be scored on changes it never saw.",
    ),
)


def _atk_def(report: Mapping[str, Any]) -> str:
    sizes = [t["tests_in_scope"] for t in report.get("trees", []) if t.get("tests_in_scope")]
    eg = ""
    if sizes:
        n = max(sizes)
        eg = f"; on this page's suite of {_n(n, 'test')}, 5% is the first {dict(budgets(n))['5%']}"
    return (
        f"The first k tests of a ranking. k is a share of the suite (1%, 5%, 10%, 25%{eg}) or "
        "a fixed count (@10, @25). It asks: had you run only those tests, would you have "
        "caught the failure?"
    )


def _defs_html(report: Mapping[str, Any]) -> str:
    items = "".join(
        f"<dt>{_e(t)}</dt><dd>{_e(_atk_def(report) if d == '@K' else d)}</dd>" for t, d in _DEFS
    )
    return f"<dl class=defs>{items}</dl>"


def _n(n: int, word: str, plural: str | None = None) -> str:
    """A count with its noun, singular or plural: "1 change", "2 changes"."""
    return f"{n} {word if n == 1 else (plural or word + 's')}"


def _change_html(key_text: str) -> str:
    """A change's key, readable ("branch: x", "pr: 12") and escaped; the raw text if it is not
    a JSON object."""
    try:
        key = json.loads(key_text)
    except ValueError:
        return _e(key_text)
    if isinstance(key, dict) and key:
        return _e(", ".join(f"{k}: {v}" for k, v in sorted(key.items())))
    return _e(key_text)


def _verdict_html(report: Mapping[str, Any]) -> str:
    v = report["verdict"]
    cs = report["counts"]
    sp = report["split"]
    run = report.get("run", {})
    if run.get("scope") == "all":
        scope = "all tests (`--all`)"
    elif run.get("effective_scope") == "all":
        scope = "all tests (the config marks none expensive)"
    else:
        scope = "the default scope, the expensive tests only (`--all` ranks every test)"
    changes = len({c["key_text"] for c in report["cases"] if c.get("scored", True)})
    n = (
        f"{_n(cs['scored'], 'scored case')} from {_n(changes, 'change')} (branches or PRs). "
        f"Tests ranked: {_e(scope)}."
    )
    rule = (
        "<p class=muted>Records are split by date, whole changes only, into an older training "
        "set and a newer evaluation set. A comparison needs at least "
        f"{VERDICT_EVAL_CASES} cases from at least {VERDICT_EVAL_KEYS} changes in the "
        f"evaluation set, and at least {VERDICT_TRAIN_LABELS} failing tests (labels) in the "
        "training set.</p>"
    )
    if v["verdict"] == "supported":
        body = f"<div class=ok><strong>Enough data to compare rankers.</strong> {n}</div>"
    else:
        ev, tr = sp["eval"], sp["train"]
        gaps = []
        if ev["cases"] < VERDICT_EVAL_CASES:
            gaps.append(
                f"Evaluation set: {_n(ev['cases'], 'case')} of the {VERDICT_EVAL_CASES} needed"
            )
        if len(ev["keys"]) < VERDICT_EVAL_KEYS:
            gaps.append(
                f"Evaluation set: {_n(len(ev['keys']), 'change')} of the {VERDICT_EVAL_KEYS} needed"
            )
        if tr["labels"] < VERDICT_TRAIN_LABELS:
            gaps.append(
                f"Training set: {_n(tr['labels'], 'failing test')} of the "
                f"{VERDICT_TRAIN_LABELS} needed"
            )
        miss = "".join(f"<li>{_e(g)}</li>" for g in gaps)
        body = (
            f"<div class=small><strong>Not enough data yet to compare rankers.</strong> {n}"
            f"</div>{rule}<p>Still short:</p><ul>{miss}</ul>"
        )
    if v["verdict"] == "supported":
        body += rule
    if run.get("keyword_only"):
        body += "<p>The stock search was not run (--keyword-only): there is no stock row.</p>"
    return body


def _numbers_html(report: Mapping[str, Any]) -> str:
    groups, sizes, merged = _columns(report)
    head_cols = [" / ".join(_bname(b) for b in g) for g in groups]
    out = []
    rankers = report["rankers"]
    present = [r for r in RANKERS if r in rankers]
    for gname in GROUP_NAMES:
        out.append(f"<h3>Failing tests: {_e(gname)}</h3>")
        base = rankers[present[0]]["primary"][gname]["summary"]
        if base["cases"] == 0:
            out.append("<p>none</p>")
            continue
        rows = []
        for rname in present:
            s = rankers[rname]["primary"][gname]["summary"]
            rows.append(
                [_e(rname)]
                + [
                    f"recall {_r2(s['budgets'][g[0]]['recall'])}, "
                    f"hit {_pct(s['budgets'][g[0]]['hit'])}"
                    for g in groups
                ]
            )
        rows.append(
            ["random expectation"]
            + [
                f"recall {_r2(base['budgets'][g[0]]['random_recall'])}, "
                f"hit {_pct(base['budgets'][g[0]]['random_hit'])}"
                for g in groups
            ]
        )
        out.append(
            f"<p>{_n(base['cases'], 'case')}, {_n(base['keys'], 'change')}, "
            f"{_n(base['labels'], 'failing test')}"
            f" (not rankable: {_kv(base['unrankable'])}).</p>"
        )
        out.append(_table(["ranker"] + [_e(h) for h in head_cols], rows))
        for rname in present:
            e = rankers[rname]["primary"][gname]
            boot = e["bootstrap"]
            if all(b["computed"] for b in boot.values()):
                cells = [
                    f"recall {_r2(boot['recall']['low'][g[0]])} to "
                    f"{_r2(boot['recall']['high'][g[0]])}, hit "
                    f"{_pct(boot['hit']['low'][g[0]])} to {_pct(boot['hit']['high'][g[0]])}"
                    for g in groups
                ]
                out.append(
                    f"<p class=muted>{_e(rname)}: 95% bootstrap CI: low\u2013high, per budget.</p>"
                    + _table(
                        ["95% bootstrap CI"] + [_e(h) for h in head_cols], [[_e(rname)] + cells]
                    )
                )
            else:
                k = next(b["keys"] for b in boot.values() if not b["computed"])
                verb = "is" if k == 1 else "are"
                out.append(
                    f"<p>{_e(rname)}: 95% bootstrap confidence interval not computed. It needs "
                    f"at least {MIN_KEYS} changes, and there {verb} {_n(k, 'change')} here. "
                    "Per-change results are below.</p>"
                )
                rows = [
                    [
                        f"{_change_html(p['key_text'])} ({_e(p['first'][:10])} to "
                        f"{_e(p['last'][:10])}, {_n(p['cases'], 'case')})"
                    ]
                    + [
                        f"recall {_r2(p['budgets'][g[0]]['recall'])}, "
                        f"hit {_pct(p['budgets'][g[0]]['hit'])}"
                        for g in groups
                    ]
                    for p in e.get("per_key", [])
                ]
                out.append(_table(["change"] + [_e(h) for h in head_cols], rows))
    if merged:
        out.append(
            "<p class=muted>Columns with two names are budgets that are the same number of "
            "tests in every tree scored.</p>"
        )
    else:
        notes = sorted({t for n in sizes for t in budget_notes(n)})
        if notes:
            out.append("<ul class=muted>" + "".join(f"<li>{_e(t)}</li>" for t in notes) + "</ul>")
    return "".join(out)


def _paired_html(report: Mapping[str, Any]) -> str:
    groups, _, _ = _columns(report)
    out = []
    for name, title in (
        ("stock_minus_keyword", "Stock minus keyword (the primary query)"),
        ("diff_minus_paths", "Diff query minus paths query"),
    ):
        p = report["paired"].get(name)
        if p is None:
            continue
        label = title
        if name == "diff_minus_paths":
            label += f" ({_e(p['ranker'])} ranker)"
        out.append(f"<h3>{label}</h3>")
        rows = []
        for gname in GROUP_NAMES:
            d = p[gname]
            if d["pairs"] == 0:
                rows.append([_e(gname), "none"] + [""] * len(groups))
                continue
            cells = []
            for g in groups:
                b = g[0]
                rec = f"recall {_sr2(d['recall'][b])}"
                bt = d["bootstrap"]["recall"]
                if bt["computed"]:
                    rec += f" [{_sr2(bt['low'][b])}, {_sr2(bt['high'][b])}]"
                cells.append(f"{rec}, hit {_spct(d['hit'][b])}")
            keys = d["bootstrap"]["recall"]["keys"]
            n = f"{_n(d['pairs'], 'pair')}, {_n(d['keys'], 'change')}"
            if not d["bootstrap"]["recall"]["computed"]:
                n += f"; confidence interval not computed ({_n(keys, 'change')}, {MIN_KEYS} needed)"
            rows.append([_e(gname), n] + cells)
        out.append(
            _table(
                ["failing tests", "N"] + [_e(" / ".join(_bname(b) for b in g)) for g in groups],
                rows,
            )
        )
    return "".join(out)


def _split_html(report: Mapping[str, Any]) -> str:
    out = []
    for side in ("train", "eval"):
        s = report["split"][side]
        rng = f"{_e(s['first'][:10])} to {_e(s['last'][:10])}" if s["first"] else "empty"
        name = "Training set" if side == "train" else "Evaluation set"
        out.append(
            f"<h3>{name}: {_n(s['cases'], 'case')}, {_n(s['labels'], 'failing test')} ({rng})</h3>"
        )
        rows = [
            [
                _change_html(k["key_text"]),
                f"{_e(k['first'][:10])} to {_e(k['last'][:10])}",
                str(k["cases"]),
            ]
            for k in s["keys"]
        ]
        out.append(_table(["change", "dates", "cases"], rows) if rows else "<p>none</p>")
    return "".join(out)


def _coverage_html(report: Mapping[str, Any]) -> str:
    rows = []
    for gname in GROUP_NAMES:
        c = report["coverage"][gname]
        sp = c["source_present"]
        pieces = c.get("pieces")
        rows.append(
            [
                _e(gname),
                str(c["cases"]),
                _pct(c["content_share_mean"]),
                _pct(c["content_share_mean_diff_cases"]),
                f"yes {sp['yes']}, no {sp['no']}, unknown {sp['unknown']}",
                str(c["labels_in_change"]),
                str(c["over_budget"]),
                str(c["unparsed"]),
                str(c["unlisted"]),
                (
                    f"mean {_r2(pieces['mean'])}, max {_e(pieces['max'])}, at cap {c['at_cap']}"
                    if pieces
                    else "not run"
                ),
            ]
        )
    out = [
        _table(
            [
                "failing tests",
                "cases",
                "content share",
                "content share (diff cases)",
                "source present",
                "failing tests in the change",
                "over budget",
                "unparsed",
                "unlisted",
                "pieces",
            ],
            rows,
        )
    ]
    cs = report["counts"]
    run = report["run"]
    fused = _pct(report.get("fused_share")) if "fused_share" in report else "not run"
    items = [
        ("cases ranked or skipped", _e(f"{cs['cases']} of {cs['cases_total']} in the records")),
        ("scored", _e(cs["scored"])),
        ("ranked but not scored", _e(cs["ranked_unscored"])),
        ("no query, by reason", _kv(cs["no_query"])),
        ("unrankable failing tests (all ranked cases), by reason", _kv(cs["unrankable"])),
        ("excluded from stock, by reason", _kv(cs["excluded_from_stock"])),
        ("keyword search failed", _kv(cs["keyword_failed"])),
        (
            "skipped",
            _e(
                f"no tree {cs['skipped_no_tree']}, tree error {cs['skipped_tree_error']}, "
                f"empty tree {cs['skipped_empty_tree']}"
            ),
        ),
        ("unparsed diff files", _e(cs["unparsed"])),
        ("query and engine disagreement", _kv(cs["no_query_mismatch"])),
        ("paths query used where the diff was unusable", _e(cs["paths_rescue"])),
        ("fused share of stock searches", fused),
        ("model loads", _e(run["model_loads"])),
    ]
    out.append(_table(["count", "value"], [[_e(k), v] for k, v in items]))
    unscored = [c for c in report.get("cases", []) if not c.get("scored", True)]
    if unscored:
        reasons: dict[str, int] = {}
        for c in unscored:
            reasons[c["not_scored"]] = reasons.get(c["not_scored"], 0) + 1
        why = "; ".join(f"{_e(r)}: {n}" for r, n in reasons.items())
        out.append(
            f"<p>{_n(len(unscored), 'case')} had no rankable failing test ({why}). "
            "A red-first test absent at the recorded commit cannot be ranked there.</p>"
        )
    return "".join(out)


_UNRANK_WORDS = {
    "absent at tree": "absent at the recorded commit",
    "outside scope": "outside the ranked scope",
}


def _state_short(state: str) -> str:
    return "record" if state.startswith("~") else _e(state[:8])


def _case_row(c: Mapping[str, Any]) -> list[str]:
    tree = f"{_e((c['tree'] or '')[:10])} ({_e(c['tree_from'])})"
    if c["query_source"]:
        query = _e(c["query_source"])
        if c.get("paths_rescue"):
            query += " (paths rescue)"
    else:
        query = "no query: " + _e("; ".join(f"{k}: {v}" for k, v in c["no_query"].items() if v))
    labs = []
    for lb in c["labels"]:
        if lb["unrankable"]:
            rk = (
                "not rankable (" + _e(_UNRANK_WORDS.get(lb["unrankable"], lb["unrankable"])) + ")"
                if not c.get("scored", True)
                else _e(lb["unrankable"])
            )
        else:
            parts = []
            for rname in RANKERS:
                src = lb["ranks"].get(rname)
                if src:
                    parts.append(
                        f"{_e(rname)} "
                        + ", ".join(
                            f"{_e(s)} {'not returned' if v is None else v}" for s, v in src.items()
                        )
                    )
            rk = "; ".join(parts) or "no ranks"
        labs.append(f"<code>{_e(lb['id'])}</code> [{_e(lb['group'])}]: {rk}")
    excl = c.get("excluded_from_stock")
    excl_t = "; ".join(f"{_e(s)}: {_e(v['reason'])}" for s, v in excl.items()) if excl else "no"
    pieces = "-" if c["pieces"] is None else f"{c['pieces']}" + (" (at cap)" if c["at_cap"] else "")
    scored = c.get("scored", True)
    row = [
        _change_html(c["key_text"]),
        _state_short(c["state"]),
        "yes" if scored else "no",
        _e(c["created"][:10]),
        tree,
        _e(c["against"]),
        query,
        "<br>".join(labs),
        excl_t,
        pieces,
        _pct(c["coverage"]["content_share"]),
    ]
    return row if scored else [f"<span class=muted>{x}</span>" for x in row]


def render_html(report: Mapping[str, Any], *, project: str, generated: str) -> str:
    """One self-contained page (inline CSS only, no script, no fetch) from a
    ``doodlebug.measure/1`` report. Every value is escaped. It holds ids, paths and counts,
    never a diff or a query."""
    run = report["run"]
    parts = [
        "<!DOCTYPE html>\n<html lang=en><head><meta charset=utf-8>",
        f"<title>doodlebug measure: {_e(project)}</title><style>{_CSS}</style></head><body>",
        f"<h1>doodlebug measure report: {_e(project)}</h1>",
        f"<p class=muted>A doodlebug measure report ({_e(report['schema'])}) for "
        f"<strong>{_e(project)}</strong>, generated {_e(generated)}. How well the search finds "
        "the tests that failed, scored on the records' failing cases. Read-only: it ran no "
        "tests.</p>",
        "<h2>Verdict</h2>",
        _verdict_html(report),
        "<h2>The search's numbers</h2>",
        _defs_html(report),
        _numbers_html(report),
        "<h2>Paired differences</h2>",
        _paired_html(report),
        "<h2>The split</h2>",
        "<p>Cases are split by date, whole changes (branches or PRs) at a time, the newest "
        "into the evaluation set and the older into the training set.</p>",
        _split_html(report),
        "<h2>What the queries could see</h2>",
        _coverage_html(report),
        "<h2>Cases</h2>",
        _table(
            [
                "change",
                "state",
                "scored",
                "date",
                "tree",
                "against",
                "query",
                "failing tests and ranks",
                "stock excluded",
                "pieces",
                "content share",
            ],
            [_case_row(c) for c in report["cases"]],
        ),
        "<h2>Notes</h2>",
    ]
    notes = report.get("notes") or []
    parts.append(
        "<ul>" + "".join(f"<li>{_e(n)}</li>" for n in notes) + "</ul>" if notes else "<p>none</p>"
    )
    parts.append(
        f"<p class=muted>Run: {_e(run['seconds'])} seconds, {_e(run['searches'])} searches, "
        f"{_e(run['model_loads'])} model loads.</p></body></html>\n"
    )
    return "".join(parts)
