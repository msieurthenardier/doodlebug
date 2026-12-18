"""The state a test run was made on, and the change it tested.

``capture`` fingerprints the working tree (uncommitted and untracked, not-ignored files included)
as a git tree id **without writing to the project's index, refs or object store**: a copy of the
index in a temporary directory, blobs written into a temporary object directory (the real store is
an alternate), and every git call carrying all three of ``GIT_INDEX_FILE``,
``GIT_OBJECT_DIRECTORY`` and ``GIT_ALTERNATE_OBJECT_DIRECTORIES``. Changed and untracked files are
hashed raw (no clean filter, textconv or external diff ever runs; a symlink is its link text), so
the fingerprint is an equality key only: it can differ across machines and it is not comparable
with discovery's blob ids.

The change is the diff of that tree against the merge base (or HEAD), cut to 64 KB. Nothing private
goes into it: a deny list by name, a size limit, and a scan of every line of a file's section for
secrets withhold the whole file, and a withheld file is counted but never named.

This module imports only ``git``, ``config`` and ``discover`` (no ``results``, no ``mapping``, no
engine, pipeline, cache or model code). The state file (``doodlebug.runstate/1``) is untrusted when
read back.
"""

from __future__ import annotations

import contextlib
import fnmatch
import hashlib
import json
import os
import re
import stat
import tempfile
import time
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from doodlebug import git
from doodlebug.config import Config
from doodlebug.discover import discover
from doodlebug.errors import GitError, UsageError

SCHEMA = "doodlebug.runstate/1"
CAPTURED = ("begin", "record", "commit")
AGAINST = ("base", "head")

MAX_STATE_BYTES = 8 * 1024 * 1024  # a state file is refused past this, on write and on read
MAX_DIFF = 64 * 1024  # the stored diff, and the largest section or blob it may hold
BIG_FILE = 8 * 1024 * 1024  # a candidate over this is fingerprinted without being stored
MAX_DIFF_FILES = 20000  # above this many eligible files no diff is stored
CHUNK_PATHS = 500  # paths in one `diff-tree -p` call
CHUNK_ARGS = 64 * 1024  # bytes of path arguments in one call
MAX_AGE = 24 * 3600  # seconds a state file stays usable
CLOCK_SLACK = 120  # seconds a `created` may lie in the future
MAX_TESTS = 100_000
MAX_MEMBERS = 200
MAX_PATH = 4096
MAX_NOTES = 50
MAX_NOTE = 500

# --- what never goes into a stored diff --------------------------------------------------------
DENY_NAMES = (
    ".env*",
    "*.pem",
    "*.key",
    "*.p12",
    "*.pfx",
    "*.jks",
    "*.keystore",
    "*.kdbx",
    "id_rsa*",
    "id_dsa*",
    "id_ecdsa*",
    "id_ed25519*",
    "*credential*",
    "*secret*",
    ".npmrc",
    ".netrc",
    ".pgpass",
    ".htpasswd",
    ".git-credentials",
    "*.tfvars",
    "terraform.tfstate*",
    ".pypirc",
    ".dockercfg",
    ".vault-token",
    "*.p8",
    "*.gpg",
    "*.asc",
    "*.ovpn",
    "kubeconfig",
    "*.tfstate",
)
DENY_DIRS = (".ssh", ".aws", ".gnupg")
# Run artifacts: never in the fingerprint or the diff (untracked files only).
ARTIFACT_NAMES = ("junit*.xml", "*.junit.xml", ".coverage*", "coverage.xml", "*.log")
ARTIFACT_DIRS = (".pytest_cache", "test-results")

SECRET_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(p)
    for p in (
        r"-----BEGIN[ A-Z]*PRIVATE KEY",
        r"(?:AKIA|ASIA)[0-9A-Z]{16}",
        r"gh[pousr]_[A-Za-z0-9]{36,}",
        r"github_pat_[A-Za-z0-9_]{20,}",
        r"glpat-[A-Za-z0-9_-]{20,}",
        r"AIza[0-9A-Za-z_-]{35}",
        r"(?:sk|rk)_live_[A-Za-z0-9]{16,}",
        r"(?<![A-Za-z0-9_-])sk-[A-Za-z0-9_-]{20,}",
        r"xox[abpr]-[A-Za-z0-9-]{10,}",
        r"eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.",
        r"://[^/\s:@]+:[^/\s@]+@",
        r"Authorization:\s*Bearer\s+\S{16,}",
        r"Account(?:Key)=",
    )
)
# A name whose last word is one of these, then `=` or `:` (not `==`), then a value of 16 or more
# characters that mixes letters and digits, quoted or not.
_ASSIGN = re.compile(
    r"(?i)(?:password|passwd|secret|token|api_?key|private_?key)[\"']?[ \t]*"
    r"(?:=(?!=)|:(?!:))[ \t]*[\"']?([^\s\"']{16,})"
)


def has_secret(text: str) -> bool:
    """Whether any line of ``text`` looks like a credential."""
    if any(p.search(text) for p in SECRET_PATTERNS):
        return True
    for m in _ASSIGN.finditer(text):
        value = m.group(1)
        if re.search(r"[A-Za-z]", value) and re.search(r"[0-9]", value):
            return True
    return False


def denied(path: str) -> bool:
    """Whether a changed file is withheld by name, whatever its content."""
    parts = path.lower().split("/")
    if any(d in parts[:-1] for d in DENY_DIRS):
        return True
    return any(fnmatch.fnmatchcase(parts[-1], pat) for pat in DENY_NAMES)


def is_artifact(path: str) -> bool:
    parts = path.lower().split("/")
    if any(d in parts[:-1] for d in ARTIFACT_DIRS):
        return True
    return any(fnmatch.fnmatchcase(parts[-1], pat) for pat in ARTIFACT_NAMES)


# --- the state --------------------------------------------------------------------------------
@dataclass(frozen=True)
class RunState:
    commit: str | None  # HEAD's id (None on an unborn HEAD), or the --commit id
    base: str | None  # the merge base with the target, or None
    target: str | None  # the branch asked for (what `base` was computed against)
    against: str  # "base", or "head": the state's commit's own tree
    fingerprint: str  # a git tree id
    dirty: bool
    captured: str  # "begin" | "record" | "commit"
    tests: Mapping[str, Mapping[str, Any]]  # id -> {"expensive": bool, "members": [paths]}
    diff: str | None
    diff_hash: str | None
    bytes: int
    files: int
    withheld: int
    cut: int
    created: str
    repo_id: str
    seconds: float
    notes: tuple[str, ...] = field(default_factory=tuple)


def _now_text(now: Callable[[], datetime] | None) -> str:
    t = (now or (lambda: datetime.now(UTC)))()
    t = t.replace(tzinfo=UTC) if t.tzinfo is None else t.astimezone(UTC)
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_time(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


def repo_id(repo: git.Repo) -> str:
    """A mix-up guard, not security: the sha256 of the realpaths of the common git directory and
    the working tree, so a state file from another clone or worktree is not taken for this one."""
    common = git.run(repo.root, "rev-parse", "--path-format=absolute", "--git-common-dir")
    parts = (os.path.realpath(git._text(common).strip()), os.path.realpath(repo.root))
    return hashlib.sha256("\0".join(parts).encode("utf-8", "surrogateescape")).hexdigest()


class _Deadline:
    """One deadline for a whole sequence of git calls."""

    def __init__(self, seconds: float):
        self.seconds = seconds
        self.end = time.monotonic() + seconds

    def left(self) -> float:
        remaining = self.end - time.monotonic()
        if remaining <= 0:
            raise GitError(f"git timed out: capturing the state took more than {self.seconds:g}s")
        return remaining


def _quote_alt(path: str) -> str:
    """The value of GIT_ALTERNATE_OBJECT_DIRECTORIES for one directory: double-quoted when it
    holds a ``:`` or a quote, as git parses it."""
    if any(c in path for c in "\n\r\0\t"):
        raise GitError("the object directory's path holds a control character")
    if ":" in path or '"' in path or "\\" in path:
        return '"' + path.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return path


class _Scratch:
    """A temporary directory holding a copy of the index and a private object store."""

    def __init__(self, repo: git.Repo, dl: _Deadline):
        self.repo = repo
        self.dl = dl
        self._tmp = tempfile.TemporaryDirectory(prefix="doodlebug-state-")
        root = Path(self._tmp.name)
        self.links = root / "links"
        self.links.mkdir()
        (root / "objects").mkdir()
        self.index = root / "index"
        objects = git.git_path(repo, "objects")
        # No attributes are read: git re-checks racily clean entries through their clean filter
        # when it writes an index, and that would run a command the repository's config names.
        self.attr = f"--attr-source={git.empty_tree(repo)}"
        self.env = {
            "GIT_INDEX_FILE": str(self.index),
            "GIT_OBJECT_DIRECTORY": str(root / "objects"),
            "GIT_ALTERNATE_OBJECT_DIRECTORIES": _quote_alt(str(objects)),
        }

    def close(self) -> None:
        self._tmp.cleanup()

    def git(
        self,
        *args: str,
        input: bytes | None = None,
        ok: tuple[int, ...] = (0,),
        attrs: bool = False,
    ) -> bytes:
        """Run git on the temporary index and object store. ``attrs`` keeps the working tree's
        attributes (only a ``diff-tree`` patch wants them, for ``-diff`` and ``binary``)."""
        pre = () if attrs else (self.attr,)
        return git.run(
            self.repo.root, *pre, *args, input=input, ok=ok, env=self.env, timeout=self.dl.left()
        )

    def fresh_index(self, head_id: str | None) -> None:
        with contextlib.suppress(OSError):
            self.index.unlink()
        if head_id is None:
            self.git("read-tree", "--empty")
        else:
            self.git("read-tree", head_id)

    def copy_index(self, head_id: str | None) -> None:
        """Start from a copy of the real index (read only); read HEAD's tree when there is none."""
        try:
            data = git.git_path(self.repo, "index").read_bytes()
        except OSError:
            self.fresh_index(head_id)
            return
        self.index.write_bytes(data)


def _head(repo: git.Repo, dl: _Deadline) -> str | None:
    out = git.run(
        repo.root,
        "rev-parse",
        "--verify",
        "--quiet",
        "--end-of-options",
        "HEAD^{commit}",
        ok=(0, 1),
        timeout=dl.left(),
    )
    return git._text(out).strip() or None


def _under(path: str, prefix: str | None) -> bool:
    return prefix is not None and (path == prefix or path.startswith(prefix + "/"))


def _norm_rel(path: str) -> str:
    return "/".join(s for s in path.replace("\\", "/").split("/") if s and s != ".")


def _hash_batch(
    sc: _Scratch, items: list[tuple[str, str]], *, write: bool
) -> dict[str, str | None]:
    """Blob ids of files, hashed raw (key, file path): one batch, then one by one for a path
    git's stdin protocol would misread or when the batch fails (a vanished file is None)."""
    out: dict[str, str | None] = {}
    flags = ["hash-object", *(["-w"] if write else []), "--no-filters"]
    batch = [(k, p) for k, p in items if not p.startswith('"')]
    singles = [(k, p) for k, p in items if p.startswith('"')]
    if batch:
        try:
            lines = sc.git(
                *flags, "--stdin-paths", input=git._bytes("\n".join(p for _, p in batch) + "\n")
            ).split(b"\n")
            for (k, _), sha in zip(batch, lines, strict=False):
                out[k] = git._text(sha)
        except GitError:
            singles = [*singles, *batch]  # one of them vanished: find which
            out = {}
    for k, p in singles:
        try:
            out[k] = git._text(sc.git(*flags, "--", p)).strip()
        except GitError:
            out[k] = None
    return out


def _file_mode(repo: git.Repo, dl: _Deadline) -> bool:
    out = git.run(
        repo.root, "config", "--type=bool", "--get", "core.fileMode", ok=(0, 1), timeout=dl.left()
    )
    return out.strip() != b"false"


def _fingerprint(
    repo: git.Repo,
    sc: _Scratch,
    dl: _Deadline,
    *,
    results_rel: str | None,
    artifacts: frozenset[str],
    head_id: str | None,
    notes: list[str],
) -> str:
    """The tree id of the working tree, built in the scratch directory."""
    zero = "0" * len(git.empty_tree(repo))
    stage = git.ls_files_stage(repo, None, timeout=dl.left())
    tracked = {path: mode for mode, _, _, path in stage}
    changed, deleted = git.diff_files(repo, timeout=dl.left())
    others = git.ls_files_others(repo, None, timeout=dl.left())
    changed -= deleted  # an unmerged deleted path is in both
    untracked = [
        p for p in others if p not in tracked and p not in artifacts and not is_artifact(p)
    ]

    skipped_nl = 0
    candidates: list[str] = []
    removals: list[str] = []
    for path in sorted(set(changed) | set(untracked) | set(deleted)):
        if _under(path, results_rel):
            continue
        if "\n" in path:
            skipped_nl += 1
            continue
        if path in deleted:
            removals.append(path)
        else:
            candidates.append(path)

    filemode = _file_mode(repo, dl)
    regular: list[tuple[str, str, str]] = []  # (path, mode, disk path)
    big: list[tuple[str, str, str]] = []
    odd = 0
    for i, path in enumerate(candidates):
        full = os.path.join(repo.root, path)
        try:
            st = os.lstat(full)
        except OSError:
            if path in tracked:
                removals.append(path)  # vanished: treated as deleted
            continue
        if stat.S_ISLNK(st.st_mode):
            try:
                target = os.readlink(os.fsencode(full))
            except OSError:
                continue
            holder = sc.links / str(i)
            holder.write_bytes(target)
            regular.append((path, git.MODE_SYMLINK, str(holder)))
        elif stat.S_ISREG(st.st_mode):
            index_mode = tracked.get(path)
            if index_mode in ("100644", "100755"):
                mode = index_mode
            else:
                mode = "100755" if filemode and st.st_mode & 0o111 else "100644"
            (big if st.st_size > BIG_FILE else regular).append((path, mode, path))
        elif stat.S_ISDIR(st.st_mode) and tracked.get(path) == git.MODE_GITLINK:
            continue  # a submodule's own state is not this repository's content
        else:
            odd += 1
    if skipped_nl:
        notes.append(f"{skipped_nl} path(s) with a newline were left out of the state")
    if odd:
        notes.append(
            f"{odd} path(s) that are not regular files or links were left out of the state"
        )

    hashes = _hash_batch(sc, [(p, d) for p, _, d in regular], write=True)
    hashes.update(_hash_batch(sc, [(p, d) for p, _, d in big], write=False))
    lines: list[bytes] = []
    for path in sorted(set(removals)):
        lines.append(git._bytes(f"0 {zero}\t{path}") + b"\0")
    for path, mode, _ in [*regular, *big]:
        sha = hashes.get(path)
        if sha:
            lines.append(git._bytes(f"{mode} {sha}\t{path}") + b"\0")
        elif path in tracked:
            lines.append(git._bytes(f"0 {zero}\t{path}") + b"\0")  # vanished while hashing

    # An index that cannot be read is replaced by HEAD's tree, once.
    for attempt in (0, 1):
        try:
            sc.copy_index(head_id) if attempt == 0 else sc.fresh_index(head_id)
            if lines:
                sc.git("update-index", "-z", "--index-info", input=b"".join(lines))
            return git._text(sc.git("write-tree", "--missing-ok")).strip()
        except GitError as exc:
            if attempt or "timed out" in str(exc):
                raise
            notes.append("the index could not be read; HEAD's tree was the starting point")
    raise AssertionError("unreachable")  # pragma: no cover


# --- the change -------------------------------------------------------------------------------
@dataclass(frozen=True)
class _Diff:
    text: str | None
    hash: str | None
    bytes: int
    files: int
    withheld: int
    cut: int


_NO_DIFF = _Diff(None, None, 0, 0, 0, 0)
_UNQUOTE = {"a": 7, "b": 8, "f": 12, "n": 10, "r": 13, "t": 9, "v": 11, "\\": 92, '"': 34}


def _unquote(s: str) -> tuple[str, str] | None:
    """A C-quoted string at the start of ``s``: (its value, the rest), or None."""
    if not s.startswith('"'):
        return None
    out = bytearray()
    i = 1
    while i < len(s):
        c = s[i]
        if c == '"':
            return out.decode("utf-8", "replace"), s[i + 1 :]
        if c == "\\":
            i += 1
            if i >= len(s):
                return None
            d = s[i]
            if d in _UNQUOTE:
                out.append(_UNQUOTE[d])
            elif d in "01234567" and re.match(r"[0-7]{3}", s[i : i + 3]):
                out.append(int(s[i : i + 3], 8) & 0xFF)
                i += 2
            else:
                return None
        else:
            out += c.encode("utf-8", "replace")
        i += 1
    return None


def _header_path(line: str) -> str | None:
    """The path of a ``diff --git a/X b/X`` line (both halves are equal under --no-renames)."""
    rest = line[len("diff --git ") :].rstrip("\n")
    if rest.startswith('"'):
        first = _unquote(rest)
        if first is None:
            return None
        a, tail = first
        second = _unquote(tail.lstrip(" ")) if tail.lstrip(" ").startswith('"') else None
        b = second[0] if second else tail.lstrip(" ")
        if not a.startswith("a/") or b != "b/" + a[2:]:
            return None
        return a[2:]
    if (len(rest) - 5) % 2 or len(rest) < 5:
        return None
    n = (len(rest) - 5) // 2
    x = rest[2 : 2 + n]
    if rest[:2] != "a/" or rest[2 + n : 5 + n] != " b/" or rest[5 + n :] != x or not x:
        return None
    return x


def _sections(text: str) -> list[tuple[str, str]] | None:
    """A patch as (path, section text) pairs, or None when a header does not parse."""
    if not text:
        return []
    marks = [m.start() for m in re.finditer(r"^diff --git ", text, re.M)]
    if not marks or marks[0] != 0:
        return None
    out = []
    for a, b in zip(marks, [*marks[1:], len(text)], strict=True):
        section = text[a:b]
        path = _header_path(section[: section.index("\n") + 1] if "\n" in section else section)
        if path is None:
            return None
        out.append((path, section))
    return out


def _u8(s: str) -> int:
    return len(s.encode("utf-8", "replace"))


def _finish(units: list[tuple[str, str]], test_paths: frozenset[str], withheld: int) -> _Diff:
    """Order (code before tests, each by path), apply the cap at file boundaries."""
    by_path: dict[str, list[str]] = {}
    for path, section in units:
        by_path.setdefault(path, []).append(section)
    ordered = sorted(by_path, key=lambda p: (p in test_paths, p))
    kept: list[str] = []
    used = 0
    cut = 0
    full = False
    for path in ordered:
        text = "".join(by_path[path])
        if full or used + _u8(text) > MAX_DIFF:
            full = True
            cut += 1
            continue
        kept.append(text)
        used += _u8(text)
    text = "".join(kept)
    if not text:
        return _Diff(None, None, 0, 0, withheld, cut)
    raw = text.encode("utf-8")
    return _Diff(text, hashlib.sha256(raw).hexdigest(), len(raw), len(kept), withheld, cut)


def _build_diff(
    repo: git.Repo,
    run: Callable[..., bytes],
    ref: str,
    tree: str,
    *,
    results_rel: str | None,
    test_paths: frozenset[str],
    artifacts: frozenset[str],
    commit_mode: bool,
    notes: list[str],
) -> _Diff:
    """The patch from ``ref`` to ``tree``, with every withholding rule applied."""
    spec = [f":(exclude,top,literal){results_rel}"] if results_rel else []
    raw = run(
        "diff-tree",
        "-r",
        "--raw",
        "-z",
        "--no-renames",
        "--no-abbrev",
        ref,
        tree,
        *(["--", *spec] if spec else []),
    ).split(b"\0")
    entries = []  # (old mode, new mode, old sha, new sha, status, path)
    for meta, path in zip(raw[0::2], raw[1::2], strict=False):
        f = meta.lstrip(b":").decode("ascii", "replace").split(" ")
        if len(f) >= 5:
            entries.append((f[0], f[1], f[2], f[3], f[4][:1], git._text(path)))
    if commit_mode:  # a committed run artifact is not part of the change either
        entries = [
            e for e in entries if not (e[4] == "A" and (is_artifact(e[5]) or e[5] in artifacts))
        ]
    if not entries:
        return _NO_DIFF

    zeros = {"0" * len(e[3]) for e in entries}
    wanted = sorted(
        {
            sha
            for e in entries
            for mode, sha in ((e[0], e[2]), (e[1], e[3]))
            if sha not in zeros and mode != git.MODE_GITLINK
        }
    )
    size: dict[str, int | None] = {}
    if wanted:
        out = run("cat-file", "--batch-check", input=git._bytes("\n".join(wanted) + "\n"))
        for line in git._text(out).splitlines():
            parts = line.split()
            if len(parts) == 3 and parts[1] != "missing":
                size[parts[0]] = int(parts[2])
            elif parts:
                size[parts[0]] = None  # missing: a large file kept out of the temporary store

    withheld = 0
    eligible: list[tuple] = []
    for e in entries:
        path = e[5]
        try:
            path.encode("utf-8")
        except UnicodeEncodeError:
            withheld += 1  # a path that is not text cannot be matched in the patch
            continue
        if denied(path):
            withheld += 1
            continue
        sizes = [size.get(sha, 0) for mode, sha in ((e[0], e[2]), (e[1], e[3])) if sha not in zeros]
        if any(s is None or s > MAX_DIFF for s in sizes):
            withheld += 1
            continue
        eligible.append(e)
    if len(eligible) > MAX_DIFF_FILES:
        notes.append(f"the change touches more than {MAX_DIFF_FILES} files: no diff is stored")
        return replace(_NO_DIFF, withheld=withheld)

    units: list[tuple[str, str]] = []
    expected: Counter = Counter()
    for chunk in _chunks(eligible):
        exp = Counter({e[5]: 2 if e[4] == "T" else 1 for e in chunk})
        patch = run(
            "diff-tree",
            "-p",
            "-r",
            "--no-renames",
            "--no-color",
            "--no-ext-diff",
            "--no-textconv",
            "--src-prefix=a/",
            "--dst-prefix=b/",
            ref,
            tree,
            "--",
            *(f":(top,literal){e[5]}" for e in chunk),
        ).decode("utf-8", "replace")
        secs = _sections(patch)
        if secs is None or Counter(p for p, _ in secs) != exp:
            notes.append("the patch did not match the list of changed files: no diff is stored")
            return replace(_NO_DIFF, withheld=withheld)
        units.extend(secs)
        expected.update(exp)

    kept: list[tuple[str, str]] = []
    bad: set[str] = set()
    for path, section in units:
        if _u8(section) > MAX_DIFF or has_secret(section):
            bad.add(path)
    for path, section in units:
        if path not in bad:
            kept.append((path, section))
    withheld += len(bad)
    return _finish(kept, test_paths, withheld)


def _chunks(entries: list) -> Iterable[list]:
    chunk: list = []
    size = 0
    for e in entries:
        n = len(e[5].encode("utf-8", "replace")) + 24
        if chunk and (len(chunk) >= CHUNK_PATHS or size + n > CHUNK_ARGS):
            yield chunk
            chunk, size = [], 0
        chunk.append(e)
        size += n
    if chunk:
        yield chunk


def recheck_diff(text: str, test_paths: frozenset[str]) -> tuple[str | None, int, str | None]:
    """Apply the withholding rules again to a stored diff's text (a state file is untrusted):
    ``(new text, files withheld now, None)``, or ``(None, 0, the reason)`` for a diff that does not
    parse or is over the cap."""
    secs = _sections(text)
    if secs is None:
        return None, 0, "its diff does not parse"
    if _u8(text) > MAX_DIFF:
        return None, 0, "its diff is over the size cap"
    kept = []
    bad = set()
    for path, section in secs:
        if denied(path) or _u8(section) > MAX_DIFF or has_secret(section):
            bad.add(path)
    for path, section in secs:
        if path not in bad:
            kept.append((path, section))
    return "".join(s for _, s in kept), len(bad), None


# --- capture ----------------------------------------------------------------------------------
def _tests_map(config: Config, repo: git.Repo, rev: str | None, notes: list[str]) -> dict:
    if not config.tests:  # nothing is named: discovery is not run
        return {}
    found = discover(repo, config, rev=rev)
    if found.skipped_odd_paths:
        notes.append(f"{found.skipped_odd_paths} test path(s) with a newline were skipped")
    return {
        t.id: {"expensive": t.expensive, "members": [m.path for m in t.members]}
        for t in found.tests.values()
    }


def _test_paths(tests: Mapping[str, Mapping[str, Any]]) -> frozenset[str]:
    return frozenset(p for t in tests.values() for p in t["members"])


def base_of(repo: git.Repo, commit: str, target: str | None, notes: list[str]) -> str | None:
    """The merge base of ``commit`` and the target branch, or None with a note saying why."""
    if target is None:
        return None
    if git.is_shallow(repo):
        notes.append("history is shallow; base not recorded (fetch with fetch-depth: 0)")
        return None
    for ref in (f"refs/remotes/origin/{target}", f"refs/heads/{target}"):
        try:
            tip = git.resolve_commit(repo, ref)
        except (GitError, UsageError):
            continue
        try:
            base = git.merge_base(repo, commit, tip)
        except GitError:
            base = None
        if base is None:
            notes.append(f"{target} shares no history with the commit; base not recorded")
        return base
    notes.append("the target branch is not available locally; base not recorded")
    return None


def capture(
    repo: git.Repo,
    config: Config,
    *,
    results_rel: str | None,
    target: str | None = None,
    diff: bool = True,
    now: Callable[[], datetime] | None = None,
    timeout: float = 60,
    captured: str = "record",
    artifacts: Iterable[str] = (),
) -> RunState:
    """Fingerprint the working tree as it is, and the change from the base (or HEAD) to it.

    Writes nothing into the project's ``.git``: see the module text. ``results_rel`` is the
    results directory relative to the root (None when it lies outside), left out of the state;
    ``artifacts`` are repository-relative paths of run output (the JUnit files) left out too.
    """
    if repo.bare:
        raise UsageError("a bare repository has no working tree to capture")
    started = time.monotonic()
    dl = _Deadline(timeout)
    notes: list[str] = []
    rel = _norm_rel(results_rel) if results_rel else None
    arts = frozenset(_norm_rel(a) for a in artifacts)
    head_id = _head(repo, dl)
    base = base_of(repo, head_id, target, notes) if head_id else None
    sc = _Scratch(repo, dl)
    try:
        tree = _fingerprint(
            repo, sc, dl, results_rel=rel, artifacts=arts, head_id=head_id, notes=notes
        )
        head_tree = (
            git._text(
                git.run(repo.root, "rev-parse", f"{head_id}^{{tree}}", timeout=dl.left())
            ).strip()
            if head_id
            else git.empty_tree(repo)
        )
        tests = _tests_map(config, repo, None, notes)
        stored = _NO_DIFF
        if diff:
            ref = git.tree_of(repo, base) if base else head_tree
            stored = _build_diff(
                repo,
                lambda *a, **k: sc.git(*a, attrs=True, **k),
                ref,
                tree,
                results_rel=rel,
                test_paths=_test_paths(tests),
                artifacts=arts,
                commit_mode=False,
                notes=notes,
            )
        rid = repo_id(repo)
    finally:
        sc.close()
    return RunState(
        commit=head_id,
        base=base,
        target=target,
        against="base" if base else "head",
        fingerprint=tree,
        dirty=tree != head_tree,
        captured=captured,
        tests=tests,
        diff=stored.text,
        diff_hash=stored.hash,
        bytes=stored.bytes,
        files=stored.files,
        withheld=stored.withheld,
        cut=stored.cut,
        created=_now_text(now),
        repo_id=rid,
        seconds=round(time.monotonic() - started, 3),
        notes=tuple(notes),
    )


def for_commit(
    repo: git.Repo,
    config: Config,
    commit: str,
    *,
    target: str | None = None,
    diff: bool = True,
    now: Callable[[], datetime] | None = None,
    timeout: float = 60,
    results_rel: str | None = None,
    artifacts: Iterable[str] = (),
) -> RunState:
    """The state of a commit with no working tree (CI): its tree is the fingerprint, and the
    change is ``base..commit`` under the same rules."""
    started = time.monotonic()
    dl = _Deadline(timeout)
    notes: list[str] = []
    commit_id = git.resolve_commit(repo, commit)
    tree = git.tree_of(repo, commit_id)
    base = base_of(repo, commit_id, target, notes)
    tests = _tests_map(config, repo, commit_id, notes)
    stored = _NO_DIFF
    if diff:
        ref = git.tree_of(repo, base) if base else tree
        if not base:
            notes.append("no base: the change of a commit with no working tree is empty")

        def run(*args: str, input: bytes | None = None) -> bytes:
            return git.run(repo.root, *args, input=input, timeout=dl.left())

        stored = _build_diff(
            repo,
            run,
            ref,
            tree,
            results_rel=_norm_rel(results_rel) if results_rel else None,
            test_paths=_test_paths(tests),
            artifacts=frozenset(_norm_rel(a) for a in artifacts),
            commit_mode=True,
            notes=notes,
        )
    return RunState(
        commit=commit_id,
        base=base,
        target=target,
        against="base" if base else "head",
        fingerprint=tree,
        dirty=False,
        captured="commit",
        tests=tests,
        diff=stored.text,
        diff_hash=stored.hash,
        bytes=stored.bytes,
        files=stored.files,
        withheld=stored.withheld,
        cut=stored.cut,
        created=_now_text(now),
        repo_id=repo_id(repo),
        seconds=round(time.monotonic() - started, 3),
        notes=tuple(notes),
    )


def refingerprint(
    repo: git.Repo,
    results_rel: str | None,
    timeout: float = 60,
    artifacts: Iterable[str] = (),
) -> str:
    """Only the fingerprint, by the same temporary-index method (used again at record time)."""
    dl = _Deadline(timeout)
    sc = _Scratch(repo, dl)
    try:
        return _fingerprint(
            repo,
            sc,
            dl,
            results_rel=_norm_rel(results_rel) if results_rel else None,
            artifacts=frozenset(_norm_rel(a) for a in artifacts),
            head_id=_head(repo, dl),
            notes=[],
        )
    finally:
        sc.close()


def reference_tree(repo: git.Repo, state: RunState) -> str:
    """The tree the change is measured against: the base's, else the state's commit's (the empty
    tree on an unborn HEAD)."""
    if state.base:
        return git.tree_of(repo, state.base)
    return git.tree_of(repo, state.commit) if state.commit else git.empty_tree(repo)


def new_test_check(repo: git.Repo, state: RunState) -> Callable[[str], bool | None]:
    """A function telling whether a test id's owner path is absent from the reference tree."""
    ref: list[str] = []

    def is_new(test_id: str) -> bool | None:
        if not test_id or "\n" in test_id or "\0" in test_id:
            return None
        try:
            if not ref:
                ref.append(reference_tree(repo, state))
            out = git.run(
                repo.root, "cat-file", "--batch-check", input=git._bytes(f"{ref[0]}:{test_id}\n")
            )
        except GitError:
            return None
        return git._text(out).strip().endswith(" missing")

    return is_new


# --- the state file ---------------------------------------------------------------------------
class StateError(ValueError):
    """A state file that is not acceptable; the message is the reason."""


def to_json(state: RunState) -> dict:
    return {
        "schema": SCHEMA,
        "repo_id": state.repo_id,
        "created": state.created,
        "captured": state.captured,
        "commit": state.commit,
        "base": state.base,
        "target": state.target,
        "against": state.against,
        "fingerprint": state.fingerprint,
        "dirty": state.dirty,
        "tests": {
            k: {"expensive": v["expensive"], "members": list(v["members"])}
            for k, v in state.tests.items()
        },
        "change": {
            "diff": state.diff,
            "hash": state.diff_hash,
            "bytes": state.bytes,
            "files": state.files,
            "withheld": state.withheld,
            "cut": state.cut,
        },
        "seconds": state.seconds,
        "notes": list(state.notes),
    }


def dumps(state: RunState) -> bytes:
    text = json.dumps(to_json(state), sort_keys=True, ensure_ascii=True, allow_nan=False)
    return (text + "\n").encode("ascii")


def _no_constant(name: str) -> Any:
    raise StateError(f"{name} is not allowed")


def _no_duplicates(pairs: list) -> dict:
    out: dict = {}
    for k, v in pairs:
        if k in out:
            raise StateError(f"duplicate key {k!r}")
        out[k] = v
    return out


_HEX = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
_SHA256 = re.compile(r"[0-9a-f]{64}")
_CREATED = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")
_TOP = {
    "schema", "repo_id", "created", "captured", "commit", "base", "target", "against",
    "fingerprint", "dirty", "tests", "change", "seconds", "notes",
}  # fmt: skip
_CHANGE = {"diff", "hash", "bytes", "files", "withheld", "cut"}


def _need(cond: bool, what: str) -> None:
    if not cond:
        raise StateError(what)


def _int(v: object, what: str, top: int = 10**9) -> int:
    _need(type(v) is int and 0 <= v <= top, f"`{what}` must be an integer of 0 or more")
    return v  # type: ignore[return-value]


def _hex_or_none(v: object, what: str) -> str | None:
    _need(
        v is None or (isinstance(v, str) and bool(_HEX.fullmatch(v))), f"`{what}` is not a hex id"
    )
    return v  # type: ignore[return-value]


def _rel_path(p: object, what: str) -> str:
    ok = isinstance(p, str) and 0 < len(p) <= MAX_PATH and "\0" not in p
    _need(ok, f"{what} must be a path")
    segs = p.split("/")  # type: ignore[union-attr]
    _need(
        not p.startswith("/") and all(s not in ("", ".", "..") for s in segs),
        f"{what} is not a clean relative path",
    )  # type: ignore[union-attr]
    return p  # type: ignore[return-value]


def from_json(raw: object) -> RunState:
    _need(isinstance(raw, dict), "the state is not an object")
    assert isinstance(raw, dict)
    _need(raw.get("schema") == SCHEMA, f"not a {SCHEMA} file")
    _need(set(raw) == _TOP, "the state has missing or unknown keys")
    _need(
        isinstance(raw["repo_id"], str) and bool(_SHA256.fullmatch(raw["repo_id"])), "bad `repo_id`"
    )
    created = raw["created"]
    _need(isinstance(created, str) and bool(_CREATED.fullmatch(created)), "bad `created`")
    try:
        _parse_time(created)
    except ValueError:
        raise StateError("bad `created`") from None
    _need(raw["captured"] in CAPTURED, "bad `captured`")
    _need(raw["against"] in AGAINST, "bad `against`")
    commit = _hex_or_none(raw["commit"], "commit")
    base = _hex_or_none(raw["base"], "base")
    fingerprint = raw["fingerprint"]
    _need(isinstance(fingerprint, str) and bool(_HEX.fullmatch(fingerprint)), "bad `fingerprint`")
    _need(type(raw["dirty"]) is bool, "bad `dirty`")
    target = raw["target"]
    _need(target is None or (isinstance(target, str) and 0 < len(target) <= 200), "bad `target`")
    _need(raw["against"] == ("base" if base else "head"), "`against` does not match `base`")
    seconds = raw["seconds"]
    _need(type(seconds) in (int, float) and 0 <= seconds < 1e7, "bad `seconds`")
    notes = raw["notes"]
    _need(
        isinstance(notes, list)
        and len(notes) <= MAX_NOTES
        and all(isinstance(n, str) and len(n) <= MAX_NOTE for n in notes),
        "bad `notes`",
    )
    tests_raw = raw["tests"]
    _need(isinstance(tests_raw, dict) and len(tests_raw) <= MAX_TESTS, "bad `tests`")
    tests: dict[str, dict] = {}
    for tid, entry in tests_raw.items():
        _rel_path(tid, "a test id")
        _need(isinstance(entry, dict) and set(entry) == {"expensive", "members"}, "bad test entry")
        _need(type(entry["expensive"]) is bool, "bad `expensive`")
        members = entry["members"]
        _need(isinstance(members, list) and 0 < len(members) <= MAX_MEMBERS, "bad `members`")
        tests[tid] = {
            "expensive": entry["expensive"],
            "members": [_rel_path(m, "a member") for m in members],
        }
    change = raw["change"]
    _need(isinstance(change, dict) and set(change) == _CHANGE, "bad `change`")
    diff, dhash = change["diff"], change["hash"]
    nbytes, files = _int(change["bytes"], "bytes"), _int(change["files"], "files")
    withheld, cut = _int(change["withheld"], "withheld"), _int(change["cut"], "cut")
    if diff is None:
        _need(dhash is None and nbytes == 0 and files == 0, "an empty change has a hash or counts")
    else:
        _need(isinstance(diff, str) and bool(diff), "bad `diff`")
        try:
            data = diff.encode("utf-8")
        except UnicodeEncodeError:
            raise StateError("the diff is not UTF-8") from None
        _need(len(data) <= MAX_DIFF, "the diff is over the size cap")
        _need(
            isinstance(dhash, str) and hashlib.sha256(data).hexdigest() == dhash,
            "the diff does not match its hash",
        )
        _need(nbytes == len(data), "`bytes` does not match the diff")
        secs = _sections(diff)
        _need(secs is not None, "the diff does not parse")
        assert secs is not None
        _need(files == len({p for p, _ in secs}), "`files` does not match the diff")
    return RunState(
        commit=commit,
        base=base,
        target=target,
        against=raw["against"],
        fingerprint=fingerprint,
        dirty=raw["dirty"],
        captured=raw["captured"],
        tests=tests,
        diff=diff,
        diff_hash=dhash,
        bytes=nbytes,
        files=files,
        withheld=withheld,
        cut=cut,
        created=created,
        repo_id=raw["repo_id"],
        seconds=float(seconds),
        notes=tuple(notes),
    )


def read_state(path: Path | str) -> tuple[RunState | None, str | None]:
    """Read a state file as untrusted input: ``(state, None)`` or ``(None, the reason)``. It never
    raises for a bad file (a FIFO, a huge file, bad JSON, deep nesting, a mismatched hash)."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    except OSError as exc:
        return None, f"cannot read {path}: {exc.strerror or exc}"
    try:
        with os.fdopen(fd, "rb") as fh:
            if not stat.S_ISREG(os.fstat(fh.fileno()).st_mode):
                return None, f"{path} is not a regular file"
            data = fh.read(MAX_STATE_BYTES + 1)
    except OSError as exc:
        return None, f"cannot read {path}: {exc.strerror or exc}"
    if len(data) > MAX_STATE_BYTES:
        return None, f"the state file is larger than {MAX_STATE_BYTES} bytes"
    try:
        raw = json.loads(
            data.decode("utf-8"), parse_constant=_no_constant, object_pairs_hook=_no_duplicates
        )
        return from_json(raw), None
    except StateError as exc:
        return None, str(exc)
    except (RecursionError, ValueError, UnicodeError, OSError) as exc:
        return None, f"invalid state file ({type(exc).__name__})"


def check_out_path(path: Path | str, forbid: Iterable[Path | str] = ()) -> Path:
    """Refuse (a UsageError) a state file path inside any ``forbid`` directory or over a symlink
    or directory; returns the resolved parent directory."""
    target = Path(path)
    parent = Path(os.path.realpath(target.parent))
    for bad in forbid:
        root = Path(os.path.realpath(bad))
        if parent == root or root in parent.parents:
            raise UsageError(f"--out-state must be outside {root}: the state is not a project file")
    if target.is_symlink() or target.is_dir():
        raise UsageError(f"--out-state is a symlink or a directory: {target}")
    return parent


def write_state(path: Path | str, state: RunState, *, forbid: Iterable[Path | str] = ()) -> Path:
    """Write the state file atomically, mode 0600. Refused (a UsageError) inside any ``forbid``
    directory (the working tree, the results directory), over a symlink, or when it would be larger
    than ``record`` accepts."""
    data = dumps(state)
    if len(data) > MAX_STATE_BYTES:
        raise UsageError(
            f"the state would be {len(data)} bytes; `record` reads at most {MAX_STATE_BYTES}"
        )
    target = Path(path)
    parent = check_out_path(target, forbid)
    parent.mkdir(parents=True, exist_ok=True)
    final = parent / target.name
    fd, tmp = tempfile.mkstemp(dir=parent, prefix=target.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, final)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise
    return final


def check_state(
    repo: git.Repo, state: RunState, now: Callable[[], datetime] | None = None
) -> tuple[RunState | None, list[str]]:
    """Whether a state read from a file may be used for this repository now.

    Returns ``(state, notes)`` (the state possibly with files withheld that were kept at begin) or
    ``(None, [reason])``. The identity, age and clock checks are mix-up guards, not security; the
    diff is re-checked as untrusted text.
    """
    t = (now or (lambda: datetime.now(UTC)))()
    t = t.replace(tzinfo=UTC) if t.tzinfo is None else t.astimezone(UTC)
    age = (t - _parse_time(state.created)).total_seconds()
    if state.repo_id != repo_id(repo):
        return None, ["the state file is from another repository or worktree"]
    if age > MAX_AGE:
        return None, ["the state file is more than 24 hours old"]
    if age < -CLOCK_SLACK:
        return None, ["the state file is dated in the future"]
    for what, rev in (("commit", state.commit), ("base", state.base)):
        if rev is None:
            continue
        try:
            git.resolve_commit(repo, rev)
        except (GitError, UsageError):
            return None, [f"the state's {what} is not in this repository"]
    notes: list[str] = []
    if state.diff is not None:
        text, newly, why = recheck_diff(state.diff, _test_paths(state.tests))
        if why:
            return None, [f"the state file is not trusted: {why}"]
        if newly:
            notes.append("a file kept at begin was withheld at record")
            raw = (text or "").encode("utf-8")
            secs = _sections(text or "") or []
            state = replace(
                state,
                diff=text or None,
                diff_hash=hashlib.sha256(raw).hexdigest() if text else None,
                bytes=len(raw),
                files=len({p for p, _ in secs}),
                withheld=state.withheld + newly,
            )
    return state, notes


# --- the stored change ------------------------------------------------------------------------
def store_change(results_dir: Path | str, state: RunState) -> str | None:
    """Write ``<results_dir>/changes/<hash>.diff`` atomically (once: an identical file stays).
    Returns the hash, or None when the state holds no diff."""
    if state.diff is None or state.diff_hash is None:
        return None
    data = state.diff.encode("utf-8")
    if hashlib.sha256(data).hexdigest() != state.diff_hash:
        raise UsageError("the change does not match its hash")
    directory = Path(results_dir) / "changes"
    target = directory / f"{state.diff_hash}.diff"
    text, why = read_change(results_dir, state.diff_hash)
    if why is None:
        return state.diff_hash
    directory.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=directory, prefix=target.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, 0o644)
        os.replace(tmp, target)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise
    return state.diff_hash


def read_change(results_dir: Path | str, h: str) -> tuple[str | None, str | None]:
    """``(text, None)``, or ``(None, reason)`` with reason ``absent``, ``corrupt`` (the bytes do
    not hash to the name) or ``unreadable`` (not a regular file, or cannot be read)."""
    if not isinstance(h, str) or not _SHA256.fullmatch(h):
        return None, "absent"
    path = Path(results_dir) / "changes" / f"{h}.diff"
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    except FileNotFoundError:
        return None, "absent"
    except OSError:
        return None, "unreadable"
    try:
        with os.fdopen(fd, "rb") as fh:
            if not stat.S_ISREG(os.fstat(fh.fileno()).st_mode):
                return None, "unreadable"
            data = fh.read(MAX_DIFF + 1)
    except OSError:
        return None, "unreadable"
    if len(data) > MAX_DIFF or hashlib.sha256(data).hexdigest() != h:
        return None, "corrupt"
    try:
        return data.decode("utf-8"), None
    except UnicodeDecodeError:
        return None, "corrupt"


__all__ = [
    "RunState",
    "SECRET_PATTERNS",
    "StateError",
    "base_of",
    "capture",
    "check_out_path",
    "check_state",
    "denied",
    "for_commit",
    "has_secret",
    "new_test_check",
    "read_change",
    "read_state",
    "refingerprint",
    "repo_id",
    "store_change",
    "write_state",
]
