"""Find the tests a config names, in the working tree or in a commit (``--rev``).

Git evaluates the globs in both modes. A test is one file, its id the file's path; files whose path
is the owner's minus its final extension plus a listed sibling extension join it as members.
Working-tree files that differ from the index (and untracked ones) are hashed from disk without any
filter, so a cache key always names the bytes that were read.
"""

from __future__ import annotations

import os
import posixpath
import stat
from dataclasses import dataclass, field

from doodlebug import git
from doodlebug.config import Config
from doodlebug.git import Entry, Repo


@dataclass
class Member:
    path: str
    blob: str
    source: str  # "git": read from the object store; "disk": read from the working tree


@dataclass
class FoundTest:
    id: str
    expensive: bool
    members: list[Member]  # the owner first, then its siblings in config order


@dataclass
class Discovery:
    tests: dict[str, FoundTest] = field(default_factory=dict)
    unmatched_globs: list[str] = field(default_factory=list)
    vanished: int = 0  # files that disappeared or could not be hashed between listing and hashing
    skipped_odd_paths: int = 0  # paths with a newline, which cannot be hashed in a batch


class _WorkTree:
    def __init__(self, repo: Repo):
        self.repo = repo
        self._state: tuple[set[str], set[str]] | None = None
        self._listing: dict[str, Entry] | None = None

    def _changes(self) -> tuple[set[str], set[str]]:
        if self._state is None:
            self._state = git.diff_files(self.repo)
        return self._state

    def _tracked(self, records) -> dict[str, Entry]:
        changed, deleted = self._changes()
        found: dict[str, Entry] = {}
        for mode, sha, stage, path in records:
            if mode in (git.MODE_SYMLINK, git.MODE_GITLINK) or path in deleted:
                continue
            disk = stage != 0 or path in changed  # unmerged paths are deduplicated by the dict
            found[path] = Entry(path, mode, None if disk else sha)
        return found

    def match(self, glob: str, excludes) -> dict[str, Entry]:
        found = self._tracked(git.ls_files_stage(self.repo, glob, excludes))
        for path in git.ls_files_others(self.repo, glob, excludes):
            found[path] = Entry(path, "100644", None)
        return found

    def listing(self) -> dict[str, Entry]:
        if self._listing is None:
            self._listing = self.match_all()
        return self._listing

    def match_all(self) -> dict[str, Entry]:
        found = self._tracked(git.ls_files_stage(self.repo, None))
        for path in git.ls_files_others(self.repo, None):
            found[path] = Entry(path, "100644", None)
        return found


class _Rev:
    def __init__(self, repo: Repo, rev: str):
        self.repo = repo
        self.tree = git.resolve_tree(repo, rev)
        self._listing: dict[str, Entry] | None = None

    def match(self, glob: str, excludes) -> dict[str, Entry]:
        return {e.path: e for e in git.diff_tree(self.repo, self.tree, glob, excludes)}

    def listing(self) -> dict[str, Entry]:
        if self._listing is None:
            self._listing = git.ls_tree(self.repo, self.tree)
        return self._listing


def discover(repo: Repo, config: Config, rev: str | None = None) -> Discovery:
    source = _Rev(repo, rev) if rev is not None else _WorkTree(repo)
    result = Discovery()

    owners: dict[str, tuple[Entry, bool, tuple[str, ...]]] = {}
    for entry in config.tests:
        matched: dict[str, Entry] = {}
        for glob in entry.paths:
            hits = source.match(glob, entry.exclude)
            if not hits:
                result.unmatched_globs.append(glob)
            matched.update(hits)
        for path, e in matched.items():
            prev = owners.get(path)
            expensive = entry.expensive or (prev[1] if prev else False)
            siblings = tuple(dict.fromkeys((prev[2] if prev else ()) + entry.siblings))
            owners[path] = (e, expensive, siblings)

    # (owner path, sibling extension) -> sibling entry, by exact lookup in a full listing
    plan: dict[str, list[Entry]] = {}
    if any(sibs for _, _, sibs in owners.values()):
        listing = source.listing()
        for path, (_, _, sibs) in owners.items():
            stem = posixpath.splitext(path)[0]
            plan[path] = [listing[stem + ext] for ext in sibs if stem + ext in listing]

    disk_paths = {e.path for e, _, _ in owners.values() if e.sha is None}
    disk_paths |= {s.path for sibs in plan.values() for s in sibs if s.sha is None}
    hashes = _hash_from_disk(repo, disk_paths, result)

    def member(e: Entry) -> Member | None:
        if e.sha is not None:
            return Member(e.path, e.sha, "git")
        sha = hashes.get(e.path)
        return Member(e.path, sha, "disk") if sha else None

    for path in sorted(owners):
        e, expensive, _ = owners[path]
        owner = member(e)
        if owner is None:
            continue
        members = [owner] + [m for s in plan.get(path, []) if (m := member(s))]
        result.tests[path] = FoundTest(path, expensive, members)
    return result


def _hash_from_disk(repo: Repo, paths: set[str], result: Discovery) -> dict[str, str]:
    """Blob ids of working-tree files. Vanished, unreadable or non-regular files are dropped."""
    usable = []
    for path in sorted(paths):
        if "\n" in path:
            result.skipped_odd_paths += 1
            continue
        try:
            st = os.lstat(os.path.join(repo.root, path))
        except OSError:
            result.vanished += 1
            continue
        if stat.S_ISREG(st.st_mode):  # a symlink or directory is not a test
            usable.append(path)
    hashes = git.hash_files(repo, usable)
    result.vanished += sum(1 for v in hashes.values() if not v)
    return {p: h for p, h in hashes.items() if h}
