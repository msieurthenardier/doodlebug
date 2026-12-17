"""Leaf helpers for printing numbers, terms and paths. Imports nothing from the package, so
``refresh``, ``notes`` and ``render`` can all use it."""

from __future__ import annotations


def _r(x: float) -> float:
    return float(f"{x:.6g}")


def _json_text(s: str) -> str:
    """Paths are carried as surrogate-escaped text; make them printable for JSON."""
    return s.encode("utf-8", "backslashreplace").decode("utf-8")


def _term_label(term: str, cap: int | None = None) -> str:
    """A term as shown to a reader: a literal (internally ``L:``-keyed) as its quoted text,
    cut at ``cap`` characters when given (notes cap at 40; the JSON keeps the full text)."""
    if not term.startswith("L:"):
        return _json_text(term)
    lit = term[2:]
    if cap is not None and len(lit) > cap:
        lit = lit[:cap] + "…"
    return _json_text('"' + lit + '"')
