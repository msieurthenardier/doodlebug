"""The query engine behind ``doodlebug.search`` and the CLI: discover the tests, refresh keyword
entries for blobs the cache lacks (always completed, never skipped), rank, cut to a budget, and
describe the answer. The CLI is a thin wrapper, so both give the same JSON by construction.

This module is the entry points (``search``, ``index``, ``status``, ``model_pin``) and nothing
else; the stages are in ``doodlebug.pipeline`` (see its docstring). The stage modules are called
through their module names, so a test can patch a stage function where it is defined.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from doodlebug import background as bg_mod
from doodlebug import git, keyword, semantic, versions
from doodlebug.cache import BUSY_TIMEOUT, Cache, cache_path
from doodlebug.config import (
    CONFIG_NAME,
    DEFAULT_MODEL_REPO,
    DEFAULT_MODEL_REVISION,
    Budget,
    Config,
    explicit_path,
    load,
    parse_budget,
)
from doodlebug.discover import FoundTest
from doodlebug.errors import GitError
from doodlebug.pipeline import notes as notes_mod
from doodlebug.pipeline import prepare, rank, refresh, render, vectors
from doodlebug.pipeline.notes import Note, note
from doodlebug.pipeline.state import BackgroundHook, Prepared, Refreshed, VectorState

COLD_KEYWORD_SECONDS = 10.0  # a keyword refresh slower than this makes the answer say so


@dataclass
class SearchResult:
    """A query's answer. ``to_dict()`` is exactly the JSON the CLI prints."""

    data: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return self.data

    @property
    def tests(self) -> list[dict]:
        return self.data["tests"]

    @property
    def notes(self) -> list[str]:
        return self.data["notes"]


def search(
    text: str,
    *,
    repo: Path | str = ".",
    config: Config | Path | str | None = None,
    rev: str | None = None,
    budget: int | str | None = None,
    scope: str | None = None,
    shape: str | None = None,
    compact: bool = False,
    keyword_only: bool = False,
    refresh_budget: float | str | None = None,
    background: BackgroundHook | None = None,
    extra_tests: Sequence[FoundTest] | None = None,
) -> SearchResult:
    """Rank the project's tests for a query: words, identifiers, paths or pasted diff text.
    Ranks by keywords and, when the `semantic` extra and the model are present and the tests have
    vectors, by meaning too (``keyword_only=True`` skips that). ``background`` is the CLI's hook
    for automatic indexing; the library passes none and never starts a process. ``extra_tests``
    is for ``measure`` (and training) only: tests discovered elsewhere, joined to the suite; the
    query path never passes it, and a ``background`` hook is ignored when it is given."""
    if extra_tests is not None:
        background = None
    shape = prepare._check_shape(shape)
    budget_spec = parse_budget(budget) if budget is not None else None
    explicit_refresh = prepare._check_refresh_budget(refresh_budget)
    cache = Cache.open()
    try:
        p = prepare._prepare(repo, config, rev, scope, cache, extra_tests=extra_tests)
        refresh_limit = (
            explicit_refresh if explicit_refresh is not None else p.config.refresh_budget
        )
        spec: Budget = budget_spec or p.config.budget
        query = keyword.analyze(text, p.all_ids)

        kw = rank.keyword_stage(p, cache, query)
        vs = vectors._vector_state(p, cache)
        sem = vectors._semantic_pass(
            p, cache, vs, query, text, list(kw.ranked), shape=shape,
            refresh_budget=refresh_limit, keyword_only=keyword_only, hook=background,
        )  # fmt: skip
        fin = rank.fuse(p, kw, sem, vs)

        n_return = spec.resolve(len(p.tests)) if query.no_query is None else 0
        notes = render.search_notes(
            p, cache, sem, kw, query.kind, sem.scores is not None,
            cold=kw.keyword_seconds > COLD_KEYWORD_SECONDS,
            capped=n_return > render.PASSAGE_CAP and not compact,
        )  # fmt: skip
        data = render.search_data(
            p, query, spec, kw, sem, fin, fin.ranked[:n_return], n_return, notes, compact=compact
        )
        return SearchResult(data)
    finally:
        cache.close()


def _index_vectors(
    p: Prepared, cache: Cache, vs: VectorState, background: bool, notes: list[Note]
) -> tuple[VectorState, Refreshed]:
    """``index``'s vector half: load the model unless that is pointless, then embed everything
    (no time budget). Returns the vector state afterwards and what was embedded."""
    refreshed = Refreshed()
    why = semantic.available(p.config.model_repo, p.config.model_revision)
    model = None
    if why:
        notes.append(note("unavailable", text=why))
    elif background and cache.degraded:
        notes.append(note("nowhere_to_save"))
    else:
        model, failure = refresh._load_model(p.config)
        if failure:
            notes.append(failure)
    if model is not None and cache.degraded:
        model = None
        notes.append(note("nowhere_to_save"))
    if model is not None:
        key = cache.vector_key(vs.spec, create=True)
        refreshed = refresh._refresh_vectors(
            p.repo, cache, key, model, p.tests, vs.done, budget=None,
            stop=(lambda: cache.degraded is not None) if background else None,
            reread_done=(lambda: cache.vector_done(key)) if background else None,
        )  # fmt: skip
        vs = vectors._count(vs.spec, key, vs.done, p.tests)
    return vs, refreshed


def index(
    *,
    repo: Path | str = ".",
    config: Config | Path | str | None = None,
    rev: str | None = None,
    scope: str | None = None,
    keyword_only: bool = False,
    background: bool = False,
    extra_tests: Sequence[FoundTest] | None = None,
) -> dict:
    """Prewarm keyword entries and, unless ``keyword_only``, the vectors of every test in scope
    (no time budget). ``background`` is the detached build's mode: a locked cache write waits
    long, never degrades silently (the build stops, before loading the model if the cache is
    already unwritable), and units embedded meanwhile by queries are skipped."""
    cache = Cache.open(busy_timeout=bg_mod.CHILD_BUSY_TIMEOUT if background else BUSY_TIMEOUT)
    try:
        p = prepare._prepare(repo, config, rev, scope, cache, extra_tests=extra_tests)
        tokenized, keyword_seconds = refresh._refresh(p.repo, cache, p.tests)
        vs = vectors._vector_state(p, cache)
        notes: list[Note] = []
        refreshed = Refreshed()
        if not keyword_only and p.config.mode != "keyword" and p.tests:
            vs, refreshed = _index_vectors(p, cache, vs, background, notes)
        notes += notes_mod.cache_notes(cache.degraded) + prepare.prepared_notes(p)
        return {
            "schema": versions.INDEX_SCHEMA,
            "repo": {"root": str(p.repo.root), "rev": rev},
            "scope": p.scope,
            "tests_in_scope": len(p.tests),
            "blobs_tokenized": tokenized,
            "skipped_missing_blobs": p.skipped_tests,
            "skipped_missing_members": p.skipped_members,
            "vectors": vs.state,
            "with_vectors": vs.with_vectors,
            "without_vectors": vs.without_vectors,
            "blobs_embedded": refreshed.blobs,
            "chunks_embedded": refreshed.chunks,
            "keyword_seconds": round(keyword_seconds, 3),
            "vector_seconds": round(refreshed.seconds, 3),
            "seconds": round(keyword_seconds + refreshed.seconds, 3),
            "cache": render._cache_info(cache),
            "notes": notes_mod.render(notes),
        }
    finally:
        cache.close()


def status(
    *,
    repo: Path | str = ".",
    config: Config | Path | str | None = None,
    rev: str | None = None,
    scope: str | None = None,
) -> dict:
    """What is indexed for the tests in scope. Read-only: never creates or writes the cache and
    never loads the model."""
    cache = Cache.open(create=False)
    try:
        p = prepare._prepare(repo, config, rev, scope, cache)
        indexed = 0
        if cache and p.tests:
            blobs = {m.blob for t in p.tests for m in t.members}
            have = cache.have(blobs)
            indexed = sum(all(m.blob in have for m in t.members) for t in p.tests)
        vs = vectors._vector_state(p, cache)
        why = semantic.available(p.config.model_repo, p.config.model_revision)
        notes = ([note("unavailable", text=why)] if why else []) + prepare.prepared_notes(p)
        return {
            "schema": versions.STATUS_SCHEMA,
            "repo": {"root": str(p.repo.root), "rev": rev},
            "scope": p.scope,
            "tests_in_scope": len(p.tests),
            "with_keyword_entries": indexed,
            "skipped_missing_blobs": p.skipped_tests,
            "skipped_missing_members": p.skipped_members,
            "vectors": vs.state,
            "with_vectors": vs.with_vectors,
            "without_vectors": vs.without_vectors,
            "model": {
                "repo": p.config.model_repo,
                "revision": p.config.model_revision,
                "source": p.config.model_source,
                "usable": why is None,
            },
            "cache": {"path": str(cache_path()), "exists": cache is not None},
            "background": vectors._status_background(p, cache, vs),
            "notes": notes_mod.render(notes),
        }
    finally:
        if cache:
            cache.close()


def model_pin(repo: Path | str, config: Config | Path | str | None) -> tuple[str, str]:
    """The (repo, revision) of the configured model, or the built-in default when there is no
    config file (``dbug model fetch`` works anywhere)."""
    if isinstance(config, Config):
        return config.model_repo, config.model_revision
    explicit = explicit_path(config)
    try:
        r = git.open_repo(repo)
    except GitError:
        if explicit:
            cfg = load(explicit)
            return cfg.model_repo, cfg.model_revision
        return DEFAULT_MODEL_REPO, DEFAULT_MODEL_REVISION
    path = explicit or r.root / CONFIG_NAME
    if explicit or path.is_file():
        cfg = load(path)
        return cfg.model_repo, cfg.model_revision
    return DEFAULT_MODEL_REPO, DEFAULT_MODEL_REVISION
