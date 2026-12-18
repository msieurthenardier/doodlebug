"""The results record format and library (``doodlebug.results``): no JUnit, no CLI."""

from __future__ import annotations

import ast
import json
import subprocess
import sys
import time
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest

from doodlebug import config as config_mod
from doodlebug import git, junit, mapping, results
from doodlebug.discover import Discovery, FoundTest, Member
from doodlebug.errors import ConfigError, GitError, RecordError, UsageError
from doodlebug.results import Counts, Execution
from tests.conftest import commit as commit_
from tests.conftest import git as git_

FIXED = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
CREATED = "2026-01-02T03:04:05Z"
A, B = "a" * 40, "b" * 40


def now():
    return FIXED


def mapper(x):
    return (x.file or x.name, False)


def ex(name, outcome="failed", cls="C", file=None, duration=None):
    return Execution(cls, name, file, outcome, duration)


def make(**kw):
    args = {"key": "pr:7", "run_id": 99, "commit": A, "created": CREATED}
    args.update(kw)
    return results.new_record(**args)


def add(rec, execs, **kw):
    kw.setdefault("source", "junit")
    kw.setdefault("mapper", mapper)
    return results.add_attempt(rec, execs, **kw)


@pytest.fixture(scope="module")
def gitrepo(tmp_path_factory):
    r = tmp_path_factory.mktemp("res") / "repo"
    r.mkdir()
    git_(r, "init", "-q", "-b", "main")
    commit_(r, {"doodlebug.toml": "version = 1\n", "a.txt": "1"})
    git_(r, "checkout", "-q", "-b", "feat")
    commit_(r, {"b.txt": "2"})
    git_(r, "tag", "-a", "-m", "t", "v1")
    commit_(r, {"c.txt": "3"})
    git_(r, "checkout", "-q", "main")
    return r


# --- git ------------------------------------------------------------------------------------
def test_resolve_commit_tag_tree_and_errors(gitrepo):
    repo = git.open_repo(gitrepo)
    head = git_(gitrepo, "rev-parse", "HEAD").strip()
    assert git.resolve_commit(repo, "HEAD") == head
    tagged = git_(gitrepo, "rev-parse", "v1^{commit}").strip()
    assert git.resolve_commit(repo, "v1") == tagged  # peeled
    assert git.tree_of(repo, head) == git_(gitrepo, "rev-parse", "HEAD^{tree}").strip()
    with pytest.raises(GitError, match="not a commit"):
        git.resolve_commit(repo, "HEAD^{tree}")
    with pytest.raises(GitError, match="unknown revision"):
        git.resolve_commit(repo, "nosuch")
    for bad in ("-x", "a\nb", "a\0b", ""):
        with pytest.raises(UsageError):
            git.resolve_commit(repo, bad)


def test_merge_base_and_shallow(gitrepo, tmp_path):
    repo = git.open_repo(gitrepo)
    main, feat = (git.resolve_commit(repo, r) for r in ("main", "feat"))
    assert git.merge_base(repo, main, feat) == main
    assert not git.is_shallow(repo)
    orphan = tmp_path / "o"
    orphan.mkdir()
    git_(orphan, "init", "-q")
    commit_(orphan, {"x": "1"})
    git_(gitrepo, "fetch", "-q", str(orphan), "HEAD:refs/heads/orphan")
    try:
        o = git.resolve_commit(repo, "orphan")
        assert git.merge_base(repo, main, o) is None
    finally:
        git_(gitrepo, "branch", "-q", "-D", "orphan")
    clone = tmp_path / "shallow"
    subprocess.run(
        ["git", "clone", "-q", "--depth", "1", f"file://{gitrepo}", str(clone)], check=True
    )
    assert git.is_shallow(git.open_repo(clone))


# --- config ---------------------------------------------------------------------------------
@pytest.mark.parametrize(
    "value",
    ['""', '"."', '"./"', '"/abs"', '"a/../b"', '".."', '"a\\\\b"', '"C:/x"', "3", "true"],
)
def test_bad_results_dir_syntax(value):
    with pytest.raises(ConfigError, match=r"\[results\]"):
        config_mod.parse(f"version = 1\n[results]\ndir = {value}\n")


def test_results_table_keys():
    assert config_mod.parse("version = 1\n[results]\ndir = 'x/y'\n").results_dir == "x/y"
    assert config_mod.parse("version = 1\n").results_dir is None
    with pytest.raises(ConfigError, match="unknown key"):
        config_mod.parse("version = 1\n[results]\nfoo = 1\n")
    with pytest.raises(ConfigError, match="must be a table"):
        config_mod.parse("version = 1\nresults = 3\n")


def test_results_dir_resolution(gitrepo, tmp_path):
    repo = git.open_repo(gitrepo)
    cfg = config_mod.Config()
    assert results.results_dir(repo, cfg, None) == gitrepo / ".doodlebug" / "results"
    ok = replace(cfg, results_dir="ci/results")
    assert results.results_dir(repo, ok, None) == gitrepo / "ci" / "results"
    out = tmp_path / "anywhere"
    assert results.results_dir(repo, ok, out) == out
    f = tmp_path / "afile"
    f.write_text("x")
    with pytest.raises(UsageError):
        results.results_dir(repo, ok, f)
    for bad in (".git", ".GIT/x", ".git/hooks"):
        with pytest.raises(ConfigError, match=r"\[results\] dir"):
            results.results_dir(repo, replace(cfg, results_dir=bad), None)
    link = gitrepo / "escape"
    link.symlink_to(tmp_path)
    try:
        with pytest.raises(ConfigError, match="outside"):
            results.results_dir(repo, replace(cfg, results_dir="escape/x"), None)
    finally:
        link.unlink()
    bare = tmp_path / "bare.git"
    subprocess.run(["git", "clone", "-q", "--bare", str(gitrepo), str(bare)], check=True)
    with pytest.raises(ConfigError, match="bare"):
        results.results_dir(git.open_repo(bare), cfg, None)
    assert results.results_dir(git.open_repo(bare), cfg, out) == out


# --- keys and names -------------------------------------------------------------------------
def test_parse_key():
    assert results.parse_key("pr:123") == {"pr": 123}
    assert results.parse_key("branch:feature/a") == {"branch": "feature/a"}
    for bad in ("pr:0", "pr:-1", "pr:abc", "pr:", "branch:", "x:1", "pr", "pr:1.5"):
        with pytest.raises(UsageError):
            results.parse_key(bad)


def test_file_names_are_safe_and_distinct():
    n = results.file_name
    assert n({"pr": 5}, 123) == "pr-5-123.json"
    a, b = n({"branch": "feature/a"}, 1), n({"branch": "feature-a"}, 1)
    assert a != b and "/" not in a
    assert n({"branch": "Feature"}, 1) != n({"branch": "feature"}, 1)
    dot = n({"pr": 1}, ".hidden run")
    assert not dot.startswith(".") and "-hidden-run-" in dot and " " not in dot
    long = n({"branch": "x" * 500}, "y" * 500)
    assert len(long) < 200
    assert n({"pr": 1}, "a" * 80) == "pr-1-" + "a" * 80 + ".json"  # fits: no hash
    assert n({"pr": 1}, "é") != n({"pr": 1}, "è")
    assert n({"pr": 1}, "\udcff")  # surrogates are hashable


# --- the format -----------------------------------------------------------------------------
def test_key_order_and_roundtrip_is_byte_identical(tmp_path):
    rec = make(tree=B, target="main", base=A, url="https://ci.example/runs/99")
    rec = add(
        rec,
        [ex("t1"), ex("t1", "passed"), ex("t2", "error", file="f.py", duration=1)],
        files=("a.xml",),
        digest="ab12",
        tested_commit=B,
    ).record
    text = results.dumps(rec)
    top = list(json.loads(text))
    assert top == [
        "schema", "created_by", "key", "run", "commit", "tree", "target", "base",
        "created", "attempts", "tests", "state", "change",
    ]  # fmt: skip
    attempt = json.loads(text)["attempts"][0]
    assert list(attempt) == [
        "n", "source", "tested_commit", "files", "digest", "counts", "ran", "fingerprint",
        "changed",
    ]  # fmt: skip
    assert list(attempt["ran"]) == [
        "tier",
        "count",
        "hash",
        "ids",
        "skipped",
        "truncated",
        "complete",
        "partial",
    ]
    assert list(attempt["counts"]) == [
        "cases", "passed", "failed", "errors", "skipped", "flaky", "unmapped", "truncated",
    ]  # fmt: skip
    entry = json.loads(text)["tests"][0]
    assert list(entry) == [
        "id", "class", "case", "file", "expensive", "outcomes", "duration", "tag", "reason",
        "verified", "broken_by", "new",
    ]  # fmt: skip
    assert text.endswith("}\n") and "\r" not in text
    p = tmp_path / "r.json"
    results.write(rec, p)
    assert p.read_text() == text
    again = results.read(p)
    assert again == rec
    assert results.dumps(again) == text


UNKNOWN = {"zz": {"b": 1, "a": [3, {"y": 1, "x": 2}]}, "aa": "é✓", "m": None}


def _with_unknowns(rec):
    sx = {"x_attempt": UNKNOWN, "a_attempt": 1}
    e = rec.tests[0]
    e = replace(
        e,
        extra={"x_entry": UNKNOWN, "a_entry": 2},
        outcomes=tuple(replace(o, extra={"note": UNKNOWN}) for o in e.outcomes),
    )
    a = rec.attempts[0]
    a = replace(a, extra=sx, counts=replace(a.counts, extra={"c": UNKNOWN}))
    return replace(
        rec,
        extra={"top_z": UNKNOWN, "top_a": 1},
        run=replace(rec.run, extra={"r": UNKNOWN}),
        attempts=(a,),
        tests=(e,),
    )


def test_unknown_keys_survive_at_every_level(tmp_path):
    rec = add(make(), [ex("é✓ test", cls="Ç", duration=0.001)]).record
    rec = _with_unknowns(rec)
    p = tmp_path / "r.json"
    results.write(rec, p)
    back = results.read(p)
    assert back == rec
    raw = json.loads(p.read_text())
    assert list(raw)[-2:] == ["top_a", "top_z"]  # unknown keys last, sorted
    assert list(raw["tests"][0])[-2:] == ["a_entry", "x_entry"]
    assert list(raw["tests"][0]["outcomes"][0]) == ["attempt", "results", "note"]
    assert list(raw["attempts"][0])[-2:] == ["a_attempt", "x_attempt"]
    assert raw["tests"][0]["case"] == "é✓ test"  # not escaped
    assert list(raw["top_z"]) == ["zz", "aa", "m"]  # nested keys keep their order
    assert results.dumps(back) == p.read_text()


def test_durations_and_surrogates(tmp_path):
    rec = add(
        make(),
        [ex("a", duration=1.0), ex("b", duration=0.001), ex("c", duration=1), ex("\udcff bad")],
    ).record
    raw = json.loads(results.dumps(rec))["tests"]
    by_case = {t["case"]: t for t in raw}
    assert by_case["a"]["duration"] == 1.0 and isinstance(by_case["a"]["duration"], float)
    assert by_case["b"]["duration"] == 0.001
    assert by_case["c"]["duration"] == 1.0
    assert "\\udcff" in json.dumps(raw)  # cleaned into backslash text at input
    p = tmp_path / "r.json"
    results.write(rec, p)
    assert results.read(p) == rec
    # a hand-edited int duration converges after one write
    text = p.read_text().replace('"duration": 1.0', '"duration": 1')
    p.write_text(text)
    once = results.dumps(results.read(p))
    q = tmp_path / "q.json"
    q.write_text(once)
    assert results.dumps(results.read(q)) == once != text


def test_verified_is_recomputed_and_defined(tmp_path):
    rec = add(make(), [ex("t", "failed"), ex("t", "passed")]).record
    e = rec.tests[0]
    assert results.verified(e) is None
    assert results.verified(replace(e, tag="flaky")) is True
    only_fail = add(make(), [ex("t", "failed")]).record.tests[0]
    assert results.verified(replace(only_fail, tag="flaky")) is False
    assert results.verified(replace(e, tag="real")) is None
    flaky = replace(rec, tests=(replace(e, tag="flaky"),))
    assert json.loads(results.dumps(flaky))["tests"][0]["verified"] is True
    p = tmp_path / "r.json"
    p.write_text(results.dumps(flaky).replace('"verified": true', '"verified": false'))
    assert results.dumps(results.read(p)) == results.dumps(flaky)  # a hand edit never survives


def mutate(rec, fn):
    raw = json.loads(results.dumps(rec))
    fn(raw)
    return json.dumps(raw)


BASE_REC = add(make(url="https://x.example/1"), [ex("t1"), ex("t2")], files=("a.xml",)).record


@pytest.mark.parametrize(
    "edit, fragment",
    [
        (lambda r: r.update(schema="doodlebug.record/3"), "newer doodlebug"),
        (lambda r: r.update(schema="doodlebug.record/10"), "newer doodlebug"),
        (lambda r: r.update(schema="doodlebug.record/0"), "unsupported"),
        (lambda r: r.update(schema="other/1"), "not a doodlebug record"),
        (lambda r: r.update(commit="ABC"), "commit"),
        (lambda r: r.update(tree="abc"), "tree"),
        (lambda r: r.update(created="2026-01-02"), "created"),
        (lambda r: r.update(key={"pr": True}), "key"),
        (lambda r: r.update(key={"pr": 1, "branch": "x"}), "key"),
        (lambda r: r.update(key={"pr": 0}), "key"),
        (lambda r: r["run"].update(id=""), "run id"),
        (lambda r: r["run"].update(url="ftp://x/y"), "http"),
        (lambda r: r["run"].update(url="https://u:p@x/y"), "user"),
        (lambda r: r.update(target="a:b"), "target"),
        (lambda r: r["tests"][0].update(tag="bogus"), "tag"),
        (lambda r: r["tests"][0].update(**{"class": ""}), "class"),
        (lambda r: r["tests"][0].update(case=None, file=None), "case or a file"),
        (lambda r: r["tests"][0].update(outcomes=[]), "no outcomes"),
        (lambda r: r["tests"][0]["outcomes"][0].update(results=["bogus"]), "unknown result"),
        (lambda r: r["tests"][0]["outcomes"][0].update(results=[]), "results"),
        (lambda r: r["tests"][0]["outcomes"][0].update(attempt=5), "not stored"),
        (lambda r: r["tests"][0].update(duration=-1), "duration"),
        (lambda r: r["tests"][0].update(duration=True), "duration"),
        (lambda r: r["tests"][0].update(reason="a\nb"), "one line"),
        (lambda r: r["tests"][0].update(broken_by="xyz"), "broken_by"),
        (lambda r: r["tests"][0].update(expensive="yes"), "expensive"),
        (lambda r: r["tests"][0].update(verified="yes"), "verified"),
        (lambda r: r["tests"].append(dict(r["tests"][0])), "duplicate"),
        (lambda r: r["attempts"][0].update(n=True), "`n`"),
        (lambda r: r["attempts"][0].update(n=0), "`n`"),
        (lambda r: r["attempts"][0].update(source="x"), "source"),
        (lambda r: r["attempts"][0].update(digest="XYZ"), "digest"),
        (lambda r: r["attempts"][0]["counts"].update(cases=-1), "cases"),
        (lambda r: r["attempts"][0]["counts"].update(cases=1.5), "cases"),
        (lambda r: r["attempts"][0]["counts"].update(failed=True), "failed"),
        (lambda r: r["attempts"].append(dict(r["attempts"][0])), "increasing"),
        (lambda r: r["attempts"][0]["files"].append(""), "files"),
        (lambda r: r.pop("tree"), "lacks"),
        (
            lambda r: r["tests"].extend(
                dict(r["tests"][0], id=str(i), case=str(i)) for i in range(600)
            ),
            "at most 500",
        ),
        (lambda r: r["tests"][0]["outcomes"][0].update(results=["failed"] * 51), "1 to 50"),
        (lambda r: r.update(attempts=r["attempts"] * 101), "at most 100"),
    ],
)
def test_read_rejects_invalid(tmp_path, edit, fragment):
    p = tmp_path / "r.json"
    p.write_text(mutate(BASE_REC, edit))
    with pytest.raises(RecordError, match=fragment) as err:
        results.read(p)
    assert "r.json" in str(err.value)


def test_read_rejects_bad_files(tmp_path):
    p = tmp_path / "r.json"
    good = results.dumps(BASE_REC)
    for data, frag in (
        (b"\xef\xbb\xbf" + good.encode(), "byte order"),
        (b"\xff\xfe{}", "UTF-8"),
        (b"{not json", "invalid JSON"),
        (b"[]", "object"),
        (good.replace('"commit"', 'NaN, "commit"').encode(), "invalid JSON"),
        (b'{"schema": "doodlebug.record/1", "x": NaN}', "NaN"),
        (b'{"schema": "doodlebug.record/1", "x": Infinity}', "Infinity"),
        (b'{"schema": "doodlebug.record/1", "schema": 2}', "duplicate"),
        (b"[" * 100000, "invalid JSON"),
    ):
        p.write_bytes(data)
        with pytest.raises(RecordError, match=frag):
            results.read(p)
    with pytest.raises(RecordError, match="cannot read"):
        results.read(tmp_path / "missing.json")


def test_read_order_invariants(tmp_path):
    rec = add(make(), [ex("t")], n=1).record
    rec = add(rec, [ex("t", "passed")], n=2).record
    p = tmp_path / "r.json"
    p.write_text(mutate(rec, lambda r: r["tests"][0]["outcomes"].reverse()))
    with pytest.raises(RecordError, match="increasing"):
        results.read(p)
    p.write_text(mutate(rec, lambda r: r["attempts"].reverse()))
    with pytest.raises(RecordError, match="increasing"):
        results.read(p)


def test_dumps_validates_what_replace_sets():
    e = BASE_REC.tests[0]
    for bad in (
        replace(e, tag="nope"),
        replace(e, reason="two\nlines"),
        replace(e, reason=""),
        replace(e, broken_by="short"),
        replace(e, duration=float("nan")),
        replace(e, duration=float("inf")),
    ):
        with pytest.raises(RecordError):
            results.dumps(replace(BASE_REC, tests=(bad,)))
    with pytest.raises(RecordError):
        results.dumps(replace(BASE_REC, extra={"x": {1, 2}}))
    with pytest.raises(RecordError):
        results.dumps(replace(BASE_REC, extra={"x": float("nan")}))
    good = replace(e, tag="real", reason="why", broken_by=B)
    assert "why" in results.dumps(replace(BASE_REC, tests=(good,)))


def test_dumps_resorts_entries():
    e1, e2 = BASE_REC.tests
    flipped = replace(BASE_REC, tests=(e2, e1))
    assert results.dumps(flipped) == results.dumps(BASE_REC)
    nullid = replace(e1, id=None)
    ids = [
        t["id"] for t in json.loads(results.dumps(replace(BASE_REC, tests=(e2, nullid))))["tests"]
    ]
    assert ids[0] is None  # null ids sort first


def test_new_record_validation():
    for kw in (
        {"commit": "abc"},
        {"commit": A.upper()},
        {"tree": "x"},
        {"base": "x"},
        {"url": "ftp://x"},
        {"url": "https://u@x/"},
        {"url": "https://x/ y"},
        {"created": "yesterday"},
        {"run_id": ""},
        {"key": "pr:0"},
    ):
        with pytest.raises(UsageError):
            make(**kw)
    for t in ("-x", "a:b", "a^", "a~1", "a..b", "a\nb", ""):
        with pytest.raises(UsageError):
            make(target=t)
    assert make(run_id=12).run.id == "12"
    assert make(commit="c" * 64).commit == "c" * 64
    assert make(created=None, now=now).created == CREATED
    long = make(url="https://x.example/" + "a" * 3000)
    assert len(long.run.url) == 2000 and long.run.url.endswith("…")
    assert len(make(run_id="r" * 500).run.id) == 200


# --- merging --------------------------------------------------------------------------------
def test_identity_cleaning_and_caps():
    rec = add(
        make(),
        [
            Execution("", "t", None, "failed", None),
            Execution(None, "", "p.py", "failed", None),
            Execution("C", "x" * 400, None, "failed", None),
            Execution("C", "x" * 400 + "y", None, "failed", None),  # same 300 chars: one identity
        ],
    ).record
    keys = {(e.class_, e.case[:5] if e.case else None, e.file) for e in rec.tests}
    assert (None, "t", None) in keys and (None, None, "p.py") in keys
    long = [e for e in rec.tests if e.class_ == "C"]
    assert len(long) == 1 and len(long[0].case) == 300 and long[0].case.endswith("…")
    assert len(long[0].outcomes[0].results) == 2
    with pytest.raises(ValueError):
        add(make(), [Execution("C", "", None, "failed", None)])
    with pytest.raises(ValueError):
        add(make(), [ex("t", "weird")])


def test_merge_semantics_across_attempts():
    calls = []

    def counting(x):
        calls.append((x.classname, x.name))
        return (f"id:{x.name}", True)

    r1 = add(
        make(),
        [ex("a", "skipped"), ex("a", "failed"), ex("b", "passed"), ex("c", "failed", duration=0.5)],
        mapper=counting,
        n=1,
    )
    assert sorted(calls) == [("C", "a"), ("C", "b"), ("C", "c")]  # passing-only mapped too
    assert [e.case for e in r1.record.tests] == ["a", "c"]  # b passed: no entry
    a = results.select(r1.record, case="a")[0]
    assert a.outcomes[0].results == ("skipped", "failed") and a.id == "id:a"
    calls.clear()
    r2 = add(
        r1.record,
        [ex("a", "passed"), ex("b", "failed"), ex("c", "passed", duration=0.25)],
        mapper=counting,
        n=2,
    )
    assert calls == [("C", "b")]  # a and c are stored: the mapper is not called for them
    rec = r2.record
    assert [e.case for e in rec.tests] == ["a", "b", "c"]
    c = results.select(rec, case="c")[0]
    assert [(o.attempt, o.results) for o in c.outcomes] == [(1, ("failed",)), (2, ("passed",))]
    assert c.duration == 0.75 and c.expensive is True
    assert results.select(rec, case="b")[0].outcomes[0].attempt == 2
    assert r2.counts == Counts(3, 2, 1, 0, 0, 0, 0, 0)
    r1c = r1.counts
    assert (r1c.cases, r1c.passed, r1c.failed, r1c.flaky) == (3, 1, 2, 0)
    # flaky within one attempt: failed then passed, counted passed and flaky
    r3 = add(make(), [ex("f", "failed"), ex("f", "passed"), ex("g", "error")])
    assert (r3.counts.passed, r3.counts.errors, r3.counts.flaky) == (1, 1, 1)
    assert r3.counts.unmapped == 0 and r3.failing


def test_unmapped_truncated_and_dropped_counts():
    nomap = lambda x: (None, None)  # noqa: E731
    r = add(make(), [ex("a"), ex("b", "passed")], mapper=nomap)
    assert r.counts.unmapped == 2
    assert results.select(r.record, id=None) == r.record.tests
    many = [ex(f"t{i:04}") for i in range(520)]
    r = add(make(), many)
    assert len(r.record.tests) == 500 and r.counts.truncated == 20
    assert r.counts.cases == 520 and r.counts.failed == 520
    assert any("500" in n for n in r.notes)
    # later attempt: existing identities still update when the cap is reached
    r2 = add(r.record, [ex("t0000", "passed"), ex("new")])
    assert len(r2.record.tests) == 500 and r2.counts.truncated == 1
    assert results.select(r2.record, case="t0000")[0].outcomes[-1].results == ("passed",)
    retry = add(make(), [ex("t")] * 60)
    assert len(retry.record.tests[0].outcomes[0].results) == 50
    assert retry.counts.results_dropped == 10
    assert json.loads(results.dumps(retry.record))["attempts"][0]["counts"]["results_dropped"] == 10
    assert "results_dropped" not in json.loads(results.dumps(r.record))["attempts"][0]["counts"]


def test_duration_sums_known_values_only():
    r = add(
        make(),
        [ex("a", duration=0.1), ex("a", duration=0.2), ex("a", duration=float("nan")),
         ex("a", duration=-3), ex("b", duration=None), ex("c", duration=float("inf"))],
    )  # fmt: skip
    d = {e.case: e.duration for e in r.record.tests}
    assert d == {"a": 0.3, "b": None, "c": None}


def test_attempt_numbers():
    r1 = add(make(), [ex("a")], digest="aa", files=("x.xml",))
    assert r1.n == 1 and r1.status == "added"
    same = add(r1.record, [ex("a")], digest="aa")  # a CI retry of the record job
    assert same.status == "noop" and same.record is r1.record and same.n == 1
    assert same.counts == r1.counts and "already recorded as attempt 1" in same.notes[0]
    r2 = add(r1.record, [ex("a", "passed")], digest="bb")
    assert r2.n == 2
    again = add(r2.record, [ex("zzz")], digest="aa", n=1)  # given n, present, same digest
    assert again.status == "noop" and again.n == 1
    with pytest.raises(RecordError, match="different input"):
        add(r2.record, [ex("a")], digest="cc", n=2)
    with pytest.raises(RecordError, match="different input"):
        add(r2.record, [ex("a")], digest=None, n=2)
    with pytest.raises(RecordError, match="in order"):
        add(add(r2.record, [ex("a")], n=5).record, [ex("a")], n=3)
    gap = add(r2.record, [ex("a", "passed")], n=5)
    assert gap.n == 5 and [a.n for a in gap.record.attempts] == [1, 2, 5]
    assert add(gap.record, [ex("a")]).n == 6
    lib1 = add(make(), [ex("a")], source="library")
    lib2 = add(lib1.record, [ex("a")], source="library")  # null digest: never a no-op
    assert lib2.n == 2 and lib2.status == "added"
    with pytest.raises(UsageError):
        add(make(), [ex("a")], n=0)


def test_hundred_attempt_cap():
    rec = make()
    for i in range(100):
        rec = add(rec, [ex("a", "failed" if i == 0 else "passed")]).record
    assert len(rec.attempts) == 100
    with pytest.raises(RecordError, match="at most 100"):
        add(rec, [ex("a")])
    green = add(rec, [ex("a", "passed")])
    assert green.status == "capped" and green.record is rec and "100" in green.notes[0]


def test_library_counts_are_computed_unless_given():
    execs = [ex("a"), ex("b", "passed"), ex("c", "skipped"), ex("d", "error")]
    r = add(make(), execs, source="library")
    assert (r.counts.cases, r.counts.passed, r.counts.failed) == (4, 1, 1)
    assert (r.counts.errors, r.counts.skipped, r.counts.unmapped) == (1, 1, 0)
    assert results.from_json(json.loads(results.dumps(r.record))).attempts[0].counts == r.counts
    given = add(make(), [ex("a")], source="library", counts=Counts(1, 0, 1, 0, 0, 0, 0, 0))
    assert given.counts.cases == 1


def test_label_resolution_order_and_validation():
    env = {"DOODLEBUG_RUN_LABEL": "runner", "CI": "true"}
    assert results.resolve_label("agent:developer", env) == ("agent:developer", [])
    assert results.resolve_label(None, env) == ("runner", [])
    assert results.resolve_label(None, {"CI": "True"}) == ("ci", [])
    assert results.resolve_label(None, {"CI": "0"}) == (None, [])
    assert results.resolve_label(None, {}) == (None, [])
    for bad in ("has space", "x" * 65, "", "é", "/home/u", "~x"):
        label, notes = results.resolve_label(bad, env)
        assert label is None and len(notes) == 1  # dropped, with a note, never an error
    assert results.resolve_label("x" * 64, {})[0] == "x" * 64


def test_run_label_and_selection_are_stored_validated_and_survive_a_tag(tmp_path):
    secret = "gh" + "p_" + "A1" * 20
    rec = make(label="agent:developer", selection=["-k", "export", secret, *["t"] * 40])
    assert rec.run.selection[:3] == ("-k", "export", "<withheld>") and len(rec.run.selection) == 32
    assert len(make(selection=["x" * 300]).run.selection[0]) == 200
    odd = make(selection=["-k", "a/../b", "/abs/t.py", "--deselect=/h/t.py::t", "C:\\x", "t/../u"])
    assert odd.run.selection == (
        "-k", "a/../b", "<outside>", "--deselect=<outside>", "<outside>", "<outside>",
    )  # fmt: skip
    rec = add(rec, [ex("a", file="t/a.py")]).record
    path = tmp_path / "r.json"
    results.write(rec, path)
    new, _ = results.tag(results.read(path), "t/a.py", as_="real")
    results.write(new, path)
    back = results.read(path)
    assert back.run.label == "agent:developer" and back.run.selection == rec.run.selection
    raw = json.loads(path.read_text())
    del raw["run"]["label"], raw["run"]["selection"]  # optional on read
    assert results.from_json(raw).run.label is None
    for bad in (replace(rec.run, label="a b"), replace(rec.run, selection=("x" * 201,))):
        with pytest.raises(RecordError):
            results.validate(replace(rec, run=bad))


def test_library_record_round_trips(tmp_path):
    rec = make(created="2025-06-01T00:00:00Z", target="main", base=B)
    rec = add(
        rec,
        [Execution(None, "", "e2e/panels.spec.ts", "failed", None)],
        source="library",
        mapper=lambda x: (x.file, None),
    ).record
    e = rec.tests[0]
    assert (e.id, e.class_, e.case, e.file) == (
        "e2e/panels.spec.ts",
        None,
        None,
        "e2e/panels.spec.ts",
    )
    assert e.duration is None and rec.attempts[0].tested_commit is None
    assert rec.attempts[0].digest is None and rec.created == "2025-06-01T00:00:00Z"
    p = tmp_path / "lib.json"
    results.write(rec, p)
    assert results.read(p) == rec
    assert results.dumps(results.read(p)) == p.read_text()


def test_select_sentinel():
    rec = add(make(), [Execution(None, "", "f.py", "failed", None), ex("a")]).record
    assert len(results.select(rec)) == 2
    assert len(results.select(rec, case=None)) == 1
    assert results.select(rec, class_="C")[0].case == "a"
    assert results.select(rec, file="nope") == ()


def test_atomic_write_cleans_up(tmp_path, monkeypatch):
    p = tmp_path / "d" / "r.json"
    p.parent.mkdir()
    results.write(BASE_REC, p)
    before = p.read_text()
    monkeypatch.setattr("os.replace", lambda *a: (_ for _ in ()).throw(OSError("boom")))
    with pytest.raises(OSError):
        results.write(replace(BASE_REC, created="2026-02-02T00:00:00Z"), p)
    assert p.read_text() == before
    assert [f.name for f in p.parent.iterdir()] == ["r.json"]  # no temp file left
    with pytest.raises(RecordError):
        results.write(replace(BASE_REC, commit="bad"), tmp_path / "d" / "no.json")
    assert [f.name for f in p.parent.iterdir()] == ["r.json"]


# --- record_run -----------------------------------------------------------------------------
def run(gitrepo, execs, out, **kw):
    kw.setdefault("key", "pr:7")
    kw.setdefault("run_id", 55)
    kw.setdefault("mapper", mapper)
    kw.setdefault("now", now)
    kw.setdefault("config", config_mod.Config())
    kw.setdefault("target", "main")
    return results.record_run(execs, repo=git.open_repo(gitrepo), out=out, **kw)


def test_record_run_writes_merges_and_summarizes(gitrepo, tmp_path):
    out = tmp_path / "out"
    s = run(gitrepo, [ex("a"), ex("b", "passed")], out, commit="feat", digest="d1", notes=("n0",))
    assert s["schema"] == "doodlebug.record/2" and s["written"] and s["attempt"] == 1
    assert s["entries"] == 1 and s["notes"][0] == "n0"
    path = Path(s["path"])
    assert path == out / "pr-7-55.json"
    rec = results.read(path)
    feat = git_(gitrepo, "rev-parse", "feat").strip()
    main = git_(gitrepo, "rev-parse", "main").strip()
    assert rec.commit == feat and rec.base == main and rec.target == "main"
    assert rec.tree == git_(gitrepo, "rev-parse", "feat^{tree}").strip()
    assert rec.created == CREATED and rec.created_by.startswith("doodlebug ")
    before = path.read_bytes()
    noop = run(
        gitrepo, [ex("a")], out, commit="feat", digest="d1", now=lambda: datetime(2030, 1, 1)
    )
    assert noop["written"] is False and noop["attempt"] == 1 and noop["entries"] == 1
    assert "already recorded as attempt 1" in noop["notes"]
    assert path.read_bytes() == before
    s2 = run(gitrepo, [ex("a", "passed")], out, commit="feat", digest="d2", tested_commit="HEAD")
    assert s2["written"] and s2["attempt"] == 2
    rec = results.read(path)
    assert rec.created == CREATED  # never rewritten
    assert rec.attempts[1].tested_commit == git_(gitrepo, "rev-parse", "HEAD").strip()
    assert [o.attempt for o in rec.tests[0].outcomes] == [1, 2]
    # same file, different commit or run: refused
    with pytest.raises(RecordError, match="commit"):
        run(gitrepo, [ex("a")], out, commit="main", digest="d3")
    # a renamed file (different content under this name) is caught by key and run id
    other = rec.run
    path.write_text(results.dumps(replace(rec, run=replace(other, id="999"))))
    with pytest.raises(RecordError, match="run id"):
        run(gitrepo, [ex("a")], out, commit="feat")
    path.write_text(results.dumps(replace(rec, key={"pr": 8})))
    with pytest.raises(RecordError, match="key"):
        run(gitrepo, [ex("a")], out, commit="feat")


def test_green_first_run_writes_a_record(gitrepo, tmp_path):
    out = tmp_path / "out"
    s = run(gitrepo, [ex("a", "passed"), ex("b", "skipped")], out)
    assert s["written"] is True and s["entries"] == 0 and s["attempt"] == 1
    assert s["path"] == str(out / "pr-7-55.json")
    rec = results.read(s["path"])
    assert rec.tests == () and rec.attempts[0].counts.cases == 2
    assert rec.attempts[0].ran.ids == ("a", "b") and rec.attempts[0].ran.skipped == ("b",)
    s = run(gitrepo, [ex("a")], out)
    assert s["written"] and s["attempt"] == 2  # a later failing call is attempt 2
    assert s["entries"] == 1
    empty = run(gitrepo, [], out)  # file exists: an empty attempt is appended
    assert empty["written"] and empty["attempt"] == 3 and empty["counts"]["cases"] == 0


def test_empty_input_writes_nothing(gitrepo, tmp_path):
    out = tmp_path / "out"
    s = run(gitrepo, [], out)
    assert s["written"] is False and "no test cases in the input" in s["notes"]
    assert not out.exists()


def test_record_run_full_attempt_cap_with_green_input(gitrepo, tmp_path):
    out = tmp_path / "out"
    run(gitrepo, [ex("a")], out)
    rec = results.read(out / "pr-7-55.json")
    full = replace(rec, attempts=tuple(replace(rec.attempts[0], n=i) for i in range(1, 101)))
    full = replace(
        full,
        tests=tuple(replace(e, outcomes=(replace(e.outcomes[0], attempt=1),)) for e in full.tests),
    )
    results.write(full, out / "pr-7-55.json")
    s = run(gitrepo, [ex("a", "passed")], out)
    assert s["written"] is False and any("100" in n for n in s["notes"])
    with pytest.raises(RecordError, match="at most 100"):
        run(gitrepo, [ex("a")], out)


def test_record_run_base_notes_and_errors(gitrepo, tmp_path):
    out = tmp_path / "out"
    s = run(gitrepo, [ex("a")], out, target="nosuch", commit="feat", run_id=1)
    assert any("target branch is not available" in n for n in s["notes"])
    assert results.read(s["path"]).base is None
    s = run(gitrepo, [ex("a")], out, target=None, commit="feat", run_id=2)
    assert results.read(s["path"]).target is None
    with pytest.raises(RecordError, match="fetch"):
        run(gitrepo, [ex("a")], out, commit="deadbeef" * 5, run_id=3)
    with pytest.raises(RecordError, match="not a commit"):
        run(gitrepo, [ex("a")], out, commit="feat^{tree}", run_id=3)
    with pytest.raises(RecordError, match="tested commit"):
        run(gitrepo, [ex("a")], out, commit="feat", tested_commit="nosuch", run_id=3)
    with pytest.raises(UsageError):
        run(gitrepo, [ex("a")], out, target="a:b", run_id=3)
    with pytest.raises(UsageError):
        run(gitrepo, [ex("a")], out, key="pr:abc", run_id=3)
    assert not (out / "pr-7-3.json").exists()
    out.mkdir(exist_ok=True)
    (out / "pr-7-4.json").write_text("not json")
    with pytest.raises(RecordError, match="pr-7-4.json"):
        run(gitrepo, [ex("a")], out, run_id=4)
    assert (out / "pr-7-4.json").read_text() == "not json"  # never overwritten


def test_record_run_origin_target_wins_and_shallow(gitrepo, tmp_path):
    clone = tmp_path / "c"
    subprocess.run(["git", "clone", "-q", f"file://{gitrepo}", str(clone)], check=True)
    git_(clone, "checkout", "-q", "-b", "feat", "origin/feat")
    old = git_(clone, "rev-parse", "origin/main").strip()
    orphan = git_(clone, "commit-tree", "-m", "x", git.empty_tree(git.open_repo(clone))).strip()
    git_(clone, "branch", "-q", "-f", "main", orphan)  # a stale local main with no shared history
    s = results.record_run(
        [ex("a")], repo=git.open_repo(clone), config=config_mod.Config(), key="pr:1", run_id=1,
        commit="feat", target="main", out=tmp_path / "o", mapper=mapper, now=now,
    )  # fmt: skip
    assert results.read(s["path"]).base == old  # origin/main, not the local one
    shallow = tmp_path / "s"
    subprocess.run(
        ["git", "clone", "-q", "--depth", "1", "-b", "feat", f"file://{gitrepo}", str(shallow)],
        check=True,
    )
    s = results.record_run(
        [ex("a")], repo=git.open_repo(shallow), config=config_mod.Config(), key="pr:1", run_id=2,
        target="main", out=tmp_path / "o", mapper=mapper, now=now,
    )  # fmt: skip
    assert results.read(s["path"]).base is None
    assert any("history is shallow" in n for n in s["notes"])


def test_record_run_reads_the_config(gitrepo, tmp_path):
    repo = git.open_repo(gitrepo)
    cfg = tmp_path / "c.toml"
    cfg.write_text("version = 1\n[results]\ndir = 'ci/res'\n")
    try:
        s = results.record_run(
            [ex("a")], repo=repo, config_path=cfg, key="branch:feature/x", run_id="r 1",
            mapper=mapper, now=now,
        )  # fmt: skip
        assert Path(s["path"]).parent == gitrepo / "ci" / "res"
        assert Path(s["path"]).name.startswith("branch-feature-x-")
    finally:
        import shutil

        shutil.rmtree(gitrepo / "ci", ignore_errors=True)
    with pytest.raises(ConfigError):
        results.record_run([ex("a")], repo=repo, config_path=tmp_path / "none.toml", key="pr:1",
                           run_id=1, mapper=mapper)  # fmt: skip


# --- structure and bounds -------------------------------------------------------------------
def test_results_imports_no_engine_cache_or_semantic():
    src = Path(results.__file__).read_text()
    names = set()
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.Import):
            names |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            names.add(base)
            names |= {f"{base}.{a.name}" for a in node.names}
    banned = ("engine", "pipeline", "semantic", "cache")
    for n in names:
        assert not any(part in banned for part in n.split(".")), n


def test_importing_results_loads_nothing_heavy():
    code = (
        "import sys, doodlebug.results, doodlebug.runstate\n"
        "bad = [m for m in ('torch', 'numpy', 'transformers', 'mcp', 'anyio', 'pydantic')\n"
        "       if m in sys.modules]\n"
        "assert not bad, bad\n"
    )
    out = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr


def _timed(rec, execs):
    t = time.perf_counter()
    add(rec, execs)
    return time.perf_counter() - t


def test_add_attempt_scales_linearly():
    seed = add(make(), [ex(f"seed{i}") for i in range(500)]).record
    assert len(seed.tests) == 500

    def load(n):
        # new failing identities (truncation path) mixed with one identity repeated (retry path)
        return [ex(f"new{i % 5000}") if i % 2 else ex("retry") for i in range(n)]

    small = min(_timed(seed, load(2000)) for _ in range(3))
    big = min(_timed(seed, load(20000)) for _ in range(3))
    assert big < 2.0
    assert big < 20 * max(small, 1e-4)


# --- the JUnit mapper (doodlebug.mapping) -------------------------------------------------------
FIXTURES = Path(__file__).parent / "fixtures" / "junit"


def disc(*paths, siblings=()):
    """A hand-made Discovery (no git): each path is a test, ``siblings`` are (owner, member)."""
    d = Discovery()
    for p in paths:
        d.tests[p] = FoundTest(p, p.startswith("tests/e2e/"), [Member(p, "0" * 40, "git")])
    for owner, member in siblings:
        d.tests[owner].members.append(Member(member, "0" * 40, "git"))
    return d


MAPPED_REPO = disc(
    "tests/e2e/test_login.py",
    "tests/e2e/test_flaky.py",
    "web/e2e/login.spec.ts",
    "web/e2e/a.spec.ts",
    "web/src/utils.test.ts",
    "crates/fixture-project/tests/basic.rs",
    "crates/other/tests/basic.rs",
    "src/test/java/com/acme/LoginIT.java",
    "src/test/java/org/acme/FlakyTest.java",
    "pkg/foo_test.go",
    "tests.py",
    "pytest.py",
)


def map_file(name, discovery=MAPPED_REPO):
    index = mapping.build_index(discovery)
    report = junit.read([str(FIXTURES / name)])
    return [(x.name, mapping.classify(index, x)) for x in report.executions]


def ids(name, discovery=MAPPED_REPO):
    return {n: m.id for n, m in map_file(name, discovery)}


@pytest.mark.parametrize("name", ["pytest-xunit2.xml", "pytest-xunit1.xml"])
def test_pytest_maps_including_the_class_form(name):
    got = {m.id for _, m in map_file(name)}
    assert got == {"tests/e2e/test_login.py"}


def test_pytest_rerunfailures_and_expensive_flag():
    got = {n: m for n, m in map_file("pytest-rerunfailures.xml")}
    assert {m.id for m in got.values()} == {"tests/e2e/test_flaky.py"}
    assert all(m.expensive is True for m in got.values())


@pytest.mark.parametrize(
    "name",
    [
        "playwright.xml",  # classname relative to testDir
        "playwright-project-name.xml",  # "[chromium] " in the name, which is never a candidate
        "playwright-classname-prefix.xml",  # "[chromium] " in the classname: stripped
        "playwright-retries.xml",
        "playwright-abs.xml",  # an absolute runner path maps through its tail
    ],
)
def test_playwright_shapes_map(name):
    got = {m.id for _, m in map_file(name)}
    assert got <= {"web/e2e/login.spec.ts", "web/e2e/a.spec.ts"} and None not in got and got


def test_playwright_prefix_in_suite_name_alone_does_not_hide_the_classname():
    index = mapping.build_index(MAPPED_REPO)
    x = results.Execution(
        "[chromium] \u203a e2e/login.spec.ts", "t", None, "failed", None, "chromium"
    )
    assert mapping.map_execution(index, x)[0] == "web/e2e/login.spec.ts"
    y = results.Execution("[chromium] e2e/login.spec.ts", "t", None, "failed", None, None)
    assert mapping.map_execution(index, y)[0] == "web/e2e/login.spec.ts"


def test_jest_maps_only_with_a_file_attribute():
    assert set(ids("jest-file.xml").values()) == {"web/src/utils.test.ts"}
    assert set(ids("jest-default.xml").values()) == {None}


def test_nextest_integration_tests_map_when_unique_or_through_the_crate():
    got = ids("nextest.xml")
    assert got["test_ok"] == "crates/fixture-project/tests/basic.rs"  # basic exists in two crates
    assert got["unit::tests::works"] is None  # a one-part classname is not a dotted name
    only = disc("crates/fixture-project/tests/basic.rs")
    assert ids("nextest.xml", only)["test_ok"] == "crates/fixture-project/tests/basic.rs"
    index = mapping.build_index(disc("crates/a/tests/basic.rs", "crates/b/tests/basic.rs"))
    x = results.Execution("nocrate::basic", "t", None, "failed", None, "nocrate::basic")
    assert mapping.classify(index, x) == (None, None, True)


def test_surefire_maps_with_inner_classes():
    got = ids("surefire.xml")
    assert set(got.values()) == {"src/test/java/com/acme/LoginIT.java"}
    assert set(ids("surefire-flaky.xml").values()) == {"src/test/java/org/acme/FlakyTest.java"}


def test_go_is_unmapped_by_design():
    got = ids("gotest.xml")
    assert set(got.values()) == {None}


def test_negatives():
    index = mapping.build_index(MAPPED_REPO)

    def m(classname=None, name="t", file=None, suite=None):
        return mapping.classify(
            index, results.Execution(classname, name, file, "failed", None, suite)
        )

    assert m("app.tests.TestFoo").id is None  # never a lone tests.py
    assert m(suite="pytest").id is None and m(classname="pytest").id is None  # never pytest.py
    assert m("pkg.mod.Foo").id is None
    assert m("test_login.TestLogin").id is None  # flat pytest layout is a known limit
    assert m("a.b..c").id is None and m("a b.c").id is None
    assert m(file="../tests/e2e/test_login.py").id is None
    assert m(file="tests/e2e/../e2e/test_login.py").id is None
    assert m("utils.format title").id is None  # a space: not a dotted name


def test_paths_are_normalized():
    index = mapping.build_index(MAPPED_REPO)
    for f in (
        "tests\\e2e\\test_login.py",
        "./tests/e2e/test_login.py",
        "C:\\w\\tests\\e2e\\test_login.py",
        "/home/runner/work/r/r/tests/e2e/test_login.py",
        "e2e/test_login.py",
        "test_login.py",
        "tests/e2e/test_login",  # no extension: stem keys
    ):
        x = results.Execution(None, "t", f, "failed", None)
        assert mapping.map_execution(index, x) == ("tests/e2e/test_login.py", True), f


def test_siblings_map_to_their_owner_and_are_not_ambiguous_with_it():
    d = disc("tests/foo.rs", "tests/bar.rs", siblings=[("tests/foo.rs", "tests/foo.stderr")])
    index = mapping.build_index(d)
    for f in ("tests/foo.stderr", "tests/foo.rs", "tests/foo"):
        assert (
            mapping.map_execution(index, results.Execution(None, "t", f, "failed", None))[0]
            == "tests/foo.rs"
        )
    clash = disc("a/x.py", "b/x.txt")
    x = results.Execution(None, "t", "x.py", "failed", None)
    assert mapping.classify(mapping.build_index(clash), x).id == "a/x.py"
    two = disc("a/x.py", "b/x.py")
    assert mapping.classify(mapping.build_index(two), x) == (None, None, True)
    longer = results.Execution(None, "t", "b/x.py", "failed", None)
    assert mapping.classify(mapping.build_index(two), longer).id == "b/x.py"


def test_an_ambiguous_candidate_falls_through_to_the_next():
    index = mapping.build_index(disc("a/x.py", "b/x.py", "c/y.py"))
    x = results.Execution(None, "t", "x.py", "failed", None, "c/y.py")
    assert mapping.classify(index, x).id == "c/y.py"


def test_the_core_names_no_consumer():
    src = Path(mapping.__file__).read_text() + Path(junit.__file__).read_text()
    for word in ("the-one", "grafana"):
        assert word not in src.lower()


def test_reading_and_mapping_scale_linearly(tmp_path):
    tests = [f"tests/pkg{i % 50}/mod{i}/test_{i}.py" for i in range(5000)]
    index = mapping.build_index(disc(*tests))

    def build(n):
        cases = "".join(
            f'<testcase classname="tests.pkg{i % 50}.mod{i % 5000}.test_{i % 5000}" name="t{i}">'
            + ("<failure/>" if i % 7 == 0 else "")
            + "</testcase>"
            for i in range(n)
        )
        p = tmp_path / f"big{n}.xml"
        p.write_text(f'<testsuite name="s" tests="{n}">{cases}</testsuite>')
        return p

    def run(p):
        t = time.perf_counter()
        execs = junit.read([str(p)]).executions
        for x in execs:
            mapping.classify(index, x)
        return time.perf_counter() - t, len(execs)

    small_p, big_p = build(2000), build(20_000)
    small = min(run(small_p)[0] for _ in range(3))
    big_t, big_n = min(run(big_p) for _ in range(2))
    assert big_n == 20_000
    assert big_t < 5.0
    assert big_t < 20 * max(small, 5e-3)  # 10x the input, well under 20x the time


# --- tag ---------------------------------------------------------------------------------------
def _tag_record():
    rec = results.new_record(key="pr:3", run_id="1", commit=A, created=CREATED)
    execs = [
        ex("t1", "failed", file="a.py"),
        ex("t1", "passed", file="a.py"),
        ex("t2", "failed", file="a.py"),
    ]
    return results.add_attempt(rec, execs, source="junit", mapper=mapper).record


def test_tag_is_pure_and_changes_only_the_tagged_entries():
    rec = _tag_record()
    new, tagged = results.tag(rec, "a.py", as_="flaky", reason="  ok  ", case="t1")
    assert [e.case for e in tagged] == ["t1"] and tagged[0].reason == "ok"
    assert {e.case: e.tag for e in rec.tests} == {"t1": "unknown", "t2": "unknown"}  # untouched
    assert {e.case: e.tag for e in new.tests} == {"t1": "flaky", "t2": "unknown"}
    assert results.verified(tagged[0]) is True
    assert results.entry_to_json(tagged[0])["verified"] is True
    assert results.dumps(new)  # still valid


def test_tag_unmapped_selection_and_errors_carry_detail():
    rec = results.add_attempt(
        results.new_record(key="pr:3", run_id="1", commit=A, created=CREATED),
        [ex("u", "failed", cls="X"), ex("u", "failed", cls="Y")],
        source="junit",
        mapper=lambda x: (None, None),
    ).record
    with pytest.raises(UsageError, match="at least one"):
        results.tag(rec, None, as_="real")
    with pytest.raises(UsageError) as info:
        results.tag(rec, None, as_="real", case="u")
    assert info.value.detail["total"] == 2
    new, tagged = results.tag(rec, None, as_="real", class_="X")
    assert [e.class_ for e in tagged] == ["X"] and len(new.tests) == 2
    with pytest.raises(UsageError):
        results.tag(rec, "nope", as_="bogus")
    assert UsageError("x").detail == {}


def test_git_is_ignored_asks_about_a_path_that_does_not_exist(tmp_path):
    r = tmp_path / "r"
    r.mkdir()
    git_(r, "init", "-q")
    (r / ".gitignore").write_text("/.doodlebug/results/\n")
    repo = git.open_repo(r)
    assert git.is_ignored(repo, ".doodlebug/results/README.md") is True
    assert git.is_ignored(repo, "other/README.md") is False


# --- record version 2: `ran`, keys, local defaults ---------------------------------------------
V1_TEXT = json.dumps(
    {
        "schema": "doodlebug.record/1",
        "created_by": "doodlebug 0.1.1",
        "key": {"pr": 7},
        "run": {"id": "99", "url": None},
        "commit": A,
        "tree": None,
        "target": None,
        "base": None,
        "created": CREATED,
        "attempts": [
            {
                "n": 1,
                "source": "junit",
                "tested_commit": None,
                "files": ["a.xml"],
                "digest": "ab",
                "counts": {
                    "cases": 1,
                    "passed": 0,
                    "failed": 1,
                    "errors": 0,
                    "skipped": 0,
                    "flaky": 0,
                    "unmapped": 0,
                    "truncated": 0,
                },  # fmt: skip
            }
        ],
        "tests": [],
    },
    indent=2,
)


def _v1(tmp_path):
    p = tmp_path / "v1.json"
    p.write_text(V1_TEXT + "\n")
    return p


def test_schema_is_version_2_and_new_records_say_so():
    from doodlebug.versions import RECORD_MAJORS, RECORD_SCHEMA

    assert RECORD_SCHEMA == "doodlebug.record/2" and RECORD_MAJORS == (1, 2)
    text = results.dumps(add(make(), [ex("t1")]).record)
    assert json.loads(text)["schema"] == "doodlebug.record/2"


def test_version_1_reads_round_trips_and_has_no_ran(tmp_path):
    rec = results.read(_v1(tmp_path))
    assert rec.version == 1 and rec.attempts[0].ran is None
    text = results.dumps(rec)
    assert json.loads(text)["schema"] == "doodlebug.record/1" and '"ran"' not in text
    assert results.loads(text.encode()) == rec


def test_version_1_with_a_new_attempt_stays_version_1(tmp_path):
    rec = results.read(_v1(tmp_path))
    res = add(rec, [ex("t1", "passed")])
    assert res.record.version == 1 and res.record.attempts[1].ran is None
    assert any("doodlebug.record/1: what ran is not recorded" in n for n in res.notes)
    assert '"ran"' not in results.dumps(res.record)


def test_capped_on_a_version_1_file(tmp_path):
    rec = results.read(_v1(tmp_path))
    full = replace(rec, attempts=tuple(replace(rec.attempts[0], n=i) for i in range(1, 101)))
    res = add(full, [ex("t1", "passed")])
    assert res.status == "capped" and res.record is full


def test_ran_per_outcome_mix_and_skipped_rules():
    execs = [
        ex("p", "passed", file="p.py"),
        ex("f", "failed", file="f.py"),
        ex("e", "error", file="e.py"),
        ex("s", "skipped", file="s.py"),
        ex("m1", "skipped", file="m.py"),  # one skipped and one passed case in a file: ran
        ex("m2", "passed", file="m.py"),
        ex("k1", "skipped", file="k.py"),  # both skipped: skipped
        ex("k2", "skipped", file="k.py"),
    ]
    res = add(make(), execs)
    ran = res.record.attempts[0].ran
    assert ran.ids == ("e.py", "f.py", "k.py", "m.py", "p.py", "s.py")
    assert ran.skipped == ("k.py", "s.py")
    assert ran.count == 6 and ran.truncated == 0 and ran.tier is None
    assert len(res.record.tests) == 2  # only the failures make entries
    results.dumps(res.record)  # validates


def test_ran_excludes_unmapped_and_counts_them():
    def m(x):
        return (None, None) if x.name == "orphan" else (x.file, False)

    res = add(make(), [ex("orphan", "passed"), ex("a", "passed", file="a.py")], mapper=m)
    assert res.record.attempts[0].ran.ids == ("a.py",)
    assert res.counts.unmapped == 1
    every = add(make(), [ex("orphan", "passed")], mapper=m)
    assert every.record.attempts[0].ran.count == 0 and every.record.attempts[0].ran.ids == ()


def test_ran_covers_stored_identities_through_their_stored_id():
    rec = add(make(), [ex("a", "failed", file="a.py")]).record
    res = add(rec, [ex("a", "passed", file="a.py")], mapper=lambda x: ("never-called", None))
    assert res.record.attempts[1].ran.ids == ("a.py",)


def test_ran_hash_is_the_sha256_of_the_sorted_ids():
    import hashlib

    res = add(make(), [ex("b", "passed", file="b.py"), ex("a", "failed", file="a.py")])
    ran = res.record.attempts[0].ran
    assert ran.hash == hashlib.sha256(b"a.py\nb.py").hexdigest() == results.ran_hash(ran.ids)


UNIVERSE = {
    "all": frozenset({"a.py", "b.py", "c.py"}),
    "expensive": frozenset({"c.py"}),
    "cheap": frozenset({"a.py", "b.py"}),
}


def test_tier_shorthand_on_and_off_with_the_same_hash():
    def ran_of(files, universe=UNIVERSE):
        execs = [ex(f, "passed", file=f) for f in files]
        return add(make(), execs, universe=universe).record.attempts[0].ran

    full = ran_of(["a.py", "b.py", "c.py"])
    assert full.tier == "all" and full.ids == () and full.count == 3
    assert ran_of(["c.py"]).tier == "expensive"
    assert ran_of(["a.py", "b.py"]).tier == "cheap"
    off = ran_of(["a.py", "b.py", "c.py"], universe=None)
    assert off.tier is None and off.ids == ("a.py", "b.py", "c.py")
    assert (off.count, off.hash) == (full.count, full.hash)
    subset = ran_of(["a.py"])
    assert subset.tier is None and subset.ids == ("a.py",)
    assert ran_of(["a.py", "zzz.py"]).tier is None  # a test outside the universe
    assert ran_of([]).tier is None  # an empty set never uses the shorthand
    same = {"all": UNIVERSE["cheap"], "expensive": frozenset(), "cheap": UNIVERSE["cheap"]}
    assert ran_of(["a.py", "b.py"], universe=same).tier == "all"  # all beats cheap
    assert ran_of(["a.py", "b.py"], universe=lambda: UNIVERSE).tier == "cheap"  # a function


def test_tier_shorthand_keeps_skipped():
    execs = [ex("a", "skipped", file="a.py"), ex("b", "passed", file="b.py")]
    ran = add(make(), execs, universe={"all": frozenset({"a.py", "b.py"})}).record.attempts[0].ran
    assert ran.tier == "all" and ran.ids == () and ran.skipped == ("a.py",)
    results.dumps(add(make(), execs, universe={"all": frozenset({"a.py", "b.py"})}).record)


def test_ran_is_cut_at_the_cap_and_still_validates(monkeypatch):
    monkeypatch.setattr(results, "MAX_RAN", 3)
    execs = [ex(f"t{i}", "passed", file=f"f{i}.py") for i in range(5)]
    res = add(make(), execs)
    ran = res.record.attempts[0].ran
    assert ran.ids == ("f0.py", "f1.py", "f2.py") and ran.count == 5 and ran.truncated == 2
    assert any("not listed in `ran`" in n for n in res.notes)
    text = results.dumps(res.record)
    assert results.loads(text.encode()) == res.record


def test_ran_total_cap_across_attempts(monkeypatch):
    monkeypatch.setattr(results, "MAX_RAN_TOTAL", 4)
    rec = make()
    for _ in (1, 2, 3):
        rec = add(rec, [ex(f"t{i}", "passed", file=f"f{i}.py") for i in range(3)]).record
    stored = [len(a.ran.ids) for a in rec.attempts]
    assert stored == [3, 1, 0] and [a.ran.count for a in rec.attempts] == [3, 3, 3]
    assert [a.ran.truncated for a in rec.attempts] == [0, 2, 3]
    results.dumps(rec)


def test_commit_key_parse_file_name_and_validation():
    assert results.parse_key(f"commit:{A}") == {"commit": A}
    assert results.file_name({"commit": A}, "r1") == f"commit-{A}-r1.json"
    for bad in ("commit:abc", f"commit:{A.upper()}", "commit:"):
        with pytest.raises(UsageError):
            results.parse_key(bad)
    rec = make(key=f"commit:{B}")
    assert json.loads(results.dumps(rec))["key"] == {"commit": B}
    with pytest.raises(UsageError, match="key"):
        make(key={"commit": B}, version=1)
    with pytest.raises(RecordError, match="key"):
        results.dumps(replace(make(), key={"commit": "nope"}))
    with pytest.raises(RecordError, match="key"):
        results.dumps(replace(make(), version=1, key={"commit": B}))


def _ran_rec(**kw):
    rec = add(make(), [ex("a", "passed", file="a.py"), ex("b", "passed", file="b.py")]).record
    a = rec.attempts[0]
    return replace(rec, attempts=(replace(a, ran=replace(a.ran, **kw)),))


@pytest.mark.parametrize(
    "kw, fragment",
    [
        ({"ids": ("b.py", "a.py")}, "sorted"),
        ({"ids": ("a.py", "a.py"), "count": 2}, "sorted"),
        ({"skipped": ("b.py", "a.py")}, "sorted"),
        ({"skipped": ("zz.py",)}, "skipped"),
        ({"count": 3}, "count"),
        ({"hash": "abc"}, "hash"),
        ({"hash": "A" * 64}, "hash"),
        ({"tier": "bogus"}, "tier"),
        ({"tier": "all"}, "tier"),  # a tier with a non-empty ids
        ({"truncated": -1}, "truncated"),
        ({"ids": ("a.py", "b.py"), "truncated": 1}, "count"),
        ({"ids": ("x" * 301,), "count": 1}, "longer"),
    ],
)
def test_ran_validation_rejects(kw, fragment):
    with pytest.raises(RecordError, match=fragment):
        results.dumps(_ran_rec(**kw))


def test_ran_on_a_version_1_record_is_rejected():
    rec = replace(_ran_rec(), version=1)
    with pytest.raises(RecordError, match="version 1"):
        results.dumps(rec)
    raw = json.loads(results.dumps(_ran_rec()))
    raw["schema"] = "doodlebug.record/1"
    with pytest.raises(RecordError, match="version 1"):
        results.loads(json.dumps(raw).encode())


def test_ran_keeps_unknown_keys_and_is_not_in_extra():
    raw = json.loads(results.dumps(_ran_rec()))
    raw["attempts"][0]["ran"]["zz"] = {"k": 1}
    rec = results.loads(json.dumps(raw).encode())
    assert rec.attempts[0].ran.extra == {"zz": {"k": 1}} and "ran" not in rec.attempts[0].extra
    assert json.loads(results.dumps(rec))["attempts"][0]["ran"]["zz"] == {"k": 1}


def run_default(gitrepo, execs, out, **kw):
    kw.setdefault("key", None)
    kw.setdefault("run_id", None)
    return run(gitrepo, execs, out, **kw)


@pytest.fixture
def freshrepo(tmp_path):
    r = tmp_path / "fresh"
    r.mkdir()
    git_(r, "init", "-q", "-b", "trunk")
    commit_(r, {"a.txt": "1"})
    return r


def test_local_defaults_branch_key_and_lowercase_run_id(freshrepo, tmp_path, monkeypatch):
    tokens = iter(["deadbeef", "cafef00d"])
    s = run_default(freshrepo, [ex("a")], tmp_path / "o", token=lambda: next(tokens), target=None)
    assert Path(s["path"]).name == "branch-trunk-20260102t030405z-deadbeef.json"
    assert results.read(s["path"]).key == {"branch": "trunk"}
    s2 = run_default(freshrepo, [ex("a")], tmp_path / "o", token=lambda: next(tokens), target=None)
    assert s2["path"] != s["path"] and s2["attempt"] == 1  # two calls, two files
    monkeypatch.setattr("secrets.token_hex", lambda n: "0123abcd")
    s3 = run_default(freshrepo, [ex("a")], tmp_path / "o", target=None)
    assert s3["path"].endswith("20260102t030405z-0123abcd.json")


def test_local_defaults_detached_head_and_other_commit(freshrepo, tmp_path):
    head = git_(freshrepo, "rev-parse", "HEAD").strip()
    commit_(freshrepo, {"b.txt": "2"})
    tip = git_(freshrepo, "rev-parse", "HEAD").strip()
    git_(freshrepo, "checkout", "-q", "--detach", "HEAD")
    s = run_default(freshrepo, [ex("a")], tmp_path / "o", token=lambda: "11111111", target=None)
    assert results.read(s["path"]).key == {"commit": tip}
    assert Path(s["path"]).name == f"commit-{tip}-20260102t030405z-11111111.json"
    git_(freshrepo, "checkout", "-q", "trunk")
    s = run_default(freshrepo, [ex("a")], tmp_path / "o", commit=head, target=None)
    assert results.read(s["path"]).key == {"commit": head}  # --commit is not HEAD


def test_explicit_key_wins_and_either_default_may_be_alone(freshrepo, tmp_path):
    git_(freshrepo, "checkout", "-q", "--detach", "HEAD")
    s = run_default(freshrepo, [ex("a")], tmp_path / "o", key="pr:5", target=None)
    assert results.read(s["path"]).key == {"pr": 5}
    s = run_default(freshrepo, [ex("a")], tmp_path / "o", run_id="r9", target=None)
    assert Path(s["path"]).name.endswith("-r9.json")


def test_unborn_branch_is_a_record_error(tmp_path):
    r = tmp_path / "unborn"
    r.mkdir()
    git_(r, "init", "-q", "-b", "main")
    with pytest.raises(RecordError, match="cannot resolve"):
        run_default(r, [ex("a")], tmp_path / "o", target=None)


def test_current_branch(freshrepo):
    repo = git.open_repo(freshrepo)
    assert git.current_branch(repo) == "trunk"
    git_(freshrepo, "checkout", "-q", "--detach", "HEAD")
    assert git.current_branch(repo) is None


def test_same_run_id_again_adds_an_attempt_and_same_input_is_a_noop(gitrepo, tmp_path):
    out = tmp_path / "o"
    one = run(gitrepo, [ex("a", "passed")], out, digest="d1")
    two = run(gitrepo, [ex("a", "passed")], out, digest="d2")  # a green re-run is added
    assert (one["attempt"], two["attempt"]) == (1, 2) and two["written"]
    again = run(gitrepo, [ex("a", "passed")], out, digest="d2")
    assert again["written"] is False and again["attempt"] == 2


def test_lazy_mapper_universe_comes_from_discovery(monkeypatch):
    found = Discovery(
        tests={
            "a.py": FoundTest("a.py", False, [Member("a.py", "x", "git")]),
            "b.py": FoundTest("b.py", True, [Member("b.py", "x", "git")]),
        }
    )
    monkeypatch.setattr(mapping.discover_mod, "discover", lambda repo, cfg, rev: found)
    monkeypatch.setattr(mapping.git, "resolve_commit", lambda repo, rev: A)
    _, _, universe = mapping.lazy_mapper(None, config_mod.Config(), "HEAD")  # type: ignore[arg-type]
    assert universe() == {
        "all": frozenset({"a.py", "b.py"}),
        "expensive": frozenset({"b.py"}),
        "cheap": frozenset({"a.py"}),
    }
