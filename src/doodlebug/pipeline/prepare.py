"""Preparing a run: the config, the discovery and the scope, and the argument checks. The config
helpers here are shared by the entry points, so they are not private to ``engine``."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from doodlebug import git
from doodlebug.cache import Cache
from doodlebug.config import Config, effective_scope, load, locate
from doodlebug.discover import FoundTest, discover
from doodlebug.errors import ConfigError, UsageError
from doodlebug.git import Repo
from doodlebug.pipeline import notes as notes_mod
from doodlebug.pipeline.notes import Note, note
from doodlebug.pipeline.state import Prepared

SCOPES = ("expensive", "all")
SHAPES = ("a", "b")


def _resolve_config(repo: Repo, config: Config | Path | str | None) -> Config:
    if isinstance(config, Config):
        return config
    return load(locate(repo, config))


def _config_name(repo: Repo, cfg: Config) -> str:
    """The config's path for messages: relative to the repository root when inside it."""
    if cfg.path is None:
        return "the config"
    try:
        return cfg.path.resolve().relative_to(repo.root.resolve()).as_posix()
    except ValueError:
        return str(cfg.path)


def _prepare(
    repo_path: Path | str,
    config: Config | Path | str | None,
    rev: str | None,
    scope: str | None,
    cache: Cache | None,
    *,
    extra_tests: Sequence[FoundTest] | None = None,
) -> Prepared:
    if scope not in (None, *SCOPES):
        raise UsageError(f"bad scope {scope!r}: use 'expensive' or 'all'")
    repo = git.open_repo(repo_path)
    cfg = _resolve_config(repo, config)
    if not cfg.tests:
        raise ConfigError(f"no tests configured: edit [[tests]] in {_config_name(repo, cfg)}")
    for t in extra_tests or ():
        if any(m.source != "git" for m in t.members):
            raise ValueError(f"extra test {t.id!r} has a member that is not read from git")
    disc = discover(repo, cfg, rev)

    has_expensive = any(e.expensive for e in cfg.tests)
    effective = effective_scope(cfg, scope)
    notes = []
    if scope != "all" and cfg.tests and not has_expensive:
        notes.append(note("no_expensive"))
    in_scope = [t for t in disc.tests.values() if effective == "all" or t.expensive]
    all_ids = list(disc.tests)
    seen: set[str] = set()
    for t in extra_tests or ():
        if t.id in disc.tests or t.id in seen:
            continue  # the tree wins, then the first of a repeated id
        seen.add(t.id)
        all_ids.append(t.id)
        if effective == "all" or t.expensive:
            in_scope.append(t)

    wanted = {m.blob for t in in_scope for m in t.members if m.source == "git"}
    cached = cache.have(wanted) if cache else set()
    present = git.present_blobs(repo, wanted, cached)
    kept, skipped_tests, skipped_members = [], 0, 0
    for t in in_scope:
        owner = t.members[0]
        if owner.source == "git" and owner.blob not in present:
            skipped_tests += 1
            continue
        members = [owner] + [m for m in t.members[1:] if m.source == "disk" or m.blob in present]
        skipped_members += len(t.members) - len(members)
        kept.append(FoundTest(t.id, t.expensive, members))
    return Prepared(
        repo,
        cfg,
        rev,
        effective,
        kept,
        all_ids,
        disc,
        skipped_tests,
        skipped_members,
        notes,
    )


def prepared_notes(p: Prepared) -> list[Note]:
    """The notes about what the preparing found: skipped files, unmatched globs, the scope."""
    d = p.discovery
    return notes_mod.skip_notes(
        p.skipped_tests, p.skipped_members, d.vanished, d.skipped_odd_paths
    ) + notes_mod.config_notes(d.unmatched_globs, p.notes_scope)


def _check_shape(shape: str | None) -> str | None:
    if shape is None:
        return None
    if not isinstance(shape, str) or shape.lower() not in SHAPES:
        raise UsageError(f"bad shape {shape!r}: use 'a' or 'b'")
    return shape.lower()


def _check_refresh_budget(value: float | str | None) -> float | None:
    """The explicit refresh budget in seconds, or None when none was given."""
    if value is None:
        return None
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        seconds = -1.0
    if not seconds >= 0 or seconds == float("inf"):
        raise UsageError(f"bad refresh budget {value!r}: use a number of seconds, 0 or more")
    return seconds
