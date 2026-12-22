"""The one place git runs.

Every call goes through :func:`run`: lazy fetch off, no prompts, no optional locks, no fsmonitor,
no hooks, inherited ``GIT_*`` variables removed, stderr captured, return codes checked. A clone's
own configuration (possibly untrusted) must not be able to run a command or reach the network.

Paths are decoded with ``surrogateescape`` so they round-trip to git; the JSON layer escapes them.
"""

from __future__ import annotations

import functools
import os
import re
import signal
import subprocess
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

from doodlebug.errors import GitError, NotAvailableOffline, UsageError

MIN_GIT = (2, 43)  # where GIT_NO_LAZY_FETCH is honoured
MODE_SYMLINK = "120000"
MODE_GITLINK = "160000"
HISTORY_TIMEOUT = 60.0  # seconds for a history read (``first_add``, ``added_paths``)

_BASE = [
    "git",
    "-c",
    "core.fsmonitor=false",
    "-c",
    "core.hooksPath=/dev/null",
    "-c",
    "protocol.allow=never",
    "-c",
    "core.quotepath=false",
    "-c",
    "core.splitIndex=false",  # a temporary index never writes a shared index into the git dir
]
# The only variables a caller may set (the temporary index and object store of ``runstate``).
ALLOWED_ENV = ("GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES")
_MISSING_HINTS = (
    "lazy fetching disabled",
    "unable to read",
    "could not fetch",
    "promisor",
    "missing blob",
    "missing tree",
    "bad object",
    "not a valid object",
)


def _env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0", LC_ALL="C")
    return env


def _text(b: bytes) -> str:
    return b.decode("utf-8", "surrogateescape")


def _bytes(s: str) -> bytes:
    return s.encode("utf-8", "surrogateescape")


@functools.lru_cache(maxsize=1)
def check_version() -> None:
    try:
        out = subprocess.run(["git", "--version"], capture_output=True, env=_env()).stdout
    except FileNotFoundError:
        raise GitError("git is not installed") from None
    m = re.search(rb"(\d+)\.(\d+)", out)
    if not m or (int(m.group(1)), int(m.group(2))) < MIN_GIT:
        need = ".".join(map(str, MIN_GIT))
        raise GitError(f"git {need} or newer is required (found: {_text(out).strip()})")


def _kill_group(proc: subprocess.Popen) -> None:
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass
    try:
        proc.kill()
    except OSError:
        pass


def _name(args: tuple[str, ...]) -> str:
    return next((a for a in args if not a.startswith("-")), "")


def run(
    root: Path | str,
    *args: str,
    input: bytes | None = None,
    ok: tuple[int, ...] = (0,),
    env: Mapping[str, str] | None = None,
    timeout: float | None = None,
) -> bytes:
    """Run git in ``root`` and return stdout. Missing objects raise NotAvailableOffline.

    ``env`` may set only ``GIT_INDEX_FILE``, ``GIT_OBJECT_DIRECTORY`` and
    ``GIT_ALTERNATE_OBJECT_DIRECTORIES`` (a ValueError otherwise); it is applied after the
    stripped environment. ``timeout`` (seconds) kills git and every process it started, and
    raises GitError. An OSError starting git (an argument list too long, say) is a
    GitError.
    """
    return _run_status(root, *args, input=input, ok=ok, env=env, timeout=timeout)[0]


def _run_status(
    root: Path | str,
    *args: str,
    input: bytes | None = None,
    ok: tuple[int, ...] = (0,),
    env: Mapping[str, str] | None = None,
    timeout: float | None = None,
) -> tuple[bytes, int]:
    """:func:`run`'s body: stdout and the exit status of a run that exited with one of ``ok``."""
    extra = dict(env or {})
    if bad := sorted(k for k in extra if k not in ALLOWED_ENV):
        raise ValueError(f"git.run may not set {', '.join(bad)}")
    check_version()
    cmd = [*_BASE, "-C", str(root), *args]
    full_env = {**_env(), **extra}
    try:
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE if input is not None else subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=full_env,
            start_new_session=True,
        )
    except OSError as exc:
        raise GitError(f"git {_name(args)} could not run: {exc}") from None
    try:
        stdout, stderr = proc.communicate(input, timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill_group(proc)
        proc.communicate()
        raise GitError(f"git {_name(args)} timed out") from None
    except BaseException:
        _kill_group(proc)
        proc.communicate()
        raise
    if proc.returncode in ok:
        return stdout, proc.returncode
    err = _text(stderr).strip()
    last = err.splitlines()[-1] if err else "no message"
    if any(h in err.lower() for h in _MISSING_HINTS):
        raise NotAvailableOffline(f"object not available offline ({last}); doodlebug never fetches")
    raise GitError(f"git {_name(args)} failed: {last}")


@dataclass(frozen=True)
class Repo:
    root: Path  # the working tree's top, or the git directory of a bare repository
    bare: bool


def open_repo(path: Path | str) -> Repo:
    p = Path(path)
    if not p.is_dir():
        raise GitError(f"not a directory: {path}")
    check_version()
    probe = run(p, "rev-parse", "--is-bare-repository", ok=(0, 128))
    if probe.strip() not in (b"true", b"false"):
        raise GitError(f"not a git repository: {path}")
    if probe.strip() == b"true":
        return Repo(Path(_text(run(p, "rev-parse", "--absolute-git-dir")).strip()), True)
    top = run(p, "rev-parse", "--show-toplevel", ok=(0, 128)).strip()
    if not top:
        raise GitError(f"not inside a git working tree: {path}")
    return Repo(Path(_text(top)), False)


def resolve_tree(repo: Repo, rev: str) -> str:
    """The tree id of a commit, tag or tree; an unknown revision is an error."""
    if rev.startswith("-"):
        raise GitError(f"bad revision: {rev!r}")
    out = run(
        repo.root,
        "rev-parse",
        "--verify",
        "--quiet",
        "--end-of-options",
        f"{rev}^{{tree}}",
        ok=(0, 1),
    ).strip()
    if not out:
        raise GitError(f"unknown revision: {rev}")
    return _text(out)


tree_of = resolve_tree  # the tree id of a commit; named for the results code


_FULL_ID = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")


def current_branch(repo: Repo) -> str | None:
    """The branch HEAD is on (an unborn one too), or None when HEAD is detached."""
    out = _text(run(repo.root, "symbolic-ref", "--quiet", "--short", "HEAD", ok=(0, 1))).strip()
    return out or None


_NAME_CONTROL = re.compile(r"[\x00-\x20\x7f]")
MAX_BRANCH_NAME = 200  # the state's and the record's cap on a target


def branch_name_problem(name: str) -> str | None:
    """Why ``name`` is not an acceptable (non-null) target branch name, or None when it is."""
    if not name:
        return "target must be a non-empty string or null"
    if name.startswith("-"):
        return "target must not start with `-`"
    if any(c in name for c in "\n\r\0:^~") or ".." in name or _NAME_CONTROL.search(name):
        return "target must be a branch name: no control characters, `..`, `:`, `^` or `~`"
    if len(name) > MAX_BRANCH_NAME:
        return f"target must be at most {MAX_BRANCH_NAME} characters"
    return None


def origin_head(repo: Repo) -> str | None:
    """The branch ``refs/remotes/origin/HEAD`` points to (``origin/`` stripped), or None when
    there is no such ref, it points elsewhere, or the name is not an acceptable branch name."""
    out = _text(
        run(repo.root, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD", ok=(0, 1))
    ).strip()
    if not out.startswith("origin/"):
        return None
    name = out[len("origin/") :]
    if not name or branch_name_problem(name):
        return None
    return name


def resolve_commit(repo: Repo, rev: str) -> str:
    """The full commit id of a commit or tag (peeled); a tree, blob or unknown revision is a
    GitError, and one that reads as an option or holds a newline or NUL is a UsageError."""
    if not isinstance(rev, str) or not rev or rev.startswith("-") or "\n" in rev or "\0" in rev:
        raise UsageError(f"bad revision: {rev!r}")
    out = _text(
        run(
            repo.root,
            "rev-parse",
            "--verify",
            "--quiet",
            "--end-of-options",
            f"{rev}^{{commit}}",
            ok=(0, 1),
        )
    ).strip()
    if not out:
        again = run(
            repo.root, "rev-parse", "--verify", "--quiet", "--end-of-options", rev, ok=(0, 1)
        ).strip()
        raise GitError(f"not a commit: {rev}" if again else f"unknown revision: {rev}")
    if not _FULL_ID.fullmatch(out):
        raise GitError(f"unexpected output resolving {rev}: {out[:80]!r}")
    return out


def merge_base(repo: Repo, a: str, b: str) -> str | None:
    """The best common ancestor of two commit ids already resolved by :func:`resolve_commit`,
    or None when they share no history."""
    out = _text(run(repo.root, "merge-base", a, b, ok=(0, 1))).strip()
    return out or None


def is_ancestor(repo: Repo, a: str, b: str) -> bool:
    """Whether commit ``a`` is an ancestor of (or equal to) commit ``b``."""
    return _run_status(repo.root, "merge-base", "--is-ancestor", a, b, ok=(0, 1))[1] == 0


def first_add(
    repo: Repo, ref: str, paths: Iterable[str], *, timeout: float = HISTORY_TIMEOUT
) -> str | None:
    """The full id of the oldest commit on ``ref``'s first-parent chain that adds any of
    ``paths`` (a merge commit counts for what it brings in), or None. One read-only call."""
    if not isinstance(ref, str) or not ref or ref.startswith("-") or "\n" in ref or "\0" in ref:
        raise GitError(f"bad revision: {ref!r}")
    specs = [f":(literal){p}" for p in paths]
    if not specs:
        return None
    out = _text(
        run(
            repo.root,
            "log",
            "--no-renames",
            "--diff-filter=A",
            "--first-parent",
            "--format=%H",
            "--end-of-options",
            ref,
            "--",
            *specs,
            timeout=timeout,
        )
    )
    lines = [ln for ln in out.splitlines() if ln.strip()]
    return lines[-1].strip() if lines else None


def added_paths(repo: Repo, commit: str, *, timeout: float = HISTORY_TIMEOUT) -> list[str]:
    """The paths ``commit`` adds against its first parent (a root commit: against the empty
    tree)."""
    if not isinstance(commit, str) or not commit or commit.startswith("-") or "\n" in commit:
        raise GitError(f"bad revision: {commit!r}")
    parent = _text(
        run(
            repo.root,
            "rev-parse",
            "--verify",
            "--quiet",
            "--end-of-options",
            f"{commit}^1",
            ok=(0, 1),
            timeout=timeout,
        )
    ).strip()
    base = parent or empty_tree(repo)
    out = run(
        repo.root,
        "diff-tree",
        "-r",
        "--no-renames",
        "--diff-filter=A",
        "--name-only",
        "-z",
        base,
        commit,
        timeout=timeout,
    )
    return [_text(x) for x in out.split(b"\0") if x]


def is_ignored(repo: Repo, path: str) -> bool:
    """Whether ``path`` (relative to the working tree's root) is ignored by a ``.gitignore``
    rule. Asked of a path that need not exist yet; no ``--no-index``."""
    out = run(repo.root, "check-ignore", "--", path, ok=(0, 1))
    return bool(out.strip())


def is_shallow(repo: Repo) -> bool:
    return run(repo.root, "rev-parse", "--is-shallow-repository").strip() == b"true"


def root_commits(repo: Repo) -> list[str]:
    """The ids of the parentless commits reachable from HEAD, sorted (a shallow clone's boundary
    commits look like roots: the caller checks ``is_shallow``). Raises on an unborn HEAD."""
    out = _text(run(repo.root, "rev-list", "--max-parents=0", "HEAD")).split()
    return sorted(out)


def git_dir(repo: Repo) -> Path:
    return Path(_text(run(repo.root, "rev-parse", "--absolute-git-dir")).strip())


def git_path(repo: Repo, name: str) -> Path:
    """An absolute path inside the git directory (the shared one for ``objects``, the working
    tree's own for ``index``), as ``git rev-parse --git-path`` says, so linked worktrees work."""
    rel = _text(run(repo.root, "rev-parse", "--git-path", name)).strip()
    return Path(os.path.abspath(os.path.join(repo.root, rel)))


def empty_tree(repo: Repo) -> str:
    """The empty tree's id in ``repo``'s object format, asked once for each opened ``Repo`` (kept
    on that instance, so a repository opened again is asked again, never answered stale)."""
    known = repo.__dict__.get("_empty_tree")
    if known is None:
        known = _text(run(repo.root, "hash-object", "-t", "tree", "/dev/null")).strip()
        object.__setattr__(repo, "_empty_tree", known)
    return known


@dataclass(frozen=True)
class Entry:
    path: str
    mode: str
    sha: str | None  # None: the content must be hashed from disk


def _glob_specs(glob: str, excludes: Iterable[str]) -> list[str]:
    return [f":(top,glob){glob}", *(f":(top,glob,exclude){e}" for e in excludes)]


def ls_files_stage(
    repo: Repo, glob: str | None, excludes: Iterable[str] = (), timeout: float | None = None
) -> list[tuple]:
    """Index entries as (mode, sha, stage, path); every stage of an unmerged path is listed."""
    args = ["ls-files", "-s", "-z"]
    if glob is not None:
        args += ["--", *_glob_specs(glob, excludes)]
    out = []
    for rec in run(repo.root, *args, timeout=timeout).split(b"\0"):
        if rec:
            meta, path = _text(rec).split("\t", 1)
            mode, sha, stage = meta.split(" ")
            out.append((mode, sha, int(stage), path))
    return out


def ls_files_others(
    repo: Repo, glob: str | None, excludes: Iterable[str] = (), timeout: float | None = None
) -> list[str]:
    """Untracked, not ignored files. Nested repositories (reported as ``dir/``) are skipped."""
    args = ["ls-files", "-o", "--exclude-standard", "-z"]
    if glob is not None:
        args += ["--", *_glob_specs(glob, excludes)]
    out = run(repo.root, *args, timeout=timeout)
    return [_text(r) for r in out.split(b"\0") if r and not r.endswith(b"/")]


def diff_files(repo: Repo, timeout: float | None = None) -> tuple[set[str], set[str]]:
    """(changed, deleted) tracked paths in the working tree, by git's own stat check."""
    # `--attr-source` an empty tree: git compares a stat-dirty file through its clean filter,
    # which would run a command named by the repository's attributes.
    toks = run(
        repo.root,
        f"--attr-source={empty_tree(repo)}",
        "diff-files",
        "--name-status",
        "-z",
        timeout=timeout,
    ).split(b"\0")
    changed: set[str] = set()
    deleted: set[str] = set()
    for status, path in zip(toks[0::2], toks[1::2], strict=False):
        (deleted if status[:1] == b"D" else changed).add(_text(path))
    return changed, deleted


def diff_tree(repo: Repo, tree: str, glob: str, excludes: Iterable[str] = ()) -> list[Entry]:
    """Files of ``tree`` matching a glob, as git evaluates it (works on bare clones)."""
    out = run(
        repo.root,
        "diff-tree",
        "-r",
        "--no-renames",
        "--no-abbrev",
        "-z",
        "--raw",
        empty_tree(repo),
        tree,
        "--",
        *_glob_specs(glob, excludes),
    ).split(b"\0")
    entries = []
    for meta, path in zip(out[0::2], out[1::2], strict=False):
        fields = meta.lstrip(b":").split(b" ")
        mode, sha = _text(fields[1]), _text(fields[3])
        if mode not in (MODE_SYMLINK, MODE_GITLINK):
            entries.append(Entry(_text(path), mode, sha))
    return entries


def ls_tree(repo: Repo, tree: str) -> dict[str, Entry]:
    """Every blob of a tree (symlinks and submodules left out)."""
    out = run(repo.root, "ls-tree", "-r", "-z", "--full-tree", tree)
    listing = {}
    for rec in out.split(b"\0"):
        if rec:
            meta, path = _text(rec).split("\t", 1)
            mode, kind, sha = meta.split(" ")
            if kind == "blob" and mode != MODE_SYMLINK:
                listing[path] = Entry(path, mode, sha)
    return listing


def hash_files(repo: Repo, paths: list[str]) -> dict[str, str | None]:
    """Blob ids of working-tree files, hashed as-is (no filter driver runs). None: unreadable."""
    if not paths:
        return {}
    try:
        out = run(
            repo.root,
            "hash-object",
            "--no-filters",
            "--stdin-paths",
            input=_bytes("\n".join(paths) + "\n"),
        ).split(b"\n")
        return {p: _text(s) for p, s in zip(paths, out, strict=False)}
    except GitError:
        result: dict[str, str | None] = {}
        for p in paths:  # a file vanished mid-batch: find which, one by one
            try:
                result[p] = _text(run(repo.root, "hash-object", "--no-filters", "--", p)).strip()
            except GitError:
                result[p] = None
        return result


def is_partial_clone(repo: Repo) -> bool:
    out = run(repo.root, "config", "--get-regexp", r"^remote\..*\.promisor$", ok=(0, 1))
    if any(line.split()[-1:] == [b"true"] for line in out.splitlines()):
        return True
    return bool(run(repo.root, "config", "--get", "extensions.partialclone", ok=(0, 1)).strip())


def present_blobs(repo: Repo, wanted: set[str], cached: set[str]) -> set[str]:
    """Which wanted blobs are in this repository's object store. Never probes an absent blob
    one by one: on a partial clone that costs a network-sized delay per blob."""
    if not wanted:
        return set()
    if is_partial_clone(repo):
        out = run(
            repo.root,
            "cat-file",
            "--batch-check=%(objectname)",
            "--batch-all-objects",
            "--unordered",
        )
        return wanted & set(_text(out).split())
    probe = sorted(wanted - cached)
    present = set(wanted & cached)  # cached blobs in a normal repository are assumed present
    if probe:
        out = run(repo.root, "cat-file", "--batch-check", input=_bytes("\n".join(probe) + "\n"))
        present |= set(probe)
        for line in _text(out).splitlines():
            parts = line.split()
            if len(parts) == 2 and parts[1] == "missing":
                present.discard(parts[0])
    return present


def read_blobs(repo: Repo, shas: list[str]) -> dict[str, bytes]:
    """Contents of blobs known to be present, in one ``cat-file --batch``."""
    if not shas:
        return {}
    out = run(repo.root, "cat-file", "--batch", input=_bytes("\n".join(shas) + "\n"))
    result, pos = {}, 0
    for sha in shas:
        nl = out.index(b"\n", pos)
        header = out[pos:nl].split()
        if len(header) < 3 or header[1] == b"missing":
            raise NotAvailableOffline(f"blob {sha} is not available offline")
        size = int(header[2])
        result[sha] = out[nl + 1 : nl + 1 + size]
        pos = nl + 1 + size + 1
    return result
