"""The JUnit reader (``doodlebug.junit``) and ``dbug record``."""

from __future__ import annotations

import hashlib
import io
import json
import subprocess
import sys
import time
from collections import defaultdict
from pathlib import Path

import pytest

from doodlebug import cli, junit, results
from doodlebug.errors import UsageError
from tests.conftest import commit as commit_
from tests.conftest import dbug
from tests.conftest import git as git_

FIX = Path(__file__).parent / "fixtures" / "junit"
AFTER_THE_RUN = "the tested state was captured after the run, not before"


def fx(name):
    return str(FIX / name)


def outcomes(report):
    """{case name: [outcomes in order]} (names are unique within each fixture used this way)."""
    out = defaultdict(list)
    for x in report.executions:
        out[x.name].append(x.outcome)
    return dict(out)


def suite_xml(body, attrs='tests="9"'):
    head = '<?xml version="1.0"?><testsuites>'
    return f'{head}<testsuite name="s" {attrs}>{body}</testsuite></testsuites>'


def read_text(tmp_path, text, name="r.xml", encoding=None):
    p = tmp_path / name
    p.write_bytes(text if isinstance(text, bytes) else text.encode(encoding or "utf-8"))
    return junit.read([str(p)])


# --- the real shapes ----------------------------------------------------------------------------
def test_pytest_xunit2_and_xunit1():
    r = junit.read([fx("pytest-xunit2.xml")])
    assert outcomes(r) == {
        "test_pass": ["passed"],
        "test_fail": ["failed"],
        "test_skip": ["skipped"],
        "test_bad": ["error"],
    }
    assert {x.file for x in r.executions} == {None} and {x.suite for x in r.executions} == {
        "pytest"
    }
    assert r.executions[-1].classname == "tests.e2e.test_login.TestLogin"
    assert r.executions[1].duration == 0.002
    r1 = junit.read([fx("pytest-xunit1.xml")])
    assert {x.file for x in r1.executions} == {"tests/e2e/test_login.py"}
    assert r.notes == [] and r1.notes == []


def test_pytest_rerunfailures_counters_mark_the_retries():
    r = junit.read([fx("pytest-rerunfailures.xml")])
    assert outcomes(r) == {
        "test_flaky": ["failed", "passed"],
        "test_always": ["failed", "failed", "failed"],
    }
    assert r.notes == []


def test_jest_equal_titles_with_matching_counters_stay_separate():
    r = junit.read([fx("jest-default.xml")])
    assert outcomes(r)["utils format pads"] == ["passed", "passed"]
    assert r.notes == [
        "1 repeated test cases kept as separate results (suite counters do not indicate retries)"
    ]
    assert junit.read([fx("jest-file.xml")]).executions[0].file == "src/utils.test.ts"


def test_nextest_and_surefire_child_order():
    r = junit.read([fx("nextest.xml")])
    o = outcomes(r)
    assert o["test_fails"] == ["failed", "failed", "failed"]
    assert o["test_flaky"] == ["failed", "failed", "passed"]
    assert o["unit::tests::works"] == ["passed"]
    assert [x.suite for x in r.executions][-1] == "fixture-project"
    s = junit.read([fx("surefire-rerun.xml")])
    assert [x.outcome for x in s.executions] == ["failed", "failed", "error"]
    f = junit.read([fx("surefire-flaky.xml")])  # the gate fires (tests=1, 2 cases), nothing repeats
    assert outcomes(f) == {"testFlaky": ["failed", "error", "passed"], "testOther": ["passed"]}
    assert f.notes == []
    p = junit.read([fx("surefire.xml")])
    assert outcomes(p) == {"testOk": ["passed"], "testBad": ["failed"], "testInner": ["error"]}


def test_playwright_retries_and_gotest_and_empty_classname():
    r = junit.read([fx("playwright-retries.xml")])
    assert outcomes(r) == {"flaky": ["failed", "passed"], "always": ["failed", "failed"]}
    g = junit.read([fx("gotest.xml")])
    assert [x.classname for x in g.executions][-1] is None
    assert junit.read([fx("playwright.xml")]).executions[0].suite == "login.spec.ts"


def test_nested_suites_and_orphans():
    r = junit.read([fx("nested-suites.xml")])
    by = {x.name: x for x in r.executions}
    assert (by["a"].suite, by["a"].file) == ("inner", "tests/e2e/test_flaky.py")  # filepath
    assert (by["b"].suite, by["b"].file) == ("outer", "tests/e2e/test_login.py")
    assert (by["orphan"].suite, by["orphan"].file, by["orphan"].outcome) == (None, None, "failed")


# --- verdicts, durations, names ---------------------------------------------------------------
def test_verdicts_and_child_order(tmp_path):
    body = (
        '<testcase name="e"><failure/><error/></testcase>'
        '<testcase name="fs"><skipped/><failure/></testcase>'
        '<testcase name="s"><skipped/></testcase>'
        '<testcase name="ord"><rerunError/><flakyError/><flakyFailure/><failure/><rerunFailure/>'
        "<flakyError/></testcase>"
    )
    r = read_text(tmp_path, suite_xml(body, 'tests="4"'))
    assert outcomes(r) == {
        "e": ["error"],
        "fs": ["failed"],
        "s": ["skipped"],
        "ord": ["error", "failed", "error", "failed", "error", "failed"],
    }


def test_gate_keeps_skipped_and_failures_of_earlier_duplicates(tmp_path):
    body = (
        '<testcase name="a"><skipped/></testcase><testcase name="a"/>'
        '<testcase name="b"><failure/></testcase><testcase name="b"/>'
        '<testcase name="c"/><testcase name="c"/><testcase name="c"/>'
    )
    r = read_text(tmp_path, suite_xml(body, 'tests="3"'))
    assert outcomes(r) == {
        "a": ["skipped", "passed"],
        "b": ["failed", "passed"],
        "c": ["failed", "failed", "passed"],
    }
    assert r.notes == []


@pytest.mark.parametrize("attr", ['tests="x"', "", 'tests="3"', 'tests="99"'])
def test_gate_needs_a_smaller_valid_counter(tmp_path, attr):
    r = read_text(tmp_path, suite_xml('<testcase name="a"/><testcase name="a"/>', attr))
    assert outcomes(r) == {"a": ["passed", "passed"]}
    assert r.notes and "repeated" in r.notes[0]


def test_gate_compares_suites_separately(tmp_path):
    xml = (
        '<testsuites><testsuite name="s1" tests="1"><testcase name="a"/><testcase name="a"/>'
        '</testsuite><testsuite name="s2" tests="5"><testcase name="a"/></testsuite></testsuites>'
    )
    r = read_text(tmp_path, xml)
    assert [x.outcome for x in r.executions] == ["failed", "passed", "passed"]
    assert any("more than one suite" in n for n in r.notes)
    assert not any("repeated" in n for n in r.notes)


@pytest.mark.parametrize(
    "t,want",
    [("0.5", 0.5), ("0", 0.0), ("nan", None), ("inf", None), ("-1", None), ("1,234.5", None),
     ("", None), ("abc", None)],
)  # fmt: skip
def test_durations(tmp_path, t, want):
    r = read_text(tmp_path, suite_xml(f'<testcase name="a" time="{t}"/>'))
    assert r.executions[0].duration == want


def test_child_durations(tmp_path):
    body = '<testcase name="a" time="9"><flakyFailure time="1"/><rerunError/></testcase>'
    r = read_text(tmp_path, suite_xml(body))
    assert [x.duration for x in r.executions] == [1.0, 9.0, None]


def test_nameless_cases_are_ignored_and_counted(tmp_path):
    r = read_text(
        tmp_path, suite_xml('<testcase classname="c"/><testcase name=""/><testcase name="x"/>')
    )
    assert [x.name for x in r.executions] == ["x"]
    assert r.notes == ["2 testcases without a name were ignored"]


def test_attributes_are_cut_at_1000_chars(tmp_path):
    r = read_text(tmp_path, suite_xml(f'<testcase name="{"n" * 5000}" classname="{"c" * 2000}"/>'))
    assert len(r.executions[0].name) == 1000 and len(r.executions[0].classname) == 1000


def test_merged_suites_keep_document_order(tmp_path):
    def two(first, second):
        return (
            f'<testsuites><testsuite name="p1"><testcase classname="c" name="t">{first}</testcase>'
            f'</testsuite><testsuite name="p2"><testcase classname="c" name="t">{second}</testcase>'
            "</testsuite></testsuites>"
        )

    flaky = read_text(tmp_path, two("<failure/>", ""))
    assert outcomes(flaky) == {"t": ["failed", "passed"]}
    assert flaky.notes == [
        "1 tests appeared in more than one suite; their results were merged "
        "(a result per suite, in document order)"
    ]
    rec = results.new_record(key="pr:1", run_id="1", commit="a" * 40)
    first = results.add_attempt(
        rec, flaky.executions, source="junit", mapper=lambda x: (None, None)
    )
    assert first.counts.flaky == 1
    other = read_text(tmp_path, two("", "<failure/>"), name="o.xml")
    second = results.add_attempt(
        rec, other.executions, source="junit", mapper=lambda x: (None, None)
    )
    assert outcomes(other) == {"t": ["passed", "failed"]} and second.counts.flaky == 0


def test_same_identity_across_files_counts_as_more_than_one_suite(tmp_path):
    a, b = tmp_path / "a.xml", tmp_path / "b.xml"
    a.write_text(suite_xml('<testcase name="t"/>'))
    b.write_text(suite_xml('<testcase name="t"><failure/></testcase>'))
    r = junit.read([str(a), str(b)])
    assert [x.outcome for x in r.executions] == ["passed", "failed"]
    assert any("1 tests appeared in more than one suite" in n for n in r.notes)


# --- untrusted input ----------------------------------------------------------------------------
DOCTYPE = '<!DOCTYPE testsuites [<!ENTITY x "y">]><testsuites><testsuite/></testsuites>'


@pytest.mark.parametrize(
    "text,encoding",
    [
        (DOCTYPE, "utf-8"),
        ('<?xml version="1.0"?><!-- c -->' + DOCTYPE, "utf-8"),
        ('<?xml version="1.0"?><?pi x?>' + DOCTYPE, "utf-8"),
        ('<?xml version="1.0" encoding="UTF-16"?>' + DOCTYPE, "utf-16"),
        ("<!DOCTYPE testsuites><testsuites/>", "utf-8"),
        ('<!DOCTYPE t SYSTEM "http://x.invalid/a.dtd"><t/>', "utf-8"),
    ],
)
def test_a_document_type_is_refused(tmp_path, text, encoding):
    with pytest.raises(UsageError, match=r"r\.xml: a document type declaration is not allowed"):
        read_text(tmp_path, text, encoding=encoding)


def test_utf16_with_bom_reads_in_chunks(tmp_path):
    decl = '<?xml version="1.0" encoding="UTF-16"?>'
    doc = '<testsuite name="s"><testcase name="é"/></testsuite>'
    r = read_text(tmp_path, b"\xff\xfe" + (decl + doc).encode("utf-16-le"))
    assert r.executions[0].name == "é"
    pad = "<!--" + "x" * (3 * junit.CHUNK + 5) + "-->"  # the chunk boundary falls inside the file
    big = decl + pad + '<testsuite name="s"><testcase name="t"/></testsuite>'
    got = read_text(tmp_path, b"\xfe\xff" + big.encode("utf-16-be"), "b.xml")
    assert got.executions[0].name == "t"


def test_depth_cap(tmp_path):
    n = junit.MAX_DEPTH - 1
    inner = "<a>" * (n - 1) + '<testcase name="t"/>' + "</a>" * (n - 1)
    ok = f"<testsuite>{inner}</testsuite>"
    assert read_text(tmp_path, ok).executions
    deep = "<testsuite>" + "<a>" * junit.MAX_DEPTH + "</a>" * junit.MAX_DEPTH + "</testsuite>"
    with pytest.raises(UsageError, match="nested more than 64 levels"):
        read_text(tmp_path, deep, "d.xml")


def test_execution_cap(tmp_path, monkeypatch):
    monkeypatch.setattr(junit, "MAX_EXECUTIONS", 5)
    read_text(tmp_path, suite_xml('<testcase name="a"/>' * 5))
    with pytest.raises(UsageError, match="more than 5 test executions"):
        read_text(tmp_path, suite_xml('<testcase name="a"><rerunFailure/></testcase>' * 3), "b.xml")


def test_size_caps_count_bytes_read(tmp_path, monkeypatch):
    monkeypatch.setattr(junit, "MAX_FILE_BYTES", 200)
    monkeypatch.setattr(junit, "MAX_TOTAL_BYTES", 300)
    big = suite_xml("<!--" + "x" * 300 + "-->")
    with pytest.raises(UsageError, match="r.xml is over the limit of 0 MiB per file"):
        read_text(tmp_path, big)
    small = tmp_path / "s.xml"
    small.write_text(suite_xml('<testcase name="a"/>'))
    two = [str(small), str(tmp_path / "s2.xml")]
    (tmp_path / "s2.xml").write_text(small.read_text())
    assert small.stat().st_size < 200 <= small.stat().st_size * 2 + 60
    monkeypatch.setattr(junit, "MAX_TOTAL_BYTES", small.stat().st_size + 10)
    with pytest.raises(UsageError, match="in all"):
        junit.read(two)
    monkeypatch.setattr(junit, "MAX_FILE_BYTES", 10_000)
    monkeypatch.setattr(junit, "MAX_TOTAL_BYTES", 100)
    with pytest.raises(UsageError, match="in all"):
        junit.read(["-"], stdin=io.BytesIO(big.encode()))  # stdin is counted as read


def test_file_count_cap_and_inputs(tmp_path):
    p = tmp_path / "a.xml"
    p.write_text(suite_xml('<testcase name="a"/>'))
    with pytest.raises(UsageError, match="at most 500 input files"):
        junit.read([str(p)] * 501)
    with pytest.raises(UsageError, match="only once"):
        junit.read(["-", "-"], stdin=io.BytesIO(b""))
    r = junit.read([str(p), str(tmp_path / "." / "a.xml"), str(p)])
    assert len(r.executions) == 1 and r.files == ["a.xml"]
    assert r.notes == ["2 input files were given more than once; each was read once"]
    s = junit.read(["-"], stdin=io.BytesIO(p.read_bytes()))
    assert s.files == ["stdin"] and len(s.executions) == 1


@pytest.mark.parametrize(
    "data,fragment",
    [
        (b"", "malformed XML"),
        (b"<testsuite><testcase name='a'>", "malformed XML"),
        (b"<testsuite>&undefined;</testsuite>", "malformed XML"),
        (b'<?xml version="1.0" encoding="nope-9"?><testsuite/>', "XML"),
        (b"<testsuite/><testsuite/>", "malformed XML"),
    ],
)
def test_malformed_input_is_a_usage_error_naming_the_file(tmp_path, data, fragment):
    with pytest.raises(UsageError, match=rf"r\.xml: .*{fragment}") as exc:
        read_text(tmp_path, data)
    if fragment == "malformed XML" and data:
        assert "line" in str(exc.value)


def test_unreadable_files(tmp_path):
    with pytest.raises(UsageError, match="cannot read"):
        junit.read([str(tmp_path / "missing.xml")])
    with pytest.raises(UsageError, match="cannot read"):
        junit.read([str(tmp_path)])


def test_the_digest_is_defined_over_names_and_bytes(tmp_path):
    a, b = tmp_path / "a.xml", tmp_path / "b.xml"
    a.write_text(suite_xml("<testcase name='a'/>"))
    b.write_text(suite_xml("<testcase name='b'/>"))
    ha = hashlib.sha256(a.read_bytes()).hexdigest()
    hb = hashlib.sha256(b.read_bytes()).hexdigest()
    want = hashlib.sha256(
        json.dumps(sorted([["a.xml", ha], ["b.xml", hb]]), separators=(",", ":")).encode()
    ).hexdigest()
    assert junit.read([str(a), str(b)]).digest == want
    assert junit.read([str(b), str(a)]).digest == want  # order does not matter
    assert junit.read([str(b), str(a)]).files == ["b.xml", "a.xml"]
    assert junit.read([str(a)]).digest != want


@pytest.mark.parametrize(
    "text,root", [("<html><body/></html>", "html"), ("<svg xmlns='x'/>", "svg")]
)
def test_a_non_junit_root_is_refused(tmp_path, text, root):
    with pytest.raises(UsageError, match=rf"r\.xml: not JUnit XML \(root {root}\)"):
        read_text(tmp_path, text)


def test_a_long_root_name_is_cut_in_the_error(tmp_path):
    with pytest.raises(UsageError) as exc:
        read_text(tmp_path, f"<{'a' * 500}/>")
    assert "a" * 40 in str(exc.value) and "a" * 41 not in str(exc.value)


def test_valid_junit_without_testcases_is_not_refused(tmp_path):
    for text in ("<testsuites/>", "<testsuite name='s'/>"):
        r = read_text(tmp_path, text)
        assert r.executions == [] and r.notes == []


def test_the_reader_uses_no_tree_and_no_unguarded_parser():
    src = (Path(junit.__file__)).read_text()
    for banned in ("ElementTree", "fromstring", "XMLParser", "iterparse", "minidom"):
        assert banned not in src
    assert "StartDoctypeDeclHandler" in src and "SetReparseDeferralEnabled" in src


# --- hostile shapes stay linear -----------------------------------------------------------------
def _scaled(tmp_path, make, name):
    def once(n):
        p = tmp_path / f"{name}{n}.xml"
        p.write_bytes(make(n))
        t = time.perf_counter()
        junit.read([str(p)])
        return time.perf_counter() - t

    small = min(once(1) for _ in range(2))
    big = min(once(2) for _ in range(2))
    return small, big


def test_one_cdata_section_of_8_mib_is_linear(tmp_path):
    def make(k):
        body = b"x" * (k * 4 * 2**20)
        return (
            b'<testsuite name="s"><testcase name="a"><system-out><![CDATA['
            + body
            + b"]]></system-out></testcase></testsuite>"
        )

    small, big = _scaled(tmp_path, make, "cdata")
    assert big < 3.0
    assert big <= 3 * max(small, 0.05)


def test_200000_empty_siblings_are_linear(tmp_path):
    def make(k):
        return (
            b"<testsuite name='s'><testcase name='a'>"
            + b"<e/>" * (k * 100_000)
            + b"</testcase></testsuite>"
        )

    small, big = _scaled(tmp_path, make, "sib")
    assert big < 3.0
    assert big <= 3 * max(small, 0.05)


# --- dbug record --------------------------------------------------------------------------------
CONFIG = """version = 1
[[tests]]
paths = ["tests/e2e/*.py"]
expensive = true
"""


@pytest.fixture
def rrepo(tmp_path):
    r = tmp_path / "rrepo"
    r.mkdir()
    git_(r, "init", "-q", "-b", "main")
    commit_(
        r,
        {
            "doodlebug.toml": CONFIG,
            "tests/e2e/test_login.py": "def test_a(): pass\n",
            "tests/e2e/test_flaky.py": "def test_flaky(): pass\n",
        },
    )
    return r


def record(rrepo, *args, capsys):
    code = cli.main(["record", *args, "--repo", str(rrepo)])
    cap = capsys.readouterr()
    assert cap.err == "" if code == 0 else True
    return code, json.loads(cap.out)


def test_record_maps_writes_and_summarizes(rrepo, capsys):
    code, s = record(
        rrepo, fx("pytest-xunit2.xml"), fx("pytest-rerunfailures.xml"),
        "--key", "pr:7", "--run-id", "55", capsys=capsys,
    )  # fmt: skip
    assert code == 0 and s["written"] is True and s["attempt"] == 1
    assert (s["mapped"], s["unmapped"], s["ambiguous"]) == (6, 0, 0)
    assert s["counts"]["cases"] == 6 and s["entries"] == 4 and s["notes"] == [AFTER_THE_RUN]
    rec = results.read(s["path"])
    assert sorted((e.id, e.case) for e in rec.tests)[0][0] == "tests/e2e/test_flaky.py"
    assert all(e.expensive is True for e in rec.tests)
    assert rec.attempts[0].files == ("pytest-xunit2.xml", "pytest-rerunfailures.xml")
    again = record(
        rrepo, fx("pytest-xunit2.xml"), fx("pytest-rerunfailures.xml"),
        "--key", "pr:7", "--run-id", "55", capsys=capsys,
    )[1]  # fmt: skip
    assert again["written"] is False and again["ambiguous"] is None
    assert (again["mapped"], again["unmapped"]) == (6, 0)
    assert again["notes"] == ["already recorded as attempt 1"]


def test_record_low_rate_note_and_ambiguous_count(rrepo, capsys, tmp_path):
    out = str(tmp_path / "o")
    _, s = record(
        rrepo, fx("gotest.xml"), "--key", "pr:7", "--run-id", "1", "--out", out, capsys=capsys
    )
    assert (s["mapped"], s["unmapped"], s["ambiguous"]) == (0, 3, 0)
    assert s["notes"][-1].startswith("only 0 of 3 tests mapped")
    commit_(
        rrepo,
        {
            "doodlebug.toml": CONFIG.replace("tests/e2e/*.py", "**/*.py"),
            "a/test_x.py": "x",
            "b/test_x.py": "x",
        },
    )
    xml = rrepo / "amb.xml"
    xml.write_text(suite_xml('<testcase classname="pkg.test_x" name="t"><failure/></testcase>'
                            '<testcase classname="pkg.test_x" name="u"/>'))  # fmt: skip
    _, s = record(rrepo, str(xml), "--key", "pr:7", "--run-id", "2", "--out", out, capsys=capsys)
    assert (s["mapped"], s["unmapped"], s["ambiguous"]) == (0, 2, 2)


def test_record_no_config_and_empty_config(rrepo, capsys, tmp_path):
    (rrepo / "doodlebug.toml").write_text("version = 1\n")
    _, s = record(rrepo, fx("pytest-xunit1.xml"), "--key", "pr:1", "--run-id", "1", capsys=capsys)
    assert s["notes"][0] == "the config names no tests; every case is unmapped"
    assert (s["mapped"], s["unmapped"]) == (0, 3)
    (rrepo / "doodlebug.toml").unlink()
    out = str(tmp_path / "o")
    _, s = record(
        rrepo,
        fx("pytest-xunit1.xml"),
        "--key",
        "pr:1",
        "--run-id",
        "2",
        "--out",
        out,
        capsys=capsys,
    )
    assert s["notes"][0] == "no doodlebug.toml; every case is unmapped"
    assert Path(s["path"]).parent == Path(out)


def test_record_errors_are_json_with_exit_2(rrepo, capsys):
    bad = rrepo / "bad.xml"
    bad.write_text("<a>")
    code = cli.main(["record", str(bad), "--key", "pr:1", "--run-id", "1", "--repo", str(rrepo)])
    cap = capsys.readouterr()
    assert (
        code == 2 and "bad.xml" in json.loads(cap.out)["error"] and cap.err.startswith("doodlebug:")
    )
    code = cli.main(
        ["record", fx("playwright.xml"), "--key", "pr:1", "--run-id", "1", "--commit", "f" * 40,
         "--repo", str(rrepo)]
    )  # fmt: skip
    assert code == 2 and "fetch" in json.loads(capsys.readouterr().out)["error"]


def test_record_help_names_its_options(capsys):
    with pytest.raises(SystemExit):
        cli.main(["record", "--help"])
    out = capsys.readouterr().out
    for word in (
        "--key",
        "--run-id",
        "--attempt",
        "--commit",
        "--tested-commit",
        "--target",
        "--out",
    ):
        assert word in out
    assert "--rev" not in out


def test_record_end_to_end_through_a_process(rrepo):
    p = dbug("record", "-", "--key", "pr:3", "--run-id", "9", "--repo", str(rrepo),
             input=Path(fx("pytest-xunit1.xml")).read_text())  # fmt: skip
    assert p.returncode == 0 and p.stderr == ""
    d = json.loads(p.stdout)
    assert d["written"] and d["mapped"] == 3 and d["notes"] == [AFTER_THE_RUN]
    assert results.read(d["path"]).attempts[0].files == ("stdin",)


def test_record_never_opens_the_cache_or_loads_the_model(rrepo, tmp_path):
    out_file = tmp_path / "result.json"
    code = (
        "import sys, json\n"
        "from doodlebug import cli\n"
        "argv = ['record', sys.argv[2], '--key', 'pr:5', '--run-id', '1', '--repo', sys.argv[1]]\n"
        "rc = cli.main(argv)\n"
        "bad = [m for m in ('torch', 'numpy', 'transformers', 'mcp', 'anyio', 'pydantic')\n"
        "       if m in sys.modules]\n"
        "open(sys.argv[3], 'w').write(json.dumps([rc, bad]))\n"
    )
    p = subprocess.run(
        [sys.executable, "-I", "-c", code, str(rrepo), fx("pytest-xunit2.xml"), str(out_file)],
        capture_output=True, text=True,
        env={"DOODLEBUG_CACHE": str(tmp_path / "cache"), "PATH": "/usr/bin:/bin"},
    )  # fmt: skip
    assert p.returncode == 0, p.stderr
    rc, bad = json.loads(out_file.read_text())
    assert rc == 0 and bad == []
    assert (rrepo / ".doodlebug" / "results" / "pr-5-1.json").is_file()
    assert not (tmp_path / "cache").exists()


def test_record_without_key_or_run_id_on_a_branch_and_detached(rrepo, capsys):
    code, s = record(rrepo, fx("pytest-xunit2.xml"), capsys=capsys)
    assert code == 0 and s["written"] is True and s["schema"] == "doodlebug.record/2"
    rec = results.read(s["path"])
    assert rec.key == {"branch": "main"}
    assert "branch-main-" in s["path"]
    assert rec.attempts[0].ran is not None and rec.attempts[0].ran.count >= 1
    other = record(rrepo, fx("pytest-xunit2.xml"), capsys=capsys)[1]
    assert other["path"] != s["path"]  # two calls, two files
    git_(rrepo, "checkout", "-q", "--detach", "HEAD")
    code, d = record(rrepo, fx("pytest-xunit2.xml"), capsys=capsys)
    head = git_(rrepo, "rev-parse", "HEAD").strip()
    assert code == 0 and results.read(d["path"]).key == {"commit": head}
    assert f"commit-{head}-" in d["path"]


def test_record_a_green_run_writes_a_record(rrepo, tmp_path, capsys):
    green = tmp_path / "green.xml"
    green.write_text(
        '<testsuite name="s"><testcase classname="tests.e2e.test_login" name="test_a" '
        'file="tests/e2e/test_login.py"/></testsuite>'
    )
    code, s = record(rrepo, str(green), "--key", "pr:3", "--run-id", "1", capsys=capsys)
    assert code == 0 and s["written"] is True and s["entries"] == 0
    rec = results.read(s["path"])
    assert rec.tests == () and rec.attempts[0].ran.count == 1
