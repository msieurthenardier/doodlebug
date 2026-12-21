"""Evaluation cases (``doodlebug.measure``): hand-built record directories, no model."""

import ast
import html as html_mod
import re
import subprocess
from dataclasses import replace
from pathlib import Path

from doodlebug import git, measure, results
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


def test_measure_imports_no_runstate_change_report_or_pipeline():
    names = set()
    for node in ast.walk(ast.parse(Path(measure.__file__).read_text())):
        if isinstance(node, ast.Import):
            names |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            names.add(base)
            names |= {f"{base}.{a.name}" for a in node.names}
    for n in names:
        assert not any(p in ("runstate", "change", "report", "pipeline") for p in n.split(".")), n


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
import json  # noqa: E402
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
    assert seen == {"scope": "all", "keyword_only": False, "max_cases": 7}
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


# --- the page and --html (leg 5) ---------------------------------------------------------------

from doodlebug.errors import UsageError  # noqa: E402


def _budget_block(n, recall=0.5):
    return {
        b: {"recall": recall, "hit": recall, "random_recall": 0.1, "random_hit": 0.1}
        for b, _ in measure.budgets(n)
    }


def _boot(computed, keys=2):
    if not computed:
        return {"computed": False, "keys": keys}
    names = [b for b, _ in measure.budgets(10)]
    return {
        "computed": True,
        "keys": keys,
        "low": dict.fromkeys(names, 0.1),
        "high": dict.fromkeys(names, 0.9),
    }


def _ranker(n, computed=False):
    out = {}
    for g in measure.GROUP_NAMES:
        e = {
            "summary": {
                "cases": 3 if g == "all" else 0,
                "keys": 2 if g == "all" else 0,
                "labels": 3,
                "unrankable": {},
                "budgets": _budget_block(n),
            },
            "bootstrap": {"recall": _boot(computed), "hit": _boot(computed)},
        }
        if not computed:
            e["per_key"] = [
                {
                    "key_text": "<k>",
                    "first": "2026-01-01T00:00:00Z",
                    "last": "2026-01-02T00:00:00Z",
                    "cases": 2,
                    "budgets": {b: {"recall": 0.5, "hit": 1.0} for b, _ in measure.budgets(n)},
                }
            ]
        out[g] = e
    return {"primary": out, "diff": out, "paths": out}


def _paired_block(computed=False):
    names = [b for b, _ in measure.budgets(10)]
    d = {
        "pairs": 3,
        "keys": 2,
        "recall": dict.fromkeys(names, 0.1),
        "hit": dict.fromkeys(names, 0.0),
        "bootstrap": {"recall": _boot(computed), "hit": _boot(computed)},
    }
    return {g: d for g in measure.GROUP_NAMES}


def _case(suite, cid="tests/<script>x</script>.py"):
    return {
        "key_text": '{"pr":1}',
        "state": "s",
        "created": "2026-01-01T00:00:00Z",
        "tree": "a" * 40,
        "tree_from": "commit",
        "against": "head",
        "labels": [
            {
                "id": cid,
                "group": "new",
                "ranks": {"stock": {"diff": 2}, "keyword": {"diff": None}},
                "unrankable": None,
            },
            {"id": "t/gone.py", "group": "existing", "ranks": {}, "unrankable": "absent at tree"},
        ],
        "query_source": "diff",
        "paths_rescue": False,
        "no_query": {"diff": None, "paths": None},
        "suite": suite,
        "excluded_from_stock": {"paths": {"reason": "no vectors", "notes": []}},
        "pieces": 16,
        "at_cap": True,
        "coverage": {"content_share": 0.5},
    }


def fake_report(n=100, keyword_only=False, computed=False):
    cov = {
        "cases": 3,
        "content_share_mean": 0.5,
        "content_share_mean_diff_cases": 0.9,
        "source_present": {"yes": 1, "no": 1, "unknown": 1},
        "over_budget": 0,
        "unparsed": 0,
        "unlisted": 1,
        "labels_in_change": 2,
        "pieces": {"queries": 2, "mean": 8.0, "max": 16},
        "at_cap": 1,
    }
    side = {
        "keys": [
            {
                "key_text": '{"pr":1}',
                "first": "2026-01-01T00:00:00Z",
                "last": "2026-01-02T00:00:00Z",
                "cases": 3,
            }
        ],
        "cases": 3,
        "labels": 3,
        "first": "2026-01-01T00:00:00Z",
        "last": "2026-01-02T00:00:00Z",
    }
    rankers = {"keyword": _ranker(n, computed)}
    paired = {"diff_minus_paths": {"ranker": "keyword", **_paired_block(computed)}}
    if not keyword_only:
        rankers["stock"] = _ranker(n, computed)
        paired["stock_minus_keyword"] = _paired_block(computed)
    report = {
        "schema": "doodlebug.measure/1",
        "verdict": {"verdict": "small", "missing": ["eval side: 5 cases of the 20 needed"]},
        "split": {"train": side, "eval": side},
        "rankers": rankers,
        "paired": paired,
        "coverage": {g: cov for g in measure.GROUP_NAMES},
        "counts": {
            "cases": 3, "cases_total": 3, "scored": 3, "ranked_unscored": 0,
            "no_query": {"no changed files": 2}, "unrankable": {"absent at tree": 1},
            "excluded_from_stock": {"no vectors": 1}, "keyword_failed": {},
            "skipped_no_tree": 0, "skipped_tree_error": 0, "skipped_empty_tree": 0,
            "unparsed": 0, "no_query_mismatch": {"diff": 0, "paths": 0}, "paths_rescue": 1,
        },
        "trees": [{"tree": "a" * 40, "cases": 3, "tests_in_scope": n}],
        "cases": [_case(n)],
        "notes": ["a <note> & more"],
        "run": {"seconds": 1.5, "searches": 4, "model_loads": 0, "scope": "default",
                "effective_scope": "expensive", "keyword_only": keyword_only},
    }  # fmt: skip
    if not keyword_only:
        report["fused_share"] = 0.5
    return report


def _page(report=None, **kw):
    return measure.render_html(report or fake_report(**kw), project="proj", generated="2026-01-01")


def test_the_page_has_every_section_and_is_self_contained():
    page = _page()
    assert page.startswith("<!DOCTYPE html>")
    for text in (
        "Verdict", "Not enough data yet to compare rankers.",
        "3 scored cases from 1 change (branches or PRs)",
        "Evaluation set: 3 cases of the 20 needed",
        "Training set: 3 failing tests of the 20 needed",
        "Failing tests: new", "random expectation", "Paired differences", "Stock minus keyword",
        "The split", "What the queries could see", "Cases", "Notes", "proj", "2026-01-01",
        "fused share", "model loads", "no changed files", "absent at tree", "not returned",
        "at cap", "stock excluded", "1.50 seconds".replace("1.50", "1.5"),
    ):  # fmt: skip
        assert text in page, text
    assert "<script" not in page and "http" not in page and "<img" not in page
    assert "<p>none</p>" in page  # an empty label group


def test_the_page_escapes_every_report_value():
    page = _page()
    assert "<script>x</script>" not in page
    assert html_mod.escape("tests/<script>x</script>.py") in page
    assert "a &lt;note&gt; &amp; more" in page
    assert "&lt;k&gt;" in page


def test_the_page_merges_budgets_that_coincide_and_otherwise_notes_them():
    big = _page(n=1000)
    assert "1% (top 1% of suite) / 5%" not in big and "@10 (top 10 tests) / @25" not in big
    assert "capped" not in big
    small = _page(n=10)  # 1%, 5% and 10% are all 1 test; @10 and @25 are 10
    assert "1% (top 1% of suite) / 5% (top 5% of suite) / 10%" in small
    assert "@10 (top 10 tests) / @25 (top 25 tests)" in small
    assert "same number of tests" in small
    # a second scored tree whose k differs un-merges the columns, and the notes appear
    r = fake_report(n=10)
    r["cases"].append(_case(100))
    r["trees"].append({"tree": "b" * 40, "cases": 1, "tests_in_scope": 100})
    page = _page(r)
    assert "1% (top 1% of suite) / 5%" not in page and "same number of tests" not in page
    assert "N = 10:" in page


def test_the_page_states_intervals_and_unscored_groups():
    page = _page()
    assert (
        f"95% bootstrap confidence interval not computed. It needs at least {measure.MIN_KEYS} "
        "changes, and there are 2 changes here. Per-change results are below."
    ) in page
    assert "&lt;k&gt;" in page
    page = _page(computed=True)
    assert "95% bootstrap CI: low\u2013high" in page and "not computed" not in page


def test_the_page_defines_its_terms_and_headers():
    page = _page(n=1000)
    dl = page[page.index("<dl") : page.index("</dl>")]
    terms = (
        "Ranker", "stock", "keyword", "Random expectation (baseline)", "@k (top k)",
        "Recall@k", "Hit@k", "Label", "Primary query", "95% bootstrap confidence interval",
        "Training set / evaluation set",
    )  # fmt: skip
    for term in terms:
        assert f"<dt>{term}</dt>" in dl, term
    assert "on this page&#x27;s suite of 1000 tests, 5% is the first 50" in dl
    assert "<th>@25 (top 25 tests)</th>" in page and "<th>5% (top 5% of suite)</th>" in page
    assert "<th>ranker</th>" in page


def test_the_page_under_keyword_only_has_no_stock_row():
    page = _page(keyword_only=True)
    assert "--keyword-only" in page and "Stock minus keyword" not in page
    assert "<td>stock</td>" not in page and "<td>keyword</td>" in page
    assert "not run" in page


def test_the_page_renders_a_report_with_no_scored_cases():
    r = fake_report()
    r["cases"] = []
    r["counts"]["scored"] = 0
    r["trees"] = []
    page = _page(r)
    assert "0 scored cases from 0 changes" in page and "Failing tests: all" in page


def test_the_page_renders_a_supported_verdict():
    r = fake_report()
    r["verdict"] = {"verdict": "supported", "missing": []}
    page = _page(r)
    assert "Enough data to compare rankers." in page and "Still short" not in page
    assert "Records are split by date, whole changes only" in page


def test_the_page_states_the_rule_and_the_new_lead():
    page = _page()
    assert "Not enough data yet to compare rankers." in page
    assert (
        "A comparison needs at least 20 cases from at least 5 changes in the evaluation set, "
        "and at least 20 failing tests (labels) in the training set." in page
    )
    assert (
        "Tests ranked: the default scope, the expensive tests only (`--all` ranks every test)."
        in page
    )
    r = fake_report()
    r["run"]["scope"] = "all"
    assert "Tests ranked: all tests (`--all`)." in _page(r)
    r = fake_report()
    r["run"]["effective_scope"] = "all"
    assert "Tests ranked: all tests (the config marks none expensive)." in _page(r)


def test_the_atk_example_uses_the_reports_own_suite_size():
    r = fake_report(n=25)
    r["trees"].append({"tree": "b" * 40, "cases": 1, "tests_in_scope": 10})
    page = _page(r)
    assert "on this page&#x27;s suite of 25 tests, 5% is the first 2)" in page
    r["trees"] = []
    page = _page(r)
    assert "on this page's suite" not in page and "25%) or a fixed count" in page


def test_the_page_uses_the_singular_and_plain_terms():
    page = _page()
    assert "Evaluation set: 1 change of the 5 needed" in page
    assert "pr: 1" in page
    text = re.sub(r"<dl.*?</dl>", " ", page, flags=re.S)
    text = re.sub(r"<[^>]*>", " ", text).replace("failing tests (labels)", "failing tests")
    assert not re.search(r"\b(keys?|labels?|eval side|train side)\b", text, re.I)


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
    page = measure.render_html(rep, project="p", generated="now")
    assert "1 case had no rankable failing test" in page
    assert "not rankable (absent at the recorded commit)" in page
    assert "every failing test unrankable: absent at tree: 1" in page
