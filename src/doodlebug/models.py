"""Trained models: where they live, how they are saved, found and pruned (Flight 4, DD8).

A model is a directory ``<cache root>/models/<project>/<revision>/`` outside every repository:
``config.json``, the tokenizer files, ``model.safetensors`` and ``doodlebug-train.json``. The
project is the repository's first root commit (sorted), and the revision is the SHA-256 of
``model.safetensors``; searches name it ``local/<project>@<revision>``. Files are copied into a
``.tmp-*`` directory and renamed, so a crash never leaves a directory that looks complete.

It copies files and hashes bytes only (no torch). ``semantic`` checks the weights on load, and
``active`` says which model a search uses.
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import re
import secrets
import shutil
from datetime import UTC, datetime
from pathlib import Path

from doodlebug import git, semantic
from doodlebug.cache import Cache, models_dir
from doodlebug.errors import UsageError

SIDES = ("compare", "shipped")
META = semantic.LOCAL_META
MIN_PREFIX = 8
# The tokenizer files copied (the shapes of semantic.FETCH_PATTERNS that name no weights or config).
_TOKENIZER = ["tokenizer*", "special_tokens_map.json", "vocab*", "merges.txt", "added_tokens.json"]
_REV = re.compile(r"[0-9a-f]{64}")


def project_id(repo: git.Repo) -> str:
    """The repository's first root commit id, in sorted order. A shallow clone is refused (its
    boundary commits look like roots), and so is an unborn HEAD."""
    try:
        if git.is_shallow(repo):
            raise UsageError("history is shallow: a trained model needs the full history")
        roots = git.root_commits(repo)
    except UsageError:
        raise
    except Exception as exc:
        raise UsageError(f"cannot name the project: {exc}") from None
    if not roots:
        raise UsageError("cannot name the project: no commits")
    return roots[0]


def _project_dir(project: str) -> Path:
    return models_dir() / project


def _copy_hash(src: Path, dst: Path, want_hash: bool = False) -> str | None:
    h = hashlib.sha256() if want_hash else None
    with open(src, "rb") as fi, open(dst, "wb") as fo:
        for block in iter(lambda: fi.read(1 << 20), b""):
            fo.write(block)
            if h:
                h.update(block)
    return h.hexdigest() if h else None


def _write_meta(path: Path, meta: dict) -> None:
    tmp = path.with_name(f".{path.name}.{secrets.token_hex(4)}")
    tmp.write_text(json.dumps(meta, indent=2, sort_keys=True) + "\n")
    os.replace(tmp, path)


def _add_side(target: Path, side: str) -> None:
    try:
        meta = json.loads((target / META).read_text())
    except (OSError, ValueError):
        return
    sides = meta.get("sides") if isinstance(meta.get("sides"), list) else []
    if side not in sides:
        meta["sides"] = [*sides, side]
        _write_meta(target / META, meta)


def save(
    project: str, side: str, src_dir: Path | str, meta: dict, *, saved: str | None = None
) -> str:
    """Copy the allowlisted model files of ``src_dir`` into the models directory and return the
    revision (the weights' SHA-256). Identical weights already stored only gain ``side``."""
    if side not in SIDES:
        raise ValueError(f"side must be one of {SIDES}")
    src = Path(src_dir)
    root = _project_dir(project)
    root.mkdir(parents=True, exist_ok=True)
    tmp = root / f".tmp-{secrets.token_hex(6)}"
    tmp.mkdir()
    try:
        names = sorted(p.name for p in src.iterdir() if p.is_file())  # follows symlinks
        for name in names:
            if name == "config.json" or any(fnmatch.fnmatchcase(name, g) for g in _TOKENIZER):
                shutil.copyfile(src / name, tmp / name)
        if not (src / "model.safetensors").is_file() or not (tmp / "config.json").is_file():
            raise UsageError(f"{src} has no config.json and model.safetensors to save")
        revision = _copy_hash(src / "model.safetensors", tmp / "model.safetensors", True)
        st = (tmp / "model.safetensors").stat()
        stamp = saved or datetime.now(UTC).isoformat(timespec="microseconds")
        full = {
            **meta,
            "sides": [side],
            "revision": revision,
            "size": st.st_size,
            "mtime_ns": st.st_mtime_ns,
            "saved": stamp,
        }
        _write_meta(tmp / META, full)
        target = root / str(revision)
        if target.exists():
            _add_side(target, side)
            shutil.rmtree(tmp, ignore_errors=True)
            return str(revision)
        try:
            os.rename(tmp, target)
        except OSError:
            if not target.exists():
                raise
            _add_side(target, side)  # lost a race to an identical save
            shutil.rmtree(tmp, ignore_errors=True)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    return str(revision)


def _read(d: Path) -> dict | None:
    """A complete model's metadata, else None."""
    if not _REV.fullmatch(d.name) or not d.is_dir():
        return None
    if not (d / "config.json").is_file() or not (d / "model.safetensors").is_file():
        return None
    if (d / "model.safetensors.index.json").exists():
        return None
    if not any(p.name.startswith(("tokenizer", "vocab")) for p in d.iterdir()):
        return None
    try:
        meta = json.loads((d / META).read_text())
    except (OSError, ValueError):
        return None
    return meta if isinstance(meta, dict) else None


def list_models(project: str) -> list[dict]:
    """The saved, complete models of a project with their metadata, newest first by ``saved``
    (ties by revision). ``.tmp-*`` and ``.tomb-*`` directories and incomplete ones are skipped."""
    root = _project_dir(project)
    out = []
    try:
        entries = sorted(root.iterdir())
    except OSError:
        return []
    for d in entries:
        meta = _read(d)
        if meta is not None:
            out.append({**meta, "revision": d.name})
    out.sort(key=lambda m: (str(m.get("saved", "")), m["revision"]), reverse=True)
    return out


def resolve(repo: git.Repo, rev: str) -> tuple[str, str, dict]:
    """``(f"local/{project}", revision, meta)`` for a full revision or a unique prefix (at least 8
    characters) among this project's models; a UsageError naming what exists otherwise."""
    project = project_id(repo)
    found = list_models(project)
    shown = ", ".join(m["revision"][:12] for m in found[:5]) or "none"
    rev = rev.strip().lower()
    hits = [m for m in found if len(rev) >= MIN_PREFIX and m["revision"].startswith(rev)]
    if len(hits) == 1:
        return f"{semantic.LOCAL_PREFIX}{project}", hits[0]["revision"], hits[0]
    if hits:
        why = "ambiguous"
    else:
        why = "too short (8 characters at least)" if len(rev) < MIN_PREFIX else "unknown"
    raise UsageError(f"trained model {rev!r}: {why}; this project's models: {shown}")


def prune(
    project: str, keep: int = 2, cache: Cache | None = None, *, protect: str | None = None
) -> dict:
    """Remove all but the newest ``keep`` models of each side (a model survives while any side
    keeps it), with their vector rows when a cache is given. ``protect`` (the revision searches
    are pointed at) is never removed. Returns ``{"removed": [revisions],
    "vector_rows": n, "notes": [...]}``."""
    if keep < 0:
        raise ValueError("keep must be 0 or more")
    found = list_models(project)
    kept: set[str] = {protect} if protect else set()
    for side in SIDES:
        mine = [m for m in found if side in (m.get("sides") or [])]
        kept.update(m["revision"] for m in mine[:keep])
    removed, rows, notes = [], 0, []
    root = _project_dir(project)
    for m in found:
        rev = m["revision"]
        if rev in kept:
            continue
        tomb = root / f".tomb-{rev}-{secrets.token_hex(4)}"
        try:
            os.rename(root / rev, tomb)
        except FileNotFoundError:
            pass  # a concurrent prune won
        else:
            shutil.rmtree(tomb, ignore_errors=True)
        removed.append(rev)
        if cache is not None:
            n = cache.drop_vectors(semantic.vector_spec(f"{semantic.LOCAL_PREFIX}{project}", rev))
            rows += n or 0
    if cache is not None and removed and cache.degraded:
        notes.append("the cache is degraded: vector rows were not dropped")
    return {"removed": removed, "vector_rows": rows, "notes": notes}


def sweep() -> int:
    """Remove the leftovers of killed runs in every project: half-saved (``.tmp-*``), half-removed
    (``.tomb-*``) and fit (``.fit-*``) directories; how many. Only for the holder of the training
    lock, so none of them belongs to a live training. A complete model is never touched."""
    removed = 0
    for pattern in (".tmp-*", ".tomb-*", ".fit-*"):
        for d in models_dir().glob(f"*/{pattern}"):
            if d.is_dir():
                shutil.rmtree(d, ignore_errors=True)
                removed += 1
    return removed
