"""Leaf helpers for printing numbers, terms and paths. Imports only ``keyword``, so
``refresh``, ``notes`` and ``render`` can all use it."""

from __future__ import annotations

from doodlebug import keyword


def _r(x: float) -> float:
    return float(f"{x:.6g}")


_json_text = keyword.json_text  # moved to ``keyword`` (a leaf both layers may import)


def _term_label(term: str, cap: int | None = None) -> str:
    """A term as shown to a reader: a literal (internally ``L:``-keyed) as its quoted text,
    cut at ``cap`` characters when given (notes cap at 40; the JSON keeps the full text)."""
    if not term.startswith("L:"):
        return _json_text(term)
    lit = term[2:]
    if cap is not None and len(lit) > cap:
        lit = lit[:cap] + "…"
    return _json_text('"' + lit + '"')
