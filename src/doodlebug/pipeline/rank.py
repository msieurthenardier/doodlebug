"""The ranking stages of a query: the keyword stage (BM25 fused with the path words) and the
fusion with the semantic scores when the semantic pass produced them."""

from __future__ import annotations

from dataclasses import dataclass, field

from doodlebug import keyword
from doodlebug.cache import Cache
from doodlebug.pipeline import refresh, vectors
from doodlebug.pipeline.state import Prepared, Sem, VectorState


@dataclass
class KeywordStage:
    """The keyword stage's answer, one entry per test in scope (in ``Prepared.tests`` order)."""

    sp: list[float]  # the path-word scores fused with the keyword scores
    final: list[int]  # the keyword rank of each test
    contrib: dict = field(default_factory=dict)  # per document, (term, contribution)
    matched: list[dict] = field(default_factory=list)  # per test, the path words that matched
    test_doc: list[int] = field(default_factory=list)  # per test, its document
    s1: list[float] = field(default_factory=list)
    term_count: int = 0
    unmatched: list[str] = field(default_factory=list)
    nothing: bool = False  # nothing in the query matched any test
    ranked: list[int] = field(default_factory=list)  # test indices, best first
    keyword_seconds: float = 0.0


def keyword_stage(p: Prepared, cache: Cache, query: keyword.Query) -> KeywordStage:
    n_tests = len(p.tests)
    ids = [t.id for t in p.tests]
    kw = KeywordStage(
        sp=[0.0] * n_tests,
        final=[0] * n_tests,
        matched=[{} for _ in ids],
        s1=[0.0] * n_tests,
    )
    if query.no_query is not None:
        return kw
    _, kw.keyword_seconds = refresh._refresh(p.repo, cache, p.tests)
    docs: dict[tuple, int] = {}
    for t in p.tests:
        kw.test_doc.append(docs.setdefault(tuple(m.blob for m in t.members), len(docs)))
    doc_scores, kw.contrib = keyword.bm25(cache, list(docs), query.terms)
    kw.s1 = [doc_scores[d] for d in kw.test_doc]
    p2, kw.matched = keyword.path_scores(ids, query.words)
    kw.sp, kw.final = keyword.fuse(p2, kw.s1, ids)
    if n_tests:
        kw.term_count, kw.unmatched, kw.nothing = keyword.unmatched_terms(
            query, kw.contrib, kw.matched
        )
    kw.ranked = sorted(range(n_tests), key=lambda i: kw.final[i])
    return kw


@dataclass
class Fused:
    """The final scores and order: fused with the semantic scores when there are any."""

    score: list[float]
    sem_rank: list[int | None]
    n_embedded: int
    ranked: list[int]
    vs: VectorState  # recounted after the refresh when the query was fused


def fuse(p: Prepared, kw: KeywordStage, sem: Sem, vs: VectorState) -> Fused:
    n_tests = len(p.tests)
    if sem.scores is None:
        return Fused(kw.sp, [None] * n_tests, 0, kw.ranked, vs)
    vs = vectors._count(vs.spec, vs.key, vs.done, p.tests)
    score, order_rank, sem_rank = keyword.fuse_semantic(
        keyword.average_ranks(kw.sp), sem.scores, [t.id for t in p.tests]
    )
    ranked = sorted(range(n_tests), key=lambda i: order_rank[i])
    return Fused(score, sem_rank, vs.with_vectors, ranked, vs)
