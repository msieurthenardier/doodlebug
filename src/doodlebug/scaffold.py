"""``dbug init``: an annotated example ``doodlebug.toml`` and the results directory. It reads
nothing about the tests from the repository; the operator writes the globs."""

from __future__ import annotations

from pathlib import Path

from doodlebug import config as config_mod
from doodlebug import git
from doodlebug.config import (
    CONFIG_NAME,
    DEFAULT_BUDGET,
    DEFAULT_MODEL_REPO,
    DEFAULT_MODEL_REVISION,
    DEFAULT_REFRESH_BUDGET,
)
from doodlebug.errors import ConfigError, DoodlebugError, GitError
from doodlebug.git import Repo

_HEAD = """\
# doodlebug configuration. Edit it, then run `dbug status` / `dbug query ...`.
# Reference: this file lists every setting with its default. Lines starting with `# ` are comments.

version = 1                     # required; the only version there is

# --- [[tests]]: where the tests are ---------------------------------------------------------
# One [[tests]] entry per kind of test; at least one is required. Keys:
#   paths      required. Globs naming the test files.
#   exclude    optional (default: none). Globs removed from `paths`.
#   expensive  optional (default: false). True for slow tests (browser, end-to-end): a query
#              ranks only expensive tests unless asked for everything (`--all`). A path matched
#              by any expensive entry is expensive, even if a cheaper entry matches it too.
#              If no entry is expensive, all tests are ranked.
#   siblings   optional (default: none). Extensions of files that join a test, e.g. [".stderr"]:
#              foo.py + foo.stderr form one test whose id is foo.py.
# Globs are git pathspec globs, relative to the repository root, case-sensitive:
# `*` stays inside one directory, `**` crosses directories.
#
# The entries below are EXAMPLES for a few layouts. Replace them with your project's own
# (`dbug init` writes this file with them commented out).

"""

_ENTRIES = """\
# Example: pytest unit tests next to the code.
[[tests]]
paths = ["**/test_*.py"]
exclude = ["**/fixtures/**", "tests/browser/**"]

# Example: Playwright end-to-end specs (slow, so expensive).
[[tests]]
paths = ["e2e/**/*.spec.ts"]
expensive = true

# Example: a browser-test folder (slow); helpers such as conftest.py do not match test_*.py.
[[tests]]
paths = ["tests/browser/**/test_*.py"]
expensive = true

# Example: rust ui tests, each with its expected-output file.
[[tests]]
paths = ["tests/ui/**/*.rs"]
expensive = true
siblings = [".stderr", ".stdout"]
"""

_TAIL = f"""
# --- [model]: the embedding model (optional) ------------------------------------------------
# When absent, the built-in default below is used. `revision` must be an exact commit (40 or 64
# hex characters) so an upgrade never changes it. `dbug model fetch` downloads it (network).
# [model]
# repo = "{DEFAULT_MODEL_REPO}"
# revision = "{DEFAULT_MODEL_REVISION}"
# `use` picks which model searches use once `dbug train` has trained one (it needs no repo or
# revision): "auto" (the trained model only when its comparison's gate passed: at least 8 held-out
# keys and no loss of recall at 5% or 10%; not a significance test), "trained", or "stock" (the way
# back). A search falls back to stock, with a note, when the trained model is missing, cannot
# load or is under 90% as indexed. Older doodlebug versions reject `use`: upgrade every install
# before committing it.
# use = "auto"

# --- [query]: defaults for `dbug query` (optional) ------------------------------------------
# [query]
# budget = {DEFAULT_BUDGET}                   # tests returned: a count, or a string such as "5%"
# refresh_budget = {DEFAULT_REFRESH_BUDGET}           # seconds a query may spend embedding
# mode = "fused"                # "fused" (keywords plus meaning) or "keyword" (no model)

# --- [index]: background indexing (optional) ------------------------------------------------
# Build the vectors in the background after a query that finds none (POSIX only; off by
# default). The environment variable DOODLEBUG_AUTO_INDEX=1|0 overrides it. `dbug index` builds
# them on demand.
# [index]
# auto = false

# --- [train]: background training (optional) ------------------------------------------------
# After `dbug record` or a query, start one low-priority process (Linux only, never under CI) that
# waits until 5 new failures and a day have passed and the machine is idle, then runs
# `dbug train --all` and switches as `[model] use` says. It pauses for test runs marked by
# `dbug begin` and when the machine is busy; it needs about 6 GB of memory. Stop it with `kill`
# (the pid is in `dbug status`). DOODLEBUG_AUTO_TRAIN=1|0 overrides it. Older doodlebug versions
# reject this table: upgrade every install before committing it.
# [train]
# auto = false

# --- [results]: records of a test run (optional) --------------------------------------------
# [results]
# dir = ".doodlebug/results"    # where `dbug record` writes records, relative to the root
# diff = true                   # false: store no diff of the change a run tested
# target = "main"               # the branch a change is measured from (else origin/HEAD)
# exclude = ["fixtures/**"]     # globs kept out of stored changes (counted, never named)
"""


def example(*, entries_active: bool) -> str:
    """The annotated example; the example [[tests]] entries are live or commented out."""
    entries = _ENTRIES
    if not entries_active:
        entries = (
            "\n".join(
                line if not line or line.startswith("#") else "# " + line
                for line in entries.splitlines()
            )
            + "\n"
        )
    return _HEAD + entries + _TAIL


def config_path(repo: Repo):
    if repo.bare:
        raise ConfigError("dbug init needs a working tree, not a bare repository")
    return repo.root / CONFIG_NAME


RESULTS_REL = ".doodlebug/results"
README_REL = f"{RESULTS_REL}/README.md"

RESULTS_README = """\
# Test results records

Each `*.json` file here is one run's record of which tests ran and the ones that failed
(`doodlebug.record/2`), written by `dbug record` from the run's JUnit XML. One file per run; the
file name holds the key (a pull request, a branch or a commit) and the run id.

- The files are safe to commit: they hold test identities, outcomes, durations and a one-line
  reason, never failure messages or output. They travel in the pull request's branch and land
  with its merge.
- `run.label` says which run is which (`ci`, `runner`, `agent:developer`): `dbug record --label`,
  else `$DOODLEBUG_RUN_LABEL`, else `ci` when `$CI` is set.
- Change a tag with `dbug tag RECORD TEST --as real|flaky|broken_base|infra|unknown`, not by
  hand. A hand edit that breaks the format makes `dbug record` and `dbug tag` refuse the file.
- `changes/<sha256>.diff` files hold the change a run tested, stored only for a run with a failure
  (at most 64 KB, with deny-listed, oversized and secret-looking files withheld), and each has a
  `changes/<sha256>.json` manifest beside it that lists every file of the change; commit them
  with the records. What one key stores is bounded (about 160 KB): past it a change is recorded
  as `stored: "over_budget"` and not stored.
- Records and stored diffs hold file names and the text of uncommitted changes. In a public
  repository they are public: check what you commit, and set `[results] diff = false` to store
  no diffs.
- If a `.gitignore` rule covers this directory, the records cannot be committed until the rule
  changes.
- The reference, with a CI recipe, is `docs/ci-recipe.md` in doodlebug's repository.
"""


def results_path(repo: Repo) -> Path:
    """The fixed place ``init`` creates: ``<root>/.doodlebug/results``. It is separate from
    ``results.results_dir()`` (which reads ``[results] dir``) because ``init`` runs before any
    config exists, and an existing config's ``dir`` is the operator's own."""
    return repo.root / ".doodlebug" / "results"


def _present(p: Path) -> bool:
    return p.exists() or p.is_symlink()


def _check_results_dir(repo: Repo) -> None:
    root = repo.root
    for p in (root / ".doodlebug", results_path(repo)):
        if _present(p) and not p.is_dir():
            raise ConfigError(f"{p} exists and is not a directory")
    resolved = results_path(repo).resolve(strict=False)
    try:
        resolved.relative_to(root.resolve())
    except ValueError:
        raise ConfigError(
            f"{results_path(repo)} resolves outside the repository: {resolved}"
        ) from None


def _existing_dir_note(repo: Repo, cfg: Path) -> str | None:
    try:
        cfg_dir = config_mod.parse(cfg.read_text(encoding="utf-8"), cfg).results_dir
    except (DoodlebugError, OSError, UnicodeDecodeError):
        return "the existing doodlebug.toml could not be read; its [results] dir was not checked"
    if cfg_dir is None:
        return None
    norm = cfg_dir.replace("\\", "/")
    while norm.startswith("./"):
        norm = norm[2:]
    norm = norm.rstrip("/")
    if norm == RESULTS_REL:
        return None
    return (
        f"the existing doodlebug.toml sets [results] dir = {cfg_dir!r}, not {RESULTS_REL}: "
        f"`dbug record` writes to {cfg_dir}; init created {RESULTS_REL} anyway"
    )


def init(repo: Repo) -> dict:
    """Write ``doodlebug.toml`` if missing and create the results directory with its README if
    missing. Every error condition is checked before anything is written."""
    cfg = config_path(repo)
    readme = results_path(repo) / "README.md"
    _check_results_dir(repo)
    if _present(readme) and not readme.is_file():
        raise ConfigError(f"{readme} exists and is not a file")
    have_cfg, have_readme = _present(cfg), _present(readme)
    if have_cfg and have_readme:
        raise ConfigError(
            f"already initialized: {CONFIG_NAME} and {README_REL} exist; not overwriting them"
        )
    notes: list[str] = []
    written = False
    if have_cfg:
        if (note := _existing_dir_note(repo, cfg)) is not None:
            notes.append(note)
    else:
        try:
            with open(cfg, "x", encoding="utf-8") as f:
                f.write(example(entries_active=False))
            written = True
        except FileExistsError:
            pass
    created = False
    if not have_readme:
        results_path(repo).mkdir(parents=True, exist_ok=True)
        try:
            with open(readme, "x", encoding="utf-8") as f:
                f.write(RESULTS_README)
            created = True
        except FileExistsError:
            pass
    if written:
        notes.insert(0, "edit [[tests]] in it (see the examples), then run `dbug status`")
    try:
        ignored = git.is_ignored(repo, README_REL)
    except GitError:  # for one, git refuses a path beyond a symbolic link: nothing to say
        ignored = False
    if ignored:
        notes.append(
            f"{README_REL} is ignored by a .gitignore rule: records there cannot be committed "
            "until the rule changes"
        )
    elif created:
        notes.append(f"commit {README_REL} so CI and agents find the results directory")
    return {
        "path": str(cfg),
        "written": written,
        "results": {"path": str(results_path(repo)), "created": created},
        "notes": notes,
    }
