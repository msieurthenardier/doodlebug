"""Refreshing the cache for the tests in scope: keyword entries (always completed) and vectors
(within a budget, one unit at a time). Every call into ``git``, ``semantic``, ``keyword`` and
``cache`` goes through its module at call time, so tests can patch the module's attribute, and
``READ_BATCH`` is read here as a global, where it is used."""

from __future__ import annotations

import hashlib
import time
from collections.abc import Callable
from pathlib import Path

from doodlebug import background as bg_mod
from doodlebug import cache as cache_mod
from doodlebug import git, keyword, semantic, versions
from doodlebug.cache import Cache
from doodlebug.config import Config
from doodlebug.discover import FoundTest, Member
from doodlebug.errors import GitError, NotAvailableOffline
from doodlebug.git import Repo
from doodlebug.pipeline.notes import Note, note
from doodlebug.pipeline.state import Refreshed
from doodlebug.pipeline.text import _json_text

STORE_BATCH = 2000  # blobs per short cache transaction
SEED_SECONDS_PER_CHUNK = 0.2  # the refresh budget's first estimate, until a blob has been timed
READ_BATCH = 16  # blobs read from git at once while embedding


def _blob_id(data: bytes, hexlen: int) -> str:
    h = hashlib.new("sha1" if hexlen == 40 else "sha256")
    h.update(b"blob %d\0" % len(data))
    h.update(data)
    return h.hexdigest()


def _read_disk(repo: Repo, member: Member) -> bytes | None:
    """A working-tree file's bytes, only if they are still the bytes that were hashed."""
    try:
        data = Path(repo.root, member.path).read_bytes()
    except OSError:
        return None
    return data if _blob_id(data, len(member.blob)) == member.blob else None


def read_blobs_or_empty(repo: Repo, blobs: list[str]) -> dict[str, bytes]:
    """The blobs git can give offline; none at all when it cannot (a partial clone without them,
    or git failing), so the caller works with what it has instead of failing the query."""
    try:
        return git.read_blobs(repo, blobs)
    except (NotAvailableOffline, GitError):
        return {}


def _refresh(repo: Repo, cache: Cache, tests: list[FoundTest]) -> tuple[int, float]:
    """Tokenize and store the in-scope blobs the cache lacks: (blobs tokenized, seconds)."""
    start = time.perf_counter()
    members: dict[str, Member] = {}
    for t in tests:
        for m in t.members:
            members.setdefault(m.blob, m)
    missing = sorted(set(members) - cache.have(members))
    for i in range(0, len(missing), STORE_BATCH):
        batch = missing[i : i + STORE_BATCH]
        from_git = git.read_blobs(repo, [b for b in batch if members[b].source == "git"])
        entries = []
        for blob in batch:
            m = members[blob]
            data = from_git.get(blob) if m.source == "git" else _read_disk(repo, m)
            if data is not None:
                entries.append((blob, keyword.count_terms(keyword.normalize(data))))
        cache.store(entries)
    return len(missing), time.perf_counter() - start


def _units(tests: list[FoundTest]) -> list[cache_mod.Member]:
    return list(dict.fromkeys((m.blob, m.path) for t in tests for m in t.members))


def _has_vectors(t: FoundTest, done: set) -> bool:
    return all((m.blob, m.path) in done for m in t.members)


def _read_chunks(
    repo: Repo,
    m: Member,
    from_git: dict[str, bytes],
    model: semantic.Model,
    clock: Callable[[], float],
) -> tuple[float, list] | None:
    """One unit's bytes, chunked: ``(t0, chunks)`` where ``t0`` is the clock just before chunking,
    or None when the bytes cannot be had. The one ``clock()`` call per unit that sits between the
    read and the chunking (tests drive the timing with a clock that advances per call)."""
    data = from_git.get(m.blob) if m.source == "git" else _read_disk(repo, m)
    if data is None:
        return None
    t0 = clock()
    return t0, semantic.chunk(_json_text(m.path), keyword.normalize(data) or "", model.tok)


def _encode_store(cache: Cache, key: int, m: Member, model: semantic.Model, chunks: list) -> int:
    """Embed a unit's chunks and store them; the number of chunks."""
    vecs = model.encode([c.text for c in chunks], versions.DOC_MAX_LEN)
    cache.store_vectors(
        key,
        m.blob,
        m.path,
        [(c.start, c.end, vecs[i].tobytes()) for i, c in enumerate(chunks)],
    )
    return len(chunks)


def _refresh_vectors(
    repo: Repo,
    cache: Cache,
    key: int,
    model: semantic.Model,
    tests: list[FoundTest],
    done: set,
    *,
    budget: float | None,
    clock: Callable[[], float] = time.perf_counter,
    blob_limit: int | None = None,
    stop: Callable[[], bool] | None = None,
    reread_done: Callable[[], set] | None = None,
) -> Refreshed:
    """Embed the (blob, member path) units of ``tests`` that have no vectors, in the order given,
    one unit at a time, each once. With a ``budget`` (seconds), a unit is started only if its
    estimated cost (chunks x the running seconds per chunk, seeded) fits what is left; units that
    do not fit are skipped and later ones may still fit. Once the budget is spent nothing more is
    read or chunked, so the whole refresh stays near the budget. ``clock`` and ``blob_limit`` are
    test seams, not public API. ``done`` gains the units embedded. The background build also passes
    ``stop`` (checked before each unit; true ends the refresh) and ``reread_done`` (called at most
    every ``DONE_REREAD_SECONDS``; units it returns were embedded by someone else and are skipped,
    additively)."""
    out = Refreshed()
    start = clock()
    if budget is not None and budget <= 0:
        return out
    members: dict[cache_mod.Member, Member] = {}
    for t in tests:
        for m in t.members:
            members.setdefault((m.blob, m.path), m)
    todo = [u for u in members if u not in done]
    rate, work = SEED_SECONDS_PER_CHUNK, 0.0
    last_reread = start
    for lo in range(0, len(todo), READ_BATCH):
        if budget is not None and clock() - start >= budget:
            break  # spent: no more reads or chunking, even to estimate units
        batch = todo[lo : lo + READ_BATCH]
        from_git = read_blobs_or_empty(
            repo, sorted({u[0] for u in batch if members[u].source == "git"})
        )
        for unit in batch:
            if blob_limit is not None and out.blobs >= blob_limit:
                out.seconds = clock() - start
                return out
            if budget is not None and clock() - start >= budget:
                out.seconds = clock() - start
                return out
            if stop is not None and stop():
                out.seconds = clock() - start
                return out
            if reread_done is not None and clock() - last_reread >= bg_mod.DONE_REREAD_SECONDS:
                done |= reread_done()
                last_reread = clock()
            if unit in done:
                continue
            m = members[unit]
            read = _read_chunks(repo, m, from_git, model, clock)
            if read is None:
                continue
            t0, chunks = read
            if budget is not None and (t0 - start) + len(chunks) * rate > budget:
                out.too_big += 1
                continue
            n = _encode_store(cache, key, m, model, chunks)
            done.add(unit)
            out.blobs += 1
            out.chunks += n
            work += clock() - t0
            rate = work / out.chunks
    out.seconds = clock() - start
    return out


def _load_model(cfg: Config) -> tuple[semantic.Model | None, Note | None]:
    """The model, or None and the fallback note when the install is broken."""
    try:
        return semantic.load(cfg.model_repo, cfg.model_revision), None
    except ImportError as exc:
        return None, note("load_import", error=str(exc))
    # Each family is a reason the model cannot start, and each answers the query on keywords
    # only (with a note) rather than failing it: OSError, the weights or tokenizer files cannot
    # be read; ValueError, the files are present but malformed or the settings are not accepted;
    # RuntimeError, the backend (torch) cannot run it (out of memory, a broken device).
    except (OSError, ValueError, RuntimeError) as exc:
        return None, note("load_start", error=str(exc))
