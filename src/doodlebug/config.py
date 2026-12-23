"""The project configuration, ``doodlebug.toml``: where the tests are and which are expensive.

The config comes from ``--config``, ``DOODLEBUG_CONFIG`` or the working tree's root, never from a
``--rev`` tree (an untrusted revision must not drive doodlebug), and it never sets the cache
location (a cloned repository must not direct doodlebug's writes).
"""

from __future__ import annotations

import math
import os
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from doodlebug.errors import ConfigError, UsageError
from doodlebug.git import Repo, branch_name_problem

CONFIG_NAME = "doodlebug.toml"
DEFAULT_BUDGET = 20
DEFAULT_REFRESH_BUDGET = 3.0
DEFAULT_MODEL_REPO = "ibm-granite/granite-embedding-small-english-r2"
DEFAULT_MODEL_REVISION = "2ab6fa8ea2d674564defd37171ae19079b864b33"

_HEX = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
_MODEL_REPO = re.compile(r"[A-Za-z0-9][\w.-]*/[\w.-]+")


@dataclass(frozen=True)
class TestEntry:
    __test__ = False  # not a pytest class

    paths: tuple[str, ...]
    exclude: tuple[str, ...] = ()
    expensive: bool = False
    siblings: tuple[str, ...] = ()


@dataclass(frozen=True)
class Budget:
    kind: str  # "count" | "fraction"
    value: float

    def resolve(self, total: int) -> int:
        if total <= 0:
            return 0
        if self.kind == "count":
            return min(int(self.value), total)
        return min(total, max(1, math.ceil(total * self.value / 100)))


@dataclass(frozen=True)
class Config:
    tests: tuple[TestEntry, ...] = ()
    model_repo: str = DEFAULT_MODEL_REPO
    model_revision: str = DEFAULT_MODEL_REVISION
    model_source: str = "default"  # "config" | "default" | "local" (trained; set by measure only)
    refresh_budget: float = DEFAULT_REFRESH_BUDGET
    budget: Budget = field(default_factory=lambda: Budget("count", DEFAULT_BUDGET))
    path: Path | None = None
    mode: str = "fused"  # "fused" (keyword plus semantic) | "keyword"
    auto_index: bool = False  # [index] auto: `dbug query` may start a background build
    results_dir: str | None = None  # [results] dir: where records go, relative to the root
    results_diff: bool = True  # [results] diff: store the change a run tested
    results_target: str | None = None  # [results] target: the branch a change is measured from
    results_exclude: tuple[str, ...] = ()  # [results] exclude: globs kept out of stored changes
    model_use: str = "auto"  # [model] use: "auto" | "trained" | "stock" (active.py)
    train_auto: bool = False  # [train] auto: a run or a search may start a background training


def effective_scope(config: Config, scope: str | None = None) -> str:
    """``"all"`` or ``"expensive"``: the tests a search ranks. The expensive tier when the config
    marks one, unless ``scope == "all"``; every test when no entry is expensive. The one copy of
    the rule (``pipeline.prepare`` and ``measure`` both call it)."""
    has_expensive = any(e.expensive for e in config.tests)
    return "all" if scope == "all" or not has_expensive else "expensive"


def parse_budget(value: object) -> Budget:
    """``20`` or ``"20"`` (a count, at least 1) or ``"5%"`` (above 0 up to 100)."""
    if isinstance(value, bool):
        raise UsageError(f"bad budget {value!r}: use a count such as 20 or a percentage such as 5%")
    if isinstance(value, int):
        text = str(value)
    elif isinstance(value, str):
        text = value.strip()
    else:
        raise UsageError(f"bad budget {value!r}: use a count such as 20 or a percentage such as 5%")
    try:
        if text.endswith("%"):
            pct = float(text[:-1])
            if not 0 < pct <= 100 or math.isnan(pct):
                raise UsageError(
                    f"bad budget {text!r}: a percentage must be above 0 and at most 100"
                )
            return Budget("fraction", pct)
        count = int(text)
    except ValueError:
        raise UsageError(
            f"bad budget {text!r}: use a count such as 20 or a percentage such as 5%"
        ) from None
    if count < 1:
        raise UsageError(f"bad budget {text!r}: a count must be at least 1")
    return Budget("count", count)


def _check_keys(table: dict, allowed: set[str], where: str) -> None:
    unknown = sorted(set(table) - allowed)
    if unknown:
        raise ConfigError(f"unknown key(s) in {where}: {', '.join(unknown)}")


def _str_list(table: dict, key: str, where: str, *, required: bool = False) -> tuple[str, ...]:
    if key not in table:
        if required:
            raise ConfigError(f"{where} needs `{key}`")
        return ()
    value = table[key]
    if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
        raise ConfigError(f"`{key}` in {where} must be a list of non-empty strings")
    if required and not value:
        raise ConfigError(f"`{key}` in {where} must not be empty")
    return tuple(value)


def parse(text: str, path: Path | None = None) -> Config:
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"invalid TOML in {path or 'config'}: {exc}") from None
    if "cache" in data:
        raise ConfigError(
            "the cache location is not set in the project config; "
            "it comes from DOODLEBUG_CACHE (or the user's cache directory)"
        )
    _check_keys(
        data, {"version", "tests", "model", "query", "index", "results", "train"}, "the config"
    )
    version = data.get("version")
    if isinstance(version, bool) or version != 1:
        raise ConfigError(f"unsupported or missing `version` (expected 1, got {version!r})")

    entries = []
    raw_tests = data.get("tests", [])
    if not isinstance(raw_tests, list) or not all(isinstance(t, dict) for t in raw_tests):
        raise ConfigError("`tests` must be an array of tables ([[tests]])")
    for i, t in enumerate(raw_tests, 1):
        where = f"[[tests]] entry {i}"
        _check_keys(t, {"paths", "exclude", "expensive", "siblings"}, where)
        expensive = t.get("expensive", False)
        if not isinstance(expensive, bool):
            raise ConfigError(f"`expensive` in {where} must be true or false")
        siblings = _str_list(t, "siblings", where)
        if not all(s.startswith(".") and "/" not in s for s in siblings):
            raise ConfigError(f'`siblings` in {where} must be extensions such as ".stderr"')
        entries.append(
            TestEntry(
                paths=_str_list(t, "paths", where, required=True),
                exclude=_str_list(t, "exclude", where),
                expensive=expensive,
                siblings=siblings,
            )
        )

    repo, revision, source = DEFAULT_MODEL_REPO, DEFAULT_MODEL_REVISION, "default"
    use = "auto"
    if "model" in data:
        model = data["model"]
        if not isinstance(model, dict):
            raise ConfigError("`model` must be a table")
        _check_keys(model, {"repo", "revision", "use"}, "[model]")
        use = model.get("use", "auto")
        if use not in ("auto", "trained", "stock"):
            raise ConfigError('[model] `use` must be "auto", "trained" or "stock"')
        if "use" not in model or "repo" in model or "revision" in model:
            repo, revision = model.get("repo"), model.get("revision")
            if not isinstance(repo, str) or not repo:
                raise ConfigError("[model] needs `repo`")
            if repo.startswith("local/"):
                raise ConfigError(
                    "[model] repo: a trained model (local/...) cannot be named: it exists on one "
                    'machine only; `[model] use = "trained"` searches with the one `dbug train` '
                    "switched to"
                )
            if not _MODEL_REPO.fullmatch(repo) or ".." in repo.split("/"):
                raise ConfigError("[model] `repo` must look like `owner/name`")
            if not isinstance(revision, str) or not _HEX.fullmatch(revision):
                raise ConfigError(
                    "[model] `revision` must be an exact commit: 40 or 64 hex characters"
                )
            source = "config"

    refresh, budget, mode = DEFAULT_REFRESH_BUDGET, Budget("count", DEFAULT_BUDGET), "fused"
    if "query" in data:
        query = data["query"]
        if not isinstance(query, dict):
            raise ConfigError("`query` must be a table")
        _check_keys(query, {"refresh_budget", "budget", "mode"}, "[query]")
        if "refresh_budget" in query:
            refresh = query["refresh_budget"]
            if (
                isinstance(refresh, bool)
                or not isinstance(refresh, int | float)
                or not math.isfinite(refresh)
                or refresh < 0
            ):
                raise ConfigError("[query] `refresh_budget` must be a number of seconds, 0 or more")
            refresh = float(refresh)
        if "budget" in query:
            try:
                budget = parse_budget(query["budget"])
            except UsageError as exc:
                raise ConfigError(f"[query] {exc}") from None
        if "mode" in query:
            mode = query["mode"]
            if mode not in ("keyword", "fused"):
                raise ConfigError('[query] `mode` must be "keyword" or "fused"')

    auto = False
    if "index" in data:
        index = data["index"]
        if not isinstance(index, dict):
            raise ConfigError("`index` must be a table")
        _check_keys(index, {"auto"}, "[index]")
        auto = index.get("auto", False)
        if not isinstance(auto, bool):
            raise ConfigError("[index] `auto` must be true or false")

    train_auto = False
    if "train" in data:
        train = data["train"]
        if not isinstance(train, dict):
            raise ConfigError("`train` must be a table")
        _check_keys(train, {"auto"}, "[train]")
        train_auto = train.get("auto", False)
        if not isinstance(train_auto, bool):
            raise ConfigError("[train] `auto` must be true or false")

    results_dir = None
    results_diff = True
    results_target = None
    results_exclude: tuple[str, ...] = ()
    if "results" in data:
        results = data["results"]
        if not isinstance(results, dict):
            raise ConfigError("`results` must be a table")
        _check_keys(results, {"dir", "diff", "target", "exclude"}, "[results]")
        if "dir" in results:
            results_dir = _results_dir_syntax(results["dir"])
        results_diff = results.get("diff", True)
        if not isinstance(results_diff, bool):
            raise ConfigError("[results] `diff` must be true or false")
        if "target" in results:
            results_target = results["target"]
            if not isinstance(results_target, str):
                raise ConfigError("[results] `target` must be a string")
            if problem := branch_name_problem(results_target):
                raise ConfigError(f"[results] `target`: {problem}")
        results_exclude = _str_list(results, "exclude", "[results]")

    return Config(
        tuple(entries),
        repo,
        revision,
        source,
        refresh,
        budget,
        path,
        mode,
        auto,
        results_dir=results_dir,
        results_diff=results_diff,
        results_target=results_target,
        results_exclude=results_exclude,
        model_use=use,
        train_auto=train_auto,
    )


def _results_dir_syntax(value: object) -> str:
    """The checks that need no file system; ``results.results_dir`` does the resolved ones."""
    where = "[results] `dir`"
    if not isinstance(value, str) or not value:
        raise ConfigError(f"{where} must be a non-empty relative path")
    if "\\" in value or "\0" in value:
        raise ConfigError(f"{where} must not contain a backslash or NUL")
    if value.startswith("/") or (len(value) > 1 and value[1] == ":"):
        raise ConfigError(f"{where} must be relative to the repository root, not absolute")
    parts = PurePosixPath(value).parts
    if ".." in parts:
        raise ConfigError(f"{where} must not contain `..`")
    if not parts:
        raise ConfigError(f"{where} must name a directory below the repository root, not `.`")
    return value


def load(path: Path) -> Config:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise ConfigError(f"config file not found: {path}") from None
    except (OSError, UnicodeDecodeError) as exc:
        raise ConfigError(f"cannot read config {path}: {exc}") from None
    return parse(text, path)


def explicit_path(explicit: Path | str | None) -> Path | None:
    """``--config``, else ``DOODLEBUG_CONFIG``, else None: the one place that choice is made."""
    chosen = explicit or os.environ.get("DOODLEBUG_CONFIG")
    return Path(chosen) if chosen else None


def locate(repo: Repo, explicit: Path | str | None) -> Path:
    """``--config``, else ``DOODLEBUG_CONFIG``, else the working tree's ``doodlebug.toml``."""
    chosen = explicit_path(explicit)
    if chosen:
        return chosen
    if repo.bare:
        raise ConfigError(
            "a bare repository has no working tree: pass --config PATH or set DOODLEBUG_CONFIG"
        )
    path = repo.root / CONFIG_NAME
    if not path.is_file():
        raise ConfigError(
            f"no {CONFIG_NAME} in {repo.root}: create it ({CONFIG_NAME} at the repository root, "
            "or pass --config PATH). `dbug init --print` prints an annotated example; "
            "see the README's configuration section"
        )
    return path
