"""Flake derivation and the ``results`` summary of ``dbug status``: hand-built records, no git."""

import hashlib
import json
import os
import time

from doodlebug import results
from doodlebug.results import Attempt, Change, Counts, Entry, Outcome, Ran, Record, Run, State

A, B, C = "a" * 40, "b" * 40, "c" * 40
CREATED = "2026-01-02T03:04:05Z"


def ran(ids=(), *, tier=None, skipped=(), complete=True, partial=()):
    ids = tuple(sorted(ids))
    return Ran(
        tier,
        len(ids),
        results.ran_hash(ids),
        () if tier else ids,
        tuple(skipped),
        0,
        complete,
        tuple(partial),
    )


def attempt(
    n, fp, ids=(), *, changed=False, tier=None, skipped=(), with_ran=True, complete=True, partial=()
):
    r = ran(ids, tier=tier, skipped=skipped, complete=complete, partial=partial)
    return Attempt(
        n, "junit", None, (), None, Counts(), ran=r if with_ran else None, fingerprint=fp,
        changed=changed,
    )  # fmt: skip


def entry(i, *outcomes, tag="unknown", new=None, expensive=True):
    outs = tuple(Outcome(n, tuple(r)) for n, r in outcomes)
    return Entry(i, None, f"case_{i}", f"{i}.py", expensive, outs, tag=tag, new=new)


def rec(run_id, attempts, tests=(), *, version=2, change=None):
    return Record(
        "doodlebug 0",
        {"pr": 7},
        Run(run_id),
        A,
        None,
        None,
        None,
        CREATED,
        tuple(attempts),
        tuple(tests),
        version=version,
        state=State(attempts[0].fingerprint or A, False, "begin") if version >= 2 else None,
        change=change,
    )


def v1(run_id, tests):
    plain = Attempt(1, "junit", None, (), None, Counts())
    return rec(run_id, [plain], tests, version=1)


def flakes(*records):
    return results.derive_flakes(records)


F = ("failed",)
P = ("passed",)


def test_a_failure_and_a_pass_on_the_same_state_is_a_flake():
    one = rec("1", [attempt(1, A, ["x", "y"])], [entry("x", (1, F))])
    two = rec("2", [attempt(1, A, ["x", "y"])], [])
    assert set(flakes(one, two)) == {"x"}
    assert flakes(one, two)["x"].across and not flakes(one, two)["x"].within


def test_a_different_state_is_not_a_flake():
    one = rec("1", [attempt(1, A, ["x"])], [entry("x", (1, F))])
    two = rec("2", [attempt(1, B, ["x"])], [])
    assert flakes(one, two) == {}


def test_two_failures_and_no_pass_is_not_a_flake():
    one = rec("1", [attempt(1, A, ["x"])], [entry("x", (1, F))])
    two = rec("2", [attempt(1, A, ["x"])], [entry("x", (1, F))])
    assert flakes(one, two) == {}


def test_a_fixed_test_is_not_a_flake_but_a_rerun_is():
    tests = [entry("x", (1, F), (2, P))]
    fixed = rec("1", [attempt(1, A, ["x"]), attempt(2, B, ["x"])], tests)
    assert flakes(fixed) == {}
    again = rec("1", [attempt(1, A, ["x"]), attempt(2, A, ["x"])], tests)
    assert set(flakes(again)) == {"x"}


def test_a_changed_tree_gives_no_evidence():
    tests = [entry("x", (1, F), (2, P))]
    r = rec("1", [attempt(1, A, ["x"]), attempt(2, A, ["x"], changed=True)], tests)
    assert flakes(r) == {}
    r = rec("1", [attempt(1, A, ["x"], changed=True), attempt(2, A, ["x"])], tests)
    assert flakes(r) == {}
    r = rec("1", [attempt(1, None, ["x"]), attempt(2, None, ["x"])], tests)
    assert flakes(r) == {}  # no stored fingerprint, no cross-attempt evidence


def test_a_retry_inside_one_outcome_is_a_flake_even_when_changed():
    r = rec("1", [attempt(1, A, ["x"], changed=True)], [entry("x", (1, ("failed", "passed")))])
    ev = flakes(r)["x"]
    assert ev.within and not ev.across
    assert set(flakes(v1("2", [entry("y", (1, ("error", "passed")))]))) == {"y"}


def test_versions_are_not_mixed_and_unmapped_entries_never_flake():
    old = v1("1", [entry("x", (1, F))])
    new = rec("2", [attempt(1, A, ["x"])], [])
    assert flakes(old, new) == {}
    assert flakes(rec("3", [attempt(1, A)], [entry(None, (1, ("failed", "passed")))])) == {}


def test_a_failure_in_the_attempt_cancels_a_ran_pass():
    # a parametrized sibling failed in the same attempt: the id is listed but did not pass
    one = rec("1", [attempt(1, A, ["x"])], [entry("x", (1, F))])
    two = rec("2", [attempt(1, A, ["x"])], [entry("x", (1, F))])
    assert flakes(one, two) == {}
    sibling = rec("3", [attempt(1, A, ["x"])], [entry("x", (1, F)), entry("x", (1, P))])
    assert flakes(one, sibling) == {}


def test_skipped_ids_are_not_passes():
    one = rec("1", [attempt(1, A, ["x"])], [entry("x", (1, F))])
    two = rec("2", [attempt(1, A, ["x"], skipped=["x"])], [])
    assert flakes(one, two) == {}


def test_a_partial_or_unknown_run_is_not_a_pass():
    # a failing file, then the same state rerun with `-k other`: the file was only part-run
    one = rec("1", [attempt(1, A, ["f"])], [entry("f", (1, F))])
    for tier in (None, "all"):
        ids = () if tier else ["f"]
        kw = {"tier": tier}
        whole = rec("2", [attempt(1, A, ids, **kw)], [])
        assert set(flakes(one, whole)) == {"f"}
        part = rec("3", [attempt(1, A, ids, partial=["f"], **kw)], [])
        assert flakes(one, part) == {}
        unknown = rec("4", [attempt(1, A, ids, complete=None, **kw)], [])
        assert flakes(one, unknown) == {}
        no = rec("5", [attempt(1, A, ids, complete=False, **kw)], [])
        assert flakes(one, no) == {}


def test_a_truncated_attempt_is_not_a_pass():
    one = rec("1", [attempt(1, A, ["f"])], [entry("f", (1, F))])
    cut = Ran(None, 2, results.ran_hash(["f", "g"]), ("f",), (), 1, True)
    two = rec("2", [Attempt(1, "junit", None, (), None, Counts(), ran=cut, fingerprint=A)], [])
    assert flakes(one, two) == {}
    counted = Counts(truncated=1)
    r = attempt(1, A, ["f"])
    three = rec("3", [Attempt(1, "junit", None, (), None, counted, ran=r.ran, fingerprint=A)], [])
    assert flakes(one, three) == {}


def test_a_listed_id_missing_from_a_truncated_list_is_unknown():
    r = Ran(None, 3, results.ran_hash(["a", "b", "x"]), ("a", "b"), (), 1)
    cut = rec("2", [Attempt(1, "junit", None, (), None, Counts(), ran=r, fingerprint=A)], [])
    one = rec("1", [attempt(1, A, ["x"])], [entry("x", (1, F))])
    assert flakes(one, cut) == {}


def test_the_tier_shorthand_counts_as_a_pass_when_the_flag_is_known():
    one = rec("1", [attempt(1, A, ["x"])], [entry("x", (1, F), expensive=True)])
    tier = rec("2", [attempt(1, A, tier="expensive")], [])
    assert set(flakes(one, tier)) == {"x"}
    cheap = rec("3", [attempt(1, A, tier="cheap")], [])
    assert flakes(one, cheap) == {}  # x is expensive, the cheap tier did not cover it
    unknown = rec("4", [attempt(1, A, ["x"])], [entry("x", (1, F), expensive=None)])
    assert flakes(unknown, tier) == {}
    conflict = rec("5", [attempt(1, A, ["x"])], [entry("x", (1, F), expensive=False)])
    assert flakes(one, conflict, tier) == {}  # the flags conflict
    skipping = rec("6", [attempt(1, A, tier="all", skipped=["x"])], [])
    assert flakes(one, skipping) == {}


def test_a_cut_skipped_list_voids_the_tier_pass():
    one = rec("1", [attempt(1, A, ["x"])], [entry("x", (1, F))])
    full = [f"s{i:05d}" for i in range(results.MAX_RAN)]
    tier = rec("2", [attempt(1, A, tier="all", skipped=full)], [])
    assert flakes(one, tier) == {}


# --- summarize --------------------------------------------------------------------------------
def write(d, name, record):
    d.mkdir(parents=True, exist_ok=True)
    results.write(record, d / name)


def test_a_missing_directory_reports_zeros(tmp_path):
    out = results.summarize(tmp_path / "none", root=tmp_path)
    assert out == results.empty_summary("none") and out["exists"] is False
    assert out["failures"] == {"unknown": 0, "real": 0, "flaky": 0, "broken_base": 0, "infra": 0}


def fixture_dir(tmp_path):
    d = tmp_path / "res"
    write(d, "r1.json", rec("1", [attempt(1, A, ["f", "g", "h", "x"])], [
        entry("f", (1, F), new=True),
        entry("g", (1, F), new=False),
        entry("h", (1, F), tag="broken_base", new=False),
        entry("x", (1, F), new=False),
    ]))  # fmt: skip
    write(d, "r2.json", rec("2", [attempt(1, A, ["f"])], [
        entry("f", (1, F), tag="real", new=True),
    ]))  # fmt: skip
    write(d, "r3.json", rec("3", [attempt(1, A, ["x"])], [entry("x", (1, P))]))
    write(d, "r4.json", v1("4", [entry("old", (1, F)), entry("fl", (1, F), tag="flaky")]))
    (d / "bad.json").write_text("{not json")
    (d / "README.md").write_text("not a record\n")
    return d


def test_summary_counts_match_a_hand_built_directory(tmp_path):
    out = results.summarize(fixture_dir(tmp_path), root=tmp_path)
    assert out["dir"] == "res" and out["exists"] is True
    assert (out["records"], out["attempts"], out["skipped_files"]) == (4, 4, 1)
    assert out["versions"] == {"1": 1, "2": 3, "other": 0}
    # failing entries: f (r1), g, h (broken_base), x, f (r2, real), old, fl (flaky)
    assert out["failures"] == {"unknown": 4, "real": 1, "flaky": 1, "broken_base": 1, "infra": 0}
    assert sum(out["failures"].values()) == 7
    assert out["verified_flakes"] == 1  # x failed in r1 and passed in r3, on the same state
    u = out["usable"]  # x's failure is not usable; h, fl are tagged
    assert u == {"total": 4, "new": 2, "existing": 1, "unknown": 1, "distinct_tests": 3}
    assert u["total"] == u["new"] + u["existing"] + u["unknown"]
    assert out["files"] == 6 and out["bytes"] > 0
    assert out["notes"] == ["1 file(s) skipped: not a valid record"]
    assert json.dumps(out) == json.dumps(results.summarize(tmp_path / "res", root=tmp_path))


def test_summary_is_the_same_on_every_call_and_writes_nothing(tmp_path):
    d = fixture_dir(tmp_path)
    before = sorted(os.listdir(d))
    a = results.summarize(d)
    assert a == results.summarize(d) and sorted(os.listdir(d)) == before


def test_limits_skip_the_rest_and_say_so(tmp_path):
    d = fixture_dir(tmp_path)
    out = results.summarize(d, max_files=2)
    assert out["records"] == 2 and out["skipped_files"] == 3  # 5 .json files, newest names first
    assert any("partial" in n for n in out["notes"])
    assert out["changes"]["unreferenced"] is None
    small = results.summarize(d, max_bytes=1)
    assert small["records"] == 0 and any("partial" in n for n in small["notes"])


def test_odd_files_are_skipped_never_raised(tmp_path):
    d = tmp_path / "res"
    write(d, "ok.json", rec("1", [attempt(1, A)], []))
    (d / "huge.json").write_bytes(b" " * (results.MAX_BYTES + 1))
    os.symlink(d / "ok.json", d / "link.json")
    os.mkfifo(d / "fifo.json")
    (d / "newer.json").write_text(json.dumps({"schema": "doodlebug.record/9"}))
    out = results.summarize(d)
    assert out["records"] == 1 and out["skipped_files"] == 4
    assert out["versions"]["other"] == 1
    assert out["notes"] == [
        "1 file(s) skipped: a newer record version",
        "1 file(s) skipped: too large",
        "2 file(s) skipped: not a regular file",
    ]


def test_diff_health(tmp_path):
    d = tmp_path / "res"
    (d / "changes").mkdir(parents=True)
    texts = {k: f"diff {k}\n".encode() for k in "abcd"}
    hashes = {k: hashlib.sha256(v).hexdigest() for k, v in texts.items()}
    for k in "abd":
        (d / "changes" / f"{hashes[k]}.diff").write_bytes(texts[k])
    (d / "changes" / f"{hashes['b']}.diff").write_bytes(b"edited\n")  # corrupt
    (d / "changes" / ("f" * 64 + ".diff")).write_bytes(b"x")  # unreferenced
    os.symlink(d / "changes" / f"{hashes['a']}.diff", d / "changes" / "link.diff")
    for i, k in enumerate("abc"):  # c has no file: missing
        ch = Change(hashes[k], 1, 1, 0, 0, "head")
        write(d, f"r{i}.json", rec(str(i), [attempt(1, A)], [], change=ch))
    c = results.summarize(d)["changes"]
    assert c == {"files": 4, "bytes": c["bytes"], "missing": 1, "corrupt": 1, "unreferenced": 2}
    assert c["bytes"] == len(texts["a"]) + len(texts["d"]) + len(b"edited\n") + 1


def test_a_symlinked_diff_is_not_followed(tmp_path):
    d = tmp_path / "res"
    (d / "changes").mkdir(parents=True)
    data = b"diff a\n"
    h = hashlib.sha256(data).hexdigest()
    (tmp_path / "elsewhere").write_bytes(data)
    os.symlink(tmp_path / "elsewhere", d / "changes" / f"{h}.diff")
    write(d, "r.json", rec("1", [attempt(1, A)], [], change=Change(h, 1, 1, 0, 0, "head")))
    c = results.summarize(d)["changes"]
    assert (c["files"], c["corrupt"], c["missing"]) == (0, 1, 0)


def test_three_hundred_records_summarize_quickly(tmp_path):
    d = tmp_path / "res"
    ids = [f"tests/test_{i:04d}.py" for i in range(300)]
    base = rec("0", [attempt(1, A, ids)], [entry(ids[0], (1, F), new=False)])
    for i in range(300):
        write(d, f"r{i:04d}.json", rec(str(i), base.attempts, base.tests))
    times = []
    for _ in range(3):
        t = time.perf_counter()
        out = results.summarize(d)
        times.append(time.perf_counter() - t)
    print("summarize 300 records:", [round(x, 2) for x in times], os.getloadavg())
    assert out["records"] == 300 and min(times) < 0.6


# --- the attempt's state, written by record_run -----------------------------------------------
def test_every_attempt_stores_its_state_fingerprint(repo, tmp_path):
    from doodlebug import git
    from doodlebug.config import Config

    out = tmp_path / "out"

    def go(n):
        return results.record_run(
            [results.Execution("C", "t", "t.py", "failed", None)],
            repo=git.open_repo(repo),
            config=Config(),
            out=out,
            key="pr:1",
            run_id="9",
            attempt=n,
            mapper=lambda x: (x.file, False),
        )

    first, second = go(1), go(2)
    rec = results.read(first["path"])
    assert [a.n for a in rec.attempts] == [1, 2] and second["attempt"] == 2
    fp = rec.state.fingerprint
    assert [(a.fingerprint, a.changed) for a in rec.attempts] == [(fp, False), (fp, False)]


def _run(repo, out, outcome, *, n=None, run_id="9", **kw):
    from doodlebug import git
    from doodlebug.config import Config

    return results.record_run(
        [results.Execution("C", "t", "t.py", outcome, None)],
        repo=git.open_repo(repo),
        config=Config(),
        out=out,
        key="pr:1",
        run_id=run_id,
        attempt=n,
        mapper=lambda x: (x.file, False),
        **kw,
    )


def test_ran_complete_and_partial_are_recorded_and_read_back(repo, tmp_path):
    out = tmp_path / "out"
    left = [results.Execution("C", "o", "o.py", "skipped", None)]
    summary = _run(repo, out, "failed", complete=True, partial=left)
    a = results.read(summary["path"]).attempts[0]
    assert (a.ran.complete, a.ran.partial) == (True, ("o.py",))
    plain = results.read(_run(repo, out, "failed", n=2)["path"]).attempts[1]
    assert (plain.ran.complete, plain.ran.partial) == (None, ())


def test_a_diff_is_stored_only_for_a_run_with_a_failure(repo, tmp_path):
    (repo / "new_file.txt").write_text("uncommitted\n")
    out = tmp_path / "out"
    green = _run(repo, out, "passed", run_id="g")
    assert green["change"] is None and not (out / "changes").exists()
    assert results.read(green["path"]).state.dirty is True  # the state is still recorded
    red = _run(repo, out, "failed", run_id="r")
    h = red["change"]["hash"]
    assert h and (out / "changes" / f"{h}.diff").is_file()
    # a green first attempt takes the change of a later failing one, and keeps it after that
    later = _run(repo, out, "failed", run_id="g", n=2)
    assert later["change"]["hash"] == h
    assert results.read(later["path"]).change.hash == h
    assert [p.name for p in (out / "changes").iterdir()] == [f"{h}.diff"]
    assert _run(repo, out, "passed", run_id="g", n=3)["change"]["hash"] == h


# --- dbug status and the MCP tool -------------------------------------------------------------
def _status(repo, *args, **kw):
    from tests.conftest import dbug

    out = dbug("status", "--repo", str(repo), *args, **kw)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def _put_records(directory):
    write(directory, "a.json", rec("1", [attempt(1, A, ["x"])], [entry("x", (1, F), new=True)]))
    write(directory, "b.json", v1("2", [entry("old", (1, F))]))
    (directory / "bad.json").write_text("nope")
    (directory / "changes").mkdir()
    (directory / "changes" / ("e" * 64 + ".diff")).write_text("x")


def test_status_reports_no_results_directory(repo):
    d = _status(repo)
    assert d["results"]["exists"] is False and d["results"]["records"] == 0
    assert not (repo / ".doodlebug").exists()


def test_status_reports_records_and_writes_nothing(repo):
    _put_records(repo / ".doodlebug" / "results")
    before = sorted(str(p) for p in repo.rglob("*") if ".git" not in p.parts)
    r = _status(repo)["results"]
    assert r["dir"] == ".doodlebug/results" and r["records"] == 2 and r["skipped_files"] == 1
    assert (r["usable"]["new"], r["usable"]["unknown"]) == (1, 1)
    assert r["changes"]["unreferenced"] is None  # a record file was skipped
    assert sorted(str(p) for p in repo.rglob("*") if ".git" not in p.parts) == before


def test_status_follows_the_configured_directory_and_a_bad_one_is_a_note(repo):
    cfg = (repo / "doodlebug.toml").read_text()
    (repo / "doodlebug.toml").write_text(cfg + '[results]\ndir = "test-records"\n')
    _put_records(repo / "test-records")
    r = _status(repo)["results"]
    assert r["dir"] == "test-records" and r["records"] == 2
    (repo / "outside").symlink_to(repo.parent)  # a link out of the repository
    (repo / "doodlebug.toml").write_text(cfg + '[results]\ndir = "outside"\n')
    r = _status(repo)["results"]
    assert r["exists"] is False and "cannot be used" in r["notes"][0]


def test_status_on_a_bare_repository_with_config_has_a_note(repo, tmp_path):
    from tests.conftest import git as git_

    bare = tmp_path / "bare.git"
    git_(tmp_path, "clone", "-q", "--bare", str(repo), str(bare))
    r = _status(bare, "--config", str(repo / "doodlebug.toml"), "--rev", "HEAD")["results"]
    assert r["exists"] is False and "cannot be used" in r["notes"][0]


def test_report_imports_nothing_heavy_and_engine_does_not_import_it():
    code = (
        "import sys, doodlebug.report\n"
        "bad = [m for m in ('torch', 'transformers', 'numpy', 'mcp', 'anyio', 'pydantic')\n"
        "       if m in sys.modules]\n"
        "assert not bad, bad\n"
        "import doodlebug.engine, doodlebug.results\n"
    )
    import subprocess
    import sys

    out = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    from pathlib import Path

    for name in ("engine.py", "results.py", "runstate.py"):
        assert "import report" not in (Path(results.__file__).parent / name).read_text()
