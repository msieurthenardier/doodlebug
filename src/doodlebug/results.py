"""Results records, ``doodlebug.record/2``: one JSON file per run, listing which tests ran and the
ones that failed. Version 1 files are still read and written back as version 1.

A record holds the run's identity (a PR, branch or commit key, a run id, the commit tested), its
attempts (re-runs of the same run, each with the ids that ran) and one entry per test identity
that failed or errored in any attempt. This module defines the types, a validating reader, a
deterministic atomic writer, the merge of one attempt's executions into a record, and the one
high-level call, :func:`record_run`. It reads no JUnit and opens no cache; it never loads a model.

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
import secrets
import stat
import sys
import tempfile
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, NamedTuple
from urllib.parse import urlsplit

from doodlebug import __version__, git, runstate
from doodlebug import change as change_mod
from doodlebug import config as config_mod
from doodlebug.errors import (
    ConfigError,
    GitError,
    RecordError,
    UsageError,
)
from doodlebug.versions import RECORD_MAJORS, RECORD_SCHEMA

OUTCOMES = ("failed", "error", "passed", "skipped")
FAILING = ("failed", "error")
TAGS = ("unknown", "real", "flaky", "broken_base", "infra")
SOURCES = ("junit", "library")
CAPTURED = runstate.CAPTURED  # when a state was captured: "begin", "record" or "commit"
AGAINST = runstate.AGAINST

# Size limits: see the table "The size limits" in docs/interface.md.
MAX_ENTRIES = 500
MAX_ATTEMPTS = 100
MAX_RESULTS = 50  # results one identity keeps in one attempt
MAX_BYTES = 32 * 1024 * 1024  # a record file bigger than this is refused on read
CAP_TEXT = 300  # id, class, case, file, suite, files
CAP_RUN_ID = 200  # run.id and a branch key
CAP_REASON = 200
CAP_URL = 2000
NAME_CAP = 80  # one part of a file name
MAX_RAN = 5000  # ids one attempt's `ran` lists (the rest are counted in `truncated`)
MAX_RAN_TOTAL = 50000  # ids (ran and skipped) stored across one record's attempts
TIERS = ("all", "expensive", "cheap")  # the `ran.tier` shorthands, in precedence order
# Most ids one attempt's `ran.tier_except` names: the tests a run left out of a tier it nearly
# ran whole. A count, not a ratio, so it bounds the record's bytes whatever the tier's size (100
# is about 18% of a 564-file tier, and far above the 4-7 measured).
MAX_EXCEPT = 100
assert MAX_EXCEPT <= MAX_RAN

# Size limits: see the table "The size limits" in docs/interface.md (their reasons and ties).
# The paths a record's trace lists, in bytes (each path plus one) (DD10): about the first 15 of
# sortie 31's 94 changed paths, which adds about 1.3 KB to a green record.
MAX_TRACE = 1024

MAX_LABEL = 64
MAX_SELECTION = 32
CAP_SELECTION_ARG = 200
_LABEL = re.compile(r"[A-Za-z0-9._:-][A-Za-z0-9._:/-]{0,63}")  # no leading /
_ABSOLUTE = re.compile(r"[/~\\]|[A-Za-z]:")
_TRUE = ("1", "true", "yes", "on")

_HEX_ID = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
_HEX_SHA256 = re.compile(r"[0-9a-f]{64}")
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
    """An attempt's counts over the distinct identities in it (null only in an older record)."""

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
    """``label`` says which run is which (`agent:developer`, `ci`); ``selection`` is the capped,
    scanned arguments that chose the tests (a hook-recorded run); both are optional."""

    id: str
    url: str | None = None
    label: str | None = None
    selection: tuple[str, ...] | None = None
    extra: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class TierExcept:
    """A near tier (version 2 ``ran``): the run was ``tier`` minus ``ids`` (sorted, unique)."""

    tier: str
    ids: tuple[str, ...]


@dataclass(frozen=True)
class Ran:
    """Which test ids ran in one attempt (version 2). ``tier`` names the whole of a tier (then
    ``ids`` is empty); ``count`` and ``hash`` always describe the full sorted list. ``complete``
    is True when every file listed ran whole (nothing deselected or unselected), None when that
    is not known; ``partial`` lists the test ids with at least one case left out. Only a complete
    attempt's ran ids count as passes in flake derivation.

    ``tier_except`` is the near form: the run was that tier minus those ids. Then ``tier`` is
    None, ``ids`` is empty and ``truncated`` equals ``count``, which a 0.2.0 reader takes as
    "this many ran, the names not kept". It is the last field because the others are positional
    in older callers; it follows ``extra`` and is written after ``partial``."""

    tier: str | None
    count: int
    hash: str
    ids: tuple[str, ...] = ()
    skipped: tuple[str, ...] = ()
    truncated: int = 0
    complete: bool | None = None
    partial: tuple[str, ...] = ()
    extra: Mapping[str, Any] = field(default_factory=dict)
    tier_except: TierExcept | None = None


@dataclass(frozen=True)
class Attempt:
    n: int
    source: str
    tested_commit: str | None
    files: tuple[str, ...]
    digest: str | None
    counts: Counts
    extra: Mapping[str, Any] = field(default_factory=dict)
    ran: Ran | None = None  # version 2 only
    fingerprint: str | None = None  # version 2: the tested state this attempt ran on
    changed: bool = (
        False  # version 2: the tree changed between begin and record (`changed_during_run`)
    )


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
    new: bool | None = None  # version 2: the owner path is absent from the reference tree


@dataclass(frozen=True)
class State:
    """The working-tree state the record's first attempt ran on (version 2)."""

    fingerprint: str
    dirty: bool
    captured: str  # "begin" | "record" | "commit"
    changed_during_run: bool = False
    record_fingerprint: str | None = (
        None  # the fingerprint taken again at record time, if it differs
    )
    extra: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Change:
    """The stored diff of the change a run tested (version 2); ``hash`` names
    ``changes/<hash>.diff``, and is None when no diff was stored."""

    hash: str | None
    bytes: int
    files: int  # files included in the diff
    withheld: int  # files kept out (a deny-listed name, over the size limit, or a secret)
    cut: int  # files dropped by the 64 KB cap
    against: str  # "base" | "head"
    # Optional fields written from 0.3.0 on (None in a change 0.2.0 stored):
    fingerprint: str | None = None  # the state the diff was taken from
    fill: str | None = None  # names the fill rules that chose the kept content
    manifest: str | None = None  # the hash of changes/<manifest>.json
    truncated: int | None = None  # files kept as a truncated patch
    withheld_by: Mapping[str, int] | None = None  # name, size, secret
    withheld_kinds: Mapping[str, int] | None = None  # source, test, other
    stored: str | None = None  # "over_budget": the key's budget kept the change out (DD9)
    excluded: int | None = None  # files `[results] exclude` left out (written only above 0)
    extra: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Trace:
    """A capped view of a change's manifest, for a record that stores no change (DD10)."""

    paths: tuple[str, ...]  # in the fill order, capped at MAX_TRACE bytes
    total: int  # the manifest's entries plus its `unlisted`
    unlisted: int  # total - len(paths)
    withheld: int  # files kept out of the change
    extra: Mapping[str, Any] = field(default_factory=dict)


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
    version: int = 2  # the schema's major version this record is written as
    state: State | None = None  # version 2 only
    change: Change | None = None  # version 2 only
    target_source: str | None = None  # "flag" | "config" | "inferred"; version 2, with a target
    trace: Trace | None = None  # version 2; only when `change` stores no manifest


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
Universe = Mapping[str, frozenset[str]]  # tier -> the test ids in it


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


def _utc_now(now: Callable[[], datetime] | None) -> datetime:
    t = (now or (lambda: datetime.now(UTC)))()
    return t.replace(tzinfo=UTC) if t.tzinfo is None else t.astimezone(UTC)


def _now_text(now: Callable[[], datetime] | None) -> str:
    return _utc_now(now).strftime("%Y-%m-%dT%H:%M:%SZ")


def schema_of(rec: Record) -> str:
    """The schema name a record is written under (``doodlebug.record/1`` or ``/2``)."""
    return f"doodlebug.record/{rec.version}"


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
    return git.branch_name_problem(target)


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
    """``pr:123``, ``branch:NAME`` or ``commit:SHA`` as the record's key object."""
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
    if sep and kind == "commit":
        if not _HEX_ID.fullmatch(value):
            raise UsageError(f"bad key {text!r}: a commit is 40 or 64 lowercase hex characters")
        return {"commit": value}
    raise UsageError(f"bad key {text!r}: use pr:NUMBER, branch:NAME or commit:SHA")


def _key_problem(key: object, version: int = 2) -> str | None:
    kinds = "pr or branch" if version < 2 else "pr, branch or commit"
    if not isinstance(key, Mapping) or len(key) != 1:
        return f"key must be exactly one of {kinds}"
    ((k, v),) = key.items()
    if k == "pr":
        return None if _is_int(v) and v >= 1 else "key.pr must be an integer of 1 or more"
    if k == "branch":
        if _is_str(v) and v and len(v) <= CAP_RUN_ID:
            return None
        return "key.branch must be a non-empty string"
    if k == "commit" and version >= 2:
        if _is_str(v) and _HEX_ID.fullmatch(v):
            return None
        return "key.commit must be 40 or 64 lowercase hex characters"
    return f"key must be exactly one of {kinds}"


def _safe_part(raw: str) -> str:
    safe = _UNSAFE.sub("-", raw.lower())
    if safe.startswith("."):
        safe = "-" + safe[1:]
    safe = safe[:NAME_CAP]
    if safe != raw:
        digest = hashlib.sha256(raw.encode("utf-8", "surrogatepass")).hexdigest()[:8]
        safe = f"{safe}-{digest}"
    return safe


def _key_part(key: Mapping[str, Any]) -> str:
    if "pr" in key:
        raw_key = f"pr-{key['pr']}"
    elif "commit" in key:
        raw_key = f"commit-{key['commit']}"
    else:
        raw_key = f"branch-{key['branch']}"
    return _safe_part(raw_key)


def file_name(key: Mapping[str, Any], run_id: str | int) -> str:
    """``{key}-{run}.json``, each part made safe for any file system and made unique by a hash of
    the raw value when it had to change."""
    return f"{_key_part(key)}-{_safe_part(str(run_id))}.json"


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
    return {
        "id": r.id,
        "url": r.url,
        "label": r.label,
        "selection": None if r.selection is None else list(r.selection),
        **_sorted_extra(r.extra),
    }


_RAN_KEYS = (
    "tier",
    "count",
    "hash",
    "ids",
    "skipped",
    "truncated",
    "complete",
    "partial",
    "tier_except",
)


def _ran_to_json(r: Ran) -> dict:
    out = {
        "tier": r.tier,
        "count": r.count,
        "hash": r.hash,
        "ids": list(r.ids),
        "skipped": list(r.skipped),
        "truncated": r.truncated,
        "complete": r.complete,
        "partial": list(r.partial),
    }
    if r.tier_except is not None:
        out["tier_except"] = {"tier": r.tier_except.tier, "ids": list(r.tier_except.ids)}
    return {**out, **_sorted_extra(r.extra)}


def _tier_except_from_json(raw: object) -> TierExcept:
    raw = _obj(raw, "ran tier_except")
    if _take(raw, ("tier", "ids"), "ran tier_except"):
        raise RecordError("ran tier_except has an unknown key")
    return TierExcept(raw["tier"], tuple(_list(raw["ids"], "ran tier_except ids")))


def _ran_from_json(raw: object) -> Ran:
    raw = _obj(raw, "ran")
    extra = _take(raw, _RAN_KEYS, "ran", optional=("complete", "partial", "tier_except"))
    return Ran(
        raw["tier"],
        raw["count"],
        raw["hash"],
        tuple(_list(raw["ids"], "ran ids")),
        tuple(_list(raw["skipped"], "ran skipped")),
        raw["truncated"],
        raw.get("complete"),
        tuple(_list(raw.get("partial", []), "ran partial")),
        extra=extra,
        tier_except=_tier_except_from_json(raw["tier_except"]) if "tier_except" in raw else None,
    )


def _attempt_to_json(a: Attempt, version: int = 2) -> dict:
    out = {
        "n": a.n,
        "source": a.source,
        "tested_commit": a.tested_commit,
        "files": list(a.files),
        "digest": a.digest,
        "counts": _counts_to_json(a.counts),
    }
    if a.ran is not None:
        out["ran"] = _ran_to_json(a.ran)
    if version >= 2:
        out["fingerprint"] = a.fingerprint
        out["changed"] = a.changed
    return {**out, **_sorted_extra(a.extra)}


_ATTEMPT_KEYS = (
    "n",
    "source",
    "tested_commit",
    "files",
    "digest",
    "counts",
    "ran",
    "fingerprint",
    "changed",
)


def _attempt_from_json(raw: object, version: int = 2) -> Attempt:
    raw = _obj(raw, "attempt")
    if version < 2 and ("fingerprint" in raw or "changed" in raw):
        raise RecordError("an attempt has `fingerprint` or `changed`, which version 1 cannot hold")
    extra = _take(raw, _ATTEMPT_KEYS, "attempt", optional=("ran", "fingerprint", "changed"))
    return Attempt(
        raw["n"],
        raw["source"],
        raw["tested_commit"],
        tuple(_list(raw["files"], "attempt files")),
        raw["digest"],
        _counts_from_json(raw["counts"]),
        extra,
        _ran_from_json(raw["ran"]) if "ran" in raw else None,
        raw.get("fingerprint"),
        raw.get("changed", False),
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


def entry_to_json(e: Entry, version: int = 2) -> dict:
    d = round(e.duration, 3) if e.duration is not None else None
    new = {"new": e.new} if version >= 2 else {}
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
        **new,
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
    "new",
)


def _entry_from_json(raw: object, version: int = 2) -> Entry:
    raw = _obj(raw, "test entry")
    if version < 2 and "new" in raw:
        raise RecordError("a test entry has `new`, which a version 1 record cannot hold")
    extra = _take(raw, _ENTRY_KEYS, "test entry", optional=("new",))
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
        raw.get("new"),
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
    "target_source",
    "base",
    "created",
    "attempts",
    "tests",
    "state",
    "change",
    "trace",
)


_TARGET_SOURCES = ("flag", "config", "inferred")
_STATE_KEYS = ("fingerprint", "dirty", "captured", "changed_during_run", "record_fingerprint")
_CHANGE_KEYS = ("hash", "bytes", "files", "withheld", "cut", "against")
# written after the legacy keys, in this order, each only when not None
_CHANGE_OPTIONAL = (
    "fingerprint",
    "fill",
    "manifest",
    "truncated",
    "withheld_by",
    "withheld_kinds",
    "stored",
    "excluded",
)


def state_to_json(s: State) -> dict:
    out = {k: getattr(s, k) for k in _STATE_KEYS}
    return {**out, **_sorted_extra(s.extra)}


def change_to_json(c: Change) -> dict:
    out = {k: getattr(c, k) for k in _CHANGE_KEYS}
    for k in _CHANGE_OPTIONAL:
        v = getattr(c, k)
        if v is not None:
            out[k] = dict(v) if isinstance(v, Mapping) else v
    return {**out, **_sorted_extra(c.extra)}


def _state_from_json(raw: object) -> State:
    raw = _obj(raw, "state")
    extra = _take(raw, _STATE_KEYS, "state")
    return State(*(raw[k] for k in _STATE_KEYS), extra=extra)


def _change_from_json(raw: object) -> Change:
    raw = _obj(raw, "change")
    extra = _take(raw, (*_CHANGE_KEYS, *_CHANGE_OPTIONAL), "change", optional=_CHANGE_OPTIONAL)
    return Change(
        *(raw[k] for k in _CHANGE_KEYS),
        **{k: raw.get(k) for k in _CHANGE_OPTIONAL},
        extra=extra,
    )


def _trace_to_json(t: Trace) -> dict:
    return {
        "paths": list(t.paths),
        "total": t.total,
        "unlisted": t.unlisted,
        "withheld": t.withheld,
        **_sorted_extra(t.extra),
    }


_TRACE_KEYS = ("paths", "total", "unlisted", "withheld")


def _trace_from_json(raw: object) -> Trace:
    raw = _obj(raw, "trace")
    extra = _take(raw, _TRACE_KEYS, "trace")
    return Trace(
        tuple(_list(raw["paths"], "trace paths")), *(raw[k] for k in _TRACE_KEYS[1:]), extra=extra
    )


def to_json(rec: Record) -> dict:
    v2 = (
        {
            "state": state_to_json(rec.state) if rec.state else None,
            "change": change_to_json(rec.change) if rec.change else None,
            **({"trace": _trace_to_json(rec.trace)} if rec.trace is not None else {}),
        }
        if rec.version >= 2
        else {}
    )
    return {
        "schema": schema_of(rec),
        "created_by": rec.created_by,
        "key": dict(rec.key),
        "run": _run_to_json(rec.run),
        "commit": rec.commit,
        "tree": rec.tree,
        "target": rec.target,
        **({"target_source": rec.target_source} if rec.target_source is not None else {}),
        "base": rec.base,
        "created": rec.created,
        "attempts": [_attempt_to_json(a, rec.version) for a in rec.attempts],
        "tests": [entry_to_json(e, rec.version) for e in sorted(rec.tests, key=_sort_key)],
        **v2,
        **_sorted_extra(rec.extra),
    }


def from_json(raw: object) -> Record:
    raw = _obj(raw, "the record")
    schema = raw.get("schema")
    m = _SCHEMA.fullmatch(schema) if isinstance(schema, str) else None
    if not m:
        raise RecordError(f"not a doodlebug record (schema {schema!r})")
    version = int(m.group(1))
    if version > max(RECORD_MAJORS):
        raise RecordError(
            f"record schema {schema} was written by a newer doodlebug; "
            f"this one reads up to {RECORD_SCHEMA}"
        )
    if version not in RECORD_MAJORS:
        raise RecordError(f"unsupported record schema {schema!r}")
    if version < 2 and (
        "state" in raw or "change" in raw or "target_source" in raw or "trace" in raw
    ):
        raise RecordError(
            "the record has `state` or `change`, which a version 1 record cannot hold"
        )
    extra = _take(
        raw, _TOP_KEYS, "the record", optional=("state", "change", "target_source", "trace")
    )
    run = _obj(raw["run"], "run")
    run_extra = _take(
        run, ("id", "url", "label", "selection"), "run", optional=("label", "selection")
    )
    selection = run.get("selection")
    if selection is not None:
        selection = tuple(_list(selection, "run selection"))
    rec = Record(
        raw["created_by"],
        _obj(raw["key"], "key"),
        Run(run["id"], run["url"], run.get("label"), selection, run_extra),
        raw["commit"],
        raw["tree"],
        raw["target"],
        raw["base"],
        raw["created"],
        tuple(_attempt_from_json(a, version) for a in _list(raw["attempts"], "attempts")),
        tuple(_entry_from_json(e, version) for e in _list(raw["tests"], "tests")),
        extra,
        version,
        _state_from_json(raw["state"]) if raw.get("state") is not None else None,
        _change_from_json(raw["change"]) if raw.get("change") is not None else None,
        raw.get("target_source"),
        _trace_from_json(raw["trace"]) if raw.get("trace") is not None else None,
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


def _sorted_unique_ids(ids: object, where: str) -> None:
    if not isinstance(ids, tuple):
        raise RecordError(f"{where} must be a list")
    if not all(_is_str(i) and i for i in ids):
        raise RecordError(f"{where} must be non-empty strings")
    if any(len(i) > CAP_TEXT for i in ids):
        raise RecordError(f"{where} holds an id longer than {CAP_TEXT} characters")
    if any(a >= b for a, b in zip(ids, ids[1:], strict=False)):
        raise RecordError(f"{where} must be sorted, with no duplicates")


def _validate_tier_except(r: Ran, where: str) -> None:
    """The near form: a tier minus a few ids. ``tier`` is null and ``truncated`` equals ``count``
    (what a 0.2.0 reader needs), and the exceptions did not run, so none is skipped. One may be
    partial: a file deselected whole never ran, and is listed as partial and left out alike."""
    te = r.tier_except
    if not isinstance(te, TierExcept):
        raise RecordError(f"{where} `tier_except` must be an object")
    if r.tier is not None:
        raise RecordError(f"{where} has a `tier` and a `tier_except`")
    if r.ids or r.truncated != r.count or r.count < 1:
        raise RecordError(f"{where} `tier_except` needs no `ids` and `truncated` equal to `count`")
    if not _is_str(te.tier) or te.tier not in TIERS:
        raise RecordError(f"{where} `tier_except` has an unknown tier {te.tier!r}")
    _sorted_unique_ids(te.ids, f"{where} tier_except ids")
    if not 1 <= len(te.ids) <= MAX_EXCEPT:
        raise RecordError(f"{where} `tier_except` names 1 to {MAX_EXCEPT} ids")
    if set(te.ids) & set(r.skipped):
        raise RecordError(f"{where} `tier_except` names an id that is also skipped")


def _validate_ran(r: object, where: str) -> int:
    """Raise RecordError for a bad ``ran``; return the ids it stores."""
    if not isinstance(r, Ran):
        raise RecordError(f"{where} must be an object")
    if r.tier is not None and r.tier not in TIERS:
        raise RecordError(f"{where} has an unknown tier {r.tier!r}")
    for name, v in (("count", r.count), ("truncated", r.truncated)):
        if not (_is_int(v) and v >= 0):
            raise RecordError(f"{where} `{name}` must be an integer of 0 or more")
    if not (_is_str(r.hash) and _HEX_SHA256.fullmatch(r.hash)):
        raise RecordError(f"{where} `hash` must be 64 lowercase hex characters")
    _sorted_unique_ids(r.ids, f"{where} ids")
    _sorted_unique_ids(r.skipped, f"{where} skipped")
    _sorted_unique_ids(r.partial, f"{where} partial")
    if r.complete is not None and not isinstance(r.complete, bool):
        raise RecordError(f"{where} `complete` must be true, false or null")
    if len(r.ids) > MAX_RAN or len(r.skipped) > MAX_RAN or len(r.partial) > MAX_RAN:
        raise RecordError(f"{where} lists more than {MAX_RAN} ids")
    if r.tier_except is not None:
        _validate_tier_except(r, where)
    elif r.tier is not None:
        if r.ids or r.truncated:
            raise RecordError(f"{where} names a tier, so `ids` must be empty and not truncated")
    elif r.count < len(r.ids) or r.truncated != r.count - len(r.ids):
        raise RecordError(f"{where} `count` does not match its ids and `truncated`")
    elif not r.truncated and not set(r.skipped) <= set(r.ids):
        raise RecordError(f"{where} `skipped` must be among its ids")
    return len(r.ids) + len(r.skipped) + len(r.partial)


def _validate_state(s: object) -> None:
    if not isinstance(s, State):
        raise RecordError("state must be an object")
    for what, v in (("fingerprint", s.fingerprint), ("record_fingerprint", s.record_fingerprint)):
        if v is None and what == "record_fingerprint":
            continue
        if not (_is_str(v) and _HEX_ID.fullmatch(v)):
            raise RecordError(f"state {what} must be 40 or 64 lowercase hex characters")
    if s.captured not in CAPTURED:
        raise RecordError(f"state has an unknown `captured` {s.captured!r}")
    for what, b in (("dirty", s.dirty), ("changed_during_run", s.changed_during_run)):
        if not isinstance(b, bool):
            raise RecordError(f"state {what} must be true or false")
    if s.changed_during_run != (s.record_fingerprint is not None):
        raise RecordError("state `record_fingerprint` is set exactly when `changed_during_run` is")


def _validate_trace(t: object) -> None:
    """Structural only: privacy is enforced when a trace is written, not on read, so a tightened
    deny list never makes a committed record unreadable."""
    if not isinstance(t, Trace):
        raise RecordError("trace must be an object")
    if not isinstance(t.paths, tuple) or not all(_is_str(p) and p for p in t.paths):
        raise RecordError("trace paths must be non-empty strings")
    if any(len(p) > CAP_TEXT for p in t.paths):
        raise RecordError(f"a trace path is longer than {CAP_TEXT} characters")
    if len(set(t.paths)) != len(t.paths):
        raise RecordError("trace paths must be unique")
    if sum(len(p.encode("utf-8", "replace")) + 1 for p in t.paths) > MAX_TRACE:
        raise RecordError(f"trace paths are more than {MAX_TRACE} bytes")
    for what in ("total", "unlisted", "withheld"):
        v = getattr(t, what)
        if not (_is_int(v) and v >= 0):
            raise RecordError(f"trace `{what}` must be an integer of 0 or more")
    if t.unlisted != t.total - len(t.paths):
        raise RecordError("trace `unlisted` must be `total` less the listed paths")


def _validate_change(c: object) -> None:
    if not isinstance(c, Change):
        raise RecordError("change must be an object")
    if c.hash is not None and not (_is_str(c.hash) and _HEX_SHA256.fullmatch(c.hash)):
        raise RecordError("change hash must be 64 lowercase hex characters or null")
    for what in ("bytes", "files", "withheld", "cut"):
        v = getattr(c, what)
        if not (_is_int(v) and v >= 0):
            raise RecordError(f"change `{what}` must be an integer of 0 or more")
    if c.bytes > runstate.MAX_DIFF:
        raise RecordError(f"change `bytes` is more than {runstate.MAX_DIFF}")
    if c.hash is None and (c.bytes or c.files):
        raise RecordError("a change with no hash has no bytes or files")
    if c.against not in AGAINST:
        raise RecordError(f"change has an unknown `against` {c.against!r}")
    _validate_change_fields(c)


def _validate_change_fields(c: Change) -> None:
    """The optional fields of a 0.3.0 change: the four counts and the fingerprint are all present
    or all absent, and the manifest and fill are present exactly when they are and a diff is."""
    if c.excluded is not None and not (_is_int(c.excluded) and c.excluded >= 0):
        raise RecordError("change `excluded` must be an integer of 0 or more")
    group = (c.truncated, c.withheld_by, c.withheld_kinds, c.fingerprint)
    present = [v is not None for v in group]
    if c.stored is not None:
        if c.stored != "over_budget":
            raise RecordError("change `stored` must be null or 'over_budget'")
        if not all(present):
            raise RecordError("a change with `stored` needs `truncated` and the other fields")
        if (
            c.hash is not None
            or c.manifest is not None
            or c.fill is not None
            or c.bytes
            or c.files
            or c.truncated
            or c.cut < 1
        ):
            raise RecordError(
                "a change that is `over_budget` has no hash, manifest, fill, bytes, files or "
                "truncated files, and cuts at least one file"
            )
    if any(present) and not all(present):
        raise RecordError(
            "change `truncated`, `withheld_by`, `withheld_kinds` and `fingerprint` "
            "are all present or all absent"
        )
    if not all(present):
        if c.fill is not None or c.manifest is not None:
            raise RecordError("change `fill` and `manifest` need `truncated` and the other fields")
        return
    if not (_is_int(c.truncated) and 0 <= c.truncated <= c.files):
        raise RecordError("change `truncated` must be an integer from 0 to `files`")
    for what, v, keys in (
        ("withheld_by", c.withheld_by, ("name", "size", "secret")),
        ("withheld_kinds", c.withheld_kinds, ("source", "test", "other")),
    ):
        if not (isinstance(v, Mapping) and set(v) == set(keys)):
            raise RecordError(f"change `{what}` must have exactly the keys {', '.join(keys)}")
        if not all(_is_int(n) and n >= 0 for n in v.values()):
            raise RecordError(f"change `{what}` values must be integers of 0 or more")
        if sum(v.values()) != c.withheld:
            raise RecordError(f"change `{what}` must sum to `withheld`")
    if not (_is_str(c.fingerprint) and _HEX_ID.fullmatch(c.fingerprint)):
        raise RecordError("change `fingerprint` must be 40 or 64 lowercase hex characters")
    if c.hash is None:
        if c.fill is not None or c.manifest is not None:
            raise RecordError("a change with no hash has no `fill` or `manifest`")
        return
    if c.fill != change_mod.FILL:
        raise RecordError(f"change `fill` must be {change_mod.FILL!r}")
    if not (_is_str(c.manifest) and _HEX_SHA256.fullmatch(c.manifest)):
        raise RecordError("change `manifest` must be 64 lowercase hex characters")


def _validate_entry(e: Entry, attempts: set[int], version: int = 2) -> None:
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
    if e.new is not None and (version < 2 or not isinstance(e.new, bool)):
        raise RecordError(f"{where} `new` must be true, false or null (and is version 2 only)")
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


def _validate_run_fields(run: Run) -> None:
    if run.label is not None and not (_is_str(run.label) and _LABEL.fullmatch(run.label)):
        raise RecordError("run label must be null or 1 to 64 characters of A-Z a-z 0-9 . _ : / -")
    sel = run.selection
    if sel is not None and not (
        isinstance(sel, tuple)
        and len(sel) <= MAX_SELECTION
        and all(_is_str(a) and len(a) <= CAP_SELECTION_ARG for a in sel)
    ):
        raise RecordError(
            f"run selection must be at most {MAX_SELECTION} strings of at most "
            f"{CAP_SELECTION_ARG} characters"
        )


def validate(rec: Record) -> None:
    """Raise RecordError if ``rec`` could not be read back from its serialization."""
    if rec.version not in RECORD_MAJORS:
        raise RecordError(f"unsupported record version {rec.version!r}")
    for what, v in (
        ("created_by", rec.created_by),
        ("run id", rec.run.id),
    ):
        if not _is_str(v) or not v:
            raise RecordError(f"{what} must be a non-empty string")
    if len(rec.run.id) > CAP_RUN_ID:
        raise RecordError(f"run id is longer than {CAP_RUN_ID} characters")
    if (msg := _key_problem(rec.key, rec.version)) or (msg := _url_problem(rec.run.url)):
        raise RecordError(msg)
    _validate_run_fields(rec.run)
    if not (_is_str(rec.commit) and _HEX_ID.fullmatch(rec.commit)):
        raise RecordError("commit must be 40 or 64 lowercase hex characters")
    _hex_or_none(rec.tree, "tree")
    _hex_or_none(rec.base, "base")
    if msg := _target_problem(rec.target):
        raise RecordError(msg)
    if rec.target_source is not None:
        if rec.version < 2:
            raise RecordError("a version 1 record cannot hold `target_source`")
        if rec.target_source not in _TARGET_SOURCES:
            raise RecordError("target_source must be one of flag, config or inferred")
        if rec.target is None:
            raise RecordError("target_source is set without a target")
    if msg := _created_problem(rec.created):
        raise RecordError(msg)
    for what, v in (("state", rec.state), ("change", rec.change), ("trace", rec.trace)):
        if v is not None and rec.version < 2:
            raise RecordError(f"a version 1 record cannot hold `{what}`")
    if rec.state is not None:
        _validate_state(rec.state)
    if rec.change is not None:
        _validate_change(rec.change)
    if rec.trace is not None:
        _validate_trace(rec.trace)
        if rec.change is not None and rec.change.manifest is not None:
            raise RecordError("a record with a stored manifest holds no trace")
    if len(rec.attempts) > MAX_ATTEMPTS:
        raise RecordError(f"a record holds at most {MAX_ATTEMPTS} attempts")
    if len(rec.tests) > MAX_ENTRIES:
        raise RecordError(f"a record holds at most {MAX_ENTRIES} test entries")
    last = 0
    ran_total = 0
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
        if a.ran is not None:
            if rec.version < 2:
                raise RecordError(f"attempt {a.n} has `ran`, which a version 1 record cannot hold")
            ran_total += _validate_ran(a.ran, f"attempt {a.n} ran")
        if rec.version < 2 and (a.fingerprint is not None or a.changed):
            raise RecordError(f"attempt {a.n} has a state field, which version 1 cannot hold")
        _hex_or_none(a.fingerprint, f"attempt {a.n} fingerprint")
        if not isinstance(a.changed, bool):
            raise RecordError(f"attempt {a.n} `changed` must be true or false")
    if ran_total > MAX_RAN_TOTAL:
        raise RecordError(f"a record stores at most {MAX_RAN_TOTAL} ids across its attempts")
    stored = {a.n for a in rec.attempts}
    seen = set()
    for e in rec.tests:
        _validate_entry(e, stored, rec.version)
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
def resolve_label(
    explicit: str | None = None, env: Mapping[str, str] | None = None
) -> tuple[str | None, list[str]]:
    """The run's label: ``explicit``, else ``DOODLEBUG_RUN_LABEL``, else ``ci`` when ``CI`` is
    true-ish, else None. An invalid one is dropped (never an error) with a note."""
    env = os.environ if env is None else env
    if explicit is not None:
        label, where = explicit, "the label"
    elif env.get("DOODLEBUG_RUN_LABEL"):
        label, where = env["DOODLEBUG_RUN_LABEL"], "DOODLEBUG_RUN_LABEL"
    elif env.get("CI", "").strip().lower() in _TRUE:
        return "ci", []
    else:
        return None, []
    if _LABEL.fullmatch(label):
        return label, []
    return None, [
        f"{where} was dropped: a label is 1 to {MAX_LABEL} characters of A-Z a-z 0-9 . _ : / -, "
        "not starting with /"
    ]


def clean_selection(args: Iterable[str] | None) -> tuple[str, ...] | None:
    """Selection arguments capped (32 entries, 200 characters each). A path-like value that is
    absolute (`/`, `~`, `\\`, a drive) or holds `..` becomes ``<outside>``; an entry that looks
    like a credential becomes ``<withheld>``. `-k` and `-m` text is kept as typed."""
    if args is None:
        return None
    out: list[str] = []
    for a in list(args)[:MAX_SELECTION]:
        a = str(a)
        prev = out[-1] if out else ""
        flag, eq, value = a.partition("=")
        if a.startswith("-"):
            check = value if eq and flag not in ("-k", "-m") else ""
        else:
            check = "" if prev in ("-k", "-m") else a
        if check and (_ABSOLUTE.match(check) or ".." in check):
            a = f"{flag}=<outside>" if a.startswith("-") else "<outside>"
        out.append("<withheld>" if runstate.has_secret(a) else _printable(a, CAP_SELECTION_ARG))
    return tuple(out)


def new_record(
    *,
    key: Mapping[str, Any] | str,
    run_id: str | int,
    url: str | None = None,
    label: str | None = None,
    selection: Iterable[str] | None = None,
    commit: str,
    tree: str | None = None,
    target: str | None = None,
    base: str | None = None,
    created: str | None = None,
    now: Callable[[], datetime] | None = None,
    version: int = 2,
    target_source: str | None = None,
) -> Record:
    """A record with no attempts. Bad values are a UsageError."""
    key = parse_key(key) if isinstance(key, str) else dict(key)
    if msg := _key_problem(key, version):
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
    if target_source is not None and (
        target_source not in _TARGET_SOURCES or target is None or version < 2
    ):
        raise UsageError("target_source must be flag, config or inferred, with a target")
    return Record(
        created_by=f"doodlebug {__version__}",
        key=key,
        run=Run(rid, url, label, clean_selection(selection)),
        commit=commit,
        tree=tree,
        target=target,
        base=base,
        created=created,
        version=version,
        target_source=target_source,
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
    universe: Universe | Callable[[], Universe | None] | None = None,
    is_new: Callable[[str], bool | None] | None = None,
    complete: bool | None = None,
    partial: Iterable[Execution] = (),
) -> AttemptResult:
    """Merge one attempt's executions (in the order given) into ``rec``.

    ``mapper`` turns an Execution into ``(id | None, expensive | None)``; it runs once for each new
    distinct identity. A new identity becomes an entry only if it failed or errored in this
    attempt (up to 500 entries); an identity already stored gains this attempt's results, passes
    included. Returns the new record, or ``rec`` itself for a no-op.

    On a version 2 record the attempt also gets ``ran``: the test ids any execution mapped to
    (existing identities keep their stored id; unmapped ones are left out). ``universe`` (tier to
    ids, or a function giving it) turns a ran set equal to one whole tier into that tier's name.
    ``complete`` True says each file that ran ran whole; ``partial`` holds one Execution for each
    case left out of the run (deselected), and the test ids they map to are recorded as partial.
    Without ``complete=True`` no ran id counts as a pass in flake derivation.
    ``is_new`` (version 2) decides ``Entry.new`` for each new failing entry that has a test id.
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
    ran_results: dict[str, list[str]] = {}  # test id -> every execution's outcome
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
            if old.id is not None:
                ran_results.setdefault(old.id, []).extend(results)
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
        if mapped_id is not None:
            ran_results.setdefault(mapped_id, []).extend(results)
        if not any(r in FAILING for r in results):
            continue
        if total >= MAX_ENTRIES:
            truncated += 1
            continue
        total += 1
        new_flag = is_new(mapped_id) if is_new and rec.version >= 2 and mapped_id else None
        added.append(
            Entry(
                id=mapped_id,
                class_=ident[0],
                case=ident[1],
                file=ident[2],
                expensive=expensive,
                outcomes=(outcome,),
                duration=round(d, 3) if d is not None else None,
                new=new_flag,
            )
        )

    if counts is None:
        counts = Counts(
            len(groups), passed, failed, errors, skipped, flaky, unmapped, truncated, dropped
        )
    ran = None
    if rec.version >= 2:
        left_out = {_ident(i) for i, _ in map(mapper, partial)} - {None}
        ran = _build_ran(rec, ran_results, universe, complete, sorted(left_out))
    attempt = Attempt(
        n=n,
        source=source,
        tested_commit=tested_commit,
        files=tuple(_printable(f, CAP_TEXT) for f in files),
        digest=digest,
        counts=counts,
        ran=ran,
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
    if ran is not None and ran.truncated and ran.tier_except is None:
        notes.append(
            f"{ran.truncated} test id(s) were not listed in `ran`: a record lists at most "
            f"{MAX_RAN} per attempt and {MAX_RAN_TOTAL} in all (the count and hash cover all)"
        )
    if rec.version < 2:
        notes.append(f"this record is {schema_of(rec)}: what ran is not recorded")
    new = replace(rec, attempts=(*rec.attempts, attempt), tests=tuple(tests))
    return AttemptResult(new, n, counts, "added", tuple(notes), failing, len(groups))


def ran_hash(ids: Iterable[str]) -> str:
    """The sha256 (hex) of the sorted ids joined by newlines."""
    return hashlib.sha256("\n".join(sorted(ids)).encode("utf-8", "surrogatepass")).hexdigest()


def _build_ran(
    rec: Record,
    ran_results: Mapping[str, Sequence[str]],
    universe: Universe | Callable[[], Universe | None] | None,
    complete: bool | None = None,
    partial: Sequence[str] = (),
) -> Ran:
    ids = sorted(ran_results)
    skipped = [i for i in ids if all(r == "skipped" for r in ran_results[i])]
    tier = None
    near: list[str] | None = None  # the near tier's name first, then its exceptions
    near_tier = None
    if ids:
        tiers = universe() if callable(universe) else universe
        if tiers:
            have = frozenset(ids)
            tier = next((t for t in TIERS if t in tiers and have == tiers[t]), None)
            if tier is None:
                # fewest exceptions win, ties in TIERS order (min keeps the first)
                fits = [
                    (len(tiers[t] - have), t)
                    for t in TIERS
                    if t in tiers
                    and have <= tiers[t]
                    and len(tiers[t] - have) <= MAX_EXCEPT
                    and len(tiers[t] - have) < len(have)  # else the list is no larger
                ]
                if fits:
                    near_tier = min(fits, key=lambda f: f[0])[1]
                    near = sorted(tiers[near_tier] - have)
    used = sum(_ran_ids(a.ran) for a in rec.attempts if a.ran is not None)
    room = max(0, MAX_RAN_TOTAL - used)
    if near is not None and len(near) > room:
        near = near_tier = None  # the exceptions do not fit: the list form
    # the room order is the exceptions, then the ids, then skipped, then partial
    spare = room - (len(near) if near is not None else 0)
    kept = [] if (tier or near is not None) else ids[: min(MAX_RAN, room)]
    keep_skipped = skipped[: min(MAX_RAN, max(0, spare - len(kept)))]
    keep_partial = partial[: min(MAX_RAN, max(0, spare - len(kept) - len(keep_skipped)))]
    if len(keep_partial) < len(partial):
        complete = None  # a cut partial list cannot vouch for the files it left out
    return Ran(
        tier=tier,
        count=len(ids),
        hash=ran_hash(ids),
        ids=tuple(kept),
        skipped=tuple(keep_skipped),
        truncated=0 if tier else len(ids) - len(kept),
        complete=complete,
        partial=tuple(keep_partial),
        tier_except=None if near is None else TierExcept(near_tier, tuple(near)),
    )


def _ran_ids(ran: Ran) -> int:
    """The ids a ``ran`` stores toward the writer's and the reader's budget (the exceptions of
    a near tier count, though validation leaves them to ``MAX_EXCEPT``)."""
    te = len(ran.tier_except.ids) if ran.tier_except is not None else 0
    return len(ran.ids) + len(ran.skipped) + len(ran.partial) + te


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


def check_page_path(repo: git.Repo, path: Path | str) -> Path:
    """Where ``dbug measure --html`` may write: the resolved path of ``path`` (relative paths
    are taken against the current directory), or a UsageError. Refused: a symlink, a directory
    or other non-regular file; anything in git's directory; anything inside the working tree
    that is not ignored by a ``.gitignore`` rule. A path outside the working tree is allowed."""
    if repo.bare:
        raise UsageError("--html: a bare repository cannot be measured")
    target = Path(os.path.abspath(path))
    final = Path(os.path.realpath(target.parent)) / target.name
    if final.is_symlink() or final.is_dir() or (final.exists() and not final.is_file()):
        raise UsageError(f"--html: not a regular file path: {final}")
    gitdir = git.git_dir(repo).resolve()
    if final == gitdir or gitdir in final.parents:
        raise UsageError(f"--html: inside the git directory: {final}")
    try:
        rel = final.relative_to(repo.root.resolve())
    except ValueError:
        return final
    if rel.parts[0].lower() == ".git":
        raise UsageError(f"--html: inside .git: {final}")
    try:
        ignored = git.is_ignored(repo, rel.as_posix())
    except GitError:
        raise UsageError("--html: inside a submodule or nested repository") from None
    if not ignored:
        raise UsageError(
            f"--html: {final} is inside the repository and not ignored; "
            "name a path outside it, or one a .gitignore rule covers"
        )
    return final


def write_page(final: Path, text: str) -> Path:
    """Write ``text`` to ``final`` atomically (a temporary file in the same directory, then a
    rename), mode 0644; the parent directories are created."""
    final.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=final.parent, prefix=final.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, 0o644)
        os.replace(tmp, final)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise
    return final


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
def _token() -> str:
    return secrets.token_hex(4)


def _resolve(repo: git.Repo, rev: str, what: str) -> str:
    try:
        return git.resolve_commit(repo, rev)
    except GitError as exc:  # includes NotAvailableOffline
        raise RecordError(
            f"cannot resolve the {what} {rev!r}: {exc}. The commit must exist locally: fetch it "
            "(`git fetch`, or `fetch-depth: 0` in CI); a depth-1 pull request checkout holds only "
            "the merge commit, so pass the PR head as --commit"
        ) from None


def rel_in_repo(repo: git.Repo, directory: Path) -> str | None:
    """The results directory relative to the working tree's root, or None when it lies outside."""
    if repo.bare:
        return None
    try:
        rel = directory.resolve(strict=False).relative_to(repo.root.resolve())
    except ValueError:
        return None
    return rel.as_posix() if rel.parts else None


resolve_rev = _resolve  # for the CLI: a commit that cannot be resolved is a RecordError


def head_or_none(repo: git.Repo) -> str | None:
    try:
        return git.resolve_commit(repo, "HEAD")
    except GitError:
        return None  # an unborn HEAD


def capture_state(
    repo: git.Repo,
    config: config_mod.Config,
    commit_id: str,
    *,
    directory: Path,
    target: str | None,
    now: Callable[[], datetime] | None = None,
    artifacts: Sequence[str] = (),
) -> runstate.RunState:
    """The state to record when none was captured before the run: the working tree when
    ``commit_id`` is HEAD, else the commit's own tree (no working tree, as in CI). ``target`` is
    the explicit one (``--target``); with none, ``resolve_target`` takes the config's, else
    ``origin/HEAD``'s."""
    rel = rel_in_repo(repo, directory)
    try:
        target, source, note = runstate.resolve_target(repo, config, target)
        state = _capture_resolved(repo, config, commit_id, rel, target, source, now, artifacts)
    except GitError as exc:
        raise RecordError(f"cannot capture the tested state: {exc}") from None
    return replace(state, notes=(*state.notes, note)) if note else state


def _capture_resolved(
    repo: git.Repo,
    config: config_mod.Config,
    commit_id: str,
    rel: str | None,
    target: str | None,
    source: str | None,
    now: Callable[[], datetime] | None,
    artifacts: Sequence[str],
) -> runstate.RunState:
    if not repo.bare and commit_id == head_or_none(repo):
        return runstate.capture(
            repo,
            config,
            results_rel=rel,
            target=target,
            target_source=source,
            diff=config.results_diff,
            now=now,
            artifacts=artifacts,
        )
    return runstate.for_commit(
        repo,
        config,
        commit_id,
        target=target,
        target_source=source,
        diff=config.results_diff,
        now=now,
        results_rel=rel,
        artifacts=artifacts,
    )


def record_run(
    executions: Iterable[Execution],
    *,
    repo: git.Repo,
    config: config_mod.Config | None = None,
    config_path: Path | str | None = None,
    key: Mapping[str, Any] | str | None = None,
    run_id: str | int | None = None,
    url: str | None = None,
    label: str | None = None,
    selection: Iterable[str] | None = None,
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
    token: Callable[[], str] | None = None,
    universe: Universe | Callable[[], Universe | None] | None = None,
    state: runstate.RunState | None = None,
    artifacts: Sequence[str] = (),
    complete: bool | None = None,
    partial: Iterable[Execution] = (),
) -> dict:
    """Open or create the run's record file, merge an attempt, write or skip, and summarize.

    ``config`` None means: load the project config through ``config_path`` (unless ``out`` is
    given, when none is needed). Offline: git is read, nothing is fetched.

    ``key`` None means the local default: ``branch:<current branch>`` when the commit is HEAD and
    HEAD is on a branch, else ``commit:<the commit>``. ``run_id`` None means a UTC time and 8
    random hex characters (``token`` supplies them in tests; ``now`` is the one clock).

    ``state`` is the tested state captured before the run (``runstate.capture``); its commit, base
    and target replace ``commit`` and ``target``, and ``mapper`` should map at its test set. With
    none, the state is captured now (the working tree when ``commit`` is HEAD, else the commit's
    tree) and a note says it was captured after the run. ``artifacts`` are repository-relative
    paths of the run's output, left out of the state.

    ``complete`` and ``partial`` go to ``add_attempt`` (what ran whole, for flake derivation).
    The change (a stored diff) is kept only for a run with a failing result: a record gets its
    ``change`` from its first failing attempt, and a green record has none.
    """
    clock = _utc_now(now)
    now = lambda: clock  # noqa: E731
    commit_id: str | None = None
    if state is not None:
        if state.commit is None:
            raise RecordError("the repository has no commits: there is nothing to record against")
        commit_id = state.commit
        if target is None or target == state.target:
            target, target_source = state.target, state.target_source
        else:
            target_source = "flag"  # a library call: the CLI refuses such a state first
    else:
        target_source = None
    if key is None:
        commit_id = commit_id or _resolve(repo, commit, "commit")
        branch = git.current_branch(repo)
        if branch is not None and commit_id == _resolve(repo, "HEAD", "commit"):
            key = {"branch": _printable(branch, CAP_RUN_ID)}
        else:
            key = {"commit": commit_id}
    key = parse_key(key) if isinstance(key, str) else dict(key)
    if msg := _key_problem(key):
        raise UsageError(msg)
    if run_id is None:
        run_id = f"{clock.strftime('%Y%m%dT%H%M%SZ').lower()}-{(token or _token)()}"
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
    if commit_id is None:
        commit_id = _resolve(repo, commit, "commit")
    tested_id = _resolve(repo, tested_commit, "tested commit") if tested_commit else None

    if state is None:
        state = capture_state(
            repo,
            config,
            commit_id,
            directory=directory,
            target=target,
            now=now,
            artifacts=artifacts,
        )
        target, target_source = state.target, state.target_source

    if existing is None:
        try:
            tree = git.tree_of(repo, commit_id)
        except GitError as exc:
            raise RecordError(f"cannot read the tree of {commit_id}: {exc}") from None
        out_notes.extend(n for n in state.notes if n not in out_notes)
        rec = new_record(
            key=key,
            run_id=rid,
            url=url,
            label=label,
            selection=selection,
            commit=commit_id,
            tree=tree,
            target=target,
            target_source=target_source,
            base=state.base,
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
        if rec.version < 2:
            out_notes.append(f"this record is {schema_of(rec)}: it takes no state or change")
        elif rec.state is not None and rec.state.fingerprint != state.fingerprint:
            out_notes.append("this attempt ran on a different state than the record's first")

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
        universe=universe,
        is_new=runstate.new_test_check(repo, state),
        complete=complete,
        partial=partial,
    )
    if state.captured == "record" and result.status == "added":
        out_notes.append("the tested state was captured after the run, not before")
    out_notes.extend(result.notes)
    write_it = result.status == "added"
    failing_run = any(x.outcome in FAILING for x in execs)
    if write_it and existing is None and not execs:
        write_it = False
        out_notes.append("no test cases in the input")
    final = result.record
    trace_now = False  # this attempt sets the record's change, so its trace follows the state
    if write_it and rec.version >= 2:
        changed, rec_fp = False, None
        if state.captured == "begin":
            try:
                again = runstate.refingerprint(
                    repo, rel_in_repo(repo, directory), artifacts=artifacts
                )
            except GitError as exc:
                out_notes.append(f"the state could not be checked at record time: {exc}")
                again = state.fingerprint
            if again != state.fingerprint:
                changed, rec_fp = True, again
                out_notes.append("the working tree changed between begin and record")
        final = replace(
            final,
            attempts=tuple(
                replace(a, fingerprint=state.fingerprint, changed=changed) if a.n == result.n else a
                for a in final.attempts
            ),
        )
        if existing is None:
            final = replace(
                final,
                state=State(state.fingerprint, state.dirty, state.captured, changed, rec_fp),
                change=_change_of(state) if config.results_diff and failing_run else None,
            )
            trace_now = config.results_diff
        elif failing_run and final.change is None and config.results_diff:
            final = replace(final, change=_change_of(state))
            trace_now = True
    if write_it:
        directory.mkdir(parents=True, exist_ok=True)
        if out is None:
            _contained(repo, directory)
        if (
            (existing is None or existing.change is None)
            and final.change is not None
            and final.change.hash is not None
        ):
            final = _store_or_leave(directory, final, state, out_notes)
        if trace_now:
            final = replace(final, trace=_trace_of(final, state, out_notes))
        write(final, path)
    shown = final if write_it or existing else None
    return {
        "schema": schema_of(final),
        "path": str(path),
        "written": write_it,
        "attempt": result.n,
        "counts": _counts_to_json(result.counts),
        "notes": out_notes,
        "entries": len(final.tests) if shown else 0,
        "state": state_to_json(shown.state) if shown and shown.state else None,
        "change": change_to_json(shown.change) if shown and shown.change else None,
    }


def _stat_size(path: Path) -> int | None:
    """The size of a regular file (a link, directory or missing file is None)."""
    try:
        st = os.lstat(path)
    except OSError:
        return None
    return st.st_size if stat.S_ISREG(st.st_mode) else None


def _key_change_bytes(directory: Path | str, key: Mapping[str, Any]) -> tuple[int, bool, bool]:
    """``(used, has_stored, partial)`` for ``key`` in ``directory``: the bytes of the distinct
    diffs and manifests its records name (a missing file counts 0), whether some record names a
    diff, and whether reading stopped at a limit. Records match on their ``key`` field; the file
    name only prefilters (``foo`` is a prefix of ``foo-bar``)."""
    scan = _Scan()
    want = dict(key)
    diffs: set[str] = set()
    mans: set[str] = set()
    has_stored = False
    for _, rec in _read_records(directory, scan, MAX_FILES, MAX_READ, _key_part(key) + "-"):
        c = rec.change
        if c is None or dict(rec.key) != want:
            continue
        if c.hash:
            has_stored = True
            diffs.add(c.hash)
        if c.manifest:
            mans.add(c.manifest)
    base = Path(directory) / "changes"
    used = sum(_stat_size(base / f"{h}.diff") or 0 for h in diffs)
    used += sum(_stat_size(base / f"{h}.json") or 0 for h in mans)
    return used, has_stored, scan.partial


def _decide_storage(*, repeat: bool, has_stored: bool, used: int, size: int, partial: bool) -> bool:
    """Whether a new change is stored (DD9): a repeat always (it costs nothing), the key's first
    one, any when the key's usage could not be fully counted, and one that fits the budget."""
    if repeat or not has_stored or partial:
        return True
    return used + size <= KEY_CHANGE_BUDGET


def _store_or_leave(
    directory: Path, final: Record, state: runstate.RunState, notes: list[str]
) -> Record:
    """Store the change under the key's budget, or return the record with the over-budget shape."""
    assert final.change is not None and state.diff_hash and state.manifest_hash
    changes = directory / "changes"
    repeat = (
        _stat_size(changes / f"{state.diff_hash}.diff") is not None
        and _stat_size(changes / f"{state.manifest_hash}.json") is not None
    )
    used, has_stored, partial = (0, False, False)
    if not repeat:
        used, has_stored, partial = _key_change_bytes(directory, final.key)
    size = state.bytes + len((state.manifest or "").encode("ascii"))
    if _decide_storage(repeat=repeat, has_stored=has_stored, used=used, size=size, partial=partial):
        if partial and not repeat and has_stored:
            notes.append("the key's stored changes could not be fully counted: reading stopped")
        runstate.store_change(directory, state)
        return final
    name = ", ".join(f"{k}={v}" for k, v in final.key.items())
    notes.append(
        f"the change was not stored: key {name} already stores {used // 1024} KB of its "
        f"{KEY_CHANGE_BUDGET // 1024} KB budget"
    )
    return replace(final, change=_over_budget(state))


def build_trace(manifest_text: str, withheld: int, *, diff_hash: str | None = None) -> Trace | None:
    """A capped view of a manifest (DD10), or None when it cannot be read. The manifest is parsed
    strictly with ``runstate.path_ok``, so a state that was never checked cannot put a path that
    fails it into a record. ``diff_hash`` is the diff the manifest must name (default: the one it
    names itself)."""
    data = manifest_text.encode("ascii", "replace")
    try:
        if diff_hash is None:
            raw = json.loads(manifest_text)
            diff_hash = raw.get("diff") if isinstance(raw, dict) else None
        m = change_mod.parse_manifest(data, diff_hash, runstate.path_ok)
    except (change_mod.ManifestError, ValueError, RecursionError):
        return None
    ordered = sorted(m.entries, key=lambda e: (change_mod.tier_of(e.kind, e.recency), e.path))
    paths: list[str] = []
    used = 0
    for e in ordered:
        cost = len(e.path.encode("utf-8")) + 1
        if used + cost > MAX_TRACE:
            break
        used += cost
        paths.append(e.path)
    total = len(m.entries) + m.unlisted
    return Trace(tuple(paths), total, total - len(paths), withheld)


def _trace_of(final: Record, state: runstate.RunState, notes: list[str]) -> Trace | None:
    """The trace a record gets from this state (DD10): none when its change stores a manifest or
    the state has none, else the manifest's capped view."""
    if (final.change is not None and final.change.manifest is not None) or state.manifest is None:
        return None
    trace = build_trace(state.manifest, state.withheld, diff_hash=state.diff_hash)
    if trace is None:
        notes.append("no trace: the manifest could not be read")
    return trace


def _over_budget(state: runstate.RunState) -> Change:
    return Change(
        None,
        0,
        0,
        state.withheld,
        state.files + state.cut,
        state.against,
        fingerprint=state.fingerprint,
        truncated=0,
        withheld_by=dict(state.withheld_by),
        withheld_kinds=dict(state.withheld_kinds),
        stored="over_budget",
        excluded=state.excluded or None,
    )


def _change_of(state: runstate.RunState) -> Change:
    return Change(
        state.diff_hash,
        state.bytes,
        state.files,
        state.withheld,
        state.cut,
        state.against,
        fingerprint=state.fingerprint,
        fill=state.fill if state.diff_hash is not None else None,
        manifest=state.manifest_hash if state.diff_hash is not None else None,
        truncated=state.truncated,
        withheld_by=dict(state.withheld_by),
        withheld_kinds=dict(state.withheld_kinds),
        excluded=state.excluded or None,
    )


# --- reading a directory, flakes and the summary --------------------------------------------
MAX_FILES = 5000  # record files one status call reads
MAX_READ = 256 * 1024 * 1024  # bytes one status call reads in all
# Size limits: see the table "The size limits" in docs/interface.md.
# What one key stores in `changes/` (DD9, in the flight's design): the first change always, then a
# change only while the key's distinct diffs and manifests stay within this. Soft: nothing locks,
# so racing recorders can overshoot. A module default, not a config key (a new `[results]` key
# would break 0.2.0, DD7).
KEY_CHANGE_BUDGET = 160 * 1024
MAX_OVER_KEYS = 20  # over-budget keys status names


@dataclass(frozen=True)
class FlakeEvidence:
    """Why a test id is a verified flake: the states (an attempt fingerprint, or a per-record
    stand-in when none was stored) it fails and passes on, and which kind of evidence."""

    id: str
    states: tuple[str, ...]
    within: bool  # a failure and a pass inside one attempt's results (a retry)
    across: bool  # a failure in one attempt and a pass in another on the same state


class _Scan:
    """What a directory scan skipped, and why."""

    def __init__(self) -> None:
        self.skipped = 0
        self.kinds: dict[str, int] = {}
        self.partial = False
        self.versions = {"1": 0, "2": 0, "other": 0}

    def skip(self, kind: str, n: int = 1) -> None:
        self.skipped += n
        self.kinds[kind] = self.kinds.get(kind, 0) + n

    def notes(self) -> list[str]:
        out = [f"{n} file(s) skipped: {kind}" for kind, n in sorted(self.kinds.items())]
        if self.partial:
            out.append("reading stopped at a limit: the flake and usable counts are partial")
        return sorted(out)


def _read_regular(path: str, limit: int) -> bytes | None:
    """The bytes of a regular file (never a symlink, FIFO or device), at most ``limit + 1``."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | getattr(os, "O_NOFOLLOW", 0))
    except OSError:
        return None
    try:
        with os.fdopen(fd, "rb") as fh:
            if not stat.S_ISREG(os.fstat(fh.fileno()).st_mode):
                return None
            return fh.read(limit + 1)
    except OSError:
        return None


def _read_records(
    directory: Path | str, scan: _Scan, max_files: int, max_bytes: int, prefix: str = ""
) -> Iterable[tuple[str, Record]]:
    """Valid records directly in ``directory`` (``*.json``, with a name starting with ``prefix``;
    the limits apply after that), newest name first; anything else is counted in ``scan``. Never
    raises on a file's content."""
    try:
        with os.scandir(directory) as it:
            names = sorted(
                (e.name for e in it if e.name.endswith(".json") and e.name.startswith(prefix)),
                reverse=True,
            )
    except OSError as exc:
        scan.skip(f"the directory could not be listed ({exc.strerror or 'error'})")
        return
    read = 0
    for i, name in enumerate(names):
        if i >= max_files or read >= max_bytes:
            scan.skip("over the read limit", len(names) - i)
            scan.partial = True
            return
        path = os.path.join(directory, name)
        try:
            st = os.lstat(path)
        except OSError:
            scan.skip("unreadable")
            continue
        if not stat.S_ISREG(st.st_mode):
            scan.skip("not a regular file")
            continue
        if st.st_size > MAX_BYTES:
            scan.skip("too large")
            continue
        if read + st.st_size > max_bytes:
            scan.skip("over the read limit", len(names) - i)
            scan.partial = True
            return
        data = _read_regular(path, MAX_BYTES)
        if data is None:
            scan.skip("unreadable")
            continue
        read += len(data)
        try:
            rec = loads(data)
        except RecordError as exc:
            if "newer doodlebug" in str(exc):
                scan.versions["other"] += 1
                scan.skip("a newer record version")
            else:
                scan.skip("not a valid record")
            continue
        scan.versions[str(rec.version)] += 1
        yield name, rec


def load_records(
    directory: Path | str, *, max_files: int = MAX_FILES, max_bytes: int = MAX_READ
) -> tuple[list[Record], list[str], int]:
    """``(records, notes, skipped)``: the valid records directly in ``directory``, newest name
    first. An unreadable or invalid file is counted and noted, never raised."""
    scan = _Scan()
    records = [r for _, r in _read_records(directory, scan, max_files, max_bytes)]
    return records, scan.notes(), scan.skipped


class Failing(NamedTuple):
    """One failing entry of one record: its id (None when unmapped), tag, ``new`` flag (None for
    version 1), the states it failed in and the attempt numbers it failed in."""

    id: str | None
    tag: str
    new: bool | None
    states: frozenset[str]
    attempts: frozenset[int]


def _attempt_state(attempt: Attempt, v2: bool, name: str) -> str:
    """The tested state of an attempt: its fingerprint (version 2), else a per-file stand-in."""
    fp = attempt.fingerprint if v2 else None
    return fp if fp is not None else f"~{name}"


def usable(
    id: str | None, tag: str, states: Iterable[str], flakes: Iterable[tuple[str, str]]
) -> bool:
    """Whether a failing entry is usable: not tagged flaky, broken_base or infra, and (when it has
    an id) not a verified flake in any state it failed in. The one rule status and measure share."""
    if tag in ("flaky", "broken_base", "infra"):
        return False
    if id is not None and any((id, st) in flakes for st in states):
        return False
    return True


class _Facts:
    """The small facts flake derivation and the summary need, reduced from each record as it is
    read (a record is not kept)."""

    def __init__(self) -> None:
        self.records = 0
        self.attempts = 0
        self.fails: dict[str, set[str]] = {}  # state -> ids that failed in an eligible attempt
        self.passes: dict[str, set[str]] = {}  # state -> ids that passed in an eligible attempt
        self.tiers: dict[str, list[tuple]] = {}  # state -> (tier, skipped, cut, failing ids)
        self.expensive: dict[tuple[str, str], set[bool | None]] = {}
        self.within: set[tuple[str, str]] = set()
        self.flakes: set[tuple[str, str]] = set()  # (id, state)
        self.across: set[str] = set()
        self.failing: list[Failing] = []
        self.hashes: set[str] = set()
        self.manifests: dict[str, str] = {}  # manifest hash -> the diff hash it names
        self.withheld: dict[tuple[str, str], tuple[Mapping[str, int], Mapping[str, int]]] = {}
        self.withheld_unknown = 0  # withheld files of changes without the counts, per record
        self.over_budget = 0  # records whose change the key's budget kept out
        self.over_keys: set[str] = set()  # their keys, as canonical JSON

    def add(self, rec: Record, name: str) -> None:
        self.records += 1
        self.attempts += len(rec.attempts)
        v2 = rec.version >= 2
        info = {a.n: (a.fingerprint if v2 else None, v2 and a.changed) for a in rec.attempts}
        by_n = {a.n: a for a in rec.attempts}

        def state(n: int) -> str:
            a = by_n.get(n)
            return _attempt_state(a, v2, name) if a is not None else f"~{name}"

        def eligible(n: int) -> bool:
            fp, changed = info.get(n, (None, True))
            return fp is not None and not changed

        per: dict[int, tuple[set[str], set[str]]] = {}
        for e in rec.tests:
            states: set[str] = set()
            failed_in: set[int] = set()
            for o in e.outcomes:
                failing = any(r in FAILING for r in o.results)
                passed = "passed" in o.results
                st = state(o.attempt)
                if failing:
                    states.add(st)
                    failed_in.add(o.attempt)
                if e.id is None:
                    continue
                fails, passes = per.setdefault(o.attempt, (set(), set()))
                if failing:
                    fails.add(e.id)
                if passed:
                    passes.add(e.id)
                if failing and passed:
                    self.flakes.add((e.id, st))
                    self.within.add((e.id, st))
                if eligible(o.attempt):
                    self.expensive.setdefault((e.id, st), set()).add(e.expensive)
            if states:
                self.failing.append(
                    Failing(
                        e.id, e.tag, e.new if v2 else None, frozenset(states), frozenset(failed_in)
                    )
                )
        used = 0
        for a in rec.attempts:
            ran = a.ran if v2 else None
            room = max(0, MAX_RAN_TOTAL - used)
            if ran is not None:
                used += _ran_ids(ran)
            if not eligible(a.n):
                continue
            fails, passes = per.get(a.n, (set(), set()))
            st = state(a.n)
            got = set(passes)
            te = ran.tier_except if ran is not None else None
            if (
                ran is not None
                and ran.complete is True
                # a near tier's `truncated` exists only for 0.2.0, so it is exempt from this gate
                and (not ran.truncated or te is not None)
                and not (a.counts.truncated or 0)
            ):
                got |= set(ran.ids) - set(ran.skipped) - set(ran.partial)
                if ran.tier or te is not None:
                    # `skipped` was cut to the room the exceptions left (as `_build_ran` did)
                    left = room - (len(te.ids) if te is not None else 0)
                    cut = len(ran.skipped) >= min(MAX_RAN, max(0, left))
                    out = frozenset(ran.skipped) | frozenset(ran.partial)
                    if te is not None:
                        out |= frozenset(te.ids)
                    self.tiers.setdefault(st, []).append(
                        (te.tier if te is not None else ran.tier, out, cut, frozenset(fails))
                    )
            self.fails.setdefault(st, set()).update(fails)
            self.passes.setdefault(st, set()).update(sys.intern(i) for i in got - fails)
        h = rec.change.hash if rec.change is not None else None
        if h:
            self.hashes.add(h)
        c = rec.change
        if c is not None:
            if c.stored == "over_budget":
                self.over_budget += 1
                self.over_keys.add(json.dumps(dict(rec.key), sort_keys=True, separators=(",", ":")))
            if c.manifest and h:
                self.manifests[c.manifest] = h
            if c.withheld_by is not None and c.withheld_kinds is not None and c.fingerprint:
                self.withheld.setdefault(
                    (c.fingerprint, c.against), (c.withheld_by, c.withheld_kinds)
                )
            elif c.withheld_by is None:
                self.withheld_unknown += c.withheld

    def finish(self) -> dict[str, FlakeEvidence]:
        for st, ids in self.fails.items():
            for i in ids:
                if i in self.passes.get(st, ()) or self._tier_pass(i, st):
                    self.flakes.add((i, st))
                    self.across.add(i)
        by_id: dict[str, set[str]] = {}
        for i, st in self.flakes:
            by_id.setdefault(i, set()).add(st)
        within = {i for i, _ in self.within}
        return {
            i: FlakeEvidence(i, tuple(sorted(sts)), i in within, i in self.across)
            for i, sts in sorted(by_id.items())
        }

    def _tier_pass(self, i: str, st: str) -> bool:
        flags = self.expensive.get((i, st), set())
        if len(flags) != 1 or None in flags:
            return False
        (expensive,) = flags
        # `skipped` here also holds a near tier's exceptions: an id the run left out never passes.
        # The universe is not consulted, so a test added after the run (and absent from both the
        # exceptions and the tier) counts as covered, exactly as with an exact tier. The real
        # guard is the fingerprint: within one tested state the test set cannot differ.
        for tier, skipped, cut, failing in self.tiers.get(st, ()):
            if i in skipped or cut or i in failing:
                continue
            if tier == "all" or (tier == "expensive") == expensive:
                return True
        return False


class RecordFacts(NamedTuple):
    """What measure keeps of one record: no tests, only these facts."""

    name: str
    key: Mapping[str, Any]
    created: str
    commit: str
    base: str | None
    change: Change | None
    trace: Trace | None
    attempts: tuple[tuple[int, str], ...]  # (n, state) per attempt
    failing: range  # indexes into ``Collected.failing``


@dataclass(frozen=True)
class Collected:
    records: tuple[RecordFacts, ...]
    failing: tuple[Failing, ...]
    flakes: frozenset[tuple[str, str]]
    notes: tuple[str, ...]
    partial: bool
    skipped: int


def collect(
    directory: Path | str,
    *,
    max_files: int = MAX_FILES,
    max_bytes: int = MAX_READ,
    until: str | None = None,
) -> Collected:
    """Read ``directory`` as status does (same order and bounds), feed every record to one
    ``_Facts`` and keep a small fact per record. Never raises on a file's content. With ``until``
    (``YYYY-MM-DDTHH:MM:SSZ``), a record created later is read (it counts against the bounds) but
    skipped, so flakes and usability are as of ``until``."""
    scan = _Scan()
    facts = _Facts()
    kept: list[RecordFacts] = []
    for name, rec in _read_records(directory, scan, max_files, max_bytes):
        if until is not None and rec.created > until:
            continue
        start = len(facts.failing)
        facts.add(rec, name)
        v2 = rec.version >= 2
        kept.append(
            RecordFacts(
                name=name,
                key=dict(rec.key),
                created=rec.created,
                commit=rec.commit,
                base=rec.base,
                change=rec.change,
                trace=rec.trace,
                attempts=tuple((a.n, _attempt_state(a, v2, name)) for a in rec.attempts),
                failing=range(start, len(facts.failing)),
            )
        )
    facts.finish()
    return Collected(
        records=tuple(kept),
        failing=tuple(facts.failing),
        flakes=frozenset(facts.flakes),
        notes=tuple(scan.notes()),
        partial=scan.partial,
        skipped=scan.skipped,
    )


def read_change(directory: Path | str, h: str) -> tuple[str | None, str | None]:
    """``runstate.read_change``: ``(diff text, None)`` or ``(None, reason)``."""
    return runstate.read_change(directory, h)


def read_manifest(
    directory: Path | str, h: str, diff_hash: str
) -> tuple[change_mod.Manifest | None, str | None]:
    """``runstate.read_manifest``: ``(Manifest, None)`` or ``(None, reason)``."""
    return runstate.read_manifest(directory, h, diff_hash)


def path_ok(path: str) -> bool:
    """``runstate.path_ok``: whether a path may be recorded."""
    return runstate.path_ok(path)


def clean_path(path: object) -> bool:
    """Whether a path read from a trace or a diff header may be used: a clean relative path
    (``change._clean_path``), not a quoted one, and one ``path_ok`` allows."""
    if not isinstance(path, str):
        return False
    return (
        change_mod._clean_path(path) is None and not path.startswith('"') and runstate.path_ok(path)
    )


def derive_flakes(records: Iterable[Record]) -> dict[str, FlakeEvidence]:
    """The verified flakes in ``records``, by test id. A test id is a verified flake when:

    - one attempt's results for it hold a failure and a pass (a retry), or
    - one attempt failed it and another passed it on the same stored, non-None fingerprint, with
      neither attempt's tree changed during its run. A pass is a ``passed`` result with no failing
      result for the id in that attempt, or the id ran in that attempt (listed in ``ran.ids`` and
      not in ``ran.skipped``, or covered by a ``ran.tier`` (or by a ``ran.tier_except``'s tier,
      minus its exceptions) when its expensive flag is known) with
      no failing result for it, but only when the attempt says ``ran.complete`` is true, the id is
      not in ``ran.partial`` and the attempt lost no ids to truncation.

    Version 1 records give the first kind only; unmapped entries are never flakes. An attempt
    that noted a different state than the record's first still counts under its own fingerprint.
    """
    facts = _Facts()
    for i, rec in enumerate(records):
        facts.add(rec, f"{i:08d}")
    return facts.finish()


def _dir_files(directory: str, suffix: str | None = None) -> tuple[dict[str, int], str | None]:
    """``{name: size}`` of the regular files directly in ``directory`` (symlinks are left out)."""
    out: dict[str, int] = {}
    try:
        with os.scandir(directory) as it:
            for e in it:
                if suffix is not None and not e.name.endswith(suffix):
                    continue
                try:
                    st = e.stat(follow_symlinks=False)
                except OSError:
                    continue
                if stat.S_ISREG(st.st_mode):
                    out[e.name] = st.st_size
    except FileNotFoundError:
        return out, None
    except OSError as exc:
        return out, f"{directory} could not be listed ({exc.strerror or 'error'})"
    return out, None


def empty_summary(shown: str, notes: Sequence[str] = ()) -> dict:
    """The ``results`` section for a directory that does not exist or cannot be used."""
    return {
        "dir": shown,
        "exists": False,
        "records": 0,
        "attempts": 0,
        "skipped_files": 0,
        "versions": {"1": 0, "2": 0, "other": 0},
        "failures": dict.fromkeys(TAGS, 0),
        "usable": {"total": 0, "new": 0, "existing": 0, "unknown": 0, "distinct_tests": 0},
        "verified_flakes": 0,
        "changes": {
            "files": 0,
            "bytes": 0,
            "missing": 0,
            "corrupt": 0,
            "unreferenced": 0,
            "manifests": {"files": 0, "bytes": 0, "missing": 0, "corrupt": 0, "unreferenced": 0},
            "withheld_by": {"name": 0, "size": 0, "secret": 0},
            "withheld_kinds": {"source": 0, "test": 0, "other": 0},
            "withheld_unknown": 0,
            "over_budget": {"records": 0, "keys": [], "more": 0},
        },
        "files": 0,
        "bytes": 0,
        "notes": sorted(notes),
    }


def summarize(
    directory: Path | str,
    *,
    root: Path | str | None = None,
    max_files: int = MAX_FILES,
    max_bytes: int = MAX_READ,
) -> dict:
    """The ``results`` section of ``dbug status``: counts over the records in ``directory``.

    Everything is recomputed on every call from the record files and ``changes/``. Reading is
    bounded (``max_files`` and ``max_bytes``, newest first); what it skips is counted.
    """
    directory = Path(directory)
    shown = str(directory)
    if root is not None:
        with contextlib.suppress(ValueError):
            shown = directory.relative_to(root).as_posix()
    out = empty_summary(shown)
    if not directory.is_dir():
        return out
    out["exists"] = True
    notes: list[str] = []
    top, problem = _dir_files(str(directory))
    stored, problem2 = _dir_files(str(directory / "changes"))
    diffs = {n: v for n, v in stored.items() if n.endswith(".diff")}
    mans = {n: v for n, v in stored.items() if n.endswith(".json")}
    notes.extend(p for p in (problem, problem2) if p)
    out["files"] = len(top) + len(diffs) + len(mans)
    out["bytes"] = sum(top.values()) + sum(diffs.values()) + sum(mans.values())
    scan = _Scan()
    facts = _Facts()
    for name, rec in _read_records(directory, scan, max_files, max_bytes):
        facts.add(rec, name)
    flakes = facts.finish()
    flake_keys = facts.flakes
    out["records"] = facts.records
    out["attempts"] = facts.attempts
    out["skipped_files"] = scan.skipped
    out["versions"] = dict(scan.versions)
    out["verified_flakes"] = len(flakes)
    usable_ids: set[str] = set()
    for f in facts.failing:
        i, tag, new = f.id, f.tag, f.new
        out["failures"][tag if tag in TAGS else "unknown"] += 1
        if not usable(i, tag, f.states, flake_keys):
            continue
        u = out["usable"]
        u["total"] += 1
        u["unknown" if new is None else ("new" if new else "existing")] += 1
        if i is not None:
            usable_ids.add(i)
    out["usable"]["distinct_tests"] = len(usable_ids)
    ch = out["changes"]
    ch["files"] = len(diffs)
    ch["bytes"] = sum(diffs.values())
    checked = 0
    for h in sorted(facts.hashes):
        if checked >= max_files:
            break
        checked += 1
        if f"{h}.diff" not in diffs:
            ch[
                "corrupt" if os.path.lexists(directory / "changes" / f"{h}.diff") else "missing"
            ] += 1
            continue
        _, why = runstate.read_change(directory, h)
        if why is not None:
            ch["corrupt"] += 1
    if scan.skipped or checked < len(facts.hashes):
        ch["unreferenced"] = None
    else:
        ch["unreferenced"] = sum(1 for n in diffs if n[:-5] not in facts.hashes)
    mn = ch["manifests"]
    mn["files"] = len(mans)
    mn["bytes"] = sum(mans.values())
    checked = 0
    for mh, dh in sorted(facts.manifests.items()):
        if checked >= max_files:
            break
        checked += 1
        if f"{mh}.json" not in mans:
            mn[
                "corrupt" if os.path.lexists(directory / "changes" / f"{mh}.json") else "missing"
            ] += 1
            continue
        if runstate.read_manifest(directory, mh, dh)[1] is not None:
            mn["corrupt"] += 1
    if scan.skipped or checked < len(facts.manifests):
        mn["unreferenced"] = None
    else:
        mn["unreferenced"] = sum(1 for n in mans if n[:-5] not in facts.manifests)
    for by, kinds in facts.withheld.values():
        for k in ch["withheld_by"]:
            ch["withheld_by"][k] += by.get(k, 0)
        for k in ch["withheld_kinds"]:
            ch["withheld_kinds"][k] += kinds.get(k, 0)
    ch["withheld_unknown"] = facts.withheld_unknown
    keys = sorted(facts.over_keys)
    ch["over_budget"] = {
        "records": facts.over_budget,
        "keys": [json.loads(k) for k in keys[:MAX_OVER_KEYS]],
        "more": max(0, len(keys) - MAX_OVER_KEYS),
    }
    out["notes"] = sorted({*notes, *scan.notes()})
    return out


__all__ = [
    "AttemptResult",
    "Attempt",
    "Counts",
    "Entry",
    "Execution",
    "Outcome",
    "Ran",
    "Record",
    "Run",
    "State",
    "Change",
    "ANY",
    "add_attempt",
    "capture_state",
    "entry_to_json",
    "dumps",
    "empty_summary",
    "FlakeEvidence",
    "derive_flakes",
    "load_records",
    "Failing",
    "RecordFacts",
    "Collected",
    "collect",
    "usable",
    "read_change",
    "read_manifest",
    "path_ok",
    "clean_path",
    "summarize",
    "file_name",
    "new_record",
    "parse_key",
    "ran_hash",
    "read",
    "record_run",
    "results_dir",
    "schema_of",
    "select",
    "tag",
    "verified",
    "write",
]
