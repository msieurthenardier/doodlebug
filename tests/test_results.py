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
from doodlebug import git, junit, mapping, results, runstate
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
    assert not any("shares no history" in n for n in s["notes"])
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
    subset = ran_of(["a.py"])  # one test short of `cheap`: the near form is no smaller
    assert subset.tier is None and subset.ids == ("a.py",) and subset.tier_except is None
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


# --- the near tier: `ran.tier_except` ---------------------------------------------------------
def _files(n):
    return [f"t{i:03d}.py" for i in range(n)]


def _ran_near(files, universe, **kw):
    execs = [ex(f, "passed", file=f) for f in files]
    return add(make(), execs, universe=universe, **kw).record.attempts[0].ran


def test_max_except_is_a_count_within_max_ran():
    assert results.MAX_EXCEPT == 100 and results.MAX_EXCEPT <= results.MAX_RAN


def test_an_exact_tier_wins_over_a_near_one():
    u = {"all": frozenset(_files(5)), "cheap": frozenset(_files(5))}
    r = _ran_near(_files(5), u)
    assert (r.tier, r.ids, r.truncated, r.tier_except) == ("all", (), 0, None)


def test_a_near_tier_stores_its_exceptions_and_a_form_for_0_2_0():
    files = _files(10)
    r = _ran_near(files[:8], {"cheap": frozenset(files)})
    assert (r.tier, r.ids, r.count, r.truncated) == (None, (), 8, 8)
    assert r.tier_except == results.TierExcept("cheap", (files[8], files[9]))
    assert r.hash == results.ran_hash(files[:8])


def test_the_tier_with_the_fewest_exceptions_wins_then_tiers_order():
    files = _files(10)
    u = {"all": frozenset(files), "expensive": frozenset(files[:9]), "cheap": frozenset(files)}
    r = _ran_near(files[:7], u)
    assert r.tier_except.tier == "expensive" and r.tier_except.ids == tuple(files[7:9])
    tie = {"all": frozenset(files), "expensive": frozenset(), "cheap": frozenset(files)}
    assert _ran_near(files[:7], tie).tier_except.tier == "all"  # a tie goes to the first
    assert _ran_near(files[:7], {"cheap": frozenset(files)}).tier_except.tier == "cheap"


def test_the_near_form_takes_at_most_max_except_exceptions():
    files = _files(results.MAX_EXCEPT + 150)
    u = {"all": frozenset(files)}
    at = _ran_near(files[: len(files) - results.MAX_EXCEPT], u)
    assert len(at.tier_except.ids) == results.MAX_EXCEPT and at.truncated == at.count
    over = _ran_near(files[: len(files) - results.MAX_EXCEPT - 1], u)
    assert over.tier_except is None and over.tier is None and len(over.ids) == over.count


def test_the_near_form_is_never_used_without_a_fitting_tier_or_ids():
    files = _files(10)
    u = {"all": frozenset(files)}
    out = _ran_near([*files[:8], "elsewhere.py"], u)  # an id outside every tier
    assert out.tier_except is None and out.ids == tuple(sorted([*files[:8], "elsewhere.py"]))
    assert _ran_near(files[:8], None).tier_except is None  # no universe
    assert _ran_near([], u).tier_except is None  # an empty run
    assert _ran_near(files[:8], lambda: u).tier_except is not None  # a function


def test_the_near_form_keeps_skipped_and_partial():
    files = _files(10)
    execs = [ex(f, "skipped" if f == files[0] else "passed", file=f) for f in files[:8]]
    r = (
        add(make(), execs, universe={"all": frozenset(files)}, complete=False)
        .record.attempts[0]
        .ran
    )
    assert r.skipped == (files[0],) and r.complete is False
    assert r.tier_except.ids == (files[8], files[9])


def _near_rec(**kw):
    """A valid near attempt to break one rule at a time."""
    files = _files(10)
    rec = add(
        make(), [ex(f, "passed", file=f) for f in files[:8]], universe={"all": frozenset(files)}
    )
    a = rec.record.attempts[0]
    return replace(rec.record, attempts=(replace(a, ran=replace(a.ran, **kw)),))


def test_a_near_record_round_trips_byte_for_byte():
    text = results.dumps(_near_rec())
    raw = json.loads(text)["attempts"][0]["ran"]
    assert list(raw)[-1] == "tier_except" and raw["tier"] is None and raw["ids"] == []
    assert results.dumps(results.loads(text.encode())) == text
    plain = results.dumps(_ran_rec())
    assert "tier_except" not in plain and results.dumps(results.loads(plain.encode())) == plain
    assert (
        results.loads(text.encode()).attempts[0].ran.tier_except
        == _near_rec().attempts[0].ran.tier_except
    )


@pytest.mark.parametrize(
    "bad",
    [[], "all", {"tier": "all"}, {"ids": ["a"]}, {"tier": "all", "ids": ["a"], "more": 1}, None],
)
def test_a_malformed_tier_except_is_a_record_error(bad):
    raw = json.loads(results.dumps(_near_rec()))
    raw["attempts"][0]["ran"]["tier_except"] = bad
    with pytest.raises(RecordError):
        results.loads(json.dumps(raw).encode())


def _te(**kw):
    base = {"tier": "all", "ids": ("t008.py", "t009.py")}
    return results.TierExcept(**{**base, **kw})


@pytest.mark.parametrize(
    "kw, fragment",
    [
        ({"tier": "all"}, "has a `tier` and a `tier_except`"),  # the mixed row
        ({"ids": ("t000.py",)}, "needs no `ids`"),
        ({"truncated": 3}, "equal to `count`"),
        ({"truncated": 0}, "equal to `count`"),
        ({"count": 0, "truncated": 0, "hash": results.ran_hash([])}, "equal to `count`"),
        ({"tier_except": _te(tier="bogus")}, "unknown tier"),
        ({"tier_except": _te(tier=["all"])}, "unknown tier"),
        ({"tier_except": _te(tier=None)}, "unknown tier"),
        ({"tier_except": _te(ids=())}, "1 to 100"),
        ({"tier_except": _te(ids=("t009.py", "t008.py"))}, "sorted"),
        ({"tier_except": _te(ids=("t008.py", "t008.py"))}, "sorted"),
        ({"tier_except": _te(ids=("",))}, "non-empty"),
        ({"tier_except": _te(ids=(1,))}, "non-empty"),
        ({"tier_except": _te(ids=("x" * 301,))}, "longer"),
        (
            {"tier_except": _te(ids=tuple(f"x{i:03d}" for i in range(101)))},
            "1 to 100",
        ),
        ({"skipped": ("t008.py",)}, "also skipped"),
        ({"tier_except": "all"}, "object"),
    ],
)
def test_near_ran_validation_rejects(kw, fragment):
    with pytest.raises(RecordError, match=fragment):
        results.dumps(_near_rec(**kw))


def test_a_partial_id_may_also_be_an_exception():
    """A file deselected whole never ran: the recorder lists it as partial, and the tier's
    left-out tests include it."""
    results.dumps(_near_rec(partial=("t008.py",)))


def test_a_version_1_record_cannot_hold_a_near_ran():
    with pytest.raises(RecordError, match="version 1"):
        results.dumps(replace(_near_rec(), version=1))


def test_exceptions_are_not_counted_toward_the_total_at_validation():
    full = tuple(f"i{i:05d}" for i in range(results.MAX_RAN))
    base = _near_rec()
    listed = []
    for n in range(1, results.MAX_RAN_TOTAL // results.MAX_RAN + 1):
        r = results.Ran(None, len(full), results.ran_hash(full), full, (), 0, True)
        listed.append(replace(base.attempts[0], n=n, ran=r))
    near = replace(base.attempts[0], n=len(listed) + 1)
    rec = replace(base, attempts=(*listed, near))
    assert sum(len(a.ran.ids) for a in rec.attempts) == results.MAX_RAN_TOTAL
    assert results.loads(results.dumps(rec).encode()) == rec  # reads: 50000 listed + one near


def test_the_near_form_needs_the_room_for_its_exceptions(monkeypatch):
    files = _files(10)
    u = {"all": frozenset(files)}
    monkeypatch.setattr(results, "MAX_RAN_TOTAL", 12)
    first = add(make(), [ex(f, "passed", file=f) for f in files[:8]], universe=u).record
    assert first.attempts[0].ran.tier_except is not None  # 2 exceptions of 12
    second = add(first, [ex(f, "passed", file=f) for f in files[:8]], universe=u).record
    assert second.attempts[1].ran.tier_except is not None  # 2 of the 10 left
    monkeypatch.setattr(results, "MAX_RAN_TOTAL", 3)
    cramped = add(make(), [ex(f, "passed", file=f) for f in files[:8]], universe=u).record
    assert cramped.attempts[0].ran.tier_except is not None  # 2 of 3 fit
    again = add(cramped, [ex(f, "passed", file=f) for f in files[:8]], universe=u).record
    r = again.attempts[1].ran  # 2 of 3 used: 1 left, the exceptions do not fit; the list form
    assert r.tier_except is None and len(r.ids) == 1 and r.truncated == 7
    results.dumps(again)


def test_skipped_is_cut_to_what_the_exceptions_leave(monkeypatch):
    files = _files(10)
    execs = [ex(f, "skipped", file=f) for f in files[:6]] + [
        ex(f, "passed", file=f) for f in files[6:8]
    ]
    monkeypatch.setattr(results, "MAX_RAN_TOTAL", 5)
    r = add(make(), execs, universe={"all": frozenset(files)}).record.attempts[0].ran
    assert len(r.tier_except.ids) == 2 and len(r.skipped) == 3  # 5 - 2
    results.dumps(add(make(), execs, universe={"all": frozenset(files)}).record)


def test_the_unlisted_note_goes_with_a_loss_not_the_near_form(monkeypatch):
    files = _files(10)
    u = {"all": frozenset(files)}
    execs = [ex(f, "passed", file=f) for f in files[:8]]

    def noted(res):
        return any("not listed in `ran`" in n for n in res.notes)

    near = add(make(), execs, universe=u)
    assert near.record.attempts[0].ran.tier_except is not None and not noted(near)
    monkeypatch.setattr(results, "MAX_RAN_TOTAL", 1)  # the 2 exceptions do not fit: the fallback
    fallback = add(make(), execs, universe=u)
    assert fallback.record.attempts[0].ran.tier_except is None and noted(fallback)
    monkeypatch.setattr(results, "MAX_RAN_TOTAL", 50000)
    monkeypatch.setattr(results, "MAX_RAN", 3)
    assert noted(add(make(), execs))  # the plain list, cut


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


# --- the change's typed fields (0.3.0) ----------------------------------------------------------
FP, DH, MH = "d" * 40, "e" * 64, "f" * 64
LEGACY = ("hash", "bytes", "files", "withheld", "cut", "against")
NEW = ("fingerprint", "fill", "manifest", "truncated", "withheld_by", "withheld_kinds")


def full_change(**kw):
    args = {
        "hash": DH, "bytes": 100, "files": 3, "withheld": 3, "cut": 1, "against": "base",
        "fingerprint": FP, "fill": "tiers-shares/1", "manifest": MH, "truncated": 2,
        "withheld_by": {"name": 1, "size": 1, "secret": 1},
        "withheld_kinds": {"source": 2, "test": 0, "other": 1},
    }  # fmt: skip
    args.update(kw)
    return results.Change(**args)


def with_change(c):
    st = results.State(FP, False, "record")
    return replace(BASE_REC, state=st, change=c)


def test_a_full_change_round_trips_with_a_fixed_key_order(tmp_path):
    rec = with_change(full_change())
    text = results.dumps(rec)
    assert list(json.loads(text)["change"]) == [*LEGACY, *NEW]
    p = tmp_path / "r.json"
    p.write_text(text)
    back = results.read(p)
    assert back == rec and back.change.truncated == 2 and back.change.fill == "tiers-shares/1"
    assert dict(back.change.withheld_by) == {"name": 1, "size": 1, "secret": 1}
    assert results.dumps(back) == text


def test_a_0_2_0_change_has_none_of_the_fields_and_is_left_alone(tmp_path):
    old = results.Change(DH, 10, 1, 0, 0, "head")
    text = results.dumps(with_change(old))
    assert list(json.loads(text)["change"]) == list(LEGACY)  # byte for byte what 0.2.0 wrote
    p = tmp_path / "r.json"
    p.write_text(text)
    back = results.read(p)
    assert all(getattr(back.change, k) is None for k in NEW) and results.dumps(back) == text


def test_legacy_keys_of_a_full_change_stay_legacy_valid():
    c = results.change_to_json(full_change())
    assert [k for k in c if k in LEGACY] == list(LEGACY)
    assert c["bytes"] <= 64 * 1024 and c["against"] in ("base", "head")
    assert c["hash"] is not None  # no hash would mean no bytes or files
    none = results.change_to_json(
        full_change(hash=None, bytes=0, files=0, fill=None, manifest=None)
    )
    assert none["hash"] is None and none["bytes"] == 0 and none["files"] == 0


def test_a_0_2_0_rewrite_order_still_reads_typed(tmp_path):
    # 0.2.0 keeps unknown keys as extras, sorted after the legacy ones
    raw = json.loads(results.dumps(with_change(full_change())))
    ch = raw["change"]
    raw["change"] = {**{k: ch[k] for k in LEGACY}, **{k: ch[k] for k in sorted(NEW)}}
    p = tmp_path / "r.json"
    p.write_text(json.dumps(raw))
    back = results.read(p).change
    assert back == full_change() and back.extra == {}


@pytest.mark.parametrize(
    "kw, fragment",
    [
        ({"truncated": None}, "all present or all absent"),
        ({"fingerprint": None}, "all present or all absent"),
        ({"withheld_by": None}, "all present or all absent"),
        ({"withheld_kinds": None}, "all present or all absent"),
        ({"truncated": -1}, "`truncated`"),
        ({"truncated": 4}, "`truncated`"),
        ({"truncated": True}, "`truncated`"),
        ({"truncated": "1"}, "`truncated`"),
        ({"withheld_by": {"name": 3, "size": 0}}, "withheld_by"),
        ({"withheld_by": {"name": 3, "size": 0, "secret": 0, "x": 0}}, "withheld_by"),
        ({"withheld_by": {"name": 2, "size": 0, "secret": 0}}, "sum"),
        ({"withheld_by": {"name": -1, "size": 3, "secret": 1}}, "withheld_by"),
        ({"withheld_by": {"name": True, "size": 1, "secret": 1}}, "withheld_by"),
        ({"withheld_kinds": {"source": 3}}, "withheld_kinds"),
        ({"withheld_kinds": {"source": 1, "test": 0, "other": 1}}, "sum"),
        ({"fingerprint": "ABC"}, "fingerprint"),
        ({"fingerprint": "d" * 41}, "fingerprint"),
        ({"fill": None}, "fill"),
        ({"fill": "other/9"}, "fill"),
        ({"manifest": None}, "manifest"),
        ({"manifest": "F" * 64}, "manifest"),
        ({"manifest": "f" * 40}, "manifest"),
        ({"hash": None}, "no hash has no bytes or files"),  # the existing rule stays
        ({"hash": None, "bytes": 0, "files": 0, "truncated": 0}, "no `fill` or `manifest`"),
    ],
)
def test_the_new_change_fields_are_validated_strictly(tmp_path, kw, fragment):
    with pytest.raises(RecordError, match=fragment):
        results.dumps(with_change(full_change(**kw)))
    # and a hand-edited file is refused when read, naming the file
    good = json.loads(results.dumps(with_change(full_change())))
    for k, v in kw.items():
        good["change"][k] = v
    p = tmp_path / "r.json"
    p.write_text(json.dumps(good))
    with pytest.raises(RecordError, match=fragment):
        results.read(p)


def test_fill_and_manifest_without_the_counts_are_refused_and_a_hashless_change_has_neither():
    bare = results.Change(DH, 10, 1, 0, 0, "head", fill="tiers-shares/1")
    with pytest.raises(RecordError, match="fill"):
        results.dumps(with_change(bare))
    empty = full_change(hash=None, bytes=0, files=0, truncated=0, fill=None, manifest=None)
    results.dumps(with_change(empty))  # all withheld: no diff, no manifest, yet the counts stay
    with pytest.raises(RecordError, match="no `fill` or `manifest`"):
        results.dumps(with_change(full_change(hash=None, bytes=0, files=0, truncated=0)))


def test_change_of_copies_the_six_fields_from_a_state():
    st = runstate.RunState(
        commit=A, base=None, target=None, against="base", fingerprint=FP, dirty=True,
        captured="begin", tests={}, diff="d", diff_hash=DH, bytes=1, files=1, withheld=2, cut=0,
        created=CREATED, repo_id="0" * 64, seconds=0.0, manifest="{}", manifest_hash=MH,
        truncated=1, withheld_by={"name": 1, "size": 1, "secret": 0},
        withheld_kinds={"source": 1, "test": 1, "other": 0}, fill="tiers-shares/1",
    )  # fmt: skip
    c = results._change_of(st)
    assert (c.fingerprint, c.manifest, c.fill, c.truncated) == (FP, MH, "tiers-shares/1", 1)
    assert c.withheld_by == st.withheld_by and c.withheld_kinds == st.withheld_kinds
    results.dumps(with_change(c))  # and it validates
    nodiff = replace(
        st, diff=None, diff_hash=None, bytes=0, files=0, manifest=None, manifest_hash=None,
        fill=None, withheld=0, withheld_by={"name": 0, "size": 0, "secret": 0},
        withheld_kinds={"source": 0, "test": 0, "other": 0}, truncated=0,
    )  # fmt: skip
    n = results._change_of(nodiff)
    assert (n.hash, n.manifest, n.fill) == (None, None, None)
    assert (n.fingerprint, n.truncated) == (FP, 0)
    results.dumps(with_change(n))


# --- the default target (Leg 5) --------------------------------------------------------------
def test_is_ancestor_answers_both_ways(gitrepo):
    repo = git.open_repo(gitrepo)
    main, feat = (git.resolve_commit(repo, r) for r in ("main", "feat"))
    assert git.is_ancestor(repo, main, feat) is True
    assert git.is_ancestor(repo, feat, main) is False
    assert git.is_ancestor(repo, main, main) is True
    with pytest.raises(GitError):
        git.is_ancestor(repo, "nosuch", main)  # any other exit is an error


@pytest.mark.parametrize("n, ok", [(200, True), (201, False)])
def test_branch_name_problem_caps_the_length_at_200(n, ok):
    assert (git.branch_name_problem("a" * n) is None) is ok
    assert (results._target_problem("a" * n) is None) is ok
    if not ok:
        assert "200" in git.branch_name_problem("a" * n)


@pytest.mark.parametrize(
    "name, fragment",
    [("", "non-empty"), ("-x", "start with"), ("a:b", "branch name"), ("a..b", "branch name"),
     ("a b", "branch name"), ("a\x7fb", "branch name"), ("release/1", None)],
)  # fmt: skip
def test_branch_name_problem_keeps_the_record_rules(name, fragment):
    msg = git.branch_name_problem(name)
    assert (msg is None) if fragment is None else (fragment in msg)


def test_origin_head_reads_the_ref_and_refuses_the_odd(gitrepo, tmp_path):
    clone = tmp_path / "c"
    subprocess.run(["git", "clone", "-q", f"file://{gitrepo}", str(clone)], check=True)
    repo = git.open_repo(clone)
    git_(clone, "remote", "set-head", "origin", "main")
    assert git.origin_head(repo) == "main"
    git_(clone, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/release/1")
    assert git.origin_head(repo) == "release/1"  # exactly one `origin/` is stripped
    git_(clone, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/-x")
    assert git.origin_head(repo) is None  # branch_name_problem refuses it
    git_(clone, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/upstream/main")
    assert git.origin_head(repo) is None  # not under origin/
    git_(clone, "symbolic-ref", "--delete", "refs/remotes/origin/HEAD")
    assert git.origin_head(repo) is None
    assert git.origin_head(git.open_repo(gitrepo)) is None  # a repository with no remote


def test_resolve_target_takes_the_first_that_applies(monkeypatch):
    repo = None
    monkeypatch.setattr(git, "origin_head", lambda r: "trunk")
    cfg = config_mod.Config(results_target="cfg")
    assert runstate.resolve_target(repo, cfg, "flag")[:2] == ("flag", "flag")  # flag beats config
    t, s, note = runstate.resolve_target(repo, cfg, None)
    assert (t, s) == ("cfg", "config") and "[results] target" in note  # config beats inference
    t, s, note = runstate.resolve_target(repo, config_mod.Config(), None)
    assert (t, s) == ("trunk", "inferred") and "the target is trunk (from origin/HEAD)" == note
    monkeypatch.setattr(git, "origin_head", lambda r: None)
    assert runstate.resolve_target(repo, config_mod.Config(), None) == (None, None, None)


def _base_repo(tmp_path):
    """main: c1 c2 c3; feat at c2. Refs are placed by the tests with update-ref."""
    r = tmp_path / "b"
    r.mkdir()
    git_(r, "init", "-q", "-b", "main")
    ids = []
    for i in range(3):
        commit_(r, {"f.txt": str(i)})
        ids.append(git_(r, "rev-parse", "HEAD").strip())
    git_(r, "branch", "feat", ids[1])
    git_(r, "checkout", "-q", "feat")
    return r, ids


def test_base_of_takes_the_nearer_of_the_remote_and_local_bases(tmp_path):
    r, (c1, c2, c3) = _base_repo(tmp_path)
    repo = git.open_repo(r)

    def place(origin, local):
        git_(r, "update-ref", "refs/remotes/origin/main", origin)
        git_(r, "update-ref", "refs/heads/main", local)
        notes: list[str] = []
        return runstate.base_of(repo, c2, "main", notes), notes

    assert place(c1, c3) == (c2, [])  # the local branch is ahead: its base is nearer
    assert place(c3, c1) == (c2, [])  # the remote is ahead: its base is nearer
    # diverged: the feature merges a side of each, so the two bases are not related
    git_(r, "checkout", "-q", "-b", "l", c1)
    commit_(r, {"l.txt": "l"})
    l1 = git_(r, "rev-parse", "HEAD").strip()
    git_(r, "checkout", "-q", "-b", "rr", c1)
    commit_(r, {"r.txt": "r"})
    r1 = git_(r, "rev-parse", "HEAD").strip()
    git_(r, "checkout", "-q", "-b", "m", l1)
    git_(r, "merge", "-q", "--no-edit", r1)
    merged = git_(r, "rev-parse", "HEAD").strip()
    git_(r, "checkout", "-q", "l")
    commit_(r, {"l2.txt": "l"})
    l2 = git_(r, "rev-parse", "HEAD").strip()
    git_(r, "checkout", "-q", "rr")
    commit_(r, {"r2.txt": "r"})
    r2 = git_(r, "rev-parse", "HEAD").strip()
    git_(r, "update-ref", "refs/remotes/origin/main", r2)
    git_(r, "update-ref", "refs/heads/main", l2)
    assert runstate.base_of(repo, merged, "main", []) == r1  # the remote's


def test_base_of_with_one_ref_the_target_itself_and_no_shared_history(tmp_path):
    r, (c1, c2, c3) = _base_repo(tmp_path)
    repo = git.open_repo(r)
    git_(r, "update-ref", "refs/heads/main", c3)
    notes: list[str] = []
    assert runstate.base_of(repo, c2, "main", notes) == c2 and notes == []  # only local
    git_(r, "checkout", "-q", "main")  # on the target branch: the base is HEAD
    assert runstate.base_of(repo, c3, "main", notes) == c3 and notes == []
    orphan = git_(r, "commit-tree", "-m", "x", git.empty_tree(repo)).strip()
    git_(r, "update-ref", "refs/heads/main", orphan)
    git_(r, "update-ref", "refs/remotes/origin/main", orphan)
    assert runstate.base_of(repo, c2, "main", notes) is None
    assert notes == ["main shares no history with the commit; base not recorded"]


def test_target_source_in_a_record(tmp_path):
    rec = replace(make(target="main", target_source="inferred"))
    assert rec.target_source == "inferred"
    text = results.dumps(rec)
    raw = json.loads(text)
    assert list(raw)[list(raw).index("target") + 1] == "target_source"  # canonical order
    assert results.loads(text.encode()) == rec
    assert "target_source" not in json.loads(results.dumps(make(target="main")))
    # a 0.2.0 rewrite sorts the unknown key among the extras: it still reads typed
    raw = {k: v for k, v in raw.items() if k != "target_source"} | {"target_source": "inferred"}
    assert results.loads(json.dumps(raw).encode()) == rec and not rec.extra
    for bad, fragment in [
        ({"target_source": "guess"}, "one of flag"),
        ({"target": None, "target_source": "flag"}, "without a target"),
    ]:
        with pytest.raises(RecordError, match=fragment):
            results.loads(json.dumps({**json.loads(text), **bad}).encode())
    with pytest.raises(UsageError):
        make(target="main", target_source="nope")
    with pytest.raises(UsageError):
        make(target_source="flag")  # no target
    v1 = json.loads(results.dumps(make(version=1)))
    v1["target_source"] = "flag"
    with pytest.raises(RecordError):
        results.loads(json.dumps(v1).encode())


# --- the over-budget change (DD9) ---------------------------------------------------------------
def over_change(**kw):
    args = dict(
        hash=None, bytes=0, files=0, fill=None, manifest=None, truncated=0, cut=2,
        stored="over_budget",
    )  # fmt: skip
    return full_change(**{**args, **kw})


def test_an_over_budget_change_round_trips_with_stored_last(tmp_path):
    rec = with_change(over_change())
    text = results.dumps(rec)
    ch = json.loads(text)["change"]
    assert list(ch)[-1] == "stored" and ch["stored"] == "over_budget" and ch["hash"] is None
    assert "manifest" not in ch and "fill" not in ch  # null, as 0.2.0 writes a hashless change
    p = tmp_path / "r.json"
    p.write_text(text)
    back = results.read(p)
    assert back == rec and back.change.stored == "over_budget" and results.dumps(back) == text
    # a change that is stored has no `stored` key at all
    assert "stored" not in results.change_to_json(full_change())


@pytest.mark.parametrize(
    "kw, fragment",
    [
        ({"stored": "full"}, "`stored`"),
        ({"stored": ""}, "`stored`"),
        ({"stored": 1}, "`stored`"),
        ({"hash": DH}, "over_budget"),
        ({"manifest": MH}, "over_budget"),
        ({"fill": "tiers-shares/1"}, "over_budget"),
        ({"bytes": 1}, "bytes|over_budget"),
        ({"files": 1}, "no bytes or files"),
        ({"truncated": 1}, "over_budget"),
        ({"cut": 0}, "over_budget"),
        ({"truncated": None}, "`stored` needs"),
        ({"fingerprint": None}, "`stored` needs"),
    ],
)
def test_the_over_budget_shape_is_validated_strictly(tmp_path, kw, fragment):
    with pytest.raises(RecordError, match=fragment):
        results.dumps(with_change(over_change(**kw)))
    good = json.loads(results.dumps(with_change(over_change())))
    for k, v in kw.items():
        good["change"][k] = v
    p = tmp_path / "r.json"
    p.write_text(json.dumps(good))
    with pytest.raises(RecordError, match=fragment):
        results.read(p)


def test_excluded_is_last_written_above_zero_and_validated(tmp_path):
    rec = with_change(full_change(excluded=3))
    ch = json.loads(results.dumps(rec))["change"]
    assert list(ch)[-1] == "excluded" and ch["excluded"] == 3
    p = tmp_path / "r.json"
    p.write_text(results.dumps(rec))
    back = results.read(p)
    assert back == rec and back.change.excluded == 3 and not back.change.extra
    assert "excluded" not in results.change_to_json(full_change())
    over = over_change(excluded=2)  # an over-budget change still says it
    assert json.loads(results.dumps(with_change(over)))["change"]["excluded"] == 2
    for bad in (-1, 1.5, "3", True):
        with pytest.raises(RecordError, match="`excluded`"):
            results.dumps(with_change(full_change(excluded=bad)))
        good = json.loads(results.dumps(rec))
        good["change"]["excluded"] = bad
        p.write_text(json.dumps(good))
        with pytest.raises(RecordError, match="`excluded`"):
            results.read(p)


def test_change_of_and_over_budget_carry_excluded_only_above_zero():
    st = runstate.RunState(
        commit=A, base=None, target=None, against="base", fingerprint=FP, dirty=True,
        captured="begin", tests={}, diff=None, diff_hash=None, bytes=0, files=0, withheld=0,
        cut=0, created=CREATED, repo_id="0" * 64, seconds=0.0,
    )  # fmt: skip
    assert results._change_of(st).excluded is None and results._over_budget(st).excluded is None
    st = replace(st, excluded=4)
    assert results._change_of(st).excluded == 4 and results._over_budget(st).excluded == 4


def test_stored_needs_the_counts():
    bare = results.Change(None, 0, 0, 0, 1, "head", stored="over_budget")
    with pytest.raises(RecordError, match="stored"):
        results.dumps(with_change(bare))


@pytest.mark.parametrize(
    "args, want",
    [
        (dict(repeat=True, has_stored=True, used=10**9, size=10**9, partial=False), True),
        (dict(repeat=False, has_stored=False, used=10**9, size=10**9, partial=False), True),
        (dict(repeat=False, has_stored=True, used=10**9, size=10**9, partial=True), True),
        (dict(repeat=False, has_stored=True, used=100, size=60, partial=False), True),
        (dict(repeat=False, has_stored=True, used=100, size=61, partial=False), False),
        (dict(repeat=False, has_stored=True, used=0, size=161, partial=False), False),
    ],
)
def test_decide_storage_rules(monkeypatch, args, want):
    monkeypatch.setattr(results, "KEY_CHANGE_BUDGET", 160)
    assert results._decide_storage(**args) is want


def test_the_key_budget_is_160_kb():
    assert results.KEY_CHANGE_BUDGET == 160 * 1024


# --- the trace (DD10) -------------------------------------------------------------------------
def _manifest(*entries, unlisted=0, diff="a" * 64):
    from doodlebug import change

    return change.manifest_bytes(entries, diff, unlisted_extra=unlisted).decode()


def _entry(path, kind="source", recency="committed", kept="whole", status="M"):
    from doodlebug.change import Entry

    return Entry(path, status, kind, recency, 1, 1, kept, 3 if kept == "truncated" else None)


def test_the_trace_cap_is_1024_bytes():
    assert results.MAX_TRACE == 1024


def test_a_trace_lists_paths_in_fill_order_whatever_the_status():
    m = _manifest(
        _entry("z/doc.md", "other", "committed", "cut"),
        _entry("t/test_a.py", "test", "uncommitted"),
        _entry("src/b.py", "source", "committed"),
        _entry("src/a.py", "source", "committed", "truncated"),
        _entry("src/c.py", "source", "uncommitted", "cut"),
    )
    t = results.build_trace(m, 4)
    assert t.paths == ("src/c.py", "src/a.py", "src/b.py", "t/test_a.py", "z/doc.md")
    assert (t.total, t.unlisted, t.withheld) == (5, 0, 4)


def test_a_trace_stops_at_the_first_path_that_does_not_fit():
    big = [_entry(f"src/{i:03d}_" + "x" * 90 + ".py") for i in range(20)]
    t = results.build_trace(_manifest(*big, _entry("zz.py")), 0)
    used = sum(len(p.encode()) + 1 for p in t.paths)
    assert used <= results.MAX_TRACE and len(t.paths) < 20
    assert t.total == 21 and t.unlisted == 21 - len(t.paths)
    # exactly full still fits; one byte more does not
    exact = "p" * (results.MAX_TRACE - 1)
    assert results.build_trace(_manifest(_entry(exact)), 0).paths == (exact,)
    assert results.build_trace(_manifest(_entry(exact + "p")), 0).paths == ()
    # a later short path is not taken past the first that does not fit
    t = results.build_trace(_manifest(_entry("a" * 1000), _entry("b" * 100), _entry("c")), 0)
    assert t.paths == ("a" * 1000,) and t.unlisted == 2


def test_a_first_path_that_is_too_long_gives_an_empty_trace():
    t = results.build_trace(_manifest(_entry("p" * 2000)), 2)
    assert t == results.Trace((), 1, 1, 2)
    results.validate(replace(make(), trace=t))


def test_a_trace_counts_the_manifests_unlisted():
    t = results.build_trace(_manifest(_entry("a.py"), _entry("b.py"), unlisted=7), 1)
    assert (t.paths, t.total, t.unlisted) == (("a.py", "b.py"), 9, 7)


def test_a_manifest_that_fails_the_parser_gives_no_trace():
    secret = "AKIA" + "ABCDEFGHIJKLMNOP"
    assert results.build_trace(_manifest(_entry("src/" + secret + ".py")), 0) is None
    assert results.build_trace(_manifest(_entry(".env")), 0) is None
    assert results.build_trace("{not json", 0) is None
    assert results.build_trace("[]", 0) is None
    assert results.build_trace(_manifest(_entry("a.py")), 0, diff_hash="b" * 64) is None
    assert results.build_trace(_manifest(_entry("a.py")) + " ", 0) is None  # not canonical
    assert results.build_trace(_manifest(_entry("a.py")), 0, diff_hash="a" * 64) is not None


def test_path_ok_is_public_and_keeps_its_old_name():
    assert runstate.path_ok("src/a.py") and not runstate.path_ok(".env")
    assert runstate._path_ok is runstate.path_ok


def _traced(**kw):
    t = results.Trace(**{"paths": ("a.py", "b.py"), "total": 3, "unlisted": 1, "withheld": 0, **kw})
    return replace(make(), trace=t)


def test_a_trace_round_trips_and_sits_after_change(tmp_path):
    rec = _traced()
    text = results.dumps(rec)
    assert list(json.loads(text))[-2:] == ["change", "trace"]
    assert list(json.loads(text)["trace"]) == ["paths", "total", "unlisted", "withheld"]
    assert results.loads(text.encode()) == rec
    path = tmp_path / "r.json"
    results.write(rec, path)
    assert results.read(path).trace == rec.trace
    assert results.dumps(results.read(path)) == text


@pytest.mark.parametrize(
    "kw, msg",
    [
        ({"paths": ("a.py", "a.py"), "total": 2, "unlisted": 0}, "unique"),
        ({"paths": ("",), "total": 1, "unlisted": 0}, "non-empty"),
        ({"paths": (1,), "total": 1, "unlisted": 0}, "non-empty"),
        ({"paths": ("x" * 301,), "total": 1, "unlisted": 0}, "longer than"),
        ({"paths": tuple(f"{i:03d}" + "y" * 96 for i in range(11)), "total": 11,
          "unlisted": 0}, "bytes"),
        ({"unlisted": 2}, "unlisted"),
        ({"total": -1, "unlisted": -3}, "total"),
        ({"total": True}, "total"),
        ({"withheld": -1}, "withheld"),
        ({"withheld": 1.5}, "withheld"),
        ({"unlisted": "1"}, "unlisted"),
    ],
)  # fmt: skip
def test_the_trace_is_validated_structurally(kw, msg):
    with pytest.raises(RecordError, match=msg):
        results.validate(_traced(**kw))


def test_a_trace_beside_a_stored_manifest_or_in_version_1_is_refused(tmp_path):
    stored = results.Change(
        "a" * 64, 1, 1, 0, 0, "head", fingerprint="1" * 40, fill="tiers-shares/1",
        manifest="b" * 64, truncated=0, withheld_by={"name": 0, "size": 0, "secret": 0},
        withheld_kinds={"source": 0, "test": 0, "other": 0},
    )  # fmt: skip
    with pytest.raises(RecordError, match="stored manifest"):
        results.validate(replace(_traced(), change=stored))
    with pytest.raises(RecordError, match="version 1"):
        results.validate(replace(_traced(), version=1))
    raw = json.loads(results.dumps(_traced()))
    raw["schema"] = "doodlebug.record/1"
    for k in ("state", "change", "target_source"):
        raw.pop(k, None)
    with pytest.raises(RecordError, match="version 1"):
        results.from_json(raw)
    # hand-edited files: a bad key, a bad type
    raw = json.loads(results.dumps(_traced()))
    raw["trace"] = []
    with pytest.raises(RecordError):
        results.from_json(raw)


def test_an_unknown_trace_key_is_kept_and_rewritten():
    raw = json.loads(results.dumps(_traced()))
    raw["trace"]["zz"] = [1]
    raw["trace"]["aa"] = 2
    rec = results.from_json(raw)
    assert rec.trace.extra == {"zz": [1], "aa": 2}
    out = json.loads(results.dumps(rec))["trace"]
    assert list(out)[-2:] == ["aa", "zz"] and out["zz"] == [1]
    assert results.from_json(json.loads(results.dumps(rec))) == rec


def test_a_small_run_of_a_big_tier_keeps_the_list_form():
    tier = frozenset(f"t{i:03d}.py" for i in range(90))
    files = sorted(tier)[:3]
    ran = add(make(), [ex(f, "passed", file=f) for f in files], universe={"all": tier}).record
    a = ran.attempts[0].ran
    assert a.tier is None and a.tier_except is None and a.ids == tuple(files)
    big = sorted(tier)[:60]  # 30 exceptions against 60 ids: the near form
    b = add(make(), [ex(f, "passed", file=f) for f in big], universe={"all": tier}).record
    assert b.attempts[0].ran.tier_except is not None


def test_a_path_that_fails_path_ok_is_not_refused_on_read():
    # privacy is enforced when a trace is written; a tightened deny list must not orphan records
    rec = _traced(paths=(".env", "b.py"))
    assert results.from_json(json.loads(results.dumps(rec))).trace.paths == (".env", "b.py")


# --- the history helpers and `until` (Mission 02, Flight 4, Leg 1) ----------------------------
def _history_repo(tmp_path):
    """main: a root commit, then a true merge of a side branch (adding two files), then a
    squash-style commit; the side branch's own commit is not on main's first-parent chain."""
    r = tmp_path / "hist"
    r.mkdir()
    git_(r, "init", "-q", "-b", "main")
    commit_(r, {"a.txt": "1"}, msg="root")
    git_(r, "checkout", "-q", "-b", "side")
    commit_(r, {"t/side_one.py": "1", "t/side_two.py": "2"}, msg="side")
    git_(r, "checkout", "-q", "main")
    commit_(r, {"m.txt": "m"}, msg="main moves on")
    git_(r, "merge", "-q", "--no-ff", "-m", "merge side", "side")
    commit_(r, {"t/squashed.py": "3", "t/star[1]*.py": "4"}, msg="squash")
    return r


def test_first_add_finds_the_merge_commit_not_the_side_branch(tmp_path):
    r = _history_repo(tmp_path)
    repo = git.open_repo(r)
    merge = git_(r, "rev-parse", "HEAD~1").strip()
    side = git_(r, "rev-parse", "side").strip()
    assert git.first_add(repo, "main", ["t/side_two.py", "t/side_one.py"]) == merge != side
    squash = git_(r, "rev-parse", "HEAD").strip()
    assert git.first_add(repo, "main", ["t/squashed.py"]) == squash
    # the oldest over several paths, and none for a path never added
    assert git.first_add(repo, "main", ["t/squashed.py", "t/side_one.py"]) == merge
    assert git.first_add(repo, "main", ["nope.py"]) is None
    assert git.first_add(repo, "main", []) is None
    assert git.first_add(repo, "main", ["t/star[1]*.py"]) == squash  # literal, not a pattern
    assert git.first_add(repo, "main", ["t/star*.py"]) is None
    for bad in ("-x", "a\nb", ""):
        with pytest.raises(GitError):
            git.first_add(repo, bad, ["a.txt"])


def test_first_add_sees_an_add_through_a_rename_setting(tmp_path):
    r = tmp_path / "ren"
    r.mkdir()
    git_(r, "init", "-q", "-b", "main")
    git_(r, "config", "diff.renames", "true")
    commit_(r, {"old.py": "line\n" * 20}, msg="root")
    git_(r, "mv", "old.py", "new.py")
    git_(r, "commit", "-q", "-m", "rename")
    renamed = git_(r, "rev-parse", "HEAD").strip()
    repo = git.open_repo(r)
    assert git.first_add(repo, "main", ["new.py"]) == renamed
    assert git.added_paths(repo, renamed) == ["new.py"]


def test_added_paths_of_a_merge_a_normal_commit_and_a_root(tmp_path):
    r = _history_repo(tmp_path)
    repo = git.open_repo(r)
    merge = git_(r, "rev-parse", "HEAD~1").strip()
    assert sorted(git.added_paths(repo, merge)) == ["t/side_one.py", "t/side_two.py"]
    assert sorted(git.added_paths(repo, "HEAD")) == ["t/squashed.py", "t/star[1]*.py"]
    root = git_(r, "rev-list", "--max-parents=0", "HEAD").strip()
    assert git.added_paths(repo, root) == ["a.txt"]
    with pytest.raises(GitError):
        git.added_paths(repo, "-x")


def test_collect_until_skips_later_records_before_the_flake_check(tmp_path):
    from tests.test_summary import A, F, P, attempt, entry, rec, write

    d = tmp_path / "res"
    early = replace(
        rec("1", [attempt(1, A, ["k"])], [entry("k", (1, F))]), created="2026-01-01T00:00:00Z"
    )
    later = replace(
        rec("2", [attempt(1, A, ["k"])], [entry("k", (1, P))]), created="2026-01-03T00:00:00Z"
    )
    write(d, "a.json", early)
    write(d, "b.json", later)
    # a pass on the same state later: k is a verified flake and not usable
    full = results.collect(d)
    assert len(full.records) == 2 and ("k", A) in full.flakes
    cut = results.collect(d, until="2026-01-02T00:00:00Z")
    assert len(cut.records) == 1 and not cut.flakes
    assert results.usable(cut.failing[0].id, cut.failing[0].tag, cut.failing[0].states, cut.flakes)
    # skipped records still count against the read bounds
    small = results.collect(d, max_files=1, until="2026-01-02T00:00:00Z")
    assert small.partial is True
