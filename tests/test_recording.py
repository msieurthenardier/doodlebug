"""The recording hook of this repository's own test runs (tests/recording.py), tested in a
temporary project, never against the real test-records directory."""

import subprocess

from doodlebug import config as config_mod
from doodlebug import results
from tests import conftest, recording
from tests.conftest import commit, git


def project(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    toml = 'version = 1\n[[tests]]\npaths = ["tests/test_*.py"]\n[results]\ndir = "test-records"\n'
    commit(
        root, {"doodlebug.toml": toml, "tests/test_a.py": "x = 1\n", "tests/test_b.py": "y = 1\n"}
    )
    return root


def feed(rec, *items):
    for nodeid, when, outcome in items:
        rec.report(nodeid, when, outcome, 0.5)


RUN = (
    ("tests/test_a.py::test_one", "setup", "passed"),
    ("tests/test_a.py::test_one", "call", "passed"),
    ("tests/test_a.py::test_one", "teardown", "passed"),
    ("tests/test_a.py::TestK::test_two[p::q]", "call", "failed"),
)


def test_the_repository_config_and_ignore_rules():
    cfg = config_mod.load(conftest.REPO_ROOT / "doodlebug.toml")
    assert cfg.results_dir == "test-records" and cfg.tests
    assert not any(e.expensive for e in cfg.tests)
    check = subprocess.run(
        [
            "git",
            "check-ignore",
            "test-records/x.json",
            "test-records/changes/x.diff",
            "test-records/changes/x.json",
        ],
        cwd=conftest.REPO_ROOT,
    )
    assert check.returncode == 1  # not ignored


def test_reports_become_executions():
    x = recording.execution("tests/test_a.py::TestK::test_two[p::q]", "call", "failed", 1.5)
    assert (x.classname, x.name, x.file, x.outcome, x.duration) == (
        "TestK", "test_two[p::q]", "tests/test_a.py", "failed", 1.5,
    )  # fmt: skip
    pairs = [("setup", "failed", "error"), ("teardown", "failed", "error"),
             ("setup", "skipped", "skipped"), ("call", "skipped", "skipped"),
             ("call", "passed", "passed")]  # fmt: skip
    for when, outcome, want in pairs:
        assert recording.execution("t.py::test_x", when, outcome, 0).outcome == want
    assert recording.execution("t.py::test_x", "setup", "passed", 0) is None
    assert recording.execution("t.py::test_x", "teardown", "skipped", 0) is None
    assert recording.execution("t.py", "call", "passed", 0) is None


def test_a_session_records_one_version_2_record(tmp_path):
    root = project(tmp_path)
    (root / "tests" / "test_a.py").write_text("x = 2\n")  # a dirty tree
    rec = recording.Recorder(root, env={})
    rec.start()
    feed(rec, *RUN)
    rec.finish()
    (path,) = (root / "test-records").glob("*.json")
    r = results.read(path)
    assert r.version == 2 and dict(r.key) == {"branch": "main"}
    assert r.state.captured == "begin" and r.state.dirty
    (a,) = r.attempts
    assert a.source == "library" and a.ran.count == 1
    # one file of a two-file tier: the near form would be no smaller, so the list
    assert a.ran.ids == ("tests/test_a.py",) and a.ran.tier_except is None
    assert a.fingerprint == r.state.fingerprint
    assert [(e.id, e.outcomes[0].results) for e in r.tests] == [("tests/test_a.py", ("failed",))]
    assert r.change.hash and (root / "test-records" / "changes" / f"{r.change.hash}.diff").is_file()


def test_nothing_is_recorded_when_off_or_empty_or_collect_only(tmp_path):
    root = project(tmp_path)
    for rec in (
        recording.Recorder(root, env={"DOODLEBUG_RECORD": "0"}),
        recording.Recorder(root, collect_only=True, env={}),
    ):
        rec.start()
        feed(rec, *RUN)
        rec.finish()
    empty = recording.Recorder(root, env={})
    empty.start()
    empty.finish()
    assert not (root / "test-records").exists()


def test_a_failure_is_one_stderr_line_and_never_raises(tmp_path, monkeypatch, capsys):
    root = project(tmp_path)
    rec = recording.Recorder(root, env={})
    rec.start()
    feed(rec, *RUN)

    def boom(*a, **kw):
        raise RuntimeError("disk\nfull")

    monkeypatch.setattr(results, "record_run", boom)
    rec.finish()  # must not raise
    err = capsys.readouterr().err
    assert err == "doodlebug: recording skipped: disk full\n"
    broken = recording.Recorder(tmp_path / "missing", env={})
    broken.start()
    broken.finish()
    assert capsys.readouterr().err.count("\n") == 1


def test_the_glue_records_only_for_this_repository(monkeypatch):
    class Cfg:
        rootpath = conftest.REPO_ROOT / "elsewhere"

        def __init__(self):
            self.registered = []
            self.pluginmanager = self

        def register(self, plugin, name):
            self.registered.append(name)

        def getoption(self, name, default=None):
            return False

    other = Cfg()
    conftest.pytest_configure(other)
    assert other.registered == []
    here = Cfg()
    here.rootpath = conftest.REPO_ROOT
    conftest.pytest_configure(here)
    assert here.registered == ["doodlebug-record-runs"]


def test_deselected_files_are_partial_and_unknown_selections_are_not_complete(tmp_path):
    root = project(tmp_path)
    cases = (
        ([], False, True, ()),
        ([], True, None, ()),  # stopped (-x, an interrupt)
        (["tests/test_a.py::test_one"], False, None, ()),  # a node id: the rest is never collected
        ([], False, True, ("tests/test_b.py::test_other",)),
    )
    for args, stopped, complete, deselected in cases:
        rec = recording.Recorder(root, env={})
        rec.start()
        feed(rec, *RUN)
        rec.deselect(list(deselected))
        rec.selection(args, stopped)
        rec.finish()
        r = results.read(next((root / "test-records").glob("*.json")))
        (a,) = r.attempts[-1:]
        assert a.ran.complete is complete
        assert a.ran.partial == (("tests/test_b.py",) if deselected else ())
        for p in (root / "test-records").glob("*.json"):
            p.unlink()


def test_a_broken_hook_setup_prints_one_line_and_never_fails(monkeypatch, capsys):
    class Cfg:
        rootpath = conftest.REPO_ROOT

        def getoption(self, name, default=None):
            raise RuntimeError("no\noption")

    conftest.pytest_configure(Cfg())
    assert capsys.readouterr().err == "doodlebug: recording skipped: no option\n"


def test_selection_is_an_allowlist_of_repository_relative_values(tmp_path):
    root = project(tmp_path)
    (root / "sub").mkdir()
    sel = recording.selection_args
    args = [
        str(root / "tests" / "test_a.py"), "tests/test_b.py::t[x]", "../elsewhere", "/etc/hosts",
        "C:\\Users\\bob\\p\\tests", "nothere.py", "-k", "export", "-m=not slow", "--lf", "-x",
        "--deselect", "tests/test_a.py::t", "--deselect=/abs/tests/a.py::t",
        "--deselect=/home/u/p/x", "--maxfail", "2", "--maxfail=x/y",
        "--cov-report", "xml:/home/u/c.xml", "--override-ini", "k=pw123", "--tb", "short",
        "--basetemp=/home/u/tmp", "-p", "no:cacheprovider", "-v", "tests/test_b.py",
    ]  # fmt: skip
    assert sel(args, root) == [
        "tests/test_a.py", "tests/test_b.py::t[x]", "<outside>", "<outside>", "<outside>",
        "<outside>", "-k", "export", "-m", "not slow", "--lf", "-x",
        "--deselect", "tests/test_a.py::t", "--deselect", "<outside>",
        "--deselect", "<outside>", "--maxfail", "2", "tests/test_b.py",
    ]  # fmt: skip
    # run from a subdirectory: paths are taken from where pytest ran, stored relative to the root
    sub = root / "sub"
    assert sel(["../tests/test_a.py", "--deselect", "../tests/test_b.py::t"], root, sub) == [
        "tests/test_a.py", "--deselect", "tests/test_b.py::t",
    ]  # fmt: skip
    assert sel(["tests/test_a.py"], root, root / "sub") == ["<outside>"]


def test_the_hook_records_label_and_selection(tmp_path):
    root = project(tmp_path)
    rec = recording.Recorder(root, env={"DOODLEBUG_RUN_LABEL": "agent:developer"})
    rec.start()
    rec.invocation(["-m", "not slow", "tests/test_a.py"])
    feed(rec, *RUN)
    rec.finish()
    (path,) = (root / "test-records").glob("*.json")
    r = results.read(path)
    assert r.run.label == "agent:developer" and r.run.selection == (
        "-m",
        "not slow",
        "tests/test_a.py",
    )


def test_the_hook_resolves_the_target_like_begin(tmp_path, monkeypatch):
    from doodlebug import git as git_mod

    root = project(tmp_path)
    monkeypatch.setattr(git_mod, "origin_head", lambda repo: "main")  # never the real checkout
    rec = recording.Recorder(root, env={})
    rec.start()
    assert (rec.state.target, rec.state.target_source) == ("main", "inferred")
    assert rec.state.against == "base"
    monkeypatch.setattr(git_mod, "origin_head", lambda repo: None)
    other = recording.Recorder(root, env={})
    other.start()
    assert (other.state.target, other.state.target_source, other.state.against) == (
        None,
        None,
        "head",
    )


def test_a_real_pytest_k_session_records_deselected_files_as_partial(tmp_path):
    """The glue in tests/conftest.py, driven by an inner pytest session with `-k` in a temporary
    project: the inner conftest points the real hook at that project, so its record goes to the
    project's own test-records and never to this repository's."""
    import os
    import sys

    root = tmp_path / "inner"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    toml = 'version = 1\n[[tests]]\npaths = ["tests/test_*.py"]\n[results]\ndir = "test-records"\n'
    hook = (
        "from pathlib import Path\n"
        "from tests import conftest as real\n"
        "real.REPO_ROOT = Path(__file__).resolve().parent\n"
        "pytest_configure = real.pytest_configure\n"
    )
    commit(
        root,
        {
            "doodlebug.toml": toml,
            "pytest.ini": "[pytest]\n",
            "conftest.py": hook,
            "tests/test_a.py": "def test_one():\n    pass\n\n\ndef test_two():\n    pass\n",
        },
    )
    before = sorted(p.name for p in (conftest.REPO_ROOT / "test-records").glob("*.json"))
    env = {k: v for k, v in os.environ.items() if not k.startswith("DOODLEBUG_")}
    env["PYTHONPATH"] = str(conftest.REPO_ROOT)
    env["DOODLEBUG_CACHE"] = str(tmp_path / "cache")
    run = subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-q", "-k", "one"],
        capture_output=True,
        text=True,
        cwd=root,
        env=env,
    )
    assert run.returncode == 0, run.stdout + run.stderr
    (path,) = (root / "test-records").glob("*.json")
    r = results.read(path)
    (a,) = r.attempts
    assert r.run.selection == ("-k", "one")
    assert a.ran.tier == "all" and a.ran.count == 1  # the one file ran
    assert a.ran.partial == ("tests/test_a.py",)  # test_two was deselected
    assert a.ran.complete is True  # a -k deselection is told by `partial`, not by `complete`
    after = sorted(p.name for p in (conftest.REPO_ROOT / "test-records").glob("*.json"))
    assert after == before
