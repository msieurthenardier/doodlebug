"""Which model searches use (Flight 5, DD1-DD4): the project's pointer to the shipped model and
``[model] use``, turned into the ``Config`` to search with.

``<cache root>/models/<project>/active.json`` names the shipped model that ``dbug train`` switched
to, its base and its gate; ``last-train.json`` beside it says how the latest training did. Both are
read on every call, with no caching, and written by a temporary file and ``os.replace``.

Selection never fails a search: a shallow clone, an unreadable pointer or a git error means stock,
with a reason. Coverage and a failed load need the cache and the model, so they are a pipeline
stage (``pipeline/fallback.py``), not here. It loads no torch.
"""

from __future__ import annotations

import dataclasses
import json
import os
import re
import secrets
from datetime import UTC, datetime
from pathlib import Path

from doodlebug import git, models, semantic
from doodlebug.cache import models_dir
from doodlebug.config import Config
from doodlebug.errors import DoodlebugError

POINTER = "active.json"
LAST_TRAIN = "last-train.json"
_REVISION = re.compile(r"[0-9a-f]{64}")


@dataclasses.dataclass(frozen=True)
class Selection:
    """The answer of ``select``. ``config`` is what to search with and ``stock`` the configured
    one; they are the same object when stock is selected. ``problem`` says why stock is selected
    when that needs saying (``kind``: "git", "pointer", "base", "gate", "missing" or "extra")."""

    config: Config
    stock: Config
    problem: str | None = None
    kind: str | None = None
    revision: str | None = None  # the pointer's model, when the pointer was read and is sound

    @property
    def trained(self) -> bool:
        return self.config is not self.stock


def trained_config(config: Config, project: str, revision: str) -> Config:
    """``config`` with the trained model ``local/<project>@<revision>`` in place of its own."""
    return dataclasses.replace(
        config,
        model_repo=semantic.LOCAL_PREFIX + project,
        model_revision=revision,
        model_source="local",
    )


def would_select(use: str, gate: dict | None) -> bool:
    """Would ``use`` select a model with this gate (leaving availability aside)?"""
    return use == "trained" or (
        use == "auto" and isinstance(gate, dict) and gate.get("passed") is True
    )


def select(repo: git.Repo, config: Config) -> Selection:
    """The model searches of ``repo`` use under ``config`` (DD1). A config that already names a
    trained model passes through. With no models directory, or ``use = "stock"``, no git call."""
    stock = Selection(config, config)
    if config.model_source == "local" or config.model_use == "stock" or not models_dir().is_dir():
        return stock

    def no(kind: str, problem: str, revision: str | None = None) -> Selection:
        return Selection(config, config, problem, kind, revision)

    try:
        project = models.project_id(repo)
    except (DoodlebugError, OSError) as exc:
        return no("git", f"cannot tell whether there is a trained model: {exc}")
    pointer, problem = read_pointer(project)
    if problem:
        return no("pointer", problem)
    if pointer is None:
        return stock
    revision = pointer["revision"]
    base = pointer["base"]
    if (base.get("repo"), base.get("revision")) != (config.model_repo, config.model_revision):
        return no(
            "base",
            f"the trained model was trained from another base ({base.get('repo')}@"
            f"{str(base.get('revision'))[:8]}) than the configured model",
            revision,
        )
    if not would_select(config.model_use, pointer.get("gate")):
        gate = pointer.get("gate")
        why = gate.get("reasons") if isinstance(gate, dict) else None
        detail = "; ".join(str(r) for r in why) if isinstance(why, list) else ""
        return no(
            "gate",
            "the trained model's gate did not pass" + (f": {detail}" if detail else ""),
            revision,
        )
    chosen = trained_config(config, project, revision)
    why_not = semantic.available(chosen.model_repo, revision)
    if why_not == semantic.NOT_INSTALLED:
        return no("extra", "semantic ranking is not installed", revision)
    if why_not:
        return no("missing", f"the trained model {revision[:8]} is missing or incomplete", revision)
    return Selection(chosen, config, revision=revision)


# --- the two files -----------------------------------------------------------------------------
def _read_json(path: Path) -> tuple[dict | None, str | None]:
    """(object, None), (None, None) when there is no file, else (None, why)."""
    try:
        data = json.loads(path.read_bytes())
    except FileNotFoundError:
        return None, None
    except (OSError, ValueError, RecursionError) as exc:
        return None, f"cannot read {path.name}: {type(exc).__name__}"
    if not isinstance(data, dict):
        return None, f"{path.name} is malformed"
    return data, None


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{secrets.token_hex(4)}")
    try:
        tmp.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def read_pointer(project: str) -> tuple[dict | None, str | None]:
    """The project's pointer and None, (None, None) without one, or (None, why) when unusable."""
    data, problem = _read_json(models_dir() / project / POINTER)
    if data is None:
        return None, problem
    revision = data.get("revision")
    sound = isinstance(revision, str) and _REVISION.fullmatch(revision)
    if not sound or not isinstance(data.get("base"), dict):
        return None, f"{POINTER} is malformed"
    return data, None


def write_pointer(project: str, revision: str, base: tuple[str, str], gate: dict) -> None:
    """Point the project's searches at the shipped model ``revision`` (in one step)."""
    _write_json(
        models_dir() / project / POINTER,
        {
            "revision": revision,
            "base": {"repo": base[0], "revision": base[1]},
            "gate": gate,
            "time": datetime.now(UTC).isoformat(timespec="seconds"),
        },
    )


def project_id(root: Path | str) -> str:
    """The project of the repository at ``root`` (for callers that may not import ``models``)."""
    return models.project_id(git.open_repo(root))


def read_last_train(project: str) -> dict:
    """``last-train.json``, or {} when there is none or it cannot be read."""
    return _read_json(models_dir() / project / LAST_TRAIN)[0] or {}


def write_last_train(project: str, data: dict) -> None:
    """Record a training's comparison, keeping the last attempt."""
    kept = read_last_train(project).get("attempt")
    if kept is not None:
        data = {**data, "attempt": kept}
    _write_json(models_dir() / project / LAST_TRAIN, data)


def write_attempt(project: str, attempt: dict) -> None:
    """Record an attempt to train, keeping the last comparison."""
    _write_json(
        models_dir() / project / LAST_TRAIN, {**read_last_train(project), "attempt": attempt}
    )


def records(repo: git.Repo) -> tuple[dict | None, dict | None]:
    """``(pointer, last training)`` of the repository's project, for status; None for whatever is
    absent or cannot be read. No git call without a models directory."""
    if not models_dir().is_dir():
        return None, None
    try:
        project = models.project_id(repo)
    except (DoodlebugError, OSError):
        return None, None
    last, _ = _read_json(models_dir() / project / LAST_TRAIN)
    return read_pointer(project)[0], last
