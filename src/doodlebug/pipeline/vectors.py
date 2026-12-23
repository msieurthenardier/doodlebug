"""What the cache holds for the tests in scope, the semantic pass of a query, and the background
build's hook (``_bg_request`` and ``_background`` live here together, so a patch of one is seen
by the other). Calls into ``refresh`` and ``background`` go through their modules."""

from __future__ import annotations

from doodlebug import background as bg_mod
from doodlebug import git, keyword, semantic, versions
from doodlebug.cache import Cache
from doodlebug.errors import GitError
from doodlebug.pipeline import notes as notes_mod
from doodlebug.pipeline import refresh
from doodlebug.pipeline.notes import note
from doodlebug.pipeline.state import BackgroundHook, Prepared, Refreshed, Sem, VectorState


def _vector_state(p: Prepared, cache: Cache | None) -> VectorState:
    spec = semantic.vector_spec(p.config.model_repo, p.config.model_revision)
    key, done = None, set()
    if cache and p.tests:
        cache.vector_scope(refresh._units(p.tests))
        key = cache.vector_key(spec)
        done = cache.vector_done(key)
    return _count(spec, key, done, p.tests)


def _count(spec, key, done, tests) -> VectorState:
    n = sum(refresh._has_vectors(t, done) for t in tests)
    return VectorState(spec, key, done, n, len(tests) - n)


def _bg_request(p: Prepared, cache: Cache | None, vs: VectorState) -> bg_mod.Request | None:
    """What the background decision (and ``dbug status``) needs; None when the tree or config
    cannot be pinned down."""
    if p.config.path is None:
        return None
    try:
        tree = git.resolve_tree(p.repo, p.rev) if p.rev else "worktree"
    except GitError:
        return None
    return bg_mod.Request(
        p.repo.root,
        tree,
        p.config.path.resolve(),
        p.scope,
        (p.config.model_repo, p.config.model_revision),
        vs.state,
        vs.with_vectors,
        cache is not None and cache.degraded is None,
        p.config.auto_index,
    )


def _background(
    hook: BackgroundHook | None, p: Prepared, cache: Cache, vs: VectorState
) -> bg_mod.Info | None:
    """Ask the hook (the CLI's) whether a background build is started or running. The library
    passes none and so never spawns."""
    if hook is None or not bg_mod.switch_on(p.config.auto_index):
        return None  # off (the default): no tree resolution, no hashing, nothing
    req = _bg_request(p, cache, vs)
    return hook(req) if req else None


def _status_background(p: Prepared, cache: Cache | None, vs: VectorState) -> dict:
    req = _bg_request(p, cache, vs)
    return bg_mod.probe_status(req) if req else {"state": "idle", "log": None}


def _none_branch(
    p: Prepared,
    cache: Cache,
    vs: VectorState,
    hook: BackgroundHook | None,
    sem: Sem,
    stand_in: bool,
):
    """No vectors under the current key: say why, ask the hook, and rank on keywords only."""
    other = cache.vectors_under_other_keys(vs.key)
    if stand_in:  # `dbug index` builds the selected model, not this one: promise nothing
        sem.notes.append(note("no_stock_vectors"))
        return
    sem.background = _background(hook, p, cache, vs)
    building = sem.background is not None and sem.background.state in ("started", "running")
    sem.notes.append(note("rebuild_other" if other else "no_vectors", building=building))
    sem.notes += notes_mod.background_notes(sem.background, late=False)


def _partial_notes(
    vs: VectorState, refreshed: Refreshed, info: bg_mod.Info | None, stand_in: bool
) -> list:
    if vs.without_vectors == 0:
        return []
    total = vs.with_vectors + vs.without_vectors
    if stand_in:
        return [note("partial_stock", without=vs.without_vectors, total=total)]
    building = info is not None and info.state in ("started", "running")
    return [
        note(
            "partial",
            without=vs.without_vectors,
            total=total,
            building=building,
            too_big=refreshed.too_big,
        )
    ]


def _score(
    p: Prepared, cache: Cache, vs: VectorState, model, pieces: list[str], key: int, sem: Sem
) -> None:
    """Encode the query and score every test that has vectors."""
    max_len = versions.Q_MAX_A if sem.shape == "a" else versions.DOC_MAX_LEN
    qvecs = model.encode(pieces, max_len)
    sem.pieces = len(pieces)
    scored = semantic.score_units(cache.load_vectors(key), qvecs)
    sem.scores, sem.best = [], []
    for t in p.tests:
        hits = [
            (scored.best[u], m.path) for m in t.members if (u := (m.blob, m.path)) in scored.best
        ]
        if refresh._has_vectors(t, vs.done) and hits:
            (sim, _idx, start, end), path = max(hits, key=lambda h: h[0][0])
            sem.scores.append(sim)
            sem.best.append((path, start, end))
        else:
            sem.scores.append(None)
            sem.best.append(None)


def _semantic_pass(
    p: Prepared,
    cache: Cache,
    vs: VectorState,
    query: keyword.Query,
    text: str,
    order: list[int],
    *,
    shape: str | None,
    refresh_budget: float,
    keyword_only: bool,
    hook: BackgroundHook | None = None,
    stand_in: bool = False,
) -> Sem:
    """Decide whether this query ranks with vectors; if so refresh them within the budget, encode
    the query and score every test that has vectors. ``stand_in`` is the stock model standing in
    for the selected trained one (``fallback.py``): its notes promise no `dbug index`."""
    sem = Sem()
    if keyword_only or p.config.mode == "keyword":
        return sem
    why = semantic.available(p.config.model_repo, p.config.model_revision)
    if why:
        sem.notes.append(note("unavailable", text=why))
        return sem
    if query.no_query is not None or not p.tests:
        return sem
    if vs.state == "none":
        _none_branch(p, cache, vs, hook, sem, stand_in)
        return sem
    model, failure = refresh._load_model(p.config)
    if model is None:
        sem.notes.append(failure)
        sem.load_error = str(failure.params["error"])
        return sem

    sem.shape = "a" if query.kind != "diff" else (shape or "b")
    if query.kind != "diff" and shape == "b":
        sem.notes.append(note("shape_b"))
    pieces = semantic.query_pieces(
        query.kind, text, query.files, query.diff_lines, sem.shape, model.tok
    )
    if not pieces:
        sem.shape = None
        sem.notes.append(note("no_tokens"))
        return sem

    key = cache.vector_key(vs.spec, create=True)
    sem.embedded = refresh._refresh_vectors(
        p.repo, cache, key, model, [p.tests[i] for i in order], vs.done,
        budget=refresh_budget,
    )  # fmt: skip
    vs = _count(vs.spec, key, vs.done, p.tests)
    if vs.without_vectors:
        sem.background = _background(hook, p, cache, vs)
    sem.notes += _partial_notes(vs, sem.embedded, sem.background, stand_in)
    sem.notes += notes_mod.background_notes(sem.background, late=True)
    _score(p, cache, vs, model, pieces, key, sem)
    return sem
