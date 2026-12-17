"""Describing a query's answer: the notes it carries and the JSON (the rows, ``query``, ``index``
and the rest). The helpers ``index`` shares (``_cache_info``) live here too. Nothing here imports
``engine``; the cold flag and the cap flag arrive as arguments."""

from __future__ import annotations

from collections.abc import Sequence

from doodlebug import keyword, versions
from doodlebug.cache import Cache
from doodlebug.config import Budget
from doodlebug.discover import FoundTest
from doodlebug.git import Repo
from doodlebug.pipeline import notes as notes_mod
from doodlebug.pipeline import prepare, refresh
from doodlebug.pipeline.notes import note
from doodlebug.pipeline.rank import Fused, KeywordStage
from doodlebug.pipeline.state import Prepared, Sem
from doodlebug.pipeline.text import _json_text, _r, _term_label

PASSAGE_CAP = 50  # tests that get a passage; later ones get null and one note
PASSAGE_CHARS = 300


def _id(path: str) -> dict:
    return {"path": _json_text(path), "case": None}


def _cache_info(cache: Cache) -> dict:
    return {"path": str(cache.path) if cache.path else None, "saved": cache.degraded is None}


def _reason(
    rank: int, total: int, words: list[dict], terms: list[dict], sem: tuple[int, int, float] | None
) -> str:
    parts = []
    if words:
        parts.append("path words " + ", ".join(w["word"] for w in words))
    if terms:
        parts.append("terms " + ", ".join(f"{t['term']} ({t['contribution']})" for t in terms))
    if not parts:
        parts.append("no keyword overlap")
    text = f"keyword rank {rank} of {total}: " + "; ".join(parts)
    if sem:
        text += f"; semantic rank {sem[0]} of {sem[1]} (best passage similarity {sem[2]:.3f})"
    return text


def _passages(
    repo: Repo,
    tests: list[FoundTest],
    query: keyword.Query,
    best: Sequence[tuple[str, int, int] | None],
) -> list[dict | None]:
    """A passage for each test, reading its blobs in one batch: the best-matching chunk (member
    path, start and end offsets) when it has one, else the best keyword lines."""
    blobs = refresh.read_blobs_or_empty(
        repo, sorted({m.blob for t in tests for m in t.members if m.source == "git"})
    )
    out = []
    for t, hit in zip(tests, best, strict=True):
        texts = []
        for m in t.members:
            data = blobs.get(m.blob) if m.source == "git" else refresh._read_disk(repo, m)
            text = keyword.normalize(data) if data is not None else None
            if text is not None:
                texts.append((m.path, text))
        passage = None
        if hit is not None:
            path, start, end = hit
            text = next((x for q, x in texts if q == path), None)
            if text is not None:
                last = max(start, end - 1)
                passage = {
                    "path": _json_text(path),
                    "start_line": text.count("\n", 0, start) + 1,
                    "end_line": text.count("\n", 0, last) + 1,
                    "text": text[start:end][:PASSAGE_CHARS],
                }
        if passage is None:
            passage = keyword.best_passage(
                [(_json_text(q), x) for q, x in texts], query.idents, query.lits
            )
        out.append(passage)
    return out


def search_notes(
    p: Prepared,
    cache: Cache,
    sem: Sem,
    kw: KeywordStage,
    kind: str,
    fused: bool,
    *,
    cold: bool,
    capped: bool,
) -> list[str]:
    """Every note a query carries, in slot order. ``cold`` and ``capped`` are decided by the caller
    (``engine.search`` owns the cold threshold and knows the budget and ``compact``)."""
    notes = sem.notes + notes_mod.cache_notes(cache.degraded)
    notes += prepare.prepared_notes(p)
    if kw.nothing:
        notes.append(note("nothing_matched", fused=fused))
    elif kw.unmatched and kind == "text":
        notes.append(note("unmatched_terms", unmatched=kw.unmatched, term_count=kw.term_count))
    if cold:
        notes.append(note("cold"))
    if capped:
        notes.append(note("passage_cap", cap=PASSAGE_CAP))
    return notes_mod.render(notes)


def _rows(
    p: Prepared,
    query: keyword.Query,
    kw: KeywordStage,
    sem: Sem,
    fin: Fused,
    ranked: list[int],
    compact: bool,
) -> list[dict]:
    """The returned tests, best first: ``compact`` gives id, rank and score only."""
    ids = [t.id for t in p.tests]
    if compact:
        return [
            {"id": _id(ids[i]), "rank": pos + 1, "score": _r(fin.score[i])}
            for pos, i in enumerate(ranked)
        ]
    top = ranked[:PASSAGE_CAP]
    best = [sem.best[i] if sem.scores is not None else None for i in top]
    passages = _passages(p.repo, [p.tests[i] for i in top], query, best)
    rows = []
    for pos, i in enumerate(ranked):
        top_terms = sorted(kw.contrib.get(kw.test_doc[i], []), key=lambda tc: (-tc[1], tc[0]))[:5]
        terms = [{"term": _term_label(t), "contribution": _r(c)} for t, c in top_terms]
        words = [
            {"word": w, "weight": _r(wt)}
            for w, wt in sorted(kw.matched[i].items(), key=lambda kv: (-kv[1], kv[0]))
        ]
        has_sem = sem.scores is not None and sem.scores[i] is not None
        sem_hit = (fin.sem_rank[i], fin.n_embedded, sem.scores[i]) if has_sem else None
        rows.append(
            {
                "id": _id(ids[i]),
                "rank": pos + 1,
                "score": _r(fin.score[i]),
                "ranks": {"keyword": kw.final[i], "semantic": fin.sem_rank[i]},
                "matched_terms": {"terms": terms, "path_words": words},
                "passage": passages[pos] if pos < PASSAGE_CAP else None,
                "reason": _reason(kw.final[i], len(ids), words, terms, sem_hit),
            }
        )
    return rows


def _query_info(query: keyword.Query, kw: KeywordStage, sem: Sem) -> dict:
    fused = sem.scores is not None
    info: dict = {
        "kind": query.kind,
        "chars": query.chars,
        "mode": "fused" if fused else "keyword",
        "shape": sem.shape if fused else None,
        "pieces": sem.pieces if fused else None,
        "term_count": kw.term_count,
        "unmatched_count": len(kw.unmatched),
        "unmatched_terms": [_term_label(t) for t in kw.unmatched[:50]],
    }
    if query.kind == "diff":
        info["files"] = [_json_text(f) for f in query.files]
    return info


def search_data(
    p: Prepared,
    query: keyword.Query,
    spec: Budget,
    kw: KeywordStage,
    sem: Sem,
    fin: Fused,
    ranked: list[int],
    n_return: int,
    notes: list[str],
    *,
    compact: bool,
) -> dict:
    """The query's JSON. ``ranked`` is already cut to the budget (``n_return`` tests)."""
    rows = _rows(p, query, kw, sem, fin, ranked, compact)
    vs = fin.vs
    return {
        "schema": versions.SCHEMA,
        "query": _query_info(query, kw, sem),
        "repo": {"root": str(p.repo.root), "rev": p.rev},
        "config": {
            "path": str(p.config.path) if p.config.path else None,
            "model_source": p.config.model_source,
            "model": {"repo": p.config.model_repo, "revision": p.config.model_revision},
        },
        "scope": p.scope,
        "budget": {
            "kind": spec.kind,
            "value": int(spec.value) if spec.kind == "count" else spec.value,
            "n": n_return,
        },
        "total_tests": len(p.tests),
        "returned": len(rows),
        "index": {
            "keyword_complete": True,
            "vectors": vs.state,
            "with_vectors": vs.with_vectors,
            "without_vectors": vs.without_vectors,
            "background": sem.background.state if sem.background else None,
            "embedded_blobs": sem.embedded.blobs,
            "skipped_missing_blobs": p.skipped_tests,
            "skipped_missing_members": p.skipped_members,
            "refresh_seconds": round(kw.keyword_seconds + sem.embedded.seconds, 3),
        },
        "notes": notes,
        "no_query": {"reason": query.no_query} if query.no_query else None,
        "tests": rows,
    }
