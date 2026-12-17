"""Results records, ``doodlebug.record/1``: one JSON file per CI run, listing the tests that failed.

A record holds the run's identity (a PR or branch key, a run id, the commit tested), its attempts
(CI re-runs of the same run) and one entry per test identity that failed or errored in any
attempt. This module defines the types, a validating reader, a deterministic atomic writer, the
merge of one attempt's executions into a record, and the one high-level call, :func:`record_run`.
It reads no JUnit and opens no cache; it never loads a model.

Every type keeps the keys it does not know in ``extra``, so a round trip preserves them at every
level. Writers are last-writer-wins: the recipe runs one ``record`` per CI run.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import math
import os
import re
import tempfile
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from doodlebug import __version__, git
from doodlebug import config as config_mod
from doodlebug.errors import (
    ConfigError,
    GitError,
    RecordError,
    UsageError,
)
from doodlebug.versions import RECORD_SCHEMA

OUTCOMES = ("failed", "error", "passed", "skipped")
FAILING = ("failed", "error")
TAGS = ("unknown", "real", "flaky", "broken_base", "infra")
SOURCES = ("junit", "library")

MAX_ENTRIES = 500
MAX_ATTEMPTS = 100
MAX_RESULTS = 50  # results one identity keeps in one attempt
MAX_BYTES = 32 * 1024 * 1024  # a record file bigger than this is refused on read
CAP_TEXT = 300  # id, class, case, file, suite, files
CAP_RUN_ID = 200  # run.id and a branch key
CAP_REASON = 200
CAP_URL = 2000
NAME_CAP = 80  # one part of a file name

_HEX_ID = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
_HEX_DIGEST = re.compile(r"[0-9a-f]{1,128}")
_CREATED = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")
_SCHEMA = re.compile(r"doodlebug\.record/(\d+)")
_UNSAFE = re.compile(r"[^a-z0-9._-]")
_CONTROL = re.compile(r"[\x00-\x20\x7f]")
ANY: Any = object()  # `select`: the argument was not given
_ANY = ANY


# --- types ----------------------------------------------------------------------------------
@dataclass(frozen=True)
class Execution:
    """One test execution in a run: a JUnit testcase element, or one of its retry children."""

    classname: str | None
    name: str
    file: str | None
    outcome: str  # one of OUTCOMES
    duration: float | None
    suite: str | None = None  # the nearest testsuite name; not identity, not stored


@dataclass(frozen=True)
class Counts:
    """An attempt's counts over the distinct identities in it; None for a library attempt."""

    cases: int | None = None
    passed: int | None = None
    failed: int | None = None
    errors: int | None = None
    skipped: int | None = None
    flaky: int | None = None
    unmapped: int | None = None
    truncated: int | None = None
    results_dropped: int = 0  # written only when non-zero
    extra: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Run:
    id: str
    url: str | None = None
    extra: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Attempt:
    n: int
    source: str
    tested_commit: str | None
    files: tuple[str, ...]
    digest: str | None
    counts: Counts
    extra: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Outcome:
    """One entry's results in one attempt, in execution order."""

    attempt: int
    results: tuple[str, ...]
    extra: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Entry:
    id: str | None
    class_: str | None
    case: str | None
    file: str | None
    expensive: bool | None
    outcomes: tuple[Outcome, ...]
    duration: float | None = None
    tag: str = "unknown"
    reason: str | None = None
    broken_by: str | None = None
    extra: Mapping[str, Any] = field(default_factory=dict)  # `verified` is derived, never stored


@dataclass(frozen=True)
class Record:
    created_by: str
    key: Mapping[str, Any]  # {"pr": n} or {"branch": name}
    run: Run
    commit: str
    tree: str | None
    target: str | None
    base: str | None
    created: str
    attempts: tuple[Attempt, ...] = ()
    tests: tuple[Entry, ...] = ()
    extra: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class AttemptResult:
    record: Record  # the same object when status is not "added"
    n: int
    counts: Counts
    status: str  # "added" | "noop" | "capped" (100 attempts, all green: not recorded)
    notes: tuple[str, ...]
    failing: bool  # some execution in the input failed or errored
    cases: int  # distinct identities in the input


Mapper = Callable[[Execution], "tuple[str | None, bool | None]"]


# --- small helpers --------------------------------------------------------------------------
def _printable(s: str, cap: int | None = None) -> str:
    """Make text printable for JSON (as ``engine._json_text`` does), cut with an ellipsis."""
    s = s.encode("utf-8", "backslashreplace").decode("utf-8")
    if cap is not None and len(s) > cap:
        s = s[: cap - 1] + "…"
    return s


def _ident(s: str | None, cap: int = CAP_TEXT) -> str | None:
    if s is None:
        return None
    s = _printable(s, cap)
    return s or None


def _is_int(x: object) -> bool:
    return type(x) is int


def _is_str(x: object) -> bool:
    if not isinstance(x, str):
        return False
    try:
        x.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _known_duration(d: object) -> float | None:
    if isinstance(d, bool) or not isinstance(d, int | float):
        return None
    d = float(d)
    return d if math.isfinite(d) and d >= 0 else None


def _now_text(now: Callable[[], datetime] | None) -> str:
    t = (now or (lambda: datetime.now(UTC)))()
    t = t.replace(tzinfo=UTC) if t.tzinfo is None else t.astimezone(UTC)
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def _url_problem(url: object) -> str | None:
    if url is None:
        return None
    if not _is_str(url) or not url:
        return "run url must be a string or null"
    if len(url) > CAP_URL:
        return f"run url is longer than {CAP_URL} characters"
    if _CONTROL.search(url):
        return "run url must not contain spaces or control characters"
    try:
        parts = urlsplit(url)
        host = parts.hostname
    except ValueError as exc:
        return f"run url is not a valid URL ({exc})"
    if parts.scheme not in ("http", "https") or not host:
        return "run url must be an http or https URL"
    if "@" in parts.netloc:
        return "run url must not contain user information"
    return None


def _target_problem(target: object) -> str | None:
    if target is None:
        return None
    if not _is_str(target) or not target:
        return "target must be a non-empty string or null"
    if target.startswith("-"):
        return "target must not start with `-`"
    if any(c in target for c in "\n\r\0:^~") or ".." in target or _CONTROL.search(target):
        return "target must be a branch name: no control characters, `..`, `:`, `^` or `~`"
    return None


def _created_problem(created: object) -> str | None:
    if not _is_str(created) or not _CREATED.fullmatch(created):
        return "created must be a UTC time like 2026-01-02T03:04:05Z"
    try:
        datetime.strptime(created, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return "created is not a valid time"
    return None


# --- keys and file names --------------------------------------------------------------------
def parse_key(text: str) -> dict:
    """``pr:123`` or ``branch:NAME`` as the record's key object."""
    kind, sep, value = str(text).partition(":")
    if sep and kind == "pr":
        if not re.fullmatch(r"[0-9]{1,12}", value) or int(value) < 1:
            raise UsageError(f"bad key {text!r}: a pull request number is a positive integer")
        return {"pr": int(value)}
    if sep and kind == "branch":
        name = _printable(value, CAP_RUN_ID)
        if not name.strip() or "\n" in name or "\0" in name:
            raise UsageError(f"bad key {text!r}: a branch name must not be empty")
        return {"branch": name}
    raise UsageError(f"bad key {text!r}: use pr:NUMBER or branch:NAME")


def _key_problem(key: object) -> str | None:
    if not isinstance(key, Mapping) or len(key) != 1:
        return "key must be exactly one of pr or branch"
    ((k, v),) = key.items()
    if k == "pr":
        return None if _is_int(v) and v >= 1 else "key.pr must be an integer of 1 or more"
    if k == "branch":
        if _is_str(v) and v and len(v) <= CAP_RUN_ID:
            return None
        return "key.branch must be a non-empty string"
    return "key must be exactly one of pr or branch"


def _safe_part(raw: str) -> str:
    safe = _UNSAFE.sub("-", raw.lower())
    if safe.startswith("."):
        safe = "-" + safe[1:]
    safe = safe[:NAME_CAP]
    if safe != raw:
        digest = hashlib.sha256(raw.encode("utf-8", "surrogatepass")).hexdigest()[:8]
        safe = f"{safe}-{digest}"
    return safe


def file_name(key: Mapping[str, Any], run_id: str | int) -> str:
    """``{key}-{run}.json``, each part made safe for any file system and made unique by a hash of
    the raw value when it had to change."""
    if "pr" in key:
        raw_key = f"pr-{key['pr']}"
    else:
        raw_key = f"branch-{key['branch']}"
    return f"{_safe_part(raw_key)}-{_safe_part(str(run_id))}.json"


# --- types to JSON and back -----------------------------------------------------------------
def _sorted_extra(extra: Mapping[str, Any]) -> dict:
    return {k: extra[k] for k in sorted(extra)}


def _obj(raw: object, where: str) -> dict:
    if not isinstance(raw, dict):
        raise RecordError(f"{where} must be an object")
    return raw


def _list(raw: object, where: str) -> list:
    if not isinstance(raw, list):
        raise RecordError(f"{where} must be a list")
    return raw


def _take(raw: dict, known: Sequence[str], where: str, optional: Sequence[str] = ()) -> dict:
    """The unknown keys of ``raw``; a missing required key is an error."""
    for k in known:
        if k not in raw and k not in optional:
            raise RecordError(f"{where} lacks `{k}`")
    return {k: v for k, v in raw.items() if k not in known}


_COUNT_KEYS = ("cases", "passed", "failed", "errors", "skipped", "flaky", "unmapped", "truncated")


def _counts_to_json(c: Counts) -> dict:
    out = {k: getattr(c, k) for k in _COUNT_KEYS}
    if c.results_dropped:
        out["results_dropped"] = c.results_dropped
    return {**out, **_sorted_extra(c.extra)}


def _counts_from_json(raw: object) -> Counts:
    raw = _obj(raw, "counts")
    extra = _take(raw, _COUNT_KEYS, "counts", optional=("results_dropped",))
    dropped = raw.get("results_dropped", 0)
    extra.pop("results_dropped", None)
    return Counts(*(raw[k] for k in _COUNT_KEYS), results_dropped=dropped, extra=extra)


def _run_to_json(r: Run) -> dict:
    return {"id": r.id, "url": r.url, **_sorted_extra(r.extra)}


def _attempt_to_json(a: Attempt) -> dict:
    return {
        "n": a.n,
        "source": a.source,
        "tested_commit": a.tested_commit,
        "files": list(a.files),
        "digest": a.digest,
        "counts": _counts_to_json(a.counts),
        **_sorted_extra(a.extra),
    }


_ATTEMPT_KEYS = ("n", "source", "tested_commit", "files", "digest", "counts")


def _attempt_from_json(raw: object) -> Attempt:
    raw = _obj(raw, "attempt")
    extra = _take(raw, _ATTEMPT_KEYS, "attempt")
    return Attempt(
        raw["n"],
        raw["source"],
        raw["tested_commit"],
        tuple(_list(raw["files"], "attempt files")),
        raw["digest"],
        _counts_from_json(raw["counts"]),
        extra,
    )


def _outcome_to_json(o: Outcome) -> dict:
    return {"attempt": o.attempt, "results": list(o.results), **_sorted_extra(o.extra)}


def _outcome_from_json(raw: object) -> Outcome:
    raw = _obj(raw, "outcome")
    extra = _take(raw, ("attempt", "results"), "outcome")
    return Outcome(raw["attempt"], tuple(_list(raw["results"], "outcome results")), extra)


def verified(entry: Entry) -> bool | None:
    """True for a ``flaky`` entry with a pass and a failure in its results across all attempts;
    false for ``flaky`` without; null for any other tag."""
    if entry.tag != "flaky":
        return None
    results = {r for o in entry.outcomes for r in o.results}
    return "passed" in results and bool(results & set(FAILING))


def entry_to_json(e: Entry) -> dict:
    d = round(e.duration, 3) if e.duration is not None else None
    return {
        "id": e.id,
        "class": e.class_,
        "case": e.case,
        "file": e.file,
        "expensive": e.expensive,
        "outcomes": [_outcome_to_json(o) for o in e.outcomes],
        "duration": d,
        "tag": e.tag,
        "reason": e.reason,
        "verified": verified(e),
        "broken_by": e.broken_by,
        **_sorted_extra(e.extra),
    }


_ENTRY_KEYS = (
    "id",
    "class",
    "case",
    "file",
    "expensive",
    "outcomes",
    "duration",
    "tag",
    "reason",
    "verified",
    "broken_by",
)


def _entry_from_json(raw: object) -> Entry:
    raw = _obj(raw, "test entry")
    extra = _take(raw, _ENTRY_KEYS, "test entry")
    duration = raw["duration"]
    if isinstance(duration, int | float) and not isinstance(duration, bool):
        duration = float(duration)
    if raw["verified"] is not None and not isinstance(raw["verified"], bool):
        raise RecordError("`verified` must be true, false or null")
    return Entry(
        raw["id"],
        raw["class"],
        raw["case"],
        raw["file"],
        raw["expensive"],
        tuple(_outcome_from_json(o) for o in _list(raw["outcomes"], "outcomes")),
        duration,
        raw["tag"],
        raw["reason"],
        raw["broken_by"],
        extra,
    )


def _sort_key(e: Entry) -> tuple:
    return tuple((v is not None, v or "") for v in (e.id, e.class_, e.case, e.file))


_TOP_KEYS = (
    "schema",
    "created_by",
    "key",
    "run",
    "commit",
    "tree",
    "target",
    "base",
    "created",
    "attempts",
    "tests",
)


def to_json(rec: Record) -> dict:
    return {
        "schema": RECORD_SCHEMA,
        "created_by": rec.created_by,
        "key": dict(rec.key),
        "run": _run_to_json(rec.run),
        "commit": rec.commit,
        "tree": rec.tree,
        "target": rec.target,
        "base": rec.base,
        "created": rec.created,
        "attempts": [_attempt_to_json(a) for a in rec.attempts],
        "tests": [entry_to_json(e) for e in sorted(rec.tests, key=_sort_key)],
        **_sorted_extra(rec.extra),
    }


def from_json(raw: object) -> Record:
    raw = _obj(raw, "the record")
    schema = raw.get("schema")
    m = _SCHEMA.fullmatch(schema) if isinstance(schema, str) else None
    if not m:
        raise RecordError(f"not a doodlebug record (schema {schema!r})")
    if int(m.group(1)) > 1:
        raise RecordError(
            f"record schema {schema} was written by a newer doodlebug; "
            f"this one reads {RECORD_SCHEMA}"
        )
    if int(m.group(1)) < 1:
        raise RecordError(f"unsupported record schema {schema!r}")
    extra = _take(raw, _TOP_KEYS, "the record")
    run = _obj(raw["run"], "run")
    run_extra = _take(run, ("id", "url"), "run")
    rec = Record(
        raw["created_by"],
        _obj(raw["key"], "key"),
        Run(run["id"], run["url"], run_extra),
        raw["commit"],
        raw["tree"],
        raw["target"],
        raw["base"],
        raw["created"],
        tuple(_attempt_from_json(a) for a in _list(raw["attempts"], "attempts")),
        tuple(_entry_from_json(e) for e in _list(raw["tests"], "tests")),
        extra,
    )
    validate(rec)
    return rec


# --- validation (one validator for read and dumps) -------------------------------------------
def _hex_or_none(v: object, what: str) -> None:
    if v is not None and not (_is_str(v) and _HEX_ID.fullmatch(v)):
        raise RecordError(f"{what} must be 40 or 64 lowercase hex characters or null")


def _text_or_none(v: object, what: str, cap: int, *, line: bool = False) -> None:
    if v is None:
        return
    if not _is_str(v) or not v:
        raise RecordError(f"{what} must be a non-empty string or null")
    if len(v) > cap:
        raise RecordError(f"{what} is longer than {cap} characters")
    if line and ("\n" in v or "\r" in v):
        raise RecordError(f"{what} must be one line")


def _validate_counts(c: Counts, where: str) -> None:
    for k in _COUNT_KEYS:
        v = getattr(c, k)
        if v is not None and not (_is_int(v) and v >= 0):
            raise RecordError(f"{where} `{k}` must be an integer of 0 or more, or null")
    if not (_is_int(c.results_dropped) and c.results_dropped >= 0):
        raise RecordError(f"{where} `results_dropped` must be an integer of 0 or more")


def _validate_entry(e: Entry, attempts: set[int]) -> None:
    where = f"test entry {e.id or e.case or e.file!r}"
    _text_or_none(e.id, f"{where} id", CAP_TEXT)
    for name, v in (("class", e.class_), ("case", e.case), ("file", e.file)):
        _text_or_none(v, f"{where} {name}", CAP_TEXT)
    if e.case is None and e.file is None:
        raise RecordError(f"{where} needs a case or a file")
    if e.expensive is not None and not isinstance(e.expensive, bool):
        raise RecordError(f"{where} `expensive` must be true, false or null")
    if e.duration is not None and _known_duration(e.duration) is None:
        raise RecordError(f"{where} `duration` must be a finite number of 0 or more, or null")
    if e.tag not in TAGS:
        raise RecordError(f"{where} has an unknown tag {e.tag!r}")
    _text_or_none(e.reason, f"{where} reason", CAP_REASON, line=True)
    _hex_or_none(e.broken_by, f"{where} broken_by")
    if not e.outcomes:
        raise RecordError(f"{where} has no outcomes")
    last = 0
    for o in e.outcomes:
        if not _is_int(o.attempt) or o.attempt <= last:
            raise RecordError(
                f"{where}: outcome attempts must be integers in strictly increasing order"
            )
        last = o.attempt
        if o.attempt not in attempts:
            raise RecordError(f"{where} has outcomes for attempt {o.attempt}, which is not stored")
        if not o.results or len(o.results) > MAX_RESULTS:
            raise RecordError(f"{where}: attempt {o.attempt} needs 1 to {MAX_RESULTS} results")
        if any(r not in OUTCOMES for r in o.results):
            raise RecordError(f"{where}: unknown result in attempt {o.attempt}")


def validate(rec: Record) -> None:
    """Raise RecordError if ``rec`` could not be read back from its serialization."""
    for what, v in (
        ("created_by", rec.created_by),
        ("run id", rec.run.id),
    ):
        if not _is_str(v) or not v:
            raise RecordError(f"{what} must be a non-empty string")
    if len(rec.run.id) > CAP_RUN_ID:
        raise RecordError(f"run id is longer than {CAP_RUN_ID} characters")
    if (msg := _key_problem(rec.key)) or (msg := _url_problem(rec.run.url)):
        raise RecordError(msg)
    if not (_is_str(rec.commit) and _HEX_ID.fullmatch(rec.commit)):
        raise RecordError("commit must be 40 or 64 lowercase hex characters")
    _hex_or_none(rec.tree, "tree")
    _hex_or_none(rec.base, "base")
    if msg := _target_problem(rec.target):
        raise RecordError(msg)
    if msg := _created_problem(rec.created):
        raise RecordError(msg)
    if len(rec.attempts) > MAX_ATTEMPTS:
        raise RecordError(f"a record holds at most {MAX_ATTEMPTS} attempts")
    if len(rec.tests) > MAX_ENTRIES:
        raise RecordError(f"a record holds at most {MAX_ENTRIES} test entries")
    last = 0
    for a in rec.attempts:
        if not _is_int(a.n) or a.n < 1:
            raise RecordError("attempt `n` must be an integer of 1 or more")
        if a.n <= last:
            raise RecordError("attempts must be in strictly increasing order of `n`")
        last = a.n
        if a.source not in SOURCES:
            raise RecordError(f"attempt {a.n} has an unknown source {a.source!r}")
        _hex_or_none(a.tested_commit, f"attempt {a.n} tested_commit")
        if not all(_is_str(f) and f for f in a.files):
            raise RecordError(f"attempt {a.n} `files` must be non-empty strings")
        if a.digest is not None and not (_is_str(a.digest) and _HEX_DIGEST.fullmatch(a.digest)):
            raise RecordError(f"attempt {a.n} `digest` must be a hex string or null")
        _validate_counts(a.counts, f"attempt {a.n} counts")
    stored = {a.n for a in rec.attempts}
    seen = set()
    for e in rec.tests:
        _validate_entry(e, stored)
        ident = (e.class_, e.case, e.file)
        if ident in seen:
            raise RecordError(f"duplicate test identity {ident!r}")
        seen.add(ident)


# --- reading and writing --------------------------------------------------------------------
def _no_constant(name: str) -> Any:
    raise RecordError(f"{name} is not allowed in a record")


def _no_duplicates(pairs: list) -> dict:
    out: dict = {}
    for k, v in pairs:
        if k in out:
            raise RecordError(f"duplicate key {k!r}")
        out[k] = v
    return out


def loads(data: bytes) -> Record:
    if data.startswith(b"\xef\xbb\xbf"):
        raise RecordError("the record starts with a byte order mark; it must be plain UTF-8")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise RecordError("the record is not UTF-8") from None
    try:
        raw = json.loads(text, parse_constant=_no_constant, object_pairs_hook=_no_duplicates)
    except json.JSONDecodeError as exc:
        raise RecordError(f"invalid JSON: {exc}") from None
    except (RecursionError, ValueError) as exc:
        if isinstance(exc, RecordError):
            raise
        raise RecordError(f"invalid JSON: {exc}") from None
    return from_json(raw)


def read(path: Path | str) -> Record:
    """Read and validate a record; every failure is a RecordError naming the file."""
    path = Path(path)
    try:
        with open(path, "rb") as fh:
            data = fh.read(MAX_BYTES + 1)
    except OSError as exc:
        raise RecordError(f"cannot read record {path}: {exc}") from None
    if len(data) > MAX_BYTES:
        raise RecordError(f"record {path} is larger than {MAX_BYTES} bytes")
    try:
        return loads(data)
    except RecordError as exc:
        raise RecordError(f"record {path}: {exc}") from None


def dumps(rec: Record) -> str:
    """The deterministic serialization; refuses a record that could not be read back."""
    validate(rec)
    try:
        text = json.dumps(to_json(rec), indent=2, ensure_ascii=False, allow_nan=False)
        text.encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise RecordError(f"the record cannot be serialized: {exc}") from None
    return text + "\n"


def write(rec: Record, path: Path | str) -> None:
    """Write atomically: a temp file in the same directory, fsynced, then renamed over ``path``."""
    path = Path(path)
    text = dumps(rec)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


# --- building -------------------------------------------------------------------------------
def new_record(
    *,
    key: Mapping[str, Any] | str,
    run_id: str | int,
    url: str | None = None,
    commit: str,
    tree: str | None = None,
    target: str | None = None,
    base: str | None = None,
    created: str | None = None,
    now: Callable[[], datetime] | None = None,
) -> Record:
    """A record with no attempts. Bad values are a UsageError."""
    key = parse_key(key) if isinstance(key, str) else dict(key)
    if msg := _key_problem(key):
        raise UsageError(msg)
    rid = _printable(str(run_id), CAP_RUN_ID)
    if not rid.strip():
        raise UsageError("the run id must not be empty")
    if url is not None:
        url = _printable(url, CAP_URL)
    target = _printable(target, CAP_RUN_ID) if target is not None else None
    created = created if created is not None else _now_text(now)
    for what, v in (("commit", commit), ("tree", tree), ("base", base)):
        if (v is None and what == "commit") or not (
            v is None or (isinstance(v, str) and _HEX_ID.fullmatch(v))
        ):
            raise UsageError(f"{what} must be 40 or 64 lowercase hex characters")
    for msg in (_url_problem(url), _target_problem(target), _created_problem(created)):
        if msg:
            raise UsageError(msg)
    return Record(
        created_by=f"doodlebug {__version__}",
        key=key,
        run=Run(rid, url),
        commit=commit,
        tree=tree,
        target=target,
        base=base,
        created=created,
    )


def select(
    rec: Record, *, id: Any = _ANY, class_: Any = _ANY, case: Any = _ANY, file: Any = _ANY
) -> tuple[Entry, ...]:
    """The entries whose given fields all equal the given values; ``None`` matches null, and an
    omitted argument matches anything."""
    want = {"id": id, "class_": class_, "case": case, "file": file}
    return tuple(
        e for e in rec.tests if all(v is _ANY or getattr(e, k) == v for k, v in want.items())
    )


CANDIDATES = 20  # identities listed when a tag selection fails


def _candidates(rec: Record, wanted: Sequence[Entry]) -> dict:
    shown = list(wanted) or list(rec.tests)
    return {
        "candidates": [
            {"id": e.id, "class": e.class_, "case": e.case, "file": e.file}
            for e in shown[:CANDIDATES]
        ],
        "total": len(shown),
    }


def tag(
    rec: Record,
    test: str | None,
    *,
    as_: str,
    reason: str | None = None,
    broken_by: str | None = None,
    class_: Any = ANY,
    case: Any = ANY,
    file: Any = ANY,
    notes: list[str] | None = None,
) -> tuple[Record, tuple[Entry, ...]]:
    """Set the tag of the entries whose ``id`` is ``test`` (``None``: the unmapped ones, which
    needs ``class_``, ``case`` or ``file`` and exactly one match), narrowed by the raw identity.

    ``reason`` None means omitted: it is kept when the tag does not change and cleared when it
    does. ``broken_by`` goes only with ``real``. Returns the new record and the tagged entries; a
    reason cut to the cap adds a line to ``notes``. Bad input is a UsageError; no match, or an
    ambiguous unmapped one, is a UsageError whose ``detail`` lists candidates.
    """
    if as_ not in TAGS:
        raise UsageError(f"bad tag {as_!r}: use one of {', '.join(TAGS)}")
    if as_ == "unknown" and (reason is not None or broken_by is not None):
        raise UsageError("--as unknown clears the reason and the commit: give neither")
    if broken_by is not None:
        if as_ != "real":
            raise UsageError("--broken-by goes only with --as real")
        broken_by = broken_by.strip().lower()
        if not _HEX_ID.fullmatch(broken_by):
            raise UsageError("--broken-by must be a commit id of 40 or 64 hex characters")
    if reason is not None:
        if "\n" in reason or "\r" in reason:
            raise UsageError("--reason must be one line")
        full = _printable(reason.strip())
        if not full:
            raise UsageError("--reason is empty: omit --reason, or use --as unknown to clear it")
        reason = _printable(full, CAP_REASON)
        if reason != full and notes is not None:
            notes.append(f"the reason was cut to {CAP_REASON} characters")
    if test is None and all(v is ANY for v in (class_, case, file)):
        raise UsageError("an unmapped test (-) needs at least one of --case, --class, --file")

    hits = select(rec, id=test, class_=class_, case=case, file=file)
    if test is None:
        pool = [e for e in rec.tests if e.id is None]
        if len(hits) != 1:
            what = "no unmapped test matches" if not hits else "several unmapped tests match"
            raise UsageError(what + ": name exactly one", detail=_candidates(rec, pool))
    elif not hits:
        pool = [e for e in rec.tests if e.id == test]
        raise UsageError(f"no test entry matches {test!r}", detail=_candidates(rec, pool))

    chosen = {id(e) for e in hits}
    out: list[Entry] = []
    changed: list[Entry] = []
    for e in rec.tests:
        if id(e) not in chosen:
            out.append(e)
            continue
        if as_ == "unknown":
            new_reason, new_by = None, None
        else:
            new_reason = reason if reason is not None else (e.reason if e.tag == as_ else None)
            if as_ != "real":
                new_by = None
            else:
                new_by = broken_by if broken_by is not None else e.broken_by
        e2 = replace(e, tag=as_, reason=new_reason, broken_by=new_by)
        out.append(e2)
        changed.append(e2)
    return replace(rec, tests=tuple(out)), tuple(changed)


def _identity(x: Execution) -> tuple[str | None, str | None, str | None]:
    return _ident(x.classname), _ident(x.name), _ident(x.file)


def add_attempt(
    rec: Record,
    executions: Iterable[Execution],
    *,
    n: int | None = None,
    source: str,
    files: Sequence[str] = (),
    digest: str | None = None,
    mapper: Mapper,
    tested_commit: str | None = None,
    counts: Counts | None = None,
) -> AttemptResult:
    """Merge one attempt's executions (in the order given) into ``rec``.

    ``mapper`` turns an Execution into ``(id | None, expensive | None)``; it runs once for each new
    distinct identity. A new identity becomes an entry only if it failed or errored in this
    attempt (up to 500 entries); an identity already stored gains this attempt's results, passes
    included. Returns the new record, or ``rec`` itself for a no-op.
    """
    if source not in SOURCES:
        raise ValueError(f"unknown attempt source {source!r}")
    execs = list(executions)
    for x in execs:
        if x.outcome not in OUTCOMES:
            raise ValueError(f"unknown execution outcome {x.outcome!r}")
    failing = any(x.outcome in FAILING for x in execs)

    # Which attempt number, or a no-op.
    by_n = {a.n: a for a in rec.attempts}
    largest = max(by_n, default=0)
    if n is not None:
        if not _is_int(n) or n < 1:
            raise UsageError("the attempt number must be an integer of 1 or more")
        if n in by_n:
            same = by_n[n]
            if digest is not None and same.digest == digest:
                return _noop(rec, same)
            raise RecordError(
                f"attempt {n} is already recorded with different input; "
                "record a re-run with a new attempt number"
            )
        if n < largest:
            raise RecordError(
                f"attempts must be recorded in order: attempt {n} comes after attempt {largest}"
            )
    else:
        if digest is not None:
            for a in rec.attempts:
                if a.digest == digest:
                    return _noop(rec, a)
        n = largest + 1

    if len(rec.attempts) >= MAX_ATTEMPTS:
        if failing:
            raise RecordError(f"a record holds at most {MAX_ATTEMPTS} attempts")
        note = f"the record already holds {MAX_ATTEMPTS} attempts; this all-green one was not added"
        return AttemptResult(rec, n, Counts(), "capped", (note,), False, 0)

    # Group executions by identity, in the order met.
    groups: dict[tuple, list[str]] = {}
    firsts: dict[tuple, Execution] = {}
    durations: dict[tuple, float | None] = {}
    for x in execs:
        ident = _identity(x)
        if ident[1] is None and ident[2] is None:
            raise ValueError("an execution needs a name or a file")
        if ident not in groups:
            groups[ident] = []
            durations[ident] = None
            firsts[ident] = replace(
                x,
                classname=ident[0],
                name=ident[1] or "",
                file=ident[2],
                suite=_ident(x.suite),
            )
        groups[ident].append(x.outcome)
        d = _known_duration(x.duration)
        if d is not None:
            durations[ident] = (durations[ident] or 0.0) + d

    existing = {(e.class_, e.case, e.file): e for e in rec.tests}
    updated: dict[tuple, Entry] = {}
    added: list[Entry] = []
    total = len(rec.tests)
    truncated = dropped = unmapped = 0
    passed = failed = errors = skipped = flaky = 0
    for ident, results in groups.items():
        final = results[-1]
        passed += final == "passed"
        failed += final == "failed"
        errors += final == "error"
        skipped += final == "skipped"
        flaky += final == "passed" and any(r in FAILING for r in results)
        kept = results[:MAX_RESULTS]
        dropped += len(results) - len(kept)
        outcome = Outcome(n, tuple(kept))
        d = durations[ident]
        old = existing.get(ident)
        if old is not None:
            unmapped += old.id is None
            total_d = (
                None if d is None and old.duration is None else (old.duration or 0.0) + (d or 0.0)
            )
            updated[ident] = replace(
                old,
                outcomes=(*old.outcomes, outcome),
                duration=round(total_d, 3) if total_d is not None else None,
            )
            continue
        mapped_id, expensive = mapper(firsts[ident])
        mapped_id = _ident(mapped_id)
        unmapped += mapped_id is None
        if not any(r in FAILING for r in results):
            continue
        if total >= MAX_ENTRIES:
            truncated += 1
            continue
        total += 1
        added.append(
            Entry(
                id=mapped_id,
                class_=ident[0],
                case=ident[1],
                file=ident[2],
                expensive=expensive,
                outcomes=(outcome,),
                duration=round(d, 3) if d is not None else None,
            )
        )

    if counts is None:
        if source == "library":
            counts = Counts()
        else:
            counts = Counts(
                len(groups), passed, failed, errors, skipped, flaky, unmapped, truncated, dropped
            )
    attempt = Attempt(
        n=n,
        source=source,
        tested_commit=tested_commit,
        files=tuple(_printable(f, CAP_TEXT) for f in files),
        digest=digest,
        counts=counts,
    )
    tests = sorted(
        [updated.get((e.class_, e.case, e.file), e) for e in rec.tests] + added, key=_sort_key
    )
    notes = []
    if truncated:
        notes.append(
            f"{truncated} failing test(s) were not recorded: a record holds at most "
            f"{MAX_ENTRIES} entries"
        )
    if dropped:
        notes.append(
            f"{dropped} result(s) were dropped: at most {MAX_RESULTS} per test per attempt"
        )
    new = replace(rec, attempts=(*rec.attempts, attempt), tests=tuple(tests))
    return AttemptResult(new, n, counts, "added", tuple(notes), failing, len(groups))


def _noop(rec: Record, attempt: Attempt) -> AttemptResult:
    note = f"already recorded as attempt {attempt.n}"
    return AttemptResult(rec, attempt.n, attempt.counts, "noop", (note,), False, 0)


# --- where files go -------------------------------------------------------------------------
def _contained(repo: git.Repo, path: Path) -> None:
    """The resolved path lies inside the working tree, outside ``.git`` and the git directory."""
    root = repo.root.resolve()
    where = "[results] dir"
    resolved = path.resolve(strict=False)
    try:
        rel = resolved.relative_to(root)
    except ValueError:
        raise ConfigError(f"{where} resolves outside the repository: {resolved}") from None
    if not rel.parts:
        raise ConfigError(f"{where} must name a directory below the repository root")
    if rel.parts[0].lower() == ".git" or resolved == git.git_dir(repo).resolve():
        raise ConfigError(f"{where} must not be inside the .git directory")
    gitdir = git.git_dir(repo).resolve()
    if gitdir in resolved.parents:
        raise ConfigError(f"{where} must not be inside the git directory")


def results_dir(repo: git.Repo, config: config_mod.Config, out: Path | str | None) -> Path:
    """``out`` when given (anywhere), else ``[results] dir``, else ``<root>/.doodlebug/results``."""
    if out is not None:
        out = Path(out)
        if out.exists() and not out.is_dir():
            raise UsageError(f"--out is an existing file, not a directory: {out}")
        return out
    if repo.bare:
        raise ConfigError("a bare repository has no working tree: pass --out DIR")
    rel = config.results_dir or ".doodlebug/results"
    path = repo.root / rel
    _contained(repo, path)
    return path


# --- the high-level call --------------------------------------------------------------------
def _resolve(repo: git.Repo, rev: str, what: str) -> str:
    try:
        return git.resolve_commit(repo, rev)
    except GitError as exc:  # includes NotAvailableOffline
        raise RecordError(
            f"cannot resolve the {what} {rev!r}: {exc}. The commit must exist locally: fetch it "
            "(`git fetch`, or `fetch-depth: 0` in CI); a depth-1 pull request checkout holds only "
            "the merge commit, so pass the PR head as --commit"
        ) from None


def _base_of(repo: git.Repo, commit: str, target: str | None, notes: list[str]) -> str | None:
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


def record_run(
    executions: Iterable[Execution],
    *,
    repo: git.Repo,
    config: config_mod.Config | None = None,
    config_path: Path | str | None = None,
    key: Mapping[str, Any] | str,
    run_id: str | int,
    url: str | None = None,
    attempt: int | None = None,
    commit: str = "HEAD",
    tested_commit: str | None = None,
    target: str | None = None,
    out: Path | str | None = None,
    source: str = "junit",
    files: Sequence[str] = (),
    digest: str | None = None,
    mapper: Mapper,
    now: Callable[[], datetime] | None = None,
    created: str | None = None,
    notes: Sequence[str] = (),
) -> dict:
    """Open or create the run's record file, merge an attempt, write or skip, and summarize.

    ``config`` None means: load the project config through ``config_path`` (unless ``out`` is
    given, when none is needed). Offline: git is read, nothing is fetched.
    """
    key = parse_key(key) if isinstance(key, str) else dict(key)
    if msg := _key_problem(key):
        raise UsageError(msg)
    rid = _printable(str(run_id), CAP_RUN_ID)
    if not rid.strip():
        raise UsageError("the run id must not be empty")
    if (target := _printable(target, CAP_RUN_ID) if target is not None else None) is not None and (
        msg := _target_problem(target)
    ):
        raise UsageError(msg)
    if config is None:
        config = (
            config_mod.Config()
            if out is not None
            else config_mod.load(config_mod.locate(repo, config_path))
        )
    out_notes = list(notes)
    directory = results_dir(repo, config, out)
    path = directory / file_name(key, rid)
    existing = None
    if path.exists() or path.is_symlink():
        if not path.is_file():
            raise RecordError(f"{path} exists and is not a file")
        existing = read(path)
    commit_id = _resolve(repo, commit, "commit")
    tested_id = _resolve(repo, tested_commit, "tested commit") if tested_commit else None

    if existing is None:
        try:
            tree = git.tree_of(repo, commit_id)
        except GitError as exc:
            raise RecordError(f"cannot read the tree of {commit_id}: {exc}") from None
        base = _base_of(repo, commit_id, target, out_notes)
        rec = new_record(
            key=key,
            run_id=rid,
            url=url,
            commit=commit_id,
            tree=tree,
            target=target,
            base=base,
            created=created,
            now=now,
        )
    else:
        rec = existing
        if dict(rec.key) != key:
            raise RecordError(f"{path} holds key {dict(rec.key)}, not the requested {key}")
        if rec.run.id != rid:
            raise RecordError(f"{path} holds run id {rec.run.id!r}, not the requested {rid!r}")
        if rec.commit != commit_id:
            raise RecordError(
                f"{path} was recorded for commit {rec.commit}, not the requested {commit_id}"
            )

    execs = list(executions)
    result = add_attempt(
        rec,
        execs,
        n=attempt,
        source=source,
        files=files,
        digest=digest,
        mapper=mapper,
        tested_commit=tested_id,
    )
    out_notes.extend(result.notes)
    write_it = result.status == "added"
    if write_it and existing is None and not result.failing:
        write_it = False
        out_notes.append(
            "no test cases in the input"
            if not execs
            else ("every test passed on its first run; nothing to record")
        )
    if write_it:
        directory.mkdir(parents=True, exist_ok=True)
        if out is None:
            _contained(repo, directory)
        write(result.record, path)
    return {
        "schema": RECORD_SCHEMA,
        "path": str(path),
        "written": write_it,
        "attempt": result.n,
        "counts": _counts_to_json(result.counts),
        "notes": out_notes,
        "entries": len(result.record.tests) if write_it or existing else 0,
    }


__all__ = [
    "AttemptResult",
    "Attempt",
    "Counts",
    "Entry",
    "Execution",
    "Outcome",
    "Record",
    "Run",
    "ANY",
    "add_attempt",
    "entry_to_json",
    "dumps",
    "file_name",
    "new_record",
    "parse_key",
    "read",
    "record_run",
    "results_dir",
    "select",
    "tag",
    "verified",
    "write",
]
