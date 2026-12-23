"""Evaluation cases (``doodlebug.measure``): hand-built record directories, no model."""

import ast
import json
import subprocess
from dataclasses import replace
from pathlib import Path

from doodlebug import git, measure, measure_html, results
from doodlebug.errors import GitError
from doodlebug.results import Change, Trace
from tests.conftest import commit as commit_
from tests.test_summary import A, B, C, F, P, _stored, attempt, entry, rec, v1, write

D = "d" * 40
T1, T2, T3 = "2026-01-01T00:00:00Z", "2026-01-02T00:00:00Z", "2026-01-03T00:00:00Z"


def r(run_id, attempts, tests, *, created=T1, key=None, commit=A, base=None, **kw):
    return replace(
        rec(run_id, attempts, tests, **kw),
        created=created,
        key=key or {"pr": 7},
        commit=commit,
        base=base,
    )


def test_usable_is_the_one_rule():
    assert results.usable("a", "unknown", {A}, set())
    assert results.usable(None, "real", {A}, {("a", A)})
    for tag in ("flaky", "broken_base", "infra"):
        assert not results.usable("a", tag, {A}, set())
    assert not results.usable("a", "unknown", {A, B}, {("a", B)})
    assert results.usable("a", "unknown", {A}, {("a", B)})


def parity_dir(tmp_path):
    d = tmp_path / "res"
    # a flake by retry (one attempt fails and passes), a flake across attempts on one state
    write(d, "a1.json", r("1", [attempt(1, A, ["retry", "x", "g"])], [
        entry("retry", (1, F + P), new=True),
        entry("x", (1, F), new=False),
        entry("g", (1, F), new=False),
    ], created=T1))  # fmt: skip
    write(d, "a2.json", r("2", [attempt(1, A, ["x"]), attempt(2, A, ["x"])], [
        entry("x", (1, F), (2, P), new=False),
        entry("t", (1, F), tag="flaky"),
        entry(None, (1, F)),
    ], created=T2))  # fmt: skip
    write(d, "a3.json", r("3", [attempt(1, B, ["g"])], [entry("g", (1, F), new=True)], created=T3))
    write(d, "a4.json", r("4", [attempt(1, B, ["g"])], [entry("g", (1, F), new=True)], created=T3))
    write(d, "a5.json", v1("5", [entry("old", (1, F)), entry("fl", (1, F), tag="flaky")]))
    (d / "bad.json").write_text("{nope")
    return d


def test_usable_entries_equal_status(tmp_path):
    d = parity_dir(tmp_path)
    s = results.summarize(d)["usable"]
    cs = measure.cases(None, d)
    assert cs.counts["usable_entries"] == s["total"]
    # retry/x are flakes, t is tagged; usable: g (a1), the unmapped one, g twice, old
    assert s["total"] == 5 and cs.counts["unmapped"] == 1
    ids = {lb.id for c in cs.cases for lb in c.labels}
    assert ids == {"g", "old"}
    assert cs.counts["records"] == 5 and len(cs.notes) == 2


def test_cases_merge_across_records_and_have_groups(tmp_path):
    cs = measure.cases(None, parity_dir(tmp_path))
    by = {(c.state): c for c in cs.cases if c.state in (A, B)}
    assert by[A].records == 1 and by[A].labels == (measure.Label("g", "existing"),)
    assert by[B].records == 2 and by[B].labels == (measure.Label("g", "new"),)
    old = [c for c in cs.cases if c.state.startswith("~")]
    assert len(old) == 1 and old[0].labels == (measure.Label("old", "unknown"),)
    assert [(c.created, c.key_text, c.state) for c in cs.cases] == sorted(
        (c.created, c.key_text, c.state) for c in cs.cases
    )
    assert cs.counts["cases"] == 3 and cs.counts["keys"] == 1
    assert cs.counts["labels"] == {"new": 1, "existing": 1, "unknown": 1}


def test_an_entry_failing_in_two_states_is_a_label_of_both_or_neither(tmp_path):
    d = tmp_path / "res"
    write(d, "a.json", r("1", [attempt(1, A, ["y"]), attempt(2, B, ["y"])], [
        entry("y", (1, F), (2, F)),
    ]))  # fmt: skip
    cs = measure.cases(None, d)
    assert {c.state for c in cs.cases} == {A, B} and cs.counts["usable_entries"] == 1
    write(d, "b.json", r("2", [attempt(1, B, ["y"]), attempt(2, B, ["y"])], [
        entry("y", (1, F), (2, P)),
    ], key={"pr": 8}))  # fmt: skip  # a flake on B: y is wholly unusable
    cs = measure.cases(None, d)
    assert cs.cases == () and cs.counts["usable_entries"] == 0


def test_the_newest_flag_wins_by_created_not_by_name(tmp_path):
    d = tmp_path / "res"
    write(d, "z.json", r("1", [attempt(1, A, ["k"])], [entry("k", (1, F), new=True)], created=T1))
    write(d, "a.json", r("2", [attempt(1, A, ["k"])], [entry("k", (1, F), new=False)], created=T2))
    (c,) = measure.cases(None, d).cases
    assert c.labels == (measure.Label("k", "existing"),) and c.created == T1 and c.records == 2


def test_a_change_pairs_by_fingerprint_and_the_newest_wins(tmp_path):
    d = tmp_path / "res"
    ch1, h1, m1 = _stored(d, "one", fp=A)
    ch2, h2, m2 = _stored(d, "two", fp=A)
    other, _, _ = _stored(d, "three", fp=B)  # another state's change: not this one's
    write(d, "z.json", r("1", [attempt(1, A)], [entry("k", (1, F))], change=ch1, created=T1))
    write(d, "a.json", r("2", [attempt(1, A)], [entry("k", (1, F))], change=ch2, created=T2))
    write(d, "m.json", r("3", [attempt(1, A)], [entry("k", (1, F))], change=other, created=T3))
    cs = measure.cases(None, d)
    (c,) = cs.cases
    assert (c.stored, c.change_hash, c.manifest_hash, c.source) == ("diff", h2, m2, "a.json")
    assert c.records == 3 and c.against == "head" and cs.counts["unpaired"] == 1
    assert cs.counts["stored"]["diff"] == 1 and any("did not pair" in n for n in cs.notes)


def test_a_change_without_a_fingerprint_pairs_with_one_failing_state(tmp_path):
    d = tmp_path / "res"
    _, h, _ = _stored(d, "old")
    ch = Change(h, 9, 1, 0, 0, "head")  # as 0.2.0 stored it: no fingerprint, no manifest
    # two failing attempts with no fingerprint share one state: the change is paired
    write(d, "a.json", r("1", [attempt(1, None), attempt(2, None)], [
        entry("k", (1, F), (2, F)),
    ], change=ch))  # fmt: skip
    (c,) = measure.cases(None, d).cases
    assert c.stored == "diff" and c.change_hash == h and c.manifest_hash is None
    # two failing states: ambiguous, so unpaired (counted once per record and state)
    d2 = tmp_path / "res2"
    write(d2, "a.json", r("1", [attempt(1, A), attempt(2, B)], [
        entry("k", (1, F)), entry("j", (2, F)),
    ], change=ch))  # fmt: skip
    cs = measure.cases(None, d2)
    assert cs.counts["unpaired"] == 2 and {c.stored for c in cs.cases} == {"none"}


def test_a_fingerprint_mismatch_supplies_nothing(tmp_path):
    d = tmp_path / "res"
    ch, _, _ = _stored(d, "x", fp=B)
    write(d, "a.json", r("1", [attempt(1, A)], [entry("k", (1, F))], change=ch))
    write(d, "b.json", r("2", [attempt(1, A)], [entry("k", (1, F))]))  # no change: not unpaired
    cs = measure.cases(None, d)
    assert (
        cs.counts["unpaired"] == 1 and cs.cases[0].stored == "none" and cs.cases[0].source is None
    )


def test_unreadable_diffs_and_manifests(tmp_path):
    d = tmp_path / "res"
    ch, h, m = _stored(d, "x", fp=A)
    (d / "changes" / f"{h}.diff").write_bytes(b"edited\n")
    write(d, "a.json", r("1", [attempt(1, A)], [entry("k", (1, F))], change=ch))
    cs = measure.cases(None, d)
    assert cs.cases[0].stored == "none" and cs.counts["change_unreadable"] == 1
    d2 = tmp_path / "res2"
    ch, h, m = _stored(d2, "y", fp=A)
    (d2 / "changes" / f"{m}.json").write_bytes(b"{}")
    write(d2, "a.json", r("1", [attempt(1, A)], [entry("k", (1, F))], change=ch))
    cs = measure.cases(None, d2)
    c = cs.cases[0]
    assert (c.stored, c.change_hash, c.manifest_hash) == ("diff", h, None)
    assert cs.counts["manifest_unreadable"] == 1


def test_over_budget_and_trace(tmp_path):
    d = tmp_path / "res"
    trace = Trace(("a.py", "b.py"), 3, 1, 0)
    over = Change(
        None, 0, 0, 0, 1, "head", fingerprint=A, truncated=0,
        withheld_by={"name": 0, "size": 0, "secret": 0},
        withheld_kinds={"source": 0, "test": 0, "other": 0}, stored="over_budget",
    )  # fmt: skip
    write(d, "a.json", r("1", [attempt(1, A)], [entry("k", (1, F))], change=over, key={"pr": 1}))
    write(d, "b.json", replace(r("2", [attempt(1, A)], [entry("k", (1, F))], key={"pr": 2}),
                               trace=trace))  # fmt: skip
    write(d, "c.json", replace(
        r("3", [attempt(1, A)], [entry("k", (1, F))], key={"pr": 3}, change=over), trace=trace,
    ))  # fmt: skip
    got = {c.key["pr"]: c for c in measure.cases(None, d).cases}
    assert got[1].stored == "over_budget" and got[1].trace is None
    assert got[2].stored == "trace" and got[2].trace == trace
    assert got[3].stored == "over_budget" and got[3].trace == trace


def _repo(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    commit_(repo, {"a.txt": "1\n"})
    full = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True, check=True
    ).stdout.strip()
    return git.open_repo(repo), full


def test_the_tree_is_the_commit_else_the_base_else_none(tmp_path, monkeypatch):
    repo, head = _repo(tmp_path)
    d = tmp_path / "res"
    t = lambda i, **kw: r(str(i), [attempt(1, A)], [entry("k", (1, F))], key={"pr": i}, **kw)  # noqa: E731
    write(d, "1.json", t(1, commit=head))
    write(d, "2.json", t(2, commit=C, base=head))
    write(d, "3.json", t(3, commit=C, base=D))
    write(d, "4.json", t(4, commit=C))
    cs = measure.cases(repo, d)
    got = {c.key["pr"]: (c.tree, c.tree_from) for c in cs.cases}
    assert got == {1: (head, "commit"), 2: (head, "base"), 3: (None, None), 4: (None, None)}
    assert cs.counts["no_tree"] == 2 and len(cs.cases) == 4
    # a malformed id (no valid record holds one) is a UsageError from git, caught like GitError
    col = results.collect(d)
    bad = col.records[0]._replace(commit="-bad", base="x\ny")
    monkeypatch.setattr(results, "collect", lambda *a, **k: replace(col, records=(bad,)))
    assert measure.cases(repo, d).counts["no_tree"] == 1
    monkeypatch.undo()
    none = measure.cases(None, d)
    assert none.counts["no_tree"] == 4 and all(c.tree is None for c in none.cases)


def test_a_missing_or_empty_directory_has_no_cases(tmp_path):
    for d in (tmp_path / "none", tmp_path):
        cs = measure.cases(None, d)
        assert cs.cases == () and cs.counts["cases"] == 0 and not cs.partial


def test_a_read_limit_is_partial(tmp_path):
    cs = measure.cases(None, parity_dir(tmp_path), max_files=2)
    assert cs.partial and any("limit" in n for n in cs.notes)


def test_collect_shares_the_failing_list(tmp_path):
    col = results.collect(parity_dir(tmp_path))
    assert isinstance(col.failing, tuple) and isinstance(col.records, tuple)
    for rf in col.records:
        assert isinstance(rf.failing, range)
        assert all(col.failing[i].attempts for i in rf.failing)
    assert col.skipped == 1


def test_wrappers_match_runstate(tmp_path):
    from doodlebug import runstate

    d = tmp_path / "res"
    _, h, m = _stored(d, "w")
    assert results.read_change(d, h) == runstate.read_change(d, h)
    assert results.read_manifest(d, m, h)[1] is None
    assert results.read_manifest(d, m, "0" * 64) == runstate.read_manifest(d, m, "0" * 64)
    assert results.path_ok("src/a.py") == runstate.path_ok("src/a.py")
    assert results.path_ok(".env") == runstate.path_ok(".env")


def test_measure_and_its_page_import_no_runstate_change_report_or_pipeline():
    for module, forbidden in (
        (measure, ("runstate", "change", "report", "pipeline")),
        (measure_html, ("engine", "runstate", "change", "report", "pipeline")),
    ):
        names = set()
        for node in ast.walk(ast.parse(Path(module.__file__).read_text())):
            if isinstance(node, ast.Import):
                names |= {a.name for a in node.names}
            elif isinstance(node, ast.ImportFrom):
                base = node.module or ""
                names.add(base)
                names |= {f"{base}.{a.name}" for a in node.names}
        for n in names:
            assert not any(p in forbidden for p in n.split(".")), (module.__name__, n)


# --- queries (leg 2) -----------------------------------------------------------------------------
import hashlib  # noqa: E402

from doodlebug import change as change_mod  # noqa: E402
from doodlebug.config import parse  # noqa: E402


def _put(d, diff, entries=None):
    """A diff (and optionally a manifest bound to it) on disk; returns the Change."""
    raw = diff.encode()
    dh = hashlib.sha256(raw).hexdigest()
    (d / "changes").mkdir(parents=True, exist_ok=True)
    (d / "changes" / f"{dh}.diff").write_bytes(raw)
    if entries is None:  # as 0.2.0 stored it: no fingerprint, no manifest
        return Change(dh, len(raw), 1, 0, 2, "head")
    if True:
        man = change_mod.manifest_bytes(entries, dh)
        mh = hashlib.sha256(man).hexdigest()
        (d / "changes" / f"{mh}.json").write_bytes(man)
    ch = Change(dh, len(raw), 1, 0, 2, "head", fingerprint=A, fill="tiers-shares/1", manifest=mh,
                truncated=0, withheld_by={"name": 0, "size": 0, "secret": 0},
                withheld_kinds={"source": 0, "test": 0, "other": 0})  # fmt: skip
    return ch


def ent(path, kind="source", kept="whole"):
    return change_mod.Entry(path, "M", kind, "uncommitted", 1, 0, kept)


def hunk(path, line="x = 1"):
    return f"diff --git a/{path} b/{path}\n--- a/{path}\n+++ b/{path}\n@@ -1 +1 @@\n-old\n+{line}\n"


def one_case(d, change=None, trace=None, labels=("tests/test_a.py",), **kw):
    t = [entry(i, (1, F)) for i in labels]
    write(d, "a.json", replace(r("1", [attempt(1, A)], t, change=change, **kw), trace=trace))
    (c,) = measure.cases(None, d).cases
    return c


def test_clean_path_rejects_the_hostile():
    ok = ["src/a.py", "docs/x.md", "a b/c.py"]
    bad = ["", "/etc/x", "../x", "a/../x", "a//b", 'a"b/c' if False else '"a/b"', "a\0b", "a\nb"]
    bad += [".env", "x" + "/" + "AKIA" + "ABCDEFGHIJKLMNOP", "keys/id_rsa", 5, None]
    assert all(results.clean_path(p) for p in ok)
    assert not any(results.clean_path(p) for p in bad)


def test_test_ids_at_is_every_discovered_id(tmp_path):
    repo, head = _repo(tmp_path)
    commit_(tmp_path / "repo", {"tests/test_x.py": "def test_x(): pass\n", "src/a.py": "x=1\n"})
    cfg = parse('version = 1\n[[tests]]\npaths = ["tests/**/*.py"]\n')
    g = git.open_repo(tmp_path / "repo")
    new = git.resolve_commit(g, "HEAD")
    assert measure.test_ids_at(g, cfg, new)[0] == frozenset({"tests/test_x.py"})
    assert measure.test_ids_at(g, cfg, head)[0] == frozenset()


def test_the_change_size_is_on_the_case(tmp_path):
    d = tmp_path / "res"
    c = one_case(d, change=_put(d, hunk("src/a.py"), [ent("src/a.py")]))
    assert (c.change_files, c.change_cut, c.change_bytes) == (1, 2, c.change_bytes)
    assert c.change_bytes and measure.queries_for(c, d, frozenset()).coverage.content_share == 1 / 3
    d2 = tmp_path / "res2"
    c = one_case(d2)
    assert (c.change_files, c.change_cut, c.change_bytes) == (None, None, None)
    # paired but its diff is unreadable: the size is still there
    d3 = tmp_path / "res3"
    ch = _put(d3, hunk("src/a.py"), [ent("src/a.py")])
    (d3 / "changes" / f"{ch.hash}.diff").write_bytes(b"edited")
    c = one_case(d3, change=ch)
    assert c.stored == "none" and c.change_files == 1


def test_manifest_paths_drop_tests_and_rank_the_diff_first(tmp_path):
    d = tmp_path / "res"
    diff = (
        hunk("src/a.py") + hunk("docs/n.md") + hunk("tests/test_a.py") + hunk("tests/test_new.py")
    )
    es = [ent("src/a.py"), ent("docs/n.md", "other"), ent("tests/test_a.py", "test"),
          ent("tests/test_new.py", "test"), ent("src/big.py", kept="cut")]  # fmt: skip
    c = one_case(d, change=_put(d, diff, es))
    q = measure.queries_for(c, d, frozenset({"tests/test_new.py"}))
    assert q.paths_from == "manifest" and q.source == "diff" and q.diff == diff
    assert q.paths == "docs/n.md\nsrc/a.py\nsrc/big.py"
    assert q.dropped == {"test_id": 1, "manifest_kind": 1, "label": 0, "test_shape": 0}
    assert q.labels_in_change == ("tests/test_a.py",) and not q.paths_rescue
    assert q.diff_no_query is None and q.coverage.source_present is True
    assert q.coverage.stored_bytes == c.change_bytes and not q.coverage.over_budget


def test_a_docs_only_diff_is_rescued_by_its_paths(tmp_path):
    d = tmp_path / "res"
    c = one_case(d, change=_put(d, hunk("docs/n.md"), [ent("docs/n.md", "other")]))
    q = measure.queries_for(c, d, frozenset())
    assert q.diff_no_query and "no code files" in q.diff_no_query
    assert q.source == "paths" and q.paths == "docs/n.md" and q.paths_rescue
    assert q.coverage.source_present is False


def test_a_test_only_change_is_no_query(tmp_path):
    d = tmp_path / "res"
    c = one_case(d, change=_put(d, hunk("tests/test_a.py"), [ent("tests/test_a.py", "test")]))
    q = measure.queries_for(c, d, frozenset({"tests/test_a.py"}))
    assert q.source is None and q.paths is None and q.paths_no_query == "test-only change"
    assert "no code files" in q.diff_no_query and not q.paths_rescue


def test_headers_of_a_0_2_0_diff_with_hostile_paths(tmp_path):
    d = tmp_path / "res"
    secret = "config/" + "AKIA" + "ABCDEFGHIJKLMNOP"
    diff = (
        hunk("src/a.py") + hunk("../x") + hunk("/etc/x") + hunk(secret) + hunk(".env")
        + hunk("tests/test_red.py") + hunk("tests/helpers/new_test.py") + hunk("ci/e2e/run.py")
        + 'diff --git "a/\\303\\251.py" "b/\\303\\251.py"\n'
        + '--- "a/\\303\\251.py"\n+++ "b/\\303\\251.py"\n'
        + "diff --git a/n\0z b/n\0z\n--- a/n\0z\n+++ b/n\0z\n"
    )  # fmt: skip
    ch = _put(d, diff)
    c = one_case(d, change=ch, labels=("tests/test_red.py",))
    q = measure.queries_for(c, d, frozenset())
    assert q.paths_from == "headers" and q.paths == "src/a.py"
    assert q.unparsed >= 6 and q.coverage.unparsed == q.unparsed
    for bad in ("..", "/etc", "AKIA", ".env", "\0", '"'):
        assert bad not in q.paths
    # the red-first label is not in the tree: dropped by the label rule, and counted
    assert q.dropped["label"] == 1 and q.labels_in_change == ("tests/test_red.py",)
    assert q.dropped["test_shape"] == 2  # new_test.py and the e2e directory
    assert q.coverage.source_present is True and q.source == "diff"


def test_a_hostile_trace_is_checked(tmp_path):
    d = tmp_path / "res"
    t = Trace(("src/a.py", "src/a.py", 5, "a\nb", "../x", "/abs", "tests/test_q.py", "README.md"),
              9, 3, 0)  # fmt: skip
    # the writer refuses such paths, so the hostile record is a case built in memory
    c = replace(one_case(d, trace=Trace(("src/a.py",), 1, 0, 0)), trace=t)
    q = measure.queries_for(c, d, frozenset({"tests/test_q.py"}))
    assert q.paths_from == "trace" and q.paths == "README.md\nsrc/a.py"
    assert q.unparsed == 4 and q.unlisted == 3 and q.diff_no_query == "no stored diff"
    assert q.source == "paths" and q.coverage.source_present is None
    assert q.coverage.content_share is None and q.dropped["test_id"] == 1


def test_a_corrupt_manifest_falls_back_to_the_headers(tmp_path):
    d = tmp_path / "res"
    ch = _put(d, hunk("src/a.py"), [ent("src/a.py"), ent("src/ghost.py")])
    (d / "changes" / f"{ch.manifest}.json").write_bytes(b"{}")
    c = one_case(d, change=ch)
    assert c.manifest_hash is None
    q = measure.queries_for(c, d, frozenset())
    assert q.paths_from == "headers" and q.paths == "src/a.py"


def test_over_budget_and_no_change(tmp_path):
    d = tmp_path / "res"
    over = Change(None, 0, 0, 0, 4, "head", fingerprint=A, truncated=0,
                  withheld_by={"name": 0, "size": 0, "secret": 0},
                  withheld_kinds={"source": 0, "test": 0, "other": 0},
                  stored="over_budget")  # fmt: skip
    c = one_case(d, change=over)
    q = measure.queries_for(c, d, frozenset())
    assert q.diff_no_query == "change over the key's budget" and q.source is None
    assert q.paths_no_query == "no stored change"
    assert q.coverage.over_budget and q.coverage.content_share == 0.0
    d2 = tmp_path / "res2"
    q = measure.queries_for(one_case(d2), d2, frozenset())
    assert q.diff_no_query == "no stored diff" and q.source is None


def test_an_unreadable_diff_now_is_change_unreadable(tmp_path):
    d = tmp_path / "res"
    ch = _put(d, hunk("src/a.py"), [ent("src/a.py")])
    c = one_case(d, change=ch)
    (d / "changes" / f"{ch.hash}.diff").write_bytes(b"edited")
    q = measure.queries_for(c, d, frozenset())
    assert q.diff is None and q.diff_no_query == "change unreadable"
    assert q.source == "paths" and q.paths_rescue  # the manifest still names the paths


def test_queries_for_writes_nothing(tmp_path):
    d = tmp_path / "res"
    c = one_case(d, change=_put(d, hunk("src/a.py"), [ent("src/a.py")]))
    before = sorted((p, p.stat().st_mtime_ns) for p in d.rglob("*"))
    measure.queries_for(c, d, frozenset())
    assert before == sorted((p, p.stat().st_mtime_ns) for p in d.rglob("*"))
    assert not hasattr(measure.CaseSet, "diff")


# --- the metric (leg 3): hand-built Ranked lists, hand-computed values ---------------------------

import math  # noqa: E402

from doodlebug.measure import Ranked  # noqa: E402


def test_constants_are_pinned():
    assert measure.BUDGET_PCTS == (1, 5, 10, 25)
    assert measure.BUDGET_COUNTS == (10, 25)
    assert (measure.RANK_FLOOR, measure.RANK_PCT) == (25, 25)
    assert (measure.RESAMPLES, measure.CONFIDENCE, measure.SEED) == (2000, 0.95, 20261220)
    assert measure.MIN_KEYS == 8
    assert measure.EVAL_SHARE == (1, 3)
    assert measure.VERDICT_EVAL_CASES == 20
    assert measure.VERDICT_EVAL_KEYS == 5
    assert measure.VERDICT_TRAIN_LABELS == 20


def rk(key, state, created, n, *labels):
    """labels: (rank, group) or (rank, group, unrankable)."""
    labs = tuple(
        (f"t{i}", lab[1], lab[0], lab[2] if len(lab) > 2 else None) for i, lab in enumerate(labels)
    )
    return Ranked((key, state), key, created, n, labs)


def test_budgets_and_rank_budget():
    assert measure.budgets(100) == (
        ("1%", 1),
        ("5%", 5),
        ("10%", 10),
        ("25%", 25),
        ("@10", 10),
        ("@25", 25),
    )
    assert measure.budgets(25) == (
        ("1%", 1),
        ("5%", 2),
        ("10%", 3),
        ("25%", 7),
        ("@10", 10),
        ("@25", 25),
    )
    assert [k for _, k in measure.budgets(1)] == [1] * 6
    assert [k for _, k in measure.budgets(20)][-1] == 20
    assert measure.rank_budget(25) == 25
    assert measure.rank_budget(400) == 100
    assert measure.rank_budget(10) == 10
    for n in (1, 7, 25, 26, 99, 400, 1001):
        assert measure.rank_budget(n) >= max(k for _, k in measure.budgets(n))


def test_budget_notes_keep_every_budget():
    notes = measure.budget_notes(10)
    assert "N = 10: 1%, 5% and 10% are all 1 test" in notes
    assert "N = 10: @10 and @25 are both 10 tests" in measure.budget_notes(10)
    assert measure.budget_notes(25) == ()
    assert len(measure.budgets(10)) == 6
    assert "N = 20: @25 is capped at 20" in measure.budget_notes(20)
    one = measure.budget_notes(1)
    assert "N = 1: 1%, 5%, 10%, 25%, @10 and @25 are all 1 test" in one
    assert "N = 1: @10 is capped at 1" in one


def test_case_scores_worked_example():
    sc = measure.case_scores(rk("k", "s", T1, 25, (1, "new"), (7, "new"), (None, "new")))
    at10 = sc["@10"]
    assert at10["recall"] == 2 / 3 and at10["hit"] == 1.0
    assert at10["random_recall"] == 10 / 25
    assert math.isclose(at10["random_hit"], 1 - math.comb(22, 10) / math.comb(25, 10))
    assert sc["1%"]["recall"] == 1 / 3  # k = 1
    assert sc["25%"]["recall"] == 2 / 3  # k = 7: ranks 1 and 7
    assert set(sc) == {"1%", "5%", "10%", "25%", "@10", "@25"}


def test_recall_and_hit_differ_on_a_case_with_two_returned_labels():
    n = 25
    k = dict(measure.budgets(n))["@10"]  # the code's own k, not a hard-coded one
    case = rk("k", "s", T1, n, (k, "new"), (k + 1, "new"))  # one label inside k, one outside
    sc = measure.case_scores(case)["@10"]
    assert sc["recall"] == 0.5 and sc["hit"] == 1.0
    s = measure.group_summary([case], "new")["budgets"]["@10"]
    assert s["recall"] == 0.5 and s["hit"] == 1.0
    # with one label per case the two are the same number
    one = rk("k", "s2", T2, n, (k, "new"))
    both = measure.group_summary([one, rk("j", "s", T3, n, (k + 1, "new"))], "new")
    assert both["budgets"]["@10"]["recall"] == both["budgets"]["@10"]["hit"] == 0.5


def test_case_scores_groups_and_unrankable():
    r1 = rk("k", "s", T1, 25, (1, "new"), (20, "existing"), (None, "existing", "outside scope"))
    assert measure.case_scores(r1, "new")["1%"]["recall"] == 1.0
    assert measure.case_scores(r1, "existing")["@10"]["recall"] == 0.0
    assert measure.case_scores(r1, "unknown") is None
    assert measure.case_scores(r1)["@25"]["recall"] == 1.0  # over both rankable labels
    assert measure.unrankable_counts(r1) == {"outside scope": 1}
    assert measure.unrankable_counts(r1, "new") == {}
    only = rk("k", "s", T1, 25, (None, "new", "absent at tree"))
    assert measure.case_scores(only) is None


def test_k_equal_n_and_one_test_suite():
    sc = measure.case_scores(rk("k", "s", T1, 1, (1, "new")))
    assert all(v["recall"] == 1.0 and v["random_hit"] == 1.0 for v in sc.values())
    sc = measure.case_scores(rk("k", "s", T1, 20, (20, "new"), (None, "new")))
    assert sc["@25"]["recall"] == 0.5 and sc["@25"]["random_hit"] == 1.0


def test_group_summary_and_per_key():
    rs = [
        rk("a", "1", T1, 25, (1, "new")),
        rk("a", "2", T2, 25, (30 - 6, "new")),  # rank 24: within @25 only
        rk("b", "1", T3, 25, (None, "new"), (None, "existing", "absent at tree")),
        rk("c", "1", T3, 25, (None, "existing", "outside scope")),
    ]
    s = measure.group_summary(rs, "new")
    assert (s["cases"], s["keys"], s["labels"]) == (3, 2, 3)
    assert s["budgets"]["@25"]["recall"] == 2 / 3 and s["budgets"]["1%"]["hit"] == 1 / 3
    assert s["unrankable"] == {}
    allg = measure.group_summary(rs, None)
    assert allg["unrankable"] == {"absent at tree": 1, "outside scope": 1}
    assert allg["cases"] == 3
    empty = measure.group_summary(rs, "unknown")
    assert empty["cases"] == 0 and empty["budgets"]["@10"]["recall"] is None
    rows = measure.per_key(rs, "new")
    assert [x["key_text"] for x in rows] == ["a", "b"]
    assert rows[0]["cases"] == 2 and (rows[0]["first"], rows[0]["last"]) == (T1, T2)
    assert rows[0]["budgets"]["@25"]["recall"] == 1.0
    assert rows[0]["budgets"]["1%"]["hit"] == 0.5


def many(nkeys, per=1, hit=lambda i: 1):
    out = []
    for i in range(nkeys):
        for j in range(per):
            out.append(rk(f"k{i}", str(j), f"2026-01-{i + 1:02d}T00:00:00Z", 25, (hit(i), "new")))
    return out


def test_bootstrap_min_keys_and_determinism():
    assert measure.bootstrap(many(7), "new", "recall") == {"computed": False, "keys": 7}
    rs = many(10, hit=lambda i: 1 if i % 2 else None)
    a = measure.bootstrap(rs, "new", "hit")
    assert a["computed"] and a["keys"] == 10
    assert a == measure.bootstrap(list(rs), "new", "hit")
    assert 0.0 <= a["low"]["1%"] <= 0.5 <= a["high"]["1%"] <= 1.0
    assert set(a["low"]) == {"1%", "5%", "10%", "25%", "@10", "@25"}
    flat = measure.bootstrap(many(8), "new", "recall")
    assert flat["low"]["@10"] == flat["high"]["@10"] == 1.0


def test_bootstrap_draws_a_keys_cases_together():
    # key k0 has two cases scoring 1 and 0 in lockstep with k0's other: every resample's pooled
    # mean over keys of (2 cases) and (1 case) is bounded; with all-or-nothing keys of 2 cases
    # the mean can only take values from whole-key draws
    rs = []
    for i in range(8):
        h = 1 if i < 4 else None
        rs += [rk(f"k{i}", "1", T1, 25, (h, "new")), rk(f"k{i}", "2", T1, 25, (h, "new"))]
    a = measure.bootstrap(rs, "new", "hit")
    assert a["computed"] and a["keys"] == 8
    assert a["low"]["@10"] <= 0.5 <= a["high"]["@10"]


def test_percentile_is_nearest_rank():
    vals = [float(i) for i in range(1, 2001)]
    assert measure._percentile(vals, 0.025) == 50.0
    assert measure._percentile(vals, 0.975) == 1950.0


def test_paired():
    a = [rk(f"k{i}", "1", T1, 25, (1, "new")) for i in range(8)]
    b = [rk(f"k{i}", "1", T1, 25, (None, "new")) for i in range(8)]
    p = measure.paired(a, b, "new")
    assert (p["pairs"], p["keys"]) == (8, 8)
    assert p["recall"]["@10"] == 1.0 and p["hit"]["1%"] == 1.0
    assert p["bootstrap"]["recall"]["computed"]
    assert measure.paired(a, a, "new")["recall"]["@10"] == 0.0
    # only cases scored in both, paired by case_id
    c = b[:3] + [rk("zz", "9", T1, 25, (1, "new"))]
    p = measure.paired(a, c, "new")
    assert p["pairs"] == 3 and p["bootstrap"]["recall"] == {"computed": False, "keys": 3}
    none = measure.paired(a, [], "new")
    assert none["pairs"] == 0 and none["recall"]["@10"] is None


class C_:
    def __init__(self, key_text, created, labels=1):
        self.key_text, self.created = key_text, created
        self.labels = (0,) * labels


def test_split_whole_keys_newest_to_eval():
    cs = [
        C_("a", "2026-01-01"),
        C_("a", "2026-01-02"),
        C_("b", "2026-01-03"),
        C_("c", "2026-01-04"),
        C_("d", "2026-01-05"),
        C_("d", "2026-01-06"),
    ]
    sp = measure.split(cs)  # 6 cases: eval needs >= 2; d holds both
    assert sp["eval"]["cases"] == 2 and [k["key_text"] for k in sp["eval"]["keys"]] == ["d"]
    assert sp["train"]["cases"] == 4 and sp["train"]["labels"] == 4
    assert sp["train"]["first"] == "2026-01-01" and sp["train"]["last"] == "2026-01-04"
    tk = {k["key_text"] for k in sp["train"]["keys"]}
    ek = {k["key_text"] for k in sp["eval"]["keys"]}
    assert not tk & ek
    # a key straddling in time still goes whole
    cs = [
        C_("a", "2026-01-01"),
        C_("b", "2026-01-02"),
        C_("a", "2026-01-09"),
        C_("c", "2026-01-03"),
    ]
    sp = measure.split(cs)  # order by earliest: a, b, c; 4 cases -> eval >= 2: c (1) then b (1)
    assert [k["key_text"] for k in sp["eval"]["keys"]] == ["b", "c"]
    assert [k["key_text"] for k in sp["train"]["keys"]] == ["a"] and sp["train"]["cases"] == 2


def test_split_edges_and_ties():
    one = measure.split([C_("a", "2026-01-01"), C_("a", "2026-01-02")])
    assert one["eval"]["cases"] == 2 and one["train"]["cases"] == 0
    assert one["train"]["keys"] == [] and one["train"]["first"] is None
    none = measure.split([])
    assert none["eval"]["cases"] == none["train"]["cases"] == 0
    tie = measure.split([C_("b", "2026-01-01"), C_("a", "2026-01-01"), C_("c", "2026-01-01")])
    assert [k["key_text"] for k in tie["eval"]["keys"]] == ["c"]  # ties by key_text, newest last


def test_verdict():
    cs = [C_(f"k{i:02d}", f"2026-01-{i + 1:02d}", labels=2) for i in range(60)]
    v = measure.verdict(measure.split(cs))
    assert v == {"verdict": "supported", "missing": []}
    small = measure.verdict(measure.split(cs[:9]))
    assert small["verdict"] == "small"
    assert "eval side: 3 cases of the 20 needed" in small["missing"]
    assert "eval side: 3 keys of the 5 needed" in small["missing"]
    assert "train side: 12 labels of the 20 needed" in small["missing"]
    # each minimum alone: 3 eval keys of 10 cases each, plenty of train labels
    side = lambda c, k, lab: {"cases": c, "keys": [0] * k, "labels": lab}  # noqa: E731
    assert (
        measure.verdict({"eval": side(20, 5, 0), "train": side(0, 0, 20)})["verdict"] == "supported"
    )
    assert measure.verdict({"eval": side(19, 5, 0), "train": side(0, 0, 20)})["missing"] == [
        "eval side: 19 cases of the 20 needed"
    ]
    assert measure.verdict({"eval": side(20, 4, 0), "train": side(0, 0, 20)})["missing"] == [
        "eval side: 4 keys of the 5 needed"
    ]
    assert measure.verdict({"eval": side(20, 5, 0), "train": side(0, 0, 19)})["missing"] == [
        "train side: 19 labels of the 20 needed"
    ]


def test_metric_is_pure():
    src = Path(measure.__file__).read_text()
    tree = ast.parse(src)
    names = {
        a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names
    }
    names |= {
        n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module
    }
    assert "numpy" not in names and "engine" not in names


# --- the run (leg 4): a tiny repository, the engine unpatched unless a test says so ---------------
import os  # noqa: E402

import pytest  # noqa: E402

from doodlebug import cli, engine  # noqa: E402
from doodlebug import config as config_mod  # noqa: E402

SECRET = "zq_secretword_77"
CFG = (
    'version = 1\n[[tests]]\npaths = ["tests/e2e/*.py"]\nexpensive = true\n'
    '[[tests]]\npaths = ["tests/unit/*.py"]\n[results]\ndir = "recs"\n'
)
LAB = "tests/e2e/test_checkout.py"
UNIT = "tests/unit/test_u.py"
GONE = "tests/gone/test_old.py"


@pytest.fixture
def world(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    commit_(
        root,
        {
            "doodlebug.toml": CFG,
            LAB: "def test_checkout_total():\n    assert checkout_total() == 3\n",
            "tests/e2e/test_login.py": "def test_login():\n    assert login_page()\n",
            UNIT: "def test_unit_checkout():\n    assert checkout_total()\n",
            "src/checkout.py": "def checkout_total():\n    return 3\n",
        },
    )
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, check=True
    ).stdout.strip()
    d = root / "recs"
    for i, (labels, created) in enumerate(
        [((LAB, UNIT, GONE), T1), ((LAB,), T2), (("tests/e2e/test_login.py",), T3)], start=1
    ):
        ch = _put(
            d, hunk("src/checkout.py", f"checkout total {SECRET} {i}"), [ent("src/checkout.py")]
        )
        t = [entry(x, (1, F)) for x in labels]
        write(
            d,
            f"{i}.json",
            r(str(i), [attempt(1, A)], t, change=ch, key={"pr": i}, commit=head, created=created),
        )
    return git.open_repo(root), config_mod.load(root / "doodlebug.toml"), d, head


def _row(report, pr):
    return next(c for c in report["cases"] if c["key"]["pr"] == pr)


def test_a_keyword_only_run(world):
    repo, cfg, d, head = world
    rep = measure.measure(repo, cfg, keyword_only=True, directory=d)
    assert rep["schema"] == "doodlebug.measure/1"
    assert set(rep["rankers"]) == {"keyword"} and "fused_share" not in rep
    assert "stock_minus_keyword" not in rep["paired"]
    assert any("--keyword-only" in n for n in rep["notes"])
    assert rep["verdict"]["verdict"] == "small" and rep["verdict"]["missing"]
    t = rep["trees"][0]
    assert t["tree"] == head and t["cases"] == 3
    assert t["tests_in_scope"] == 2 and t["vectors"] == "none" and "index_seconds" in t
    c = _row(rep, 1)
    by = {lb["id"]: lb for lb in c["labels"]}
    assert by[LAB]["ranks"]["keyword"]["diff"] == 1 and by[LAB]["unrankable"] is None
    assert (
        by[UNIT]["unrankable"] == "outside scope" and by[UNIT]["ranks"]["keyword"]["diff"] is None
    )
    assert by[GONE]["unrankable"] == "absent at tree"
    assert c["query_source"] == "diff" and c["unrankable"] == {
        "outside scope": 1,
        "absent at tree": 1,
    }
    assert rep["counts"]["unrankable"] == {"outside scope": 1, "absent at tree": 1}
    assert rep["counts"]["scored"] == 3 and rep["counts"]["cases"] == 3
    assert [x["created"] for x in rep["cases"]] == [T1, T2, T3]
    assert rep["run"]["keyword_only"] and rep["run"]["model_loads"] == 0
    assert rep["run"]["searches"] == 6  # a diff and a paths query per case
    grp = rep["rankers"]["keyword"]["primary"]["all"]
    assert grp["summary"]["cases"] == 3 and grp["bootstrap"]["recall"]["computed"] is False
    assert "per_key" in grp
    for name in ("new", "existing", "unknown", "all"):
        assert name in rep["coverage"]
    # the dumped report holds no diff or query text
    assert SECRET not in json.dumps(rep)
    assert json.loads(json.dumps(rep))["schema"] == "doodlebug.measure/1"


def test_all_scope_ranks_the_unit_tier(world):
    repo, cfg, d, _ = world
    rep = measure.measure(repo, cfg, scope="all", keyword_only=True, directory=d)
    assert rep["trees"][0]["tests_in_scope"] == 3 and rep["run"]["scope"] == "all"
    by = {lb["id"]: lb for lb in _row(rep, 1)["labels"]}
    assert by[UNIT]["unrankable"] is None and by[UNIT]["ranks"]["keyword"]["diff"] is not None


def test_the_scope_rule_matches_the_engine(world):
    repo, cfg, d, head = world
    for scope in (None, "all"):
        _, in_scope = measure.test_ids_at(repo, cfg, head, scope)
        ix = engine.index(repo=repo.root, config=cfg, rev=head, scope=scope, keyword_only=True)
        assert len(in_scope) == ix["tests_in_scope"] + ix["skipped_missing_blobs"]
    plain = parse('version = 1\n[[tests]]\npaths = ["tests/**/*.py"]\n')
    a, s_ = measure.test_ids_at(repo, plain, head)
    assert a == s_


def test_max_cases_takes_whole_keys_newest_first(world):
    repo, cfg, d, _ = world
    rep = measure.measure(repo, cfg, keyword_only=True, directory=d, max_cases=2)
    assert [c["key"]["pr"] for c in rep["cases"]] == [2, 3]
    assert rep["counts"]["cases"] == 2 and rep["counts"]["cases_total"] == 3
    assert any("--max-cases 2" in n and "1 case" in n for n in rep["notes"])
    rep = measure.measure(repo, cfg, keyword_only=True, directory=d, max_cases=1)
    assert [c["key"]["pr"] for c in rep["cases"]] == [3]
    for bad in (0, -1, True, "5"):
        with pytest.raises(measure.UsageError):
            measure.measure(repo, cfg, keyword_only=True, directory=d, max_cases=bad)


def _fake(monkeypatch, *, mode, without=0):
    """Index and search answer as the keyword ranker, with vectors and a mode as told."""
    real_index, real_search = engine.index, engine.search

    def index(**kw):
        out = real_index(**{**kw, "keyword_only": True})
        out["vectors"], out["with_vectors"] = "complete", out["tests_in_scope"]
        return out

    def search(text, **kw):
        res = real_search(text, **{**kw, "keyword_only": True})
        res.data["query"]["mode"] = mode
        res.data["query"]["pieces"] = 16 if mode == "fused" else None
        res.data["index"]["without_vectors"] = without
        return res

    monkeypatch.setattr(engine, "index", index)
    monkeypatch.setattr(engine, "search", search)


def test_a_stock_result_in_keyword_mode_is_excluded(world, monkeypatch):
    repo, cfg, d, _ = world
    _fake(monkeypatch, mode="keyword")
    rep = measure.measure(repo, cfg, directory=d)
    assert rep["fused_share"] == 0 and rep["counts"]["excluded_from_stock"] == {"keyword mode": 6}
    assert rep["rankers"]["stock"]["primary"]["all"]["summary"]["cases"] == 0
    assert rep["rankers"]["keyword"]["primary"]["all"]["summary"]["cases"] == 3
    assert rep["paired"]["stock_minus_keyword"]["all"]["pairs"] == 0
    assert _row(rep, 1)["excluded_from_stock"]["diff"]["reason"] == "keyword mode"


def test_a_stock_result_with_partial_vectors_is_excluded(world, monkeypatch):
    repo, cfg, d, _ = world
    _fake(monkeypatch, mode="fused", without=1)
    rep = measure.measure(repo, cfg, directory=d)
    assert rep["counts"]["excluded_from_stock"] == {"partial vectors": 6}
    assert rep["fused_share"] == 1.0  # fused, but not stock-eligible


def test_a_fused_run_scores_the_stock_row(world, monkeypatch):
    repo, cfg, d, _ = world
    _fake(monkeypatch, mode="fused")
    rep = measure.measure(repo, cfg, directory=d)
    assert rep["fused_share"] == 1.0 and rep["counts"]["excluded_from_stock"] == {}
    assert rep["run"]["model_loads"] == 6 and rep["run"]["searches"] == 12
    assert rep["rankers"]["stock"]["primary"]["all"]["summary"]["cases"] == 3
    assert rep["paired"]["stock_minus_keyword"]["all"]["pairs"] == 3
    assert rep["paired"]["stock_minus_keyword"]["all"]["recall"]["@10"] == 0.0
    assert _row(rep, 1)["pieces"] == 16 and _row(rep, 1)["at_cap"] is True
    assert rep["coverage"]["all"]["at_cap"] == 3


def test_no_vectors_skips_the_stock_searches(world):
    repo, cfg, d, _ = world  # no model in the test cache: the index reports vectors none
    rep = measure.measure(repo, cfg, directory=d)
    assert rep["fused_share"] == 0 and rep["run"]["model_loads"] == 0
    assert rep["counts"]["excluded_from_stock"] == {"keyword mode (no vectors)": 6}
    assert rep["run"]["searches"] == 6  # the keyword calls only


def test_a_keyword_mode_config_excludes_every_stock_result(world):
    repo, cfg, d, _ = world
    kw = parse(CFG.replace("version = 1\n", 'version = 1\n[query]\nmode = "keyword"\n', 1))
    rep = measure.measure(repo, kw, directory=d)
    assert rep["fused_share"] == 0 and sum(rep["counts"]["excluded_from_stock"].values()) == 6


def test_the_engine_disagreeing_about_no_query_is_counted(world, monkeypatch):
    repo, cfg, d, _ = world
    real = engine.search

    def search(text, **kw):
        res = real(text, **kw)
        res.data["no_query"] = {"reason": "no_tokens"}
        return res

    monkeypatch.setattr(engine, "search", search)
    rep = measure.measure(repo, cfg, keyword_only=True, directory=d)
    assert rep["counts"]["no_query_mismatch"] == {"diff": 3, "paths": 3}
    assert rep["counts"]["scored"] == 0
    assert [c["scored"] for c in rep["cases"]] == [False] * 3
    assert all(c["not_scored"].startswith("no keyword ranking") for c in rep["cases"])


def test_a_tree_that_fails_is_skipped_and_counted(world, monkeypatch):
    repo, cfg, d, _ = world

    def boom(**kw):
        raise measure.GitError("no such tree")

    monkeypatch.setattr(engine, "index", boom)
    rep = measure.measure(repo, cfg, keyword_only=True, directory=d)
    assert rep["counts"]["skipped_tree_error"] == 3 and rep["cases"] == []
    assert rep["trees"][0]["error"] == "no such tree"


def test_a_case_without_a_tree_is_counted(world):
    repo, cfg, d, _ = world
    write(d, "9.json", r("9", [attempt(1, A)], [entry(LAB, (1, F))], key={"pr": 9}, commit=C))
    rep = measure.measure(repo, cfg, keyword_only=True, directory=d)
    assert rep["counts"]["skipped_no_tree"] == 1 and rep["counts"]["cases"] == 4
    assert rep["counts"]["no_query"] == {} and rep["counts"]["scored"] == 3


def _tree_state(root):
    out = {}
    for p in sorted(Path(root).rglob("*")):
        if p.is_file():
            out[str(p.relative_to(root))] = p.read_bytes()
    return out


def test_the_command_prints_the_report_and_changes_nothing(world, capsys):
    repo, cfg, d, _ = world
    before = _tree_state(repo.root)
    assert cli.main(["measure", "--repo", str(repo.root), "--keyword-only"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["schema"] == "doodlebug.measure/1" and out["counts"]["scored"] == 3
    assert _tree_state(repo.root) == before  # .git and the working tree, byte for byte


def test_the_command_maps_all_and_max_cases(world, monkeypatch, capsys):
    repo, cfg, d, _ = world
    seen = {}

    def fake(rp, c, **kw):
        seen.update(kw)
        return {"schema": "x"}

    monkeypatch.setattr(measure, "measure", fake)
    cli.main(["measure", "--repo", str(repo.root), "--all", "--max-cases", "7"])
    assert seen == {
        "scope": "all",
        "keyword_only": False,
        "max_cases": 7,
        "target": None,
        "target_source": None,
        "target_note": None,
        "until": None,
    }
    cli.main(["measure", "--repo", str(repo.root)])
    assert seen["scope"] is None and seen["max_cases"] == measure.MAX_CASES
    capsys.readouterr()


def test_the_command_needs_a_config(tmp_path, capsys):
    root = tmp_path / "bare"
    root.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    assert cli.main(["measure", "--repo", str(root)]) == 2
    assert "error" in json.loads(capsys.readouterr().out)
    assert os.path.exists(root / ".git")


# --- --html (leg 5; the page itself is tested in test_measure_html.py) ---------------------------

from doodlebug.errors import UsageError  # noqa: E402

# the path check

PAGE_REPO_FILES = {".gitignore": "out/\n*.html.ignored\n", "tracked.html": "x\n", "a.txt": "a\n"}


@pytest.fixture
def prepo(tmp_path):
    root = tmp_path / "prepo"
    root.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    commit_(root, PAGE_REPO_FILES)
    return git.open_repo(root)


def _refused(repo, path, text="--html:"):
    with pytest.raises(UsageError) as exc:
        results.check_page_path(repo, path)
    assert str(exc.value).startswith(text)


def test_a_page_path_inside_the_repository_is_refused_unless_ignored(prepo, tmp_path):
    root = prepo.root
    _refused(prepo, root / "tracked.html")
    _refused(prepo, root / "new.html")  # untracked, not ignored
    _refused(prepo, root / "newdir" / "deep" / "new.html")
    _refused(prepo, root / ".git" / "page.html")
    _refused(prepo, root / ".GIT" / "page.html")
    assert results.check_page_path(prepo, root / "out" / "p.html") == (root / "out" / "p.html")
    # a directory that does not exist yet, inside an ignored one
    assert results.check_page_path(prepo, root / "out" / "x" / "y" / "p.html")
    assert results.check_page_path(prepo, tmp_path / "elsewhere" / "p.html")


def test_a_page_path_refuses_symlinks_directories_and_fifos(prepo, tmp_path):
    root = prepo.root
    out = tmp_path / "outside"
    out.mkdir()
    (out / "real.html").write_text("x")
    os.symlink(out / "real.html", out / "link.html")
    _refused(prepo, out / "link.html")
    _refused(prepo, out)  # a directory
    os.mkfifo(out / "fifo.html")
    _refused(prepo, out / "fifo.html")
    # a symlinked parent that resolves into the repository, and one that resolves out of it
    os.symlink(root, tmp_path / "into")
    _refused(prepo, tmp_path / "into" / "new.html")
    os.symlink(out, tmp_path / "outof")
    assert results.check_page_path(prepo, tmp_path / "outof" / "p.html") == out / "p.html"
    assert results.check_page_path(prepo, out / "real.html") == out / "real.html"


def test_a_page_path_is_resolved_against_the_current_directory(prepo, tmp_path, monkeypatch):
    out = tmp_path / "cwd"
    out.mkdir()
    monkeypatch.chdir(out)
    assert results.check_page_path(prepo, "p.html") == out / "p.html"
    monkeypatch.chdir(prepo.root)
    _refused(prepo, "p.html")


def test_a_page_path_in_a_nested_repository_or_submodule_is_refused(prepo, tmp_path):
    nested = prepo.root / "nested"
    nested.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=nested, check=True)
    _refused(prepo, nested / "p.html")
    other = tmp_path / "other"
    other.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=other, check=True)
    commit_(other, {"x": "x\n"})
    subprocess.run(
        ["git", "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(other), "sub"],
        cwd=prepo.root,
        check=True,
    )
    _refused(prepo, prepo.root / "sub" / "p.html", "--html: inside a submodule or nested")


def test_a_page_path_in_a_linked_worktrees_git_directory_is_refused(prepo, tmp_path):
    wt = tmp_path / "wt"
    subprocess.run(
        ["git", "worktree", "add", "-q", "--detach", str(wt)], cwd=prepo.root, check=True
    )
    linked = git.open_repo(wt)
    gd = git.git_dir(linked)
    _refused(linked, gd / "p.html")
    assert gd != wt / ".git"


def test_a_bare_repository_is_refused(tmp_path):
    bare = tmp_path / "b.git"
    subprocess.run(["git", "init", "-q", "--bare", str(bare)], check=True)
    _refused(git.open_repo(bare), tmp_path / "p.html")


def test_the_page_is_written_atomically(tmp_path, monkeypatch):
    target = tmp_path / "d" / "p.html"
    results.write_page(target, "one")
    assert target.read_text() == "one" and (target.stat().st_mode & 0o777) == 0o644

    def boom(a, b):
        raise OSError("no")

    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError):
        results.write_page(target, "two")
    assert target.read_text() == "one" and os.listdir(target.parent) == ["p.html"]


def test_html_checks_the_path_before_measuring(world, monkeypatch, capsys):
    repo, cfg, d, _ = world

    def never(*a, **kw):
        raise AssertionError("measure ran")

    monkeypatch.setattr(measure, "measure", never)
    bad = repo.root / "page.html"
    assert cli.main(["measure", "--repo", str(repo.root), "--html", str(bad)]) == 2
    assert "--html:" in capsys.readouterr().err and not bad.exists()


def test_html_writes_a_page_and_the_json_stays_on_stdout(world, tmp_path, capsys):
    repo, cfg, d, _ = world
    page = tmp_path / "pages" / "m.html"
    args = ["measure", "--repo", str(repo.root), "--keyword-only", "--html", str(page)]
    assert cli.main(args) == 0
    out = json.loads(capsys.readouterr().out)
    assert page.read_text().startswith("<!DOCTYPE html>")
    assert out["run"]["html"] == str(page) and "repo" in page.read_text()


def test_a_failed_page_write_still_prints_the_report(world, tmp_path, monkeypatch, capsys):
    repo, cfg, d, _ = world
    page = tmp_path / "m.html"

    def boom(*a, **kw):
        raise OSError("disk full")

    monkeypatch.setattr(results, "write_page", boom)
    args = ["measure", "--repo", str(repo.root), "--keyword-only", "--html", str(page)]
    assert cli.main(args) == 2
    cap = capsys.readouterr()
    assert json.loads(cap.out)["schema"] == "doodlebug.measure/1" and "disk full" in cap.err


def test_a_case_with_no_rankable_failing_test_is_listed_but_not_scored(world):
    repo, cfg, d, head = world
    ch = _put(d, hunk("src/checkout.py", "checkout total 9"), [ent("src/checkout.py")])
    write(
        d,
        "9.json",
        r(
            "9",
            [attempt(1, A)],
            [entry(GONE, (1, F))],
            change=ch,
            key={"pr": 9},
            commit=head,
            created=T3,
        ),
    )
    rep = measure.measure(repo, cfg, keyword_only=True, directory=d)
    c = _row(rep, 9)
    assert c["scored"] is False
    assert c["not_scored"] == "every failing test unrankable: absent at tree"
    assert c["labels"][0]["unrankable"] == "absent at tree"
    assert all(
        _row(rep, i)["scored"] is True and _row(rep, i)["not_scored"] is None for i in (1, 2, 3)
    )
    assert rep["counts"]["unrankable"] == {"outside scope": 1, "absent at tree": 2}
    assert rep["counts"]["scored"] == 3 and rep["counts"]["ranked_unscored"] == 1
    # the metric still excludes it
    assert rep["rankers"]["keyword"]["primary"]["all"]["summary"]["cases"] == 3
    assert rep["split"]["eval"]["cases"] + rep["split"]["train"]["cases"] == 3
    page = measure_html.render_html(rep, project="p", generated="now")
    assert "1 case had no rankable failing test" in page
    assert "not rankable (absent at the recorded commit)" in page
    assert "every failing test unrankable: absent at tree: 1" in page


# --- the ranking suite: the merged basis (Mission 02, Flight 4, Leg 1) ---------------------------
NEW1, NEW2 = "tests/e2e/test_new_one.py", "tests/e2e/test_new_two.py"
SQ = "tests/e2e/test_squashed.py"


def _g(root, *args):
    return subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True, check=True
    ).stdout.strip()


@pytest.fixture
def mworld(tmp_path):
    """main holds the recorded commit; a side branch is merged (true merge) with two new tests,
    and a third new test lands as a squash commit after it. Records: pr 1 fails NEW1 (a merge
    overlay), pr 2 fails SQ (a squash overlay), pr 3 fails a test nothing ever adds."""
    root = tmp_path / "repo"
    root.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=root, check=True)
    commit_(
        root,
        {
            "doodlebug.toml": CFG,
            LAB: "def test_checkout_total():\n    assert checkout_total() == 3\n",
            "tests/e2e/test_login.py": "def test_login():\n    assert login_page()\n",
            "src/checkout.py": "def checkout_total():\n    return 3\n",
        },
    )
    head = _g(root, "rev-parse", "HEAD")
    _g(root, "checkout", "-q", "-b", "side")
    commit_(
        root,
        {
            NEW1: "def test_new_one():\n    assert checkout_total() == 4\n",
            NEW2: "def test_new_two():\n    assert checkout_total() == 5\n",
        },
        msg="side",
    )
    _g(root, "checkout", "-q", "main")
    commit_(root, {"docs.txt": "x"}, msg="main moves")
    _g(root, "merge", "-q", "--no-ff", "-m", "merge side", "side")
    merge = _g(root, "rev-parse", "HEAD")
    commit_(root, {SQ: "def test_squashed():\n    assert checkout_total() == 6\n"}, msg="sq")
    squash = _g(root, "rev-parse", "HEAD")
    d = root / "recs"
    for i, (label, created) in enumerate([(NEW1, T1), (SQ, T2), (GONE, T3)], start=1):
        ch = _put(d, hunk("src/checkout.py", f"checkout total {i}"), [ent("src/checkout.py")])
        write(
            d,
            f"{i}.json",
            r(str(i), [attempt(1, A)], [entry(label, (1, F))], change=ch, key={"pr": i},
              commit=head, created=created),
        )  # fmt: skip
    cfg = config_mod.load(root / "doodlebug.toml")
    return git.open_repo(root), cfg, d, {"head": head, "merge": merge, "squash": squash}


def test_a_merged_overlay_ranks_a_test_the_commit_lacks(mworld):
    repo, cfg, d, h = mworld
    rep = measure.measure(repo, cfg, keyword_only=True, directory=d, target="main")
    c1, c2, c3 = (_row(rep, i) for i in (1, 2, 3))
    assert c1["overlay"] == {"basis": "merged", "commit": h["merge"], "tests": 2}
    assert c1["overlay_note"] is None and c1["scored"] is True
    assert c1["labels"][0]["unrankable"] is None and c1["tree_from"] == "commit"
    assert c2["overlay"] == {"basis": "merged", "commit": h["squash"], "tests": 1}
    assert c3["overlay"] is None and c3["overlay_note"] == "no merge commit found"
    assert c3["labels"][0]["unrankable"] == "absent at tree" and c3["scored"] is False
    assert c3["not_scored"] == "every failing test unrankable: absent at tree"
    assert rep["counts"]["bases"] == {"merged": 2, "commit": 1, "base": 0}
    assert rep["counts"]["scored"] == 2 and rep["counts"]["unrankable"] == {"absent at tree": 1}
    assert rep["run"]["target"] == "main" and rep["run"]["until"] is None
    rows = {t["suite"]: t for t in rep["trees"]}
    assert len(rows) == 3 and all(t["tree"] for t in rows.values())
    m = rows[f"{h['head']}+{h['merge']}"]
    assert m["overlay"]["tests"] == 2 and m["tests_in_scope"] == 4  # 2 in the tree + 2 added
    assert set(rep["run"]["index_seconds"]) == set(rows)


def test_overlay_notes_when_there_is_no_overlay(mworld, monkeypatch):
    repo, cfg, d, h = mworld
    no_target = measure.measure(repo, cfg, keyword_only=True, directory=d)
    assert _row(no_target, 1)["overlay_note"] == "no target"
    assert no_target["counts"]["bases"] == {"merged": 0, "commit": 3, "base": 0}
    gone = measure.measure(repo, cfg, keyword_only=True, directory=d, target="nosuch")
    assert _row(gone, 1)["overlay_note"] == "target ref not found"
    monkeypatch.setattr(git, "is_shallow", lambda repo: True)
    sh = measure.measure(repo, cfg, keyword_only=True, directory=d, target="main")
    assert _row(sh, 1)["overlay_note"] == "history is shallow"
    monkeypatch.undo()

    def boom(*a, **k):
        raise GitError("git log timed out")

    monkeypatch.setattr(git, "first_add", boom)
    bad = measure.measure(repo, cfg, keyword_only=True, directory=d, target="main")
    assert _row(bad, 1)["overlay_note"] == "overlay failed: git log timed out"
    assert bad["counts"]["scored"] == 0 and bad["counts"]["cases"] == 3


def test_an_incomplete_overlay_says_so_and_keeps_the_reason(mworld):
    repo, cfg, d, h = mworld
    ch = _put(d, hunk("src/checkout.py", "checkout total 9"), [ent("src/checkout.py")])
    # NEW1 is added by the merge; GONE never is: the key's M is the merge, GONE stays absent
    write(
        d, "9.json",
        r("9", [attempt(1, A)], [entry(NEW1, (1, F)), entry(GONE, (1, F))], change=ch,
          key={"pr": 9}, commit=h["head"], created=T3),
    )  # fmt: skip
    rep = measure.measure(repo, cfg, keyword_only=True, directory=d, target="main")
    c = _row(rep, 9)
    assert c["overlay"]["commit"] == h["merge"]
    assert c["overlay_note"] == "overlay incomplete: 1 failing test(s) still absent"
    by = {lb["id"]: lb["unrankable"] for lb in c["labels"]}
    assert by == {NEW1: None, GONE: "absent at tree"} and c["scored"] is True


def test_two_keys_on_one_tree_with_different_overlays_are_two_suites(mworld):
    repo, cfg, d, h = mworld
    rep = measure.measure(repo, cfg, keyword_only=True, directory=d, target="main")
    tree = _row(rep, 1)["tree"]
    rows = [t for t in rep["trees"] if t["tree"] == tree]
    assert len(rows) == 3 and len({t["suite"] for t in rows}) == 3
    assert len(rep["run"]["index_seconds"]) == 3


def test_an_overlay_page_shows_the_basis(mworld):
    repo, cfg, d, h = mworld
    rep = measure.measure(repo, cfg, keyword_only=True, directory=d, target="main")
    page = measure_html.render_html(rep, project="p", generated="now")
    assert f"merged: + {h['merge'][:10]}, 2 tests added" in page
    assert "no merge commit found" in page and "ranking suite, cases by basis" in page
    assert "merged: 2, commit: 1, base: 0" in page and "<dt>Ranking suite</dt>" in page
    # a 0.5.0 report (no overlay fields) still renders
    for c in rep["cases"]:
        c.pop("overlay"), c.pop("overlay_note")
    rep["counts"].pop("bases")
    measure_html.render_html(rep, project="p", generated="now")


def test_the_digest_pins_cases_and_labels_and_until_restores_it(world):
    repo, cfg, d, head = world
    base = measure.measure(repo, cfg, keyword_only=True, directory=d)
    assert (
        base["cases_digest"]
        == hashlib.sha256(("\n".join(base["case_ids"]) + "\n").encode()).hexdigest()
    )
    assert base["case_ids"] == sorted(base["case_ids"]) and len(base["case_ids"]) == 3
    ch = _put(d, hunk("src/checkout.py", "checkout total 7"), [ent("src/checkout.py")])
    late = "2026-02-01T00:00:00Z"
    write(d, "n.json", r("n", [attempt(1, A)], [entry(LAB, (1, F))], change=ch,
                         key={"pr": 40}, commit=head, created=late))  # fmt: skip
    more = measure.measure(repo, cfg, keyword_only=True, directory=d)
    assert more["cases_digest"] != base["cases_digest"] and len(more["case_ids"]) == 4
    cut = measure.measure(repo, cfg, keyword_only=True, directory=d, until="2026-01-31T23:59:59Z")
    assert cut["cases_digest"] == base["cases_digest"]
    assert cut["run"]["until"] == "2026-01-31T23:59:59Z"
    # a record that adds a label to an existing case changes it, and `until` restores it
    write(d, "l.json", r("l", [attempt(1, A)], [entry("tests/e2e/test_login.py", (1, F))],
                         change=ch, key={"pr": 40}, commit=head, created=late))  # fmt: skip
    labelled = measure.measure(repo, cfg, keyword_only=True, directory=d)
    assert labelled["cases_digest"] not in (base["cases_digest"], more["cases_digest"])
    assert (
        measure.measure(repo, cfg, keyword_only=True, directory=d, until="2026-01-31T23:59:59Z")[
            "cases_digest"
        ]
        == base["cases_digest"]
    )


def test_an_empty_selection_has_the_digest_of_a_newline(world):
    repo, cfg, d, _ = world
    rep = measure.measure(repo, cfg, keyword_only=True, directory=d, until="2025-01-01T00:00:00Z")
    assert rep["case_ids"] == [] and rep["counts"]["cases"] == 0
    assert rep["cases_digest"] == hashlib.sha256(b"\n").hexdigest()
    assert rep["verdict"]["verdict"] == "small"


def test_until_forms_and_errors(world, capsys):
    assert measure.parse_until("2026-01-02") == "2026-01-02T23:59:59Z"
    assert measure.parse_until("2026-01-02T03:04:05Z") == "2026-01-02T03:04:05Z"
    for bad in ("2026-1-2", "2026-13-01", "yesterday", "2026-01-02T03:04:05", ""):
        with pytest.raises(UsageError, match="YYYY-MM-DD"):
            measure.parse_until(bad)
    repo, cfg, d, _ = world
    with pytest.raises(UsageError):
        measure.measure(repo, cfg, directory=d, until="2026-01-02")  # not normalised
    assert cli.main(["measure", "--repo", str(repo.root), "--until", "soon"]) == 2
    assert "YYYY-MM-DDTHH:MM:SSZ" in capsys.readouterr().err


def test_the_command_passes_the_target_and_until(world, monkeypatch, capsys):
    repo, cfg, d, _ = world
    seen = {}

    def fake(rp, c, **kw):
        seen.update(kw)
        return {"schema": "x"}

    monkeypatch.setattr(measure, "measure", fake)
    cli.main(["measure", "--repo", str(repo.root), "--until", "2026-01-02"])
    assert seen["until"] == "2026-01-02T23:59:59Z"
    assert seen["target"] is None and seen["target_source"] is None
    capsys.readouterr()


def test_the_history_helpers_are_used_only_by_git_and_measure():
    src = Path(measure.__file__).parent
    for p in sorted(src.rglob("*.py")):
        if p.name in ("git.py", "measure.py"):
            continue
        tree = ast.parse(p.read_text())
        for node in ast.walk(tree):
            name = getattr(node, "attr", None) or getattr(node, "id", None)
            assert name not in ("first_add", "added_paths"), (p.name, name)


def test_every_case_of_a_key_shares_its_overlay(mworld):
    repo, cfg, d, h = mworld
    # pr 1's second case (another state) fails only LAB, which is in its tree
    ch = _put(d, hunk("src/checkout.py", "checkout total 11"), [ent("src/checkout.py")])
    ch = replace(ch, fingerprint=B)
    write(
        d, "11.json",
        r("11", [attempt(1, B)], [entry(LAB, (1, F))], change=ch, key={"pr": 1},
          commit=h["head"], created=T2),
    )  # fmt: skip
    rep = measure.measure(repo, cfg, keyword_only=True, directory=d, target="main")
    rows = [c for c in rep["cases"] if c["key"]["pr"] == 1]
    assert len(rows) == 2
    assert all(c["overlay"] == {"basis": "merged", "commit": h["merge"], "tests": 2} for c in rows)
    assert all(c["overlay_note"] is None for c in rows)
    assert rep["counts"]["bases"] == {"merged": 3, "commit": 1, "base": 0}
    suite = {t["suite"]: t for t in rep["trees"]}[f"{h['head']}+{h['merge']}"]
    assert suite["cases"] == 2 and suite["tests_in_scope"] == 4  # the second case sees M's tests


# --- the trained ranker (flight 4, leg 2) --------------------------------------------------------
from doodlebug import models, semantic  # noqa: E402
from tests.conftest import TINY_REPO, TINY_REV  # noqa: E402
from tests.conftest import git as git_  # noqa: E402


@pytest.fixture
def trained_world(semrepo):
    """The tiny-model repository with three recorded cases, and the tiny model saved as a
    trained model: (repo, config, records dir, (repo name, revision), meta)."""
    root = semrepo
    head = git_(root, "rev-parse", "HEAD").strip()
    d = root / "recs"
    labels = ["tests/e2e/test_cart.py", "tests/e2e/test_login.py", "tests/e2e/sub/test_search.py"]
    for i, (lab, created) in enumerate(zip(labels, (T1, T2, T3), strict=True), start=1):
        ch = _put(d, hunk("src/app/cart.py", f"checkout cart {i}"), [ent("src/app/cart.py")])
        write(
            d,
            f"{i}.json",
            r(str(i), [attempt(1, A)], [entry(lab, (1, F))], change=ch, key={"pr": i},
              commit=head, created=created),
        )  # fmt: skip
    repo = git.open_repo(root)
    cfg = config_mod.load(root / "doodlebug.toml")
    project = models.project_id(repo)
    rev = models.save(
        project, "compare", semantic.snapshot_dir(TINY_REPO, TINY_REV), {"examples": {"all": 3}}
    )
    return repo, cfg, d, (f"local/{project}", rev), {"examples": {"all": 3}}


def test_a_trained_run_equals_stock_with_identical_weights(trained_world):
    repo, cfg, d, model, meta = trained_world
    rep = measure.measure(repo, cfg, scope="all", directory=d, trained=model, trained_meta=meta)
    assert set(rep["rankers"]) == {"stock", "keyword", "trained"}
    assert rep["fused_share"] == 1.0 and rep["fused_share_trained"] == 1.0
    assert rep["counts"]["trained_calls"] == rep["counts"]["stock_calls"] == 6
    assert rep["counts"]["excluded_from_trained"] == {} and rep["counts"]["scored"] == 3
    assert rep["run"]["model"] == {"repo": model[0], "revision": model[1], "meta": meta}
    for c in rep["cases"]:
        assert c["excluded_from_trained"] is None
        for kind in ("diff", "paths"):
            if f"trained/{kind}" in c["runs"]:
                assert c["runs"][f"trained/{kind}"]["mode"] == "fused"
        for lb in c["labels"]:
            assert lb["ranks"]["trained"] == lb["ranks"]["stock"]
    t = rep["trees"][0]["trained"]
    assert t["vectors"] == "complete" and t["with_vectors"] > 0 and t["blobs_embedded"] > 0
    assert set(t) >= {"without_vectors", "index_seconds", "notes"} and "error" not in t
    assert rep["trees"][0]["blobs_embedded"] > 0  # the stock suite was embedded under its own key
    p = rep["paired"]["trained_minus_stock"]["all"]
    assert p["pairs"] == 3 and all(v == 0 for v in p["recall"].values())
    assert (
        rep["rankers"]["trained"]["primary"]["all"]["summary"]
        == (rep["rankers"]["stock"]["primary"]["all"]["summary"])
    )
    page = measure_html.render_html(rep, project="p", generated="2026-01-01")
    assert "Trained minus stock" in page and "trained excluded" in page
    assert "same search with this project" in page and model[1][:8] in page


def test_a_report_without_a_model_has_no_trained_parts(world):
    repo, cfg, d, _ = world
    rep = measure.measure(repo, cfg, keyword_only=True, directory=d)
    assert "trained_minus_stock" not in rep["paired"] and rep["run"]["model"] is None
    assert "excluded_from_trained" not in rep["counts"] and "fused_share_trained" not in rep
    assert "trained" not in rep["trees"][0]
    assert all("excluded_from_trained" not in c for c in rep["cases"])


def test_a_model_with_keyword_only_is_a_usage_error(world):
    repo, cfg, d, _ = world
    with pytest.raises(UsageError, match="--keyword-only"):
        measure.measure(repo, cfg, keyword_only=True, directory=d, trained=("local/x", "y"))


def test_a_trained_model_gone_missing_is_excluded_never_scored(trained_world):
    repo, cfg, d, model, meta = trained_world
    (cache_dir_models(model) / "model.safetensors").unlink()
    rep = measure.measure(repo, cfg, scope="all", directory=d, trained=model, trained_meta=meta)
    assert rep["counts"]["excluded_from_trained"] == {"keyword mode (no vectors)": 6}
    assert rep["rankers"]["trained"]["primary"]["all"]["summary"]["cases"] == 0
    assert rep["fused_share_trained"] == 0.0
    assert rep["trees"][0]["trained"]["vectors"] == "none"
    assert _row(rep, 1)["excluded_from_trained"]["diff"]["reason"].startswith("keyword mode")
    page = measure_html.render_html(rep, project="p", generated="2026-01-01")
    assert "excluded from trained, by reason" in page


def cache_dir_models(model):
    from doodlebug.cache import models_dir

    return models_dir() / model[0].removeprefix("local/") / model[1]


def test_a_trained_index_error_excludes_that_suites_trained_searches(trained_world, monkeypatch):
    repo, cfg, d, model, meta = trained_world
    real = engine.index

    def index(**kw):
        if kw["config"].model_source == "local":
            from doodlebug.errors import DoodlebugError

            raise DoodlebugError("no index for you")
        return real(**kw)

    monkeypatch.setattr(engine, "index", index)
    rep = measure.measure(repo, cfg, scope="all", directory=d, trained=model, trained_meta=meta)
    assert rep["trees"][0]["trained"] == {"error": "no index for you"}
    assert rep["counts"]["excluded_from_trained"] == {"error": 6}
    assert rep["counts"]["scored"] == 3  # the stock and keyword rows are unaffected


def test_the_command_passes_the_resolved_model(trained_world, monkeypatch, capsys):
    repo, cfg, d, model, meta = trained_world
    seen = {}

    def fake(repo_, cfg_, **kw):
        seen.update(kw)
        raise UsageError("stop here")

    monkeypatch.setattr(measure, "measure", fake)
    code = cli.main(["measure", "--repo", str(repo.root), "--model", model[1][:10]])
    assert code == 2 and seen["trained"] == model
    assert seen["trained_meta"]["revision"] == model[1]
    assert cli.main(["measure", "--repo", str(repo.root), "--model", "0" * 12]) == 2
    assert "unknown" in capsys.readouterr().err


# --- the shared pieces train uses (flight 4, leg 3) ----------------------------------------------
def test_suites_returns_each_cases_suite_and_a_tree_error(mworld):
    repo, cfg, d, h = mworld
    cs = measure.cases(repo, d)
    taken, _ = measure.capped(cs.cases, measure.MAX_CASES)
    ids = {}

    def ids_of(tree):
        if tree not in ids:
            ids[tree] = measure.test_ids_at(repo, cfg, tree, "all")
        return ids[tree]

    su, notes = measure.suites(repo, cfg, taken, target="main", scope="all", ids_of=ids_of)
    assert notes == [] and set(su) == {(c.key_text, c.state) for c in taken}
    by_pr = {json.loads(k[0])["pr"]: v for k, v in su.items()}
    assert by_pr[1].overlay.commit == h["merge"] and NEW1 in by_pr[1].all_ids
    assert NEW1 in by_pr[1].in_scope and by_pr[1].name == f"{by_pr[1].tree}+{h['merge']}"
    assert by_pr[3].overlay is None and by_pr[3].overlay_note == "no merge commit found"
    assert by_pr[3].name == by_pr[3].tree and NEW1 not in by_pr[3].all_ids

    def broken(tree):
        raise GitError("no tree for you")

    bad, _ = measure.suites(repo, cfg, taken, target="main", scope="all", ids_of=broken)
    assert all(v.error == "no tree for you" and not v.all_ids for v in bad.values())


def test_capped_is_the_public_cap(world):
    repo, cfg, d, _ = world
    cs = measure.cases(repo, d)
    taken, notes = measure.capped(cs.cases, 1)
    assert len(taken) == 1 and notes and "--max-cases 1" in notes[0]


def test_the_document_text_is_shaped_in_one_place(tiny):
    from doodlebug import keyword, semantic
    from tests.conftest import TINY_REPO, TINY_REV

    tok = semantic.load(TINY_REPO, TINY_REV).tok
    data = b"def test_x():\n    pass\n"
    got = semantic.document_chunks("tests/a b.py", data, tok)
    assert got == semantic.chunk("tests/a b.py", keyword.normalize(data) or "", tok)
    assert keyword.json_text("a\udcffb") == "a\\udcffb"


# --- scoring one side (flight 4, leg 4) ----------------------------------------------------------
def test_eval_side_counts_only_eval_cases_and_the_default_is_unchanged(world):
    repo, cfg, d, _ = world
    full = measure.measure(repo, cfg, keyword_only=True, directory=d)
    ev = measure.measure(repo, cfg, keyword_only=True, directory=d, score_side="eval")
    assert full["run"]["score_side"] == "all" and ev["run"]["score_side"] == "eval"
    eval_keys = {k["key_text"] for k in ev["split"]["eval"]["keys"]}
    assert eval_keys and ev["split"] == full["split"]
    assert ev["case_ids"] == full["case_ids"] and ev["cases_digest"] == full["cases_digest"]
    assert ev["eval_case_ids"] == full["eval_case_ids"]
    assert ev["counts"]["scored_eval"] == ev["split"]["eval"]["cases"] == len(ev["eval_case_ids"])
    assert ev["counts"]["scored"] == full["counts"]["scored"] == 3
    assert ev["verdict"] == full["verdict"]
    assert {c["side"] for c in ev["cases"]} == {"train", "eval"}
    assert [c["side"] for c in ev["cases"]] == [c["side"] for c in full["cases"]]
    n_eval = ev["counts"]["scored_eval"]
    assert ev["rankers"]["keyword"]["primary"]["all"]["summary"]["cases"] == n_eval
    assert full["rankers"]["keyword"]["primary"]["all"]["summary"]["cases"] == 3
    assert n_eval < 3 and ev["coverage"]["all"]["cases"] == n_eval


@pytest.mark.slow
def test_eval_side_paired_differences_use_only_eval_pairs(trained_world):
    repo, cfg, d, model, meta = trained_world
    full = measure.measure(repo, cfg, scope="all", directory=d, trained=model, trained_meta=meta)
    ev = measure.measure(
        repo, cfg, scope="all", directory=d, trained=model, trained_meta=meta, score_side="eval"
    )
    n = ev["counts"]["scored_eval"]
    assert full["paired"]["trained_minus_stock"]["all"]["pairs"] == 3
    assert ev["paired"]["trained_minus_stock"]["all"]["pairs"] == n < 3
    assert ev["paired"]["stock_minus_keyword"]["all"]["pairs"] == n
    page = measure_html.render_html(ev, project="p", generated="2026-01-01")
    assert "Scored on the eval side:" in page and "listed but not counted" in page


def test_an_empty_eval_side_notes_it_and_does_not_crash(world, monkeypatch):
    repo, cfg, d, _ = world
    real = measure.split
    monkeypatch.setattr(
        measure,
        "split",
        lambda cs: {
            **real(cs),
            "eval": {"cases": 0, "keys": [], "labels": 0, "first": None, "last": None},
        },
    )
    rep = measure.measure(repo, cfg, keyword_only=True, directory=d, score_side="eval")
    assert "no eval-side case was scored" in rep["notes"]
    assert rep["rankers"]["keyword"]["primary"]["all"]["summary"]["cases"] == 0
    assert rep["eval_case_ids"] == []
    measure_html.render_html(rep, project="p", generated="2026-01-01")


def test_a_bad_score_side_is_a_usage_error(world):
    repo, cfg, d, _ = world
    with pytest.raises(UsageError, match="score_side"):
        measure.measure(repo, cfg, directory=d, score_side="train")


def test_an_older_report_without_side_fields_still_renders(world):
    repo, cfg, d, _ = world
    rep = measure.measure(repo, cfg, keyword_only=True, directory=d)
    rep["run"].pop("score_side")
    for c in rep["cases"]:
        c.pop("side")
    page = measure_html.render_html(rep, project="p", generated="2026-01-01")
    assert "Scored over every case." in page


@pytest.mark.parametrize(
    ("meta_sides", "expected"),
    [(["compare"], "eval"), (["shipped", "compare"], "eval"), (["shipped"], None)],
)
def test_the_command_scores_the_eval_side_for_a_compare_model(
    trained_world, monkeypatch, meta_sides, expected
):
    repo, cfg, d, model, meta = trained_world
    seen = {}

    def fake(repo_, cfg_, **kw):
        seen.update(kw)
        raise UsageError("stop here")

    def resolve(repo_, rev):
        return model[0], model[1], {"side": meta_sides[0], "sides": meta_sides}

    monkeypatch.setattr(measure, "measure", fake)
    monkeypatch.setattr(cli.models, "resolve", resolve)
    assert cli.main(["measure", "--repo", str(repo.root), "--model", model[1][:10]]) == 2
    assert seen.get("score_side") == expected
