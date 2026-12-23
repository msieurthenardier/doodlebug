"""The fallback stage (Flight 5, DD3): when the selected trained model would serve a search worse
than stock, stock serves it. ``active.py`` chooses; this stage gets the stock ``Config`` as an
argument, because it needs what only the cache and a load can tell: the two models' vector counts,
and whether the trained one starts."""

from __future__ import annotations

from dataclasses import dataclass, replace

from doodlebug import keyword, semantic
from doodlebug.cache import Cache
from doodlebug.config import Config
from doodlebug.pipeline import notes as notes_mod
from doodlebug.pipeline import vectors
from doodlebug.pipeline.notes import note
from doodlebug.pipeline.state import BackgroundHook, Prepared, Sem, VectorState


@dataclass
class Served:
    """The model that serves: the prepared run with its config, and its vectors."""

    p: Prepared
    vs: VectorState


def by_coverage(p: Prepared, cache: Cache | None, vs: VectorState, stock: Config) -> Served | None:
    """The stock side, when the trained model (``p``, ``vs``) has vectors for under 90% as many
    in-scope tests as stock has and stock can run; else None."""
    other = replace(p, config=stock)
    svs = vectors._vector_state(other, cache)
    if 10 * vs.with_vectors >= 9 * svs.with_vectors:
        return None
    if semantic.available(stock.model_repo, stock.model_revision):
        return None  # never drop a usable model for a keyword-only answer
    return Served(other, svs)


def semantic_stage(
    p: Prepared,
    cache: Cache,
    stock: Config | None,
    query: keyword.Query,
    text: str,
    order: list[int],
    *,
    shape: str | None,
    refresh_budget: float,
    keyword_only: bool,
    hook: BackgroundHook | None,
    missing: str | None = None,
) -> tuple[Served, Sem]:
    """The semantic pass, with the model that serves it. ``p`` holds the selected model; ``stock``
    is the configured config when that model is a trained one, else None. A query that ranks no
    vectors takes the same model as ``status`` would, with no note and no hook. ``missing`` is the
    revision of a trained model that was selected but cannot be found."""
    vs = vectors._vector_state(p, cache)
    ranks = not (
        keyword_only or p.config.mode == "keyword" or query.no_query is not None or not p.tests
    )

    def run(served: Served, hook: BackgroundHook | None, stand_in: bool) -> Sem:
        return vectors._semantic_pass(
            served.p, cache, served.vs, query, text, order, shape=shape,
            refresh_budget=refresh_budget, keyword_only=keyword_only, hook=hook,
            stand_in=stand_in,
        )  # fmt: skip

    if stock is None:
        served = Served(p, vs)
        sem = run(served, hook, False)
        if missing and ranks:
            sem.notes.insert(0, note("trained_missing", revision=missing[:8]))
        return served, sem

    other = by_coverage(p, cache, vs, stock)
    if other is not None:
        if not ranks:
            return other, run(other, None, True)
        # the trained model is what a background build would build: ask for it, with its counts
        info = vectors._background(hook, p, cache, vs)
        sem = run(other, None, True)
        building = info is not None and info.state in ("started", "running")
        head = note(
            "trained_coverage",
            covered=vs.with_vectors,
            stock=other.vs.with_vectors,
            building=building,
        )
        sem.notes = [head, *notes_mod.background_notes(info, late=False), *sem.notes]
        sem.background = info
        return other, sem

    served = Served(p, vs)
    sem = run(served, hook, False)
    if sem.load_error is None or semantic.available(stock.model_repo, stock.model_revision):
        return served, sem
    other = Served(replace(p, config=stock), vs)
    other.vs = vectors._vector_state(other.p, cache)
    retry = run(other, None, True)
    retry.notes = [note("trained_load", error=sem.load_error), *retry.notes]
    return other, retry
