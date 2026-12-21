"""The `dbug measure --html` page: a pure function of the doodlebug.measure/1 report (DD9)."""

from __future__ import annotations

import html
import json
from collections.abc import Mapping
from typing import Any

from doodlebug.measure import (
    GROUP_NAMES,
    MIN_KEYS,
    RANKERS,
    RESAMPLES,
    VERDICT_EVAL_CASES,
    VERDICT_EVAL_KEYS,
    VERDICT_TRAIN_LABELS,
    budget_notes,
    budgets,
)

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
