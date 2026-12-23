"""Notes as data. A note is a code and its parameters; one table gives each code its slot and its
template, and ``render`` turns a list of notes into the strings a command prints.

The slot fixes where a note stands among the others, whichever stage emitted it; notes that share a
slot keep their emission order (the sort is stable). Slots, in order:

 1 the trained model's fallback, availability, load failure, no tokens, the ``none``-state notes
 2 background notes, early (a ``none`` state or the coverage fallback; never with slot 6)
 3 nowhere to save (``index`` only)
 4 cache degraded
 5 partial
 6 background notes, late
 7 shape b
 8 the three skip notes
 9 nothing matched, or unmatched terms
10 unmatched globs
11 no expensive entry
12 cold keyword
13 passage cap

Three kinds of outside text enter as parameters of their own codes, unchanged: ``semantic.
available()``'s strings (``unavailable``), ``background.Info.note`` (``background_note_*``) and
exception texts (``load_import``, ``load_start``). This module imports only ``text``, so every
stage can use it.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from doodlebug.pipeline.text import _term_label


@dataclass(frozen=True)
class Note:
    """One note: a code from ``TEMPLATES`` and the parameters its template needs."""

    code: str
    params: Mapping[str, Any] = field(default_factory=dict)


def note(code: str, **params: Any) -> Note:
    return Note(code, params)


def _cooling(log: str, until: float | None) -> str:
    when = time.strftime("%H:%M:%S", time.localtime(until)) if until else "later"
    return (
        f"the last background build failed or made no progress; see {log} "
        f"(next attempt after {when})"
    )


def _no_vectors(building: bool) -> str:
    if building:
        return "vectors are being built in the background; ranked on keywords only"
    return "no vectors yet; run `dbug index` to build them; ranked on keywords only"


def _rebuild_other(building: bool) -> str:
    what = "vectors for these tests were built with another model or settings; "
    if building:
        return what + "being rebuilt in the background; ranked on keywords only"
    return what + "run `dbug index` to rebuild them; ranked on keywords only"


def _partial(without: int, total: int, building: bool, too_big: int) -> str:
    text = f"{without} of {total} tests have no vectors yet and were ranked on keywords only; " + (
        "the rest are being built in the background"
        if building
        else "run `dbug index` to build them"
    )
    if too_big:
        text += f" ({too_big} files were too large for the refresh budget)"
    return text


def _nothing_matched(fused: bool) -> str:
    return "nothing in the query matched any test; " + (
        "ranked on meaning alone" if fused else "the order is arbitrary"
    )


def _unmatched_terms(unmatched: Sequence[str], term_count: int) -> str:
    shown = ", ".join(_term_label(t, 40) for t in unmatched[:10])
    more = ", …" if len(unmatched) > 10 else ""
    return f"{len(unmatched)} of {term_count} query terms matched no test: {shown}{more}"


def _trained_coverage(covered: int, stock: int, building: bool) -> str:
    text = (
        f"the trained model has vectors for {covered} tests, under 90% of the stock model's "
        f"{stock}: searching with the stock model; "
    )
    if building:
        return text + "the trained model's vectors are being built in the background"
    return text + "run `dbug index` to build the trained model's vectors"


_BG_EARLY, _BG_LATE = 2, 6

# code -> (slot, template). A template is a ``str.format`` string over the parameters, or a
# function of them where the text has a branch.
TEMPLATES: dict[str, tuple[int, str | Callable[..., str]]] = {
    "trained_missing": (
        1,
        "the trained model {revision} is missing or incomplete: searching with the stock model",
    ),
    "trained_coverage": (1, _trained_coverage),
    "trained_load": (
        1,
        "the trained model could not start ({error}): searching with the stock model",
    ),
    "no_stock_vectors": (1, "no vectors for the stock model yet; ranked on keywords only"),
    "partial_stock": (
        5,
        "{without} of {total} tests have no vectors under the stock model and were ranked on "
        "keywords only",
    ),
    "unavailable": (1, "{text}"),
    "load_import": (
        1,
        "semantic ranking is not installed (import failed: {error}); ranked on keywords only",
    ),
    "load_start": (1, "semantic ranking could not start ({error}); ranked on keywords only"),
    "no_tokens": (1, "the query has no tokens for the model; ranked on keywords only"),
    "rebuild_other": (1, _rebuild_other),
    "no_vectors": (1, _no_vectors),
    "background_note_early": (_BG_EARLY, "{text}"),
    "background_cooling_early": (_BG_EARLY, _cooling),
    "nowhere_to_save": (3, "vectors were not built: there is nowhere to save them"),
    "cache_readonly": (4, "the cache is read-only or locked; new entries were not saved"),
    "cache_memory": (4, "the cache location is not writable; new entries were not saved"),
    "partial": (5, _partial),
    "background_note_late": (_BG_LATE, "{text}"),
    "background_cooling_late": (_BG_LATE, _cooling),
    "shape_b": (7, "--shape b applies to diff-shaped text only; free text is one query"),
    "skipped": (
        8,
        "{tests} tests skipped and {members} sibling files left out: "
        "their blobs are not in this repository (doodlebug never fetches)",
    ),
    "vanished": (8, "{count} files vanished or could not be read and were dropped"),
    "odd_paths": (8, "{count} paths containing a newline were skipped"),
    "nothing_matched": (9, _nothing_matched),
    "unmatched_terms": (9, _unmatched_terms),
    # (the globs are printed as they are: not passed through the JSON-text escape)
    "unmatched_globs": (10, lambda globs: "globs that matched nothing: " + ", ".join(globs)),
    "no_expensive": (11, "no [[tests]] entry is expensive; ranking all tests"),
    "cold": (12, "keyword index was cold; run `dbug index` ahead of queries"),
    "passage_cap": (13, "passages are returned for the first {cap} tests only"),
}


def _text(n: Note) -> str:
    template = TEMPLATES[n.code][1]
    if callable(template):
        return template(**n.params)
    return template.format(**n.params)


def render(notes: Sequence[Note]) -> list[str]:
    """The notes as printed: ordered by slot (stable), then formatted."""
    return [_text(n) for n in sorted(notes, key=lambda n: TEMPLATES[n.code][0])]


# --- builders for the families that more than one command shares -------------------------------
def cache_notes(degraded: str | None) -> list[Note]:
    if degraded == "readonly":
        return [note("cache_readonly")]
    if degraded == "memory":
        return [note("cache_memory")]
    return []


def skip_notes(tests: int, members: int, vanished: int, odd_paths: int) -> list[Note]:
    out = []
    if tests or members:
        out.append(note("skipped", tests=tests, members=members))
    if vanished:
        out.append(note("vanished", count=vanished))
    if odd_paths:
        out.append(note("odd_paths", count=odd_paths))
    return out


def config_notes(unmatched_globs: Sequence[str], scope_notes: Sequence[Note]) -> list[Note]:
    out = [note("unmatched_globs", globs=list(unmatched_globs))] if unmatched_globs else []
    return out + list(scope_notes)


def background_notes(info: Any, *, late: bool) -> list[Note]:
    """The notes for a background decision (a ``background.Info`` or None); ``late`` is the
    position after a refresh, ``early`` the one in a ``none`` state."""
    where = "late" if late else "early"
    out = []
    if info and info.note:
        out.append(note("background_note_" + where, text=info.note))
    if info and info.state == "cooling_down":
        out.append(note("background_cooling_" + where, log=info.log, until=info.until))
    return out
