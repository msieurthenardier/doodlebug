"""``dbug tag``: the CLI around ``results.tag``, run in process."""

from __future__ import annotations

import json

import pytest

from doodlebug import cli, results
from doodlebug.results import Execution

A, B = "a" * 40, "b" * 40


def build(path, extra=()):
    """A record with: test_flaky (failed, passed), test_always (failed x2), two cases in one
    file-level id, and one unmapped case."""
    rec = results.new_record(key="pr:7", run_id="9", commit=A, created="2026-01-02T03:04:05Z")

    def mapper(x):
        if x.name == "orphan":
            return (None, None)
        return ("tests/e2e/test_x.py" if x.name.startswith("case") else x.file, True)

    execs = [
        Execution("C", "test_flaky", "tests/e2e/test_flaky.py", "failed", 1.0),
        Execution("C", "test_flaky", "tests/e2e/test_flaky.py", "passed", 1.0),
        Execution("C", "test_always", "tests/e2e/test_always.py", "failed", 1.0),
        Execution("C", "test_always", "tests/e2e/test_always.py", "failed", 1.0),
        Execution("C", "case_one", "tests/e2e/test_x.py", "failed", 1.0),
        Execution("C", "case_two", "tests/e2e/test_x.py", "failed", 1.0),
        Execution("D", "orphan", None, "failed", 1.0),
        Execution("E", "orphan", None, "error", 1.0),
        *extra,
    ]
    res = results.add_attempt(rec, execs, source="junit", mapper=mapper)
    results.write(res.record, path)
    return path


@pytest.fixture
def rec_path(tmp_path):
    return build(tmp_path / "pr-7-9.json")


def run(capsys, *argv):
    code = cli.main(["tag", *argv])
    out = capsys.readouterr()
    return code, json.loads(out.out), out.err


def test_tag_flaky_is_verified_and_always_is_not(rec_path, capsys):
    code, d, err = run(
        capsys, str(rec_path), "tests/e2e/test_flaky.py", "--as", "flaky", "--reason", "retry ok"
    )
    assert code == 0 and err == ""
    assert d["schema"] == "doodlebug.record/2" and d["path"] == str(rec_path)
    (e,) = d["tagged"]
    assert e["tag"] == "flaky" and e["reason"] == "retry ok" and e["verified"] is True
    assert d["notes"] == []
    code, d, _ = run(capsys, str(rec_path), "tests/e2e/test_always.py", "--as", "flaky")
    assert d["tagged"][0]["verified"] is False
    assert d["notes"] == [
        "1 flaky tags are claimed, not verified: no attempt recorded both a failure and a pass"
    ]
    on_disk = results.read(rec_path)
    assert {e.case: e.tag for e in on_disk.tests}["test_flaky"] == "flaky"


def test_file_level_id_tags_every_case_and_narrowing_picks_one(rec_path, capsys):
    _, d, _ = run(capsys, str(rec_path), "tests/e2e/test_x.py", "--as", "infra")
    assert sorted(e["case"] for e in d["tagged"]) == ["case_one", "case_two"]
    _, d, _ = run(
        capsys, str(rec_path), "tests/e2e/test_x.py", "--as", "real", "--case", "case_one"
    )
    assert [e["case"] for e in d["tagged"]] == ["case_one"]
    tags = {e.case: e.tag for e in results.read(rec_path).tests}
    assert tags["case_one"] == "real" and tags["case_two"] == "infra"


def test_unmapped_needs_narrowing_and_exactly_one(rec_path, capsys):
    code, d, err = run(capsys, str(rec_path), "-", "--as", "real")
    assert code == 2 and "at least one" in d["error"]
    assert len(err.strip().splitlines()) == 1
    code, d, _ = run(capsys, str(rec_path), "-", "--as", "real", "--case", "orphan")
    assert code == 2 and d["total"] == 2  # two unmapped entries match
    assert {c["class"] for c in d["candidates"]} == {"D", "E"}
    code, d, _ = run(capsys, str(rec_path), "-", "--as", "real", "--case=orphan", "--class", "D")
    assert code == 0 and d["tagged"][0]["class"] == "D" and d["tagged"][0]["id"] is None


def test_empty_value_means_null_and_omitted_means_anything(rec_path, capsys):
    # --file= means "file is null": the two orphans have no file; mapped entries have one.
    code, d, _ = run(capsys, str(rec_path), "-", "--as", "real", "--file=", "--class", "E")
    assert code == 0 and d["tagged"][0]["class"] == "E"
    code, d, _ = run(capsys, str(rec_path), "-", "--as", "real", "--file=")
    assert code == 2 and d["total"] == 2  # both null-id entries have a null file: ambiguous
    # an omitted --case does not narrow; `--case ""` is the same as `--case=`
    code, d, _ = run(capsys, str(rec_path), "tests/e2e/test_x.py", "--as", "infra", "--case", "")
    assert code == 2 and d["total"] == 2  # no entry of that id has a null case


def test_no_match_lists_candidates(rec_path, capsys):
    code, d, err = run(capsys, str(rec_path), "tests/e2e/nope.py", "--as", "real")
    assert code == 2 and "no test entry matches" in d["error"]
    assert d["total"] == 6 and len(d["candidates"]) == 6  # none share the id: all entries
    assert set(d["candidates"][0]) == {"id", "class", "case", "file"}
    assert len(err.strip().splitlines()) == 1
    code, d, _ = run(capsys, str(rec_path), "tests/e2e/test_x.py", "--as", "real", "--case", "zz")
    assert d["total"] == 2  # the entries that share the id


def test_error_without_detail_prints_only_error(tmp_path, capsys):
    code, d, _ = run(capsys, str(tmp_path / "missing.json"), "x", "--as", "real")
    assert code == 2 and list(d) == ["error"] and "cannot read record" in d["error"]


def test_candidates_are_capped_at_twenty(tmp_path, capsys):
    execs = [Execution("C", f"t{i:02d}", f"f{i}.py", "failed", 1.0) for i in range(30)]
    rec = results.new_record(key="pr:1", run_id="1", commit=A)
    rec = results.add_attempt(rec, execs, source="junit", mapper=lambda x: (x.file, None)).record
    path = tmp_path / "r.json"
    results.write(rec, path)
    code, d, _ = run(capsys, str(path), "nope", "--as", "real")
    assert code == 2 and d["total"] == 30 and len(d["candidates"]) == 20


def test_broken_by_rules(rec_path, capsys):
    t = "tests/e2e/test_always.py"
    code, d, _ = run(capsys, str(rec_path), t, "--as", "flaky", "--broken-by", A)
    assert code == 2 and "--as real" in d["error"]
    code, d, _ = run(capsys, str(rec_path), t, "--as", "real", "--broken-by", "xyz")
    assert code == 2 and "40 or 64" in d["error"]
    code, d, _ = run(capsys, str(rec_path), t, "--as", "real", "--broken-by", "A" * 40)
    assert code == 0 and d["tagged"][0]["broken_by"] == A  # lowercased
    # real -> real without --broken-by keeps it; away from real clears it
    _, d, _ = run(capsys, str(rec_path), t, "--as", "real")
    assert d["tagged"][0]["broken_by"] == A
    _, d, _ = run(capsys, str(rec_path), t, "--as", "infra")
    assert d["tagged"][0]["broken_by"] is None
    assert len(results.read(rec_path).tests) == 6


def test_reason_rules(rec_path, capsys):
    t = "tests/e2e/test_always.py"
    run(capsys, str(rec_path), t, "--as", "real", "--reason", "mine")
    _, d, _ = run(capsys, str(rec_path), t, "--as", "real")  # unchanged tag: kept
    assert d["tagged"][0]["reason"] == "mine"
    _, d, _ = run(capsys, str(rec_path), t, "--as", "infra")  # tag changed: cleared
    assert d["tagged"][0]["reason"] is None
    run(capsys, str(rec_path), t, "--as", "real", "--reason", "again")
    _, d, _ = run(capsys, str(rec_path), t, "--as", "unknown")
    assert d["tagged"][0]["reason"] is None and d["tagged"][0]["tag"] == "unknown"
    for bad in ("", "   ", "two\nlines", "a\rb"):
        code, d, _ = run(capsys, str(rec_path), t, "--as", "real", "--reason", bad)
        assert code == 2 and "error" in d
    code, d, _ = run(capsys, str(rec_path), t, "--as", "unknown", "--reason", "x")
    assert code == 2
    code, d, _ = run(capsys, str(rec_path), t, "--as", "unknown", "--broken-by", A)
    assert code == 2
    code, d, _ = run(capsys, str(rec_path), t, "--as", "real", "--reason", "x" * 250)
    assert code == 0 and len(d["tagged"][0]["reason"]) == 200
    assert any("cut to 200" in n for n in d["notes"])


def test_retag_with_same_values_leaves_the_bytes_alone(rec_path, capsys):
    t = "tests/e2e/test_always.py"
    run(capsys, str(rec_path), t, "--as", "real", "--reason", "same", "--broken-by", B)
    before = rec_path.read_bytes()
    code, _, _ = run(capsys, str(rec_path), t, "--as", "real", "--reason", "same")
    assert code == 0 and rec_path.read_bytes() == before


def test_tagging_changes_nothing_else_and_keeps_unknown_keys(rec_path, capsys):
    raw = json.loads(rec_path.read_text())
    raw["future"] = {"a": 1}
    raw["tests"][0]["extra_key"] = 3
    rec_path.write_text(json.dumps(raw))
    before = results.read(rec_path)
    run(capsys, str(rec_path), "tests/e2e/test_always.py", "--as", "infra")
    after = results.read(rec_path)
    assert after.attempts == before.attempts and after.extra == {"future": {"a": 1}}
    assert [e.outcomes for e in after.tests] == [e.outcomes for e in before.tests]
    assert any(e.extra.get("extra_key") == 3 for e in after.tests)


def test_errors_are_json_with_exit_2(tmp_path, rec_path, capsys):
    code, d, err = run(capsys, str(rec_path), "tests/e2e/test_flaky.py", "--as", "bogus")
    assert code == 2 and "bad tag" in d["error"] and len(err.strip().splitlines()) == 1
    raw = json.loads(rec_path.read_text())
    raw["schema"] = "doodlebug.record/3"
    newer = tmp_path / "newer.json"
    newer.write_text(json.dumps(raw))
    code, d, _ = run(capsys, str(newer), "x", "--as", "real")
    assert code == 2 and "newer doodlebug" in d["error"]
    bad = tmp_path / "bad.json"
    bad.write_text("{not json")
    code, d, _ = run(capsys, str(bad), "x", "--as", "real")
    assert code == 2 and "invalid JSON" in d["error"]


def test_tag_takes_no_repo_config_or_rev():
    parser = cli.build_parser()
    sub = next(a for a in parser._actions if a.dest == "command").choices["tag"]
    flags = {o for a in sub._actions for o in a.option_strings}
    assert not flags & {"--repo", "--config", "--rev", "--all"}


def test_bad_as_is_one_stderr_line_and_a_json_error(rec_path, capsys):
    code, d, err = run(capsys, str(rec_path), "tests/e2e/test_flaky.py", "--as", "bogus")
    assert code == 2 and "bad tag" in d["error"]
    assert len(err.strip().splitlines()) == 1
    code, _, err = run(capsys, str(rec_path), "tests/e2e/test_flaky.py", "--as", "flaky")
    assert code == 0 and err == ""


def test_tag_keeps_ran_and_every_other_version_2_field(rec_path, capsys):
    before = json.loads(rec_path.read_text())
    assert before["attempts"][0]["ran"]["ids"]  # the fixture's attempt has a `ran`
    code, d, _ = run(capsys, str(rec_path), "tests/e2e/test_flaky.py", "--as", "real")
    assert code == 0 and d["schema"] == "doodlebug.record/2"
    after = json.loads(rec_path.read_text())
    assert after["attempts"] == before["attempts"] and after["schema"] == before["schema"]
    changed = [(b, a) for b, a in zip(before["tests"], after["tests"], strict=True) if b != a]
    assert len(changed) == 1
    for b, a in changed:
        assert {k for k in a if a[k] != b[k]} <= {"tag", "reason", "broken_by", "verified"}


def test_tag_on_a_version_1_file_stays_version_1(tmp_path, rec_path, capsys):
    raw = json.loads(rec_path.read_text())
    raw["schema"] = "doodlebug.record/1"
    for a in raw["attempts"]:
        del a["ran"], a["fingerprint"], a["changed"]
    del raw["state"], raw["change"]
    for e in raw["tests"]:
        del e["new"]
    v1 = tmp_path / "v1.json"
    v1.write_text(json.dumps(raw, indent=2, ensure_ascii=False) + "\n")
    code, d, _ = run(capsys, str(v1), "tests/e2e/test_flaky.py", "--as", "real")
    assert code == 0 and d["schema"] == "doodlebug.record/1"
    after = json.loads(v1.read_text())
    assert after["schema"] == "doodlebug.record/1"
    assert all("ran" not in a for a in after["attempts"])
