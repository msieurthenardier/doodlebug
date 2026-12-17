"""Read JUnit XML, which is untrusted CI output, into :class:`doodlebug.results.Execution` values.

The reader streams the file through ``pyexpat`` handlers and keeps no tree: only the attributes of
``testsuite`` and ``testcase`` elements (each cut to 1,000 characters in the handler) and the tags
of a testcase's result children. It never stores text (``system-out``, stack traces). A document
type declaration is refused, which also rules out entity declarations; the input's size, its
nesting depth and the number of executions are capped. Nothing in the input is executed or used as
a path.

Each ``testcase`` yields its executions in order: its ``flakyFailure``/``flakyError`` children
(earlier attempts), its own verdict, then its ``rerunFailure``/``rerunError`` children (later
attempts).
Where pytest-rerunfailures repeats a testcase without marking the earlier attempts, the suite's own
counters tell (see :func:`_emit`).
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import BinaryIO
from xml.parsers import expat

from doodlebug.errors import UsageError
from doodlebug.results import Execution

MAX_FILES = 500
MAX_FILE_BYTES = 256 * 1024 * 1024
MAX_TOTAL_BYTES = 1024 * 1024 * 1024
MAX_DEPTH = 64
MAX_EXECUTIONS = 250_000
CAP_ATTR = 1000
CHUNK = 1024 * 1024

_FLAKY = {"flakyFailure": "failed", "flakyError": "error"}
_RERUN = {"rerunFailure": "failed", "rerunError": "error"}
_RESULT_TAGS = frozenset(("failure", "error", "skipped", *_FLAKY, *_RERUN))


@dataclass
class Report:
    executions: list[Execution]
    files: list[str]  # base names, in the order given (duplicates dropped)
    digest: str
    notes: list[str] = field(default_factory=list)


class _Refused(Exception):
    """A handler's reason for refusing the document."""


def _cap(value: str | None) -> str | None:
    return None if value is None else value[:CAP_ATTR]


def _time(text: str | None) -> float | None:
    if not text:
        return None
    try:
        v = float(text)
    except ValueError:
        return None
    return v if math.isfinite(v) and v >= 0 else None


def _tests_attr(text: str | None) -> int | None:
    try:
        return int(text.strip()) if text else None
    except ValueError:
        return None


class _Reader:
    def __init__(self) -> None:
        self.executions: list[Execution] = []
        self.n_exec = 0
        self.nameless = 0
        self.repeats_kept = 0
        self.multi: set[tuple] = set()  # identities seen in more than one suite
        self._first_suite: dict[tuple, int] = {}
        self._suite_base = 0
        self._begin_file()

    # --- per file state -------------------------------------------------------------------
    def _begin_file(self) -> None:
        self.depth = 0
        # [name, file, tests attribute, testcases directly inside]; entry 0 holds orphan cases
        self.suites: list[list] = [[None, None, None, 0]]
        self.suite_stack: list[tuple[int, int]] = []  # (depth, index into suites)
        self.cases: list[tuple] = []
        self.case: tuple | None = None
        self.case_depth = 0
        self.children: list[tuple[str, str | None]] = []

    # --- expat handlers ---------------------------------------------------------------------
    def start(self, name: str, attrs: dict) -> None:
        d = self.depth = self.depth + 1
        if d > MAX_DEPTH:
            raise _Refused(f"elements are nested more than {MAX_DEPTH} levels deep")
        if d == 1 and name not in ("testsuites", "testsuite"):
            raise _Refused(f"not JUnit XML (root {name[:40]})")
        if self.case is not None:
            if d == self.case_depth + 1 and name in _RESULT_TAGS:
                self.children.append((name, _cap(attrs.get("time"))))
            return
        if name == "testsuite":
            self.suites.append(
                [
                    _cap(attrs.get("name")),
                    _cap(attrs.get("file")) or _cap(attrs.get("filepath")),
                    _cap(attrs.get("tests")),
                    0,
                ]
            )
            self.suite_stack.append((d, len(self.suites) - 1))
        elif name == "testcase":
            sid = self.suite_stack[-1][1] if self.suite_stack else 0
            self.suites[sid][3] += 1
            self.case = (
                sid,
                _cap(attrs.get("classname")),
                _cap(attrs.get("name")),
                _cap(attrs.get("file")),
                _cap(attrs.get("time")),
            )
            self.case_depth = d
            self.children = []

    def end(self, name: str) -> None:
        d = self.depth
        if self.case is not None:
            if d == self.case_depth:
                self._finish_case()
        elif self.suite_stack and self.suite_stack[-1][0] == d:
            self.suite_stack.pop()
        self.depth = d - 1

    def _finish_case(self) -> None:
        sid, classname, name, file, time = self.case  # type: ignore[misc]
        self.case = None
        if not name:
            self.nameless += 1
            return
        before: list[tuple[str, float | None]] = []
        after: list[tuple[str, float | None]] = []
        tags = set()
        for tag, t in self.children:
            if tag in _FLAKY:
                before.append((_FLAKY[tag], _time(t)))
            elif tag in _RERUN:
                after.append((_RERUN[tag], _time(t)))
            else:
                tags.add(tag)
        self.n_exec += 1 + len(before) + len(after)
        if self.n_exec > MAX_EXECUTIONS:
            raise _Refused(f"more than {MAX_EXECUTIONS:,} test executions in the input")
        verdict = (
            "error"
            if "error" in tags
            else "failed"
            if "failure" in tags
            else "skipped"
            if "skipped" in tags
            else "passed"
        )
        file = file or self.suites[sid][1]
        self.cases.append(
            (sid, classname or None, name, file or None, _time(time), before, verdict, after)
        )
        self.children = []

    @staticmethod
    def _refuse_doctype(*_args) -> None:
        raise _Refused("a document type declaration is not allowed")

    @staticmethod
    def _refuse_entity(*_args) -> int:
        raise _Refused("entities are not allowed")

    # --- one file ---------------------------------------------------------------------------
    def parse(self, label: str, stream: BinaryIO, budget: list[int]) -> str:
        """Feed ``stream`` through expat; returns the hex SHA-256 of the bytes read."""
        self._begin_file()
        parser = expat.ParserCreate()
        if hasattr(parser, "SetReparseDeferralEnabled"):
            parser.SetReparseDeferralEnabled(True)
        parser.StartElementHandler = self.start
        parser.EndElementHandler = self.end
        parser.StartDoctypeDeclHandler = self._refuse_doctype
        parser.EntityDeclHandler = self._refuse_entity
        parser.ExternalEntityRefHandler = self._refuse_entity
        sha = hashlib.sha256()
        size = 0
        try:
            while True:
                try:
                    chunk = stream.read(CHUNK)
                except OSError as exc:
                    raise UsageError(f"cannot read {label}: {exc.strerror or exc}") from None
                if not chunk:
                    break
                size += len(chunk)
                budget[0] += len(chunk)
                if size > MAX_FILE_BYTES:
                    raise UsageError(
                        f"{label} is over the limit of {MAX_FILE_BYTES // 2**20} MiB per file"
                    )
                if budget[0] > MAX_TOTAL_BYTES:
                    raise UsageError(
                        f"the input is over the limit of {MAX_TOTAL_BYTES // 2**30} GiB in all"
                    )
                sha.update(chunk)
                parser.Parse(chunk, False)
            parser.Parse(b"", True)
        except _Refused as exc:
            raise UsageError(f"{label}: {exc}") from None
        except expat.ExpatError as exc:
            raise UsageError(f"{label}: malformed XML ({exc})") from None
        except LookupError as exc:
            raise UsageError(f"{label}: unknown XML encoding ({exc})") from None
        except ValueError as exc:
            raise UsageError(f"{label}: cannot parse the XML ({exc})") from None
        self._emit()
        return sha.hexdigest()

    def _emit(self) -> None:
        """Turn the file's cases into executions, in document order."""
        suites, cases = self.suites, self.cases
        gated = set()
        for sid, s in enumerate(suites):
            tests = _tests_attr(s[2])
            if sid and tests is not None and tests < s[3]:
                gated.add(sid)
        last: dict[tuple, int] = {}
        for i, c in enumerate(cases):
            if c[0] in gated:
                last[(c[0], c[1], c[2], c[3])] = i
        seen: set[tuple] = set()
        base = self._suite_base
        out = self.executions
        for i, (sid, classname, name, file, time, before, verdict, after) in enumerate(cases):
            ident = (classname, name, file)
            suite = suites[sid][0] or None
            if sid in gated:
                if verdict == "passed" and last[(sid, classname, name, file)] != i:
                    verdict = "failed"  # an earlier attempt of a rerun test: no marker, it failed
            elif (sid, ident) in seen:
                self.repeats_kept += 1
            else:
                seen.add((sid, ident))
            first = self._first_suite.setdefault(ident, base + sid)
            if first != base + sid:
                self.multi.add(ident)
            for outcome, t in before:
                out.append(Execution(classname, name, file, outcome, t, suite))
            out.append(Execution(classname, name, file, verdict, time, suite))
            for outcome, t in after:
                out.append(Execution(classname, name, file, outcome, t, suite))
        self._suite_base += len(suites)


def digest_of(pairs: Sequence[tuple[str, str]]) -> str:
    """``sha256`` of the sorted ``[base name, sha256 hex of bytes]`` pairs as compact ASCII JSON."""
    text = json.dumps(sorted([n, h] for n, h in pairs), ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("ascii")).hexdigest()


def read(paths: Sequence[str], *, stdin: BinaryIO | None = None) -> Report:
    """Read the JUnit files (``-`` is standard input, at most once) into one :class:`Report`."""
    if len(paths) > MAX_FILES:
        raise UsageError(f"at most {MAX_FILES} input files per call (got {len(paths)})")
    if not paths:
        raise UsageError("no input files")
    if list(paths).count("-") > 1:
        raise UsageError("standard input (-) may be given only once")
    todo: list[tuple[str, str]] = []  # (path, base name)
    seen: set[str] = set()
    repeated = 0
    for p in paths:
        key = "-" if p == "-" else os.path.realpath(p)
        if key in seen:
            repeated += 1
            continue
        seen.add(key)
        todo.append((p, "stdin" if p == "-" else os.path.basename(p) or p))
    reader = _Reader()
    budget = [0]
    pairs: list[tuple[str, str]] = []
    for path, base in todo:
        if path == "-":
            pairs.append((base, reader.parse("stdin", stdin or sys.stdin.buffer, budget)))
            continue
        try:
            handle = open(path, "rb")  # noqa: SIM115 (closed below, error text differs)
        except OSError as exc:
            raise UsageError(f"cannot read {path}: {exc.strerror or exc}") from None
        with handle:
            pairs.append((base, reader.parse(path, handle, budget)))
    notes = []
    if repeated:
        notes.append(f"{repeated} input files were given more than once; each was read once")
    if reader.nameless:
        notes.append(f"{reader.nameless} testcases without a name were ignored")
    if reader.repeats_kept:
        notes.append(
            f"{reader.repeats_kept} repeated test cases kept as separate results "
            "(suite counters do not indicate retries)"
        )
    if reader.multi:
        notes.append(
            f"{len(reader.multi)} tests appeared in more than one suite; their results were "
            "merged (a result per suite, in document order)"
        )
    return Report(reader.executions, [b for _, b in todo], digest_of(pairs), notes)
