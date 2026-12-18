"""The full status report: the index status plus the project's recorded test runs.

This small module sits above both ``engine`` (the cache, read-only) and ``results`` (the record
files), which must not import each other. ``dbug status`` and the MCP ``index_status`` tool both
call :func:`status`, so their output is identical. It loads no model.
"""

from __future__ import annotations

from pathlib import Path

from doodlebug import config as config_mod
from doodlebug import engine, git, results
from doodlebug.config import Config
from doodlebug.errors import ConfigError


def status(
    *,
    repo: Path | str = ".",
    config: Config | Path | str | None = None,
    rev: str | None = None,
    scope: str | None = None,
) -> dict:
    """``engine.status`` plus a ``results`` section (see ``results.summarize``).

    The config is loaded once (``config``, else ``DOODLEBUG_CONFIG``, else the working tree's
    ``doodlebug.toml``) and fails as ``engine.status`` always did. The records directory is read
    from that config even when ``rev`` is given, because records are working-tree files; a
    problem with it becomes a note, never an error.
    """
    opened = git.open_repo(repo)
    cfg = (
        config if isinstance(config, Config) else config_mod.load(config_mod.locate(opened, config))
    )
    out = engine.status(repo=repo, config=cfg, rev=rev, scope=scope)
    shown = cfg.results_dir or ".doodlebug/results"
    try:
        directory = results.results_dir(opened, cfg, None)
    except ConfigError as exc:
        out["results"] = results.empty_summary(
            shown, [f"the results directory cannot be used: {exc}"]
        )
        return out
    try:
        out["results"] = results.summarize(directory, root=opened.root)
    except Exception as exc:  # noqa: BLE001 - records must never make status fail
        out["results"] = results.empty_summary(
            shown, [f"the records could not be read: {type(exc).__name__}"]
        )
    return out
