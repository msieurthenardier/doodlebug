"""Flake derivation and the ``results`` summary of ``dbug status``: hand-built records, no git."""

import hashlib
import json
import os
import subprocess
import sys
import time
from dataclasses import replace
from pathlib import Path

import pytest

from doodlebug import results, runstate
from doodlebug.results import (
    Attempt,
    Change,
    Counts,
    Entry,
    Outcome,
    Ran,
    Record,
    Run,
    State,
    TierExcept,
)

A, B, C = "a" * 40, "b" * 40, "c" * 40
CREATED = "2026-01-02T03:04:05Z"


def ran(ids=(), *, tier=None, skipped=(), complete=True, partial=(), near=None):
    """``near`` is ``(tier, exceptions)``: the near form, whose ``ids`` are only counted."""
    ids = tuple(sorted(ids))
    if near is not None:
        return Ran(
            None, len(ids), results.ran_hash(ids), (), tuple(skipped), len(ids), complete,
            tuple(partial), tier_except=TierExcept(near[0], tuple(sorted(near[1]))),
        )  # fmt: skip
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
    n, fp, ids=(), *, changed=False, tier=None, skipped=(), with_ran=True, complete=True,
    partial=(), near=None,
):  # fmt: skip
    r = ran(ids, tier=tier, skipped=skipped, complete=complete, partial=partial, near=near)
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


# --- the near tier (`ran.tier_except`) -------------------------------------------------------
def _failed_x(**kw):
    return rec("1", [attempt(1, A, ["x"])], [entry("x", (1, F), **kw)])


def _near(*exceptions, tier="expensive", **kw):
    return rec("2", [attempt(1, A, ["x", "y"], near=(tier, exceptions), **kw)], [])


def test_a_near_tier_passes_what_it_did_not_leave_out():
    assert set(flakes(_failed_x(), _near("z"))) == {"x"}  # x was not among the exceptions
    assert flakes(_failed_x(), _near("x", "z")) == {}  # x was left out of the run


@pytest.mark.parametrize("complete", [None, False])
def test_an_incomplete_near_attempt_gives_no_flake(complete):
    assert flakes(_failed_x(), _near("z", complete=complete)) == {}


def test_a_near_tier_covers_only_its_own_expensive_flag():
    assert flakes(_failed_x(expensive=True), _near("z", tier="cheap")) == {}
    assert set(flakes(_failed_x(expensive=False), _near("z", tier="cheap"))) == {"x"}
    assert flakes(_failed_x(expensive=None), _near("z")) == {}  # the flag is not known


def test_a_near_attempt_skipped_and_partial_ids_never_pass():
    assert flakes(_failed_x(), _near("z", skipped=["x"])) == {}
    assert flakes(_failed_x(), _near("z", partial=["x"])) == {}


def test_a_near_attempt_with_a_failure_of_its_own_never_passes_it():
    failing = rec("2", [attempt(1, A, ["x"], near=("expensive", ["z"]))], [entry("x", (1, F))])
    assert flakes(_failed_x(), failing) == {}  # the same failure, not a flake


def test_a_skipped_list_cut_by_the_exceptions_room_gives_no_flake(monkeypatch):
    """`skipped` is cut to the room the exceptions leave, so reading must use the same room: with
    the whole room, three stored skipped ids would look complete and an id beyond them a pass."""
    monkeypatch.setattr(results, "MAX_RAN_TOTAL", 5)
    cut = _near("z1", "z2", skipped=["s1", "s2", "s3"])  # 5 - 2 = 3 of them: cut
    assert flakes(_failed_x(), cut) == {}
    roomy = _near("z1", "z2", skipped=["s1", "s2"])  # 2 of 3 stored: not cut
    assert set(flakes(_failed_x(), roomy)) == {"x"}


def test_the_exceptions_count_toward_the_budget_the_reader_sees(monkeypatch):
    monkeypatch.setattr(results, "MAX_RAN_TOTAL", 4)
    first = rec("2", [attempt(1, A, ["x"], near=("expensive", ["z1", "z2", "z3"]))], [])
    second = Attempt(2, "junit", None, (), None, Counts(), ran=ran(["x"], tier="expensive"),
                     fingerprint=A)  # fmt: skip
    both = replace(first, attempts=(first.attempts[0], second))
    # attempt 2 has room 4 - 3 = 1, no skipped ids: `cut` is 0 >= 1, false; the pass counts
    assert set(flakes(_failed_x(), both)) == {"x"}
    monkeypatch.setattr(results, "MAX_RAN_TOTAL", 3)
    assert flakes(_failed_x(), both) == {}  # room 0: the skipped list may have been cut


def test_a_test_missing_from_both_tier_and_exceptions_counts_as_the_exact_tier_does():
    """Parity: `_tier_pass` never consults the universe, so a test the run did not name is
    covered by an exact tier and by the near form alike (the fingerprint is the real guard)."""
    exact = rec("3", [attempt(1, A, tier="expensive")], [])
    assert set(flakes(_failed_x(), exact)) == {"x"}
    assert set(flakes(_failed_x(), _near("z"))) == {"x"}


# --- 0.2.0 reads the near form conservatively -------------------------------------------------
V020 = "a423751"  # the commit 0.2.0 was built from


def _archive(tmp_path, rev, name):
    """The source at ``rev`` (``git archive``), extracted under ``tmp_path / name``; skips when
    the commit or tag is absent."""
    old = tmp_path / name
    old.mkdir()
    probe = subprocess.run(["git", "cat-file", "-e", f"{rev}^{{commit}}"], capture_output=True)
    if probe.returncode:
        pytest.skip(f"{rev} is not in this repository (a shallow checkout)")
    archive = subprocess.run(
        ["git", "archive", rev, "src/doodlebug"], capture_output=True, check=True
    )
    subprocess.run(["tar", "-x", "-C", str(old)], input=archive.stdout, check=True)
    return old


def _archive_020(tmp_path):
    """0.2.0's source (``git archive``), extracted under ``tmp_path``; skips when it is absent."""
    return _archive(tmp_path, V020, "v020")


_READ_020 = """
import json, sys
sys.path.insert(0, sys.argv[1])
from pathlib import Path
import doodlebug
from doodlebug import results
assert doodlebug.__version__ == "0.2.0", doodlebug.__version__
assert Path(doodlebug.__file__).is_relative_to(sys.argv[1]), doodlebug.__file__
d = Path(sys.argv[2])
recs = [results.read(p) for p in sorted(d.glob("*.json"))]
out = {"flakes": sorted(results.derive_flakes(recs))}
out["summary"] = results.summarize(d)
tagged, _ = results.tag(recs[1], "y", as_="flaky", reason="triaged by 0.2.0")
results.write(tagged, d / "r2.json")
print(json.dumps(out))
"""


def test_0_2_0_reads_the_near_form_and_derives_no_pass_from_it(tmp_path):
    old = _archive_020(tmp_path)
    d = tmp_path / "res"
    write(d, "r1.json", rec("1", [attempt(1, A, ["x", "y"])], [
        entry("x", (1, F)), entry("y", (1, F)),
    ]))  # fmt: skip
    write(d, "r2.json", replace(_near("z"), tests=(entry("y", (1, F)),)))
    run = subprocess.run(
        [sys.executable, "-I", "-c", _READ_020, str(old / "src"), str(d)],
        capture_output=True, text=True, timeout=120, cwd=tmp_path,
    )  # fmt: skip
    assert run.returncode == 0, run.stderr
    out = json.loads(run.stdout)
    assert out["summary"]["skipped_files"] == 0 and out["summary"]["records"] == 2
    assert out["flakes"] == []  # "this many ran, the names not kept": no pass
    assert out["summary"]["verified_flakes"] == 0
    # the development build, on the same records: x passed in the near attempt, y failed there
    assert set(flakes(*(results.read(p) for p in sorted(d.glob("*.json"))))) == {"x"}
    # 0.2.0 tagged and rewrote r2: tier_except is kept among its extras, and read back typed
    back = results.read(d / "r2.json")
    assert back.attempts[0].ran.tier_except == TierExcept("expensive", ("z",))
    assert back.attempts[0].ran.extra == {}
    assert back.tests[0].tag == "flaky"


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
    assert {k: c[k] for k in ("files", "bytes", "missing", "corrupt", "unreferenced")} == {
        "files": 4,
        "bytes": c["bytes"],
        "missing": 1,
        "corrupt": 1,
        "unreferenced": 2,
    }
    assert c["manifests"] == {"files": 0, "bytes": 0, "missing": 0, "corrupt": 0, "unreferenced": 0}
    assert c["bytes"] == len(texts["a"]) + len(texts["d"]) + len(b"edited\n") + 1


def _stored(d, tag, **kw):
    """A change whose diff and manifest are on disk, valid and bound to each other."""
    from doodlebug import change as change_mod

    diff = f"diff {tag}\n".encode()
    dh = hashlib.sha256(diff).hexdigest()
    entry = change_mod.Entry(f"src/{tag}.py", "M", "source", "uncommitted", 1, 0, "whole")
    man = change_mod.manifest_bytes([entry], dh)
    mh = hashlib.sha256(man).hexdigest()
    (d / "changes").mkdir(parents=True, exist_ok=True)
    (d / "changes" / f"{dh}.diff").write_bytes(diff)
    (d / "changes" / f"{mh}.json").write_bytes(man)
    return _change(dh, mh, **kw), dh, mh


def _change(dh, mh, *, fp="1" * 40, by=(0, 0, 0), kinds=(0, 0, 0), against="head"):
    name, size, secret = by
    return Change(
        dh, 9, 1, name + size + secret, 0, against, fingerprint=fp, fill="tiers-shares/1",
        manifest=mh, truncated=0, withheld_by={"name": name, "size": size, "secret": secret},
        withheld_kinds=dict(zip(("source", "test", "other"), kinds, strict=True)),
    )  # fmt: skip


def test_manifest_health(tmp_path):
    d = tmp_path / "res"
    ok, _, mh_ok = _stored(d, "ok")
    gone, _, mh_gone = _stored(d, "gone")
    bad, _, mh_bad = _stored(d, "bad")
    (d / "changes" / f"{mh_gone}.json").unlink()  # a manifest no file backs: missing
    (d / "changes" / f"{mh_bad}.json").write_bytes(b"{}")  # not its hash: corrupt
    (d / "changes" / ("a" * 64 + ".json")).write_bytes(b"{}")  # no record names it
    (d / "changes" / "notes.txt").write_bytes(b"ignored")  # neither a diff nor a manifest
    for i, c in enumerate((ok, gone, bad)):
        write(d, f"r{i}.json", rec(str(i), [attempt(1, A)], [], change=c))
    out = results.summarize(d)
    m = out["changes"]["manifests"]
    assert m == {"files": 3, "bytes": m["bytes"], "missing": 1, "corrupt": 1, "unreferenced": 1}
    assert m["bytes"] == len(b"{}") * 2 + (d / "changes" / f"{mh_ok}.json").stat().st_size
    assert out["changes"]["files"] == 3  # the diffs only
    diff_bytes = sum(p.stat().st_size for p in (d / "changes").glob("*.diff"))
    assert out["changes"]["bytes"] == diff_bytes
    top = sum(p.stat().st_size for p in d.glob("*.json"))
    assert out["files"] == len(list(d.glob("*.json"))) + 3 + 3
    assert out["bytes"] == top + diff_bytes + m["bytes"]


def test_a_manifest_naming_another_diff_is_corrupt(tmp_path):
    d = tmp_path / "res"
    c, dh, mh = _stored(d, "one")
    other, odh, _ = _stored(d, "two")
    write(d, "r.json", rec("1", [attempt(1, A)], [], change=replace(c, hash=odh, manifest=mh)))
    assert results.summarize(d)["changes"]["manifests"]["corrupt"] == 1


def test_a_cut_scan_leaves_manifests_unreferenced_unknown(tmp_path):
    d = tmp_path / "res"
    c, *_ = _stored(d, "one")
    write(d, "r.json", rec("1", [attempt(1, A)], [], change=c))
    (d / "bad.json").write_text("nope")
    assert results.summarize(d)["changes"]["manifests"]["unreferenced"] is None
    d2 = tmp_path / "res2"
    for i in range(3):
        write(d2, f"r{i}.json", rec(str(i), [attempt(1, A)], [], change=_stored(d2, str(i))[0]))
    assert results.summarize(d2, max_files=2)["changes"]["manifests"]["unreferenced"] is None
    assert results.summarize(d2)["changes"]["manifests"]["unreferenced"] == 0


def test_withheld_counts_once_per_distinct_change_and_0_2_0_changes_are_apart(tmp_path):
    d = tmp_path / "res"
    one, *_ = _stored(d, "one", fp="1" * 40, by=(2, 1, 0), kinds=(1, 1, 1))
    two, *_ = _stored(d, "two", fp="2" * 40, by=(0, 0, 3), kinds=(0, 2, 1))
    write(d, "r0.json", rec("0", [attempt(1, A)], [], change=one))
    write(d, "r1.json", rec("1", [attempt(1, A)], [], change=one))  # the same state: once
    write(d, "r2.json", rec("2", [attempt(1, A)], [], change=two))
    write(d, "r3.json", rec("3", [attempt(1, A)], [], change=replace(two, against="base")))
    old = Change("c" * 64, 5, 1, 4, 0, "head")  # written by 0.2.0
    write(d, "r4.json", rec("4", [attempt(1, A)], [], change=old))
    write(d, "r5.json", rec("5", [attempt(1, A)], [], change=old))
    write(d, "r6.json", rec("6", [attempt(1, A)], [], change=None))
    c = results.summarize(d)["changes"]
    assert c["withheld_by"] == {"name": 2, "size": 1, "secret": 6}  # one + two + two(base)
    assert c["withheld_kinds"] == {"source": 1, "test": 5, "other": 3}
    assert c["withheld_unknown"] == 8  # per record


def test_a_shared_change_is_counted_once_in_the_manifest_files(tmp_path):
    d = tmp_path / "res"
    c, *_ = _stored(d, "one")
    for i in range(2):
        write(d, f"r{i}.json", rec(str(i), [attempt(1, A)], [], change=c))
    m = results.summarize(d)["changes"]["manifests"]
    assert (m["files"], m["missing"], m["corrupt"], m["unreferenced"]) == (1, 0, 0, 0)


def test_empty_summary_has_the_new_keys():
    c = results.empty_summary("x")["changes"]
    assert c["manifests"] == {"files": 0, "bytes": 0, "missing": 0, "corrupt": 0, "unreferenced": 0}
    assert c["withheld_by"] == {"name": 0, "size": 0, "secret": 0}
    assert c["withheld_kinds"] == {"source": 0, "test": 0, "other": 0}
    assert c["withheld_unknown"] == 0
    assert results.summarize(Path("/nonexistent-dir-xyz"))["changes"] == c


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
    for i in range(300):  # each with a stored diff and manifest, to be checked
        c, *_ = _stored(d, str(i))
        write(d, f"r{i:04d}.json", rec(str(i), base.attempts, base.tests, change=c))
    times = []
    for _ in range(3):
        t = time.perf_counter()
        out = results.summarize(d)
        times.append(time.perf_counter() - t)
    print("summarize 300 records:", [round(x, 2) for x in times], os.getloadavg())
    assert out["records"] == 300 and min(times) < 0.6
    assert out["changes"]["manifests"]["files"] == 300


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
    m = red["change"]["manifest"]  # both files are stored, each readable and bound to the other
    assert m and (out / "changes" / f"{m}.json").is_file()
    assert runstate.read_change(out, h)[1] is None
    assert runstate.read_manifest(out, m, h)[1] is None
    # a green first attempt takes the change of a later failing one, and keeps it after that
    later = _run(repo, out, "failed", run_id="g", n=2)
    assert later["change"]["hash"] == h
    assert results.read(later["path"]).change.hash == h
    assert sorted(p.name for p in (out / "changes").iterdir()) == sorted([f"{h}.diff", f"{m}.json"])
    assert _run(repo, out, "passed", run_id="g", n=3)["change"]["hash"] == h


def test_the_change_names_the_state_it_came_from(repo, tmp_path):
    out = tmp_path / "out"
    (repo / "one.txt").write_text("1\n")
    # pass, then fail on another tree: the change (and its fingerprint) is the failing attempt's
    _run(repo, out, "passed", run_id="p")
    (repo / "two.txt").write_text("2\n")
    fail = _run(repo, out, "failed", run_id="p", n=2)
    rec = results.read(fail["path"])
    assert rec.attempts[0].fingerprint != rec.attempts[1].fingerprint
    assert rec.change.fingerprint == rec.attempts[1].fingerprint
    assert rec.state.fingerprint == rec.attempts[0].fingerprint
    assert runstate.read_manifest(out, rec.change.manifest, rec.change.hash)[1] is None
    # fail, then fail on another tree: the change stays the first attempt's
    first = _run(repo, out, "failed", run_id="f")
    (repo / "three.txt").write_text("3\n")
    second = _run(repo, out, "failed", run_id="f", n=2)
    rec = results.read(second["path"])
    assert rec.attempts[0].fingerprint != rec.attempts[1].fingerprint
    assert rec.change == results.read(first["path"]).change
    assert rec.change.fingerprint == rec.attempts[0].fingerprint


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


# --- a key's change budget (DD9) --------------------------------------------------------------
def _key_rec(key, run_id, change):
    return replace(rec(run_id, [attempt(1, A)], [], change=change), key=key)


def _put(d, key, run_id, tag, size=0, **kw):
    """A record of ``key`` naming a stored change, its diff padded to ``size`` bytes."""
    c, dh, mh = _stored(d, tag, **kw)
    if size:
        (d / "changes" / f"{dh}.diff").write_bytes(b"x" * size)
    name = results.file_name(key, run_id)
    write(d, name, _key_rec(key, run_id, c))
    return c, dh, mh


def test_key_bytes_count_distinct_diffs_and_manifests_once(tmp_path):
    d = tmp_path / "res"
    key = {"branch": "foo"}
    c, dh, mh = _put(d, key, "1", "a", size=1000)
    write(d, results.file_name(key, "2"), _key_rec(key, "2", c))  # the same pair again
    msize = (d / "changes" / f"{mh}.json").stat().st_size
    assert results._key_change_bytes(d, key) == (1000 + msize, True, False)
    assert results._key_change_bytes(d, {"branch": "none"}) == (0, False, False)


def test_key_bytes_do_not_mix_a_key_that_is_a_name_prefix(tmp_path):
    d = tmp_path / "res"
    _put(d, {"branch": "foo"}, "1", "a", size=500)
    _put(d, {"branch": "foo-bar"}, "1", "b", size=7000)
    used, has, _ = results._key_change_bytes(d, {"branch": "foo"})
    assert 500 <= used < 1500 and has
    used2, _, _ = results._key_change_bytes(d, {"branch": "foo-bar"})
    assert used2 >= 7000
    # a pr and a branch never meet either
    assert results._key_change_bytes(d, {"pr": 1}) == (0, False, False)


def test_key_bytes_with_an_odd_hashed_branch_name(tmp_path):
    d = tmp_path / "res"
    key = {"branch": "Feature/Odd Name!"}
    assert results.file_name(key, "1").count("-") >= 3  # a hashed part
    _put(d, key, "1", "a", size=300)
    _put(d, {"branch": "Feature/Odd Name?"}, "1", "b", size=900)  # the same safe name, another hash
    used, has, _ = results._key_change_bytes(d, key)
    assert has and 300 <= used < 900


def test_key_bytes_a_missing_file_counts_zero_and_a_0_2_0_change_has_no_manifest(tmp_path):
    d = tmp_path / "res"
    key = {"branch": "m"}
    _, dh, mh = _put(d, key, "1", "a", size=400)
    (d / "changes" / f"{mh}.json").unlink()
    assert results._key_change_bytes(d, key) == (400, True, False)
    (d / "changes" / f"{dh}.diff").unlink()
    assert results._key_change_bytes(d, key) == (0, True, False)  # named, but the bytes are gone
    old = Change("9" * 64, 10, 1, 0, 0, "head")
    (d / "changes" / ("9" * 64 + ".diff")).write_bytes(b"y" * 250)
    write(d, results.file_name(key, "2"), _key_rec(key, "2", old))
    assert results._key_change_bytes(d, key) == (250, True, False)
    # a symlink is not a regular file
    os.symlink(d / "changes" / ("9" * 64 + ".diff"), d / "changes" / ("8" * 64 + ".diff"))
    write(d, results.file_name(key, "3"), _key_rec(key, "3", replace(old, hash="8" * 64)))
    assert results._key_change_bytes(d, key)[0] == 250


def test_key_bytes_skip_an_invalid_record_and_a_change_free_one(tmp_path):
    d = tmp_path / "res"
    key = {"branch": "k"}
    _put(d, key, "1", "a", size=100)
    (d / (results.file_name(key, "2"))).write_text("{not json")
    write(d, results.file_name(key, "3"), _key_rec(key, "3", None))
    assert results._key_change_bytes(d, key)[0] >= 100


def test_key_bytes_report_a_partial_scan(tmp_path, monkeypatch):
    d = tmp_path / "res"
    key = {"branch": "p"}
    for i in range(3):
        _put(d, key, str(i), f"t{i}")
    for i in range(4):  # other keys' files do not use the limit
        write(d, f"other-{i}.json", _key_rec({"branch": "other"}, str(i), None))
    monkeypatch.setattr(results, "MAX_FILES", 2)
    used, has, partial = results._key_change_bytes(d, key)
    assert partial and has
    monkeypatch.setattr(results, "MAX_FILES", 3)
    assert results._key_change_bytes(d, key)[2] is False


def _git_run(repo, out, run_id, *, outcome="failed", key="branch:topic", config=None):
    from doodlebug import git
    from doodlebug.config import Config

    return results.record_run(
        [results.Execution("C", "t", "t.py", outcome, None)],
        repo=git.open_repo(repo),
        config=config or Config(),
        out=out,
        key=key,
        run_id=run_id,
        mapper=lambda x: (x.file, False),
    )


def test_record_run_applies_the_key_budget(repo, tmp_path, monkeypatch):
    out = tmp_path / "out"
    (repo / "one.txt").write_text("1\n" * 50)
    first = _git_run(repo, out, "1")
    h, m = first["change"]["hash"], first["change"]["manifest"]
    assert h and "stored" not in first["change"]
    one = (out / "changes" / f"{h}.diff").stat().st_size + (
        out / "changes" / f"{m}.json"
    ).stat().st_size
    monkeypatch.setattr(results, "KEY_CHANGE_BUDGET", one + 10)
    files = sorted(p.name for p in (out / "changes").iterdir())
    # a repeat of the same state costs nothing, however full the key is
    again = _git_run(repo, out, "2")
    assert again["change"]["hash"] == h and not any("not stored" in n for n in again["notes"])
    assert sorted(p.name for p in (out / "changes").iterdir()) == files
    # a different state does not fit
    (repo / "two.txt").write_text("2\n" * 50)
    over = _git_run(repo, out, "3")
    ch = over["change"]
    assert ch["stored"] == "over_budget" and ch["hash"] is None and "manifest" not in ch
    assert (ch["bytes"], ch["files"], ch["truncated"]) == (0, 0, 0) and ch["cut"] >= 2
    assert ch["fingerprint"] and ch["against"]
    assert any("the change was not stored: key branch=topic" in n for n in over["notes"])
    assert sorted(p.name for p in (out / "changes").iterdir()) == files
    back = results.read(over["path"]).change
    assert back.stored == "over_budget" and back.hash is None
    # another key still gets its first slot
    other = _git_run(repo, out, "4", key="branch:other")
    assert other["change"]["hash"] and "stored" not in other["change"]
    # and the status counts the one record
    assert results.summarize(out)["changes"]["over_budget"] == {
        "records": 1, "keys": [{"branch": "topic"}], "more": 0,
    }  # fmt: skip


def test_status_counts_over_budget_records_and_caps_the_keys(tmp_path):
    d = tmp_path / "res"
    assert results.empty_summary("x")["changes"]["over_budget"] == {
        "records": 0, "keys": [], "more": 0,
    }  # fmt: skip
    over = replace(_change("a" * 64, "b" * 64), hash=None, bytes=0, files=0, fill=None,
                   manifest=None, cut=1, stored="over_budget")  # fmt: skip
    assert results.summarize(tmp_path / "nope")["changes"]["over_budget"]["records"] == 0
    for i in range(23):
        key = {"branch": f"b{i:02d}"}
        for run in ("1", "2"):  # two records per key
            write(d, results.file_name(key, run), _key_rec(key, run, over))
    write(
        d, results.file_name({"pr": 5}, "1"), _key_rec({"pr": 5}, "1", _change("c" * 64, "d" * 64))
    )
    ob = results.summarize(d)["changes"]["over_budget"]
    assert ob["records"] == 46 and ob["more"] == 3 and len(ob["keys"]) == 20
    names = [k["branch"] for k in ob["keys"]]
    assert names == sorted(names) == [f"b{i:02d}" for i in range(20)]
    # sorted by canonical JSON, across key shapes
    write(d, results.file_name({"pr": 5}, "2"), _key_rec({"pr": 5}, "2", over))
    ob = results.summarize(d)["changes"]["over_budget"]
    assert ob["keys"][0] == {"branch": "b00"} and ob["more"] == 4


_TAG_020 = """
import json, sys
sys.path.insert(0, sys.argv[1])
from pathlib import Path
import doodlebug
from doodlebug import results
assert doodlebug.__version__ == "0.2.0", doodlebug.__version__
assert Path(doodlebug.__file__).is_relative_to(sys.argv[1]), doodlebug.__file__
d = Path(sys.argv[2])
recs = [results.read(p) for p in sorted(d.glob("*.json"))]
tagged, _ = results.tag(recs[0], "x", as_="flaky", reason="by 0.2.0")
results.write(tagged, d / "r1.json")
print(json.dumps({"summary": results.summarize(d), "stored": recs[0].change.extra.get("stored")}))
"""


@pytest.mark.parametrize(("rev", "version"), [(V020, "0.2.0"), ("v0.3.0", "0.3.0")])
def test_old_code_reads_excluded_and_a_widened_stored_diff_and_keeps_excluded_through_a_tag(
    repo, tmp_path, rev, version
):
    """One record with both a widened stored diff and `excluded`, read and tagged by old code."""
    from tests.conftest import commit

    commit(repo, {"src/w.py": "".join(f"line {i}\n" for i in range(80))})
    (repo / "src/w.py").write_text("".join(f"line {i}\n" for i in range(80)).replace("40", "forty"))
    out = tmp_path / "out"
    run_ = _git_run(repo, out, "1", key="branch:w")
    h = run_["change"]["hash"]
    stored = (out / "changes" / f"{h}.diff").read_text()
    assert "line 20\n" in stored and stored.count("\n line ") > 6  # wider than git's 3 lines
    assert run_["change"]["fill"] == "tiers-shares/1"
    first = results.read(run_["path"])
    results.write(replace(first, change=replace(first.change, excluded=7)), run_["path"])
    old = _archive(tmp_path, rev, "vold")
    script = (
        _TAG_020.replace('"0.2.0"', f'"{version}"')
        .replace('"x"', '"t.py"')
        .replace('recs[0].change.extra.get("stored")', 'recs[0].change.extra.get("excluded")')
    )
    proc = subprocess.run(
        [sys.executable, "-I", "-c", script, str(old / "src"), str(out)],
        capture_output=True, text=True, timeout=120, cwd=tmp_path,
    )  # fmt: skip
    assert proc.returncode == 0, proc.stderr
    got = json.loads(proc.stdout)
    summary = got["summary"]  # the record, and the copy `tag` wrote
    assert summary["skipped_files"] == 0 and summary["records"] == 2
    assert got["stored"] == 7  # an unknown extra to the old code
    if version != "0.2.0":  # 0.2.0 reports no manifests
        m = summary["changes"]["manifests"]
        assert (m["corrupt"], m["missing"]) == (0, 0)
    back = results.read(out / "r1.json")  # rewritten by the old code, read typed by this build
    assert back.change.excluded == 7 and back.change.extra == {}
    assert back.change.hash == h and back.change.fill == "tiers-shares/1"
    assert next(e for e in back.tests if e.id == "t.py").tag == "flaky"


def test_0_2_0_reads_the_over_budget_shape_and_keeps_stored(tmp_path):
    old = _archive_020(tmp_path)
    d = tmp_path / "res"
    over = replace(_change("a" * 64, "b" * 64), hash=None, bytes=0, files=0, fill=None,
                   manifest=None, cut=2, stored="over_budget")  # fmt: skip
    write(d, "r1.json", _key_rec({"pr": 7}, "1", over))
    # (the record has no failing entry for `x`; give it one so `tag` has something to tag)
    write(d, "r1.json", replace(_key_rec({"pr": 7}, "1", over), tests=(entry("x", (1, F)),)))
    run = subprocess.run(
        [sys.executable, "-I", "-c", _TAG_020, str(old / "src"), str(d)],
        capture_output=True, text=True, timeout=120, cwd=tmp_path,
    )  # fmt: skip
    assert run.returncode == 0, run.stderr
    out = json.loads(run.stdout)
    assert out["summary"]["skipped_files"] == 0 and out["summary"]["records"] == 1
    assert out["stored"] == "over_budget"  # an extra to 0.2.0
    back = results.read(d / "r1.json")  # rewritten by 0.2.0, read typed by this build
    assert back.change.stored == "over_budget" and back.change.extra == {}
    assert back.tests[0].tag == "flaky"


# --- the trace (DD10) -------------------------------------------------------------------------
def _trace_of_run(run):
    return results.read(run["path"]).trace


def test_a_green_run_carries_a_trace_and_a_stored_failure_carries_none(repo, tmp_path):
    out = tmp_path / "out"
    (repo / "one.txt").write_text("1\n" * 5)
    green = _git_run(repo, out, "g", outcome="passed", key="branch:a")
    assert green["change"] is None
    t = _trace_of_run(green)
    assert t.paths == ("one.txt",) and (t.total, t.unlisted, t.withheld) == (1, 0, 0)
    failing = _git_run(repo, out, "f", key="branch:b")
    assert failing["change"]["manifest"] and _trace_of_run(failing) is None


def test_a_failure_over_the_budget_carries_a_trace_of_its_state(repo, tmp_path, monkeypatch):
    out = tmp_path / "out"
    (repo / "one.txt").write_text("1\n" * 50)
    _git_run(repo, out, "1")
    monkeypatch.setattr(results, "KEY_CHANGE_BUDGET", 10)
    (repo / "two.txt").write_text("2\n" * 50)
    over = _git_run(repo, out, "2")
    assert over["change"]["stored"] == "over_budget"
    t = _trace_of_run(over)
    assert t.paths == ("one.txt", "two.txt") and t.withheld == over["change"]["withheld"]
    assert not any("no trace" in n for n in over["notes"])


def test_the_trace_follows_the_change_attempts_set(repo, tmp_path, monkeypatch):
    out = tmp_path / "out"
    (repo / "one.txt").write_text("1\n" * 50)
    _git_run(repo, out, "0", key="branch:k")  # the key's first slot
    monkeypatch.setattr(results, "KEY_CHANGE_BUDGET", 10)
    (repo / "two.txt").write_text("2\n" * 50)
    # green, then a failing run that is stored (a repeat of a stored pair): the trace is dropped
    _git_run(repo, out, "s", outcome="passed", key="branch:s")
    assert results.read(out / results.file_name({"branch": "s"}, "s")).trace is not None
    monkeypatch.setattr(results, "KEY_CHANGE_BUDGET", 160 * 1024)
    stored = _git_run(repo, out, "s", key="branch:s")
    assert stored["change"]["manifest"] and _trace_of_run(stored) is None
    # green, then failing over the budget: rewritten from the second state
    monkeypatch.setattr(results, "KEY_CHANGE_BUDGET", 10)
    _git_run(repo, out, "o", outcome="passed", key="branch:k")
    first = results.read(out / results.file_name({"branch": "k"}, "o")).trace
    (repo / "three.txt").write_text("3\n" * 50)
    over = _git_run(repo, out, "o", key="branch:k")
    assert over["change"]["stored"] == "over_budget"
    assert first.paths == ("one.txt", "two.txt")
    assert _trace_of_run(over).paths == ("one.txt", "three.txt", "two.txt")


def test_a_null_hash_change_clears_the_trace(repo, tmp_path):
    out = tmp_path / "out"
    (repo / "one.txt").write_text("1\n" * 5)
    _git_run(repo, out, "n", outcome="passed", key="branch:n")
    assert results.read(out / results.file_name({"branch": "n"}, "n")).trace is not None
    for p in repo.iterdir():  # everything the state could list is now withheld
        if p.name == "one.txt":
            p.unlink()
    (repo / ".env").write_text("A=1\n")
    nul = _git_run(repo, out, "n", key="branch:n")
    assert nul["change"]["hash"] is None and nul["change"]["withheld"] >= 1
    assert _trace_of_run(nul) is None


def test_a_stored_failure_then_a_green_attempt_leaves_both_alone(repo, tmp_path):
    out = tmp_path / "out"
    (repo / "one.txt").write_text("1\n" * 5)
    first = _git_run(repo, out, "x", key="branch:x")
    green = _git_run(repo, out, "x", outcome="passed", key="branch:x")
    assert green["change"] == first["change"] and _trace_of_run(green) is None


def test_diff_false_gives_no_trace(repo, tmp_path):
    from doodlebug.config import Config

    out = tmp_path / "out"
    (repo / "one.txt").write_text("1\n" * 5)
    run = _git_run(repo, out, "d", outcome="passed", config=Config(results_diff=False))
    assert _trace_of_run(run) is None


def test_a_green_record_carries_base_when_a_target_resolves(repo, tmp_path):
    from doodlebug import git as git_mod
    from doodlebug.config import Config

    out = tmp_path / "out"
    (repo / "one.txt").write_text("1\n" * 5)
    branch = git_mod.current_branch(git_mod.open_repo(repo))
    run = _git_run(repo, out, "b", outcome="passed", config=Config(results_target=branch))
    rec = results.read(run["path"])
    assert rec.base and rec.target == branch and rec.target_source == "config"
    none = _git_run(repo, out, "c", outcome="passed", key="branch:c")
    assert results.read(none["path"]).base is None and results.read(none["path"]).target is None


_TAG_020_TRACE = _TAG_020.replace(
    'recs[0].change.extra.get("stored")', 'recs[0].extra.get("trace")'
)


def test_0_2_0_reads_a_record_with_a_trace_and_keeps_it(tmp_path):
    old = _archive_020(tmp_path)
    d = tmp_path / "res"
    trace = results.Trace(("a.py", "b.py"), 3, 1, 0)
    write(d, "r1.json", replace(_key_rec({"pr": 7}, "1", None), trace=trace,
                                tests=(entry("x", (1, F)),)))  # fmt: skip
    run = subprocess.run(
        [sys.executable, "-I", "-c", _TAG_020_TRACE, str(old / "src"), str(d)],
        capture_output=True, text=True, timeout=120, cwd=tmp_path,
    )  # fmt: skip
    assert run.returncode == 0, run.stderr
    out = json.loads(run.stdout)
    assert out["summary"]["skipped_files"] == 0
    assert out["stored"] == {"paths": ["a.py", "b.py"], "total": 3, "unlisted": 1, "withheld": 0}
    back = results.read(d / "r1.json")  # rewritten by 0.2.0: the trace is an extra, kept
    assert back.trace == trace and back.tests[0].tag == "flaky"
