"""The tested state and the stored change (``doodlebug.runstate``), ``dbug begin`` and
``dbug record --state``. Secret-shaped strings are built by concatenation, never written out."""

from __future__ import annotations

import ast
import hashlib
import json
import os
import shutil
import signal
import stat
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from doodlebug import change, cli, git, results, runstate
from doodlebug import config as config_mod
from doodlebug.errors import GitError, UsageError
from tests.conftest import commit as commit_
from tests.conftest import git as git_
from tests.conftest import write

CFG = 'version = 1\n[[tests]]\npaths = ["tests/**/*.py"]\n'
REL = ".doodlebug/results"
AKIA = "AK" + "IA" + "ABCDEFGH12345678"
GHP = "gh" + "p_" + "aB3dE5" * 6
PW = "pa" + "ss" + "word"


def make_repo(tmp_path, name="proj", files=None):
    r = tmp_path / name
    r.mkdir()
    git_(r, "init", "-q", "-b", "main")
    git_(r, "config", "gc.auto", "0")
    git_(r, "config", "maintenance.auto", "false")
    commit_(
        r,
        files
        or {
            "doodlebug.toml": CFG,
            ".gitignore": "ignored.txt\nbuild/\n",
            "src/app.py": "x = 1\n",
            "tests/test_a.py": "def test_a():\n    pass\n",
        },
    )
    return r


@pytest.fixture(scope="module")
def _template(tmp_path_factory):
    return make_repo(tmp_path_factory.mktemp("template"))


@pytest.fixture
def proj(tmp_path, _template):
    """A fresh copy of one committed repository (copied, not initialised again, for each test)."""
    dst = tmp_path / "proj"
    shutil.copytree(_template, dst, symlinks=True)
    return dst


def open_(r):
    return git.open_repo(r)


def cfg_of(r):
    return config_mod.load(Path(r) / "doodlebug.toml")


def cap(r, **kw):
    kw.setdefault("results_rel", REL)
    return runstate.capture(open_(r), cfg_of(r), **kw)


def junit_file(tmp_path, failing=("tests/test_new.py",), passing=(), name="j.xml"):
    cases = [
        f'<testcase classname="{Path(p).stem}" name="{Path(p).stem}" file="{p}">'
        '<failure message="boom"/></testcase>'
        for p in failing
    ] + [
        f'<testcase classname="{Path(p).stem}" name="{Path(p).stem}" file="{p}"/>' for p in passing
    ]
    n = len(cases)
    p = tmp_path / name
    p.write_text(
        f'<testsuites><testsuite name="s" tests="{n}">{"".join(cases)}</testsuite></testsuites>'
    )
    return str(p)


def cli_run(capsys, *argv):
    code = cli.main([str(a) for a in argv])
    out = capsys.readouterr()
    return code, json.loads(out.out)


def begin(capsys, r, tmp_path, *extra, name="state.json"):
    st = tmp_path / name
    code, d = cli_run(capsys, "begin", "--out-state", st, "--repo", r, *extra)
    return code, d, st


def snapshot(*dirs):
    """Content of every file and the list of files and directories (mtimes are not compared)."""
    snap = {}
    for d in dirs:
        for root, subdirs, files in os.walk(d):
            for name in subdirs:
                snap[os.path.join(root, name)] = "dir"
            for name in files:
                p = os.path.join(root, name)
                if os.path.islink(p):
                    snap[p] = "link:" + os.readlink(p)
                else:
                    snap[p] = hashlib.sha256(Path(p).read_bytes()).hexdigest()
    return snap


# --- git.run: env whitelist, timeout, OSError ---------------------------------------------------
def test_git_run_env_whitelist(proj):
    with pytest.raises(ValueError, match="GIT_DIR"):
        git.run(proj, "status", env={"GIT_DIR": "/x"})
    with pytest.raises(ValueError):
        git.run(proj, "status", env={"PATH": "/x"})
    out = git.run(proj, "rev-parse", "--git-path", "index", env={"GIT_INDEX_FILE": "/nowhere/i"})
    assert out.strip()  # an allowed key is accepted


def test_git_run_timeout_kills_git(proj):
    fifo = proj / "block.fifo"
    os.mkfifo(fifo)  # opening it for reading blocks until a writer appears
    with pytest.raises(GitError, match="timed out"):
        git.run(proj, "hash-object", "--stdin-paths", input=b"block.fifo\n", timeout=0.5)


def test_git_run_turns_oserror_into_giterror(proj):
    with pytest.raises(GitError, match="could not run"):
        git.run(proj, "rev-parse", "x" * (1 << 20))


def test_git_path_is_absolute_in_a_linked_worktree(proj, tmp_path):
    wt = tmp_path / "wt"
    git_(proj, "worktree", "add", "-q", "-b", "other", str(wt))
    repo = open_(wt)
    assert git.git_path(repo, "objects") == (proj / ".git" / "objects").resolve()
    assert git.git_path(repo, "index").parent.name == "wt"
    assert git.git_path(repo, "index").is_absolute()


# --- capture: the fingerprint -------------------------------------------------------------------
def test_fingerprint_steps_on_one_repository(proj):
    s = cap(proj)  # clean: the fingerprint is HEAD's tree
    assert s.fingerprint == git_(proj, "rev-parse", "HEAD^{tree}").strip()
    assert s.dirty is False and s.diff is None and s.captured == "record"
    assert s.commit == git_(proj, "rev-parse", "HEAD").strip() and s.against == "head"
    assert s.tests == {"tests/test_a.py": {"expensive": False, "members": ["tests/test_a.py"]}}
    assert cap(proj).fingerprint == s.fingerprint  # stable
    # ignored files and the results directory are not part of it
    write(proj, {"ignored.txt": "x", "build/out.bin": "y", f"{REL}/pr-1-1.json": "{}"})
    write(proj, {f"{REL}/changes/abc.diff": "z"})
    assert cap(proj).fingerprint == s.fingerprint and cap(proj).dirty is False
    # content of tracked and untracked files
    write(proj, {"src/app.py": "x = 2\n"})
    tracked = cap(proj)
    assert tracked.dirty and tracked.fingerprint != s.fingerprint
    assert cap(proj).fingerprint == tracked.fingerprint
    write(proj, {"notes.txt": "one\n"})
    one = cap(proj)
    write(proj, {"notes.txt": "two\n"})
    two = cap(proj)
    assert len({s.fingerprint, tracked.fingerprint, one.fingerprint, two.fingerprint}) == 4


def test_staged_only_changes_are_captured(proj):
    write(proj, {"tests/test_new.py": "def test_new():\n    assert 0\n"})
    git_(proj, "add", "tests/test_new.py")  # staged, nothing unstaged
    s = cap(proj)
    assert s.dirty is True and "tests/test_new.py" in s.diff
    assert "tests/test_new.py" in s.tests


def test_deleted_file_is_removed_from_the_tree(proj):
    (proj / "src" / "app.py").unlink()
    s = cap(proj)
    assert s.dirty and "deleted file mode" in s.diff
    assert cap(proj).fingerprint == s.fingerprint


def test_unborn_head(tmp_path):
    r = tmp_path / "unborn"
    r.mkdir()
    git_(r, "init", "-q", "-b", "main")
    write(r, {"doodlebug.toml": CFG, "tests/test_a.py": "def test_a(): pass\n"})
    s = cap(r)
    assert s.commit is None and s.base is None and s.against == "head" and s.dirty
    assert "tests/test_a.py" in s.diff
    empty = tmp_path / "empty"
    empty.mkdir()
    git_(empty, "init", "-q")
    s2 = runstate.capture(open_(empty), config_mod.Config(), results_rel=REL)
    assert s2.dirty is False and s2.fingerprint == git.empty_tree(open_(empty))


def test_bare_repository_is_a_usage_error(proj, tmp_path):
    import subprocess

    bare = tmp_path / "b.git"
    subprocess.run(["git", "clone", "-q", "--bare", str(proj), str(bare)], check=True)
    with pytest.raises(UsageError, match="bare"):
        runstate.capture(open_(bare), config_mod.Config(), results_rel=None)
    s = runstate.for_commit(open_(bare), config_mod.Config(), "HEAD")
    assert s.captured == "commit" and s.dirty is False


def test_deadline_is_one_for_the_whole_sequence(proj):
    with pytest.raises(GitError, match="timed out"):
        cap(proj, timeout=1e-9)


def test_refingerprint_equals_capture_and_honours_exclusions(proj):
    write(proj, {"src/app.py": "x = 2\n", "report.xml": "<x/>", "extra/log.txt": "z"})
    s = cap(proj, artifacts=["report.xml"])
    again = runstate.refingerprint(open_(proj), REL, artifacts=["report.xml"])
    assert again == s.fingerprint
    assert runstate.refingerprint(open_(proj), REL) != s.fingerprint  # report.xml counts then


def test_linked_worktree_captures_its_own_index(proj, tmp_path):
    wt = tmp_path / "wt"
    git_(proj, "worktree", "add", "-q", "-b", "other", str(wt))
    write(wt, {"src/app.py": "x = 3\n"})
    s = runstate.capture(open_(wt), cfg_of(wt), results_rel=REL)
    assert s.dirty and "+x = 3" in s.diff
    assert cap(proj).dirty is False  # the main worktree is untouched


# --- the odd files ------------------------------------------------------------------------------
def test_symlink_is_its_link_text_and_never_followed(proj, tmp_path):
    outside = tmp_path / "outside.txt"
    outside.write_text("TOPSECRET-CONTENT-OF-THE-OTHER-FILE\n")
    (proj / "ln").symlink_to(outside)
    (proj / "dangling").symlink_to("no/such/file")
    s = cap(proj)
    assert "TOPSECRET" not in s.diff
    assert str(outside) in s.diff and "new file mode 120000" in s.diff
    assert "no/such/file" in s.diff
    assert cap(proj).fingerprint == s.fingerprint


def test_a_retargeted_tracked_symlink_changes_the_fingerprint(tmp_path):
    r = make_repo(tmp_path, "lnrepo")
    (r / "lnk").symlink_to("src/app.py")
    git_(r, "add", "-A")
    git_(r, "commit", "-q", "-m", "link")
    clean = cap(r)
    assert clean.dirty is False
    (r / "lnk").unlink()
    (r / "lnk").symlink_to("tests/test_a.py")
    s = cap(r)
    assert s.dirty and "+tests/test_a.py" in s.diff and "-src/app.py" in s.diff


def test_a_file_swapped_for_a_symlink_stores_a_diff(proj):
    (proj / "src" / "app.py").unlink()
    (proj / "src" / "app.py").symlink_to("../tests/test_a.py")
    s = cap(proj)
    assert s.dirty and s.diff is not None
    assert "deleted file mode 100644" in s.diff and "new file mode 120000" in s.diff
    assert s.files == 1


def test_a_fifo_is_skipped_and_does_not_block(proj):
    os.mkfifo(proj / "pipe.fifo")  # git does not list an untracked FIFO at all
    os.unlink(proj / "src" / "app.py")
    os.mkfifo(proj / "src" / "app.py")  # a tracked file replaced by one
    s = cap(proj, timeout=30)
    assert s.dirty is False  # the tracked entry is left as it was
    assert any("not regular files" in n for n in s.notes)


def test_a_conflicted_merge_is_captured(tmp_path):
    r = make_repo(tmp_path, "conf")
    git_(r, "checkout", "-q", "-b", "side")
    commit_(r, {"src/app.py": "x = side\n"})
    git_(r, "checkout", "-q", "main")
    commit_(r, {"src/app.py": "x = main\n"})
    git_(r, "merge", "side", check=False)
    assert "UU" in git_(r, "status", "--porcelain")
    s = cap(r)
    assert s.dirty and "<<<<<<<" in s.diff
    assert cap(r).fingerprint == s.fingerprint
    (r / "src" / "app.py").unlink()  # an unmerged path that is now deleted
    gone = cap(r)
    assert gone.dirty and "deleted file mode" in gone.diff


def test_a_path_with_a_newline_is_skipped_with_a_note(proj):
    (proj / "odd\nname.txt").write_text("x")
    s = cap(proj)
    assert s.dirty is False and any("newline" in n for n in s.notes)


def test_a_path_that_starts_with_a_quote_and_one_with_spaces_are_hashed(proj):
    write(proj, {'"quoted".txt': "q\n", "with space.txt": "s\n"})
    s = cap(proj)
    assert 'b/"quoted".txt' in s.diff.replace('\\"', '"')
    assert "with space.txt" in s.diff
    assert s.files == 2


def test_a_big_untracked_file_is_fingerprinted_but_never_stored(proj, monkeypatch):
    sizes = []
    original = runstate._Scratch.close

    def spy(self):
        total = sum(f.stat().st_size for f in Path(self._tmp.name).rglob("*") if f.is_file())
        sizes.append(total)
        original(self)

    monkeypatch.setattr(runstate._Scratch, "close", spy)
    base = cap(proj).fingerprint
    (proj / "big.bin").write_bytes(b"\x01" * (9 * 1024 * 1024))
    s = cap(proj)
    assert s.fingerprint != base and s.dirty
    assert s.withheld == 1 and s.diff is None
    assert sizes[-1] < 1024 * 1024  # nothing of the 9 MB landed in the temporary store


# --- .git is not written (F8) -------------------------------------------------------------------
def _dirty_up(r):
    write(
        r,
        {
            "src/app.py": "x = 2\n",
            "tests/test_new.py": "def test_new():\n    assert 0\n",
            ".env": "A=1\n",
            "ignored.txt": "i",
            f"{REL}/seed.json": "{}",
        },
    )


def _sequence(r, tmp_path, capsys):
    st = tmp_path / "seq-state.json"
    code, _ = cli_run(capsys, "begin", "--out-state", st, "--repo", r)
    assert code == 0
    j = junit_file(tmp_path, passing=("tests/test_a.py",))
    code, d = cli_run(capsys, "record", j, "--state", st, "--key", "pr:1", "--run-id", "1",
                      "--repo", r)  # fmt: skip
    assert code == 0 and d["written"] and d["state"]["captured"] == "begin"
    return d


def _check_untouched(r, tmp_path, capsys, *extra_dirs):
    gitdirs = [Path(git_(r, "rev-parse", "--path-format=absolute", "--git-common-dir").strip())]
    gitdirs += list(extra_dirs)
    before = snapshot(*gitdirs)
    d = _sequence(r, tmp_path, capsys)
    assert snapshot(*gitdirs) == before
    return d


def test_git_dir_is_untouched_with_a_split_index_past_20_percent(tmp_path, capsys):
    files = {"doodlebug.toml": CFG, "tests/test_a.py": "def test_a(): pass\n"}
    files |= {f"src/f{i}.py": f"v = {i}\n" for i in range(10)}
    r = make_repo(tmp_path, "split", files)
    git_(r, "config", "core.splitIndex", "true")
    git_(r, "update-index", "--split-index")
    for i in range(6):
        write(r, {f"src/f{i}.py": f"v = {i + 100}\n"})
    write(r, {"tests/test_new.py": "def test_new(): assert 0\n"})
    assert list((r / ".git").glob("sharedindex.*"))
    _check_untouched(r, tmp_path, capsys)
    assert len(list((r / ".git").glob("sharedindex.*"))) == 1


def test_git_dir_is_untouched_with_index_extensions(proj, tmp_path, capsys):
    write(proj, {"src/b.py": "b = 1\n", "src/c.py": "c = 1\n"})
    git_(proj, "add", "-A")
    git_(proj, "commit", "-q", "-m", "more")
    git_(proj, "config", "core.untrackedCache", "true")
    git_(proj, "update-index", "--untracked-cache")
    git_(proj, "update-index", "--assume-unchanged", "src/b.py")
    git_(proj, "update-index", "--skip-worktree", "src/c.py")
    git_(proj, "status")  # writes the cache into the index
    _dirty_up(proj)
    _check_untouched(proj, tmp_path, capsys)


def test_git_dir_is_untouched_in_a_linked_worktree(proj, tmp_path, capsys):
    wt = tmp_path / "wt"
    git_(proj, "worktree", "add", "-q", "-b", "other", str(wt))
    _dirty_up(wt)
    d = _check_untouched(wt, tmp_path, capsys)
    assert d["change"]["files"] == 2 and d["change"]["withheld"] == 1


def test_git_dir_is_untouched_with_alternates(proj, tmp_path, capsys):
    import subprocess

    clone = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", "--shared", str(proj), str(clone)], check=True)
    git_(clone, "config", "gc.auto", "0")
    assert (clone / ".git" / "objects" / "info" / "alternates").is_file()
    _dirty_up(clone)
    d = _check_untouched(clone, tmp_path, capsys, proj / ".git")
    assert d["change"]["files"] == 2


def test_no_configured_command_runs(proj, tmp_path, capsys):
    marker = tmp_path / "ran"
    scripts = {}
    for name in ("fsmonitor", "external", "textconv", "clean", "smudge", "process"):
        script = tmp_path / f"{name}.sh"
        script.write_text(
            f'#!/bin/sh\necho {name} $(tr "\\\\0" " " < /proc/$PPID/cmdline) >> {marker}\ncat\n'
        )
        script.chmod(0o755)
        scripts[name] = str(script)
    (proj / ".gitattributes").write_text("*.py diff=hooked filter=hooked\n")
    git_(proj, "add", "-A")
    git_(proj, "commit", "-q", "-m", "attrs")
    for k, v in (
        ("core.fsmonitor", scripts["fsmonitor"]),
        ("diff.external", scripts["external"]),
        ("diff.hooked.textconv", scripts["textconv"]),
        ("filter.hooked.clean", scripts["clean"]),
        ("filter.hooked.smudge", scripts["smudge"]),
        ("filter.hooked.process", scripts["process"]),
        ("core.hooksPath", str(tmp_path / "hooks")),
    ):
        git_(proj, "config", k, v)
    _dirty_up(proj)
    write(proj, {"src/new_mod.py": "z = 1\n"})
    d = _sequence(proj, tmp_path, capsys)
    assert d["change"]["files"] >= 2
    assert not marker.exists(), marker.read_text()


# --- the change: withholding, order and the cap -------------------------------------------------
@pytest.mark.parametrize(
    "name",
    [
        ".env", ".env.local", "a/.ENV", "server.pem", "x/tls.KEY", "a.p12", "a.pfx", "a.jks",
        "a.keystore", "vault.kdbx", "id_rsa", "id_rsa.pub", "id_ed25519", "my_credentials.json",
        "app-secrets.yml", "Secret.txt", ".npmrc", ".netrc", ".pgpass", ".htpasswd",
        ".git-credentials", "prod.tfvars", "terraform.tfstate", "terraform.tfstate.backup",
        ".ssh/config", "home/.aws/config", "x/.gnupg/pubring.kbx",
        ".pypirc", ".dockercfg", ".vault-token", "a/AuthKey.p8", "a.gpg", "sig.asc",
        "client.ovpn", "deploy/kubeconfig", "prod.tfstate",
    ],
)  # fmt: skip
def test_deny_list_matches(name):
    assert runstate.denied(name)


@pytest.mark.parametrize(
    "name", ["src/app.py", "environment.py", "keys.py", "id.py", "tests/test_a.py", "ssh/config"]
)
def test_deny_list_near_misses(name):
    assert not runstate.denied(name)


HITS = [
    "-----BEGIN " + "RSA PRIVATE KEY-----",
    "-----BEGIN " + "PRIVATE KEY-----",
    "k = " + AKIA,
    "k = ASIA" + "ABCDEFGH12345678",
    GHP,
    "github_pat_" + "a1" * 11,
    "glpat-" + "a1" * 10,
    "AI" + "za" + "A1" * 17 + "B",
    "sk_" + "live_" + "a1" * 8,
    "rk_" + "live_" + "a1" * 8,
    "sk-" + "a1" * 10,
    "xox" + "b-" + "1234567890",
    "eyJ" + "a" * 12 + ".eyJ" + "b" * 12 + ".sig",
    "url = 'postgres://user:" + "pw" + "@db.example'",
    "Authorization: Bearer " + "a" * 20,
    "Account" + "Key=" + "abc",
    'api_key = "' + "abc123" * 3 + '"',
    "password: " + "abcd1234efgh5678",
    'SECRET_TOKEN="' + "Zz9" * 6 + '"',
    "db_" + "passwd = " + "Ab1" * 6,
    "private_key: '" + "q1" * 9 + "'",
]
NEAR_MISSES = [
    'tokenizer = "bert-base-uncased"',
    "token_count = 'abcdefghij'",
    'SECRET_NAME = "my-secret-name-here"',
    "password == 'x'",
    "ghp_short",
    "sk-short",
    "task-list-with-a-rather-long-name-here",
    "AKIA" + "ABCDEFGH1234567",
    'password = "abcdefghijklmnopqrst"',
    'password = "short1"',
    "see https://example.com/a:b and git@github.com:org/repo.git",
    "Authorization: Bearer short",
    "xox" + "b-short",
    "def password_hint(): return 'type your password'",
    "-----BEGIN " + "CERTIFICATE-----",
]


@pytest.mark.parametrize("line", HITS)
def test_secret_patterns_hit(line):
    assert runstate.has_secret(f"+{line}\n")


@pytest.mark.parametrize("line", NEAR_MISSES)
def test_secret_patterns_near_misses(line):
    assert not runstate.has_secret(f"+{line}\n")


def test_every_line_of_a_section_is_scanned_not_only_added_lines(proj):
    write(proj, {"src/app.py": f"x = 1\nkey = '{AKIA}'\n"})
    git_(proj, "add", "-A")
    git_(proj, "commit", "-q", "-m", "oops")
    write(proj, {"src/app.py": f"x = 2\nkey = '{AKIA}'\n"})  # the key is only context now
    s = cap(proj)
    assert s.diff is None and s.withheld == 1


def test_withheld_files_are_kept_out_and_never_named(proj, tmp_path, capsys):
    write(proj, {"src/conf.py": "val = 1\n", "src/ok.py": "fine = 1\n"})
    commit_(proj, {})
    write(
        proj,
        {
            "src/app.py": f"x = 1\nkey = '{AKIA}'\n",
            "src/conf.py": f'{PW} = "{"Hunter2" * 3}"\n',
            "conf/my_secret_notes.txt": "notes\n",
            ".env": "A=1\n",
            "blob_big_one.txt": "y" * 70000,
            "src/ok.py": "fine = 2\n",
        },
    )
    s = cap(proj, max_scan=50000)  # a small limit, so the 70 KB file is over it
    assert s.withheld == 5 and s.files == 1
    assert s.withheld_by == {"name": 2, "size": 1, "secret": 2}
    assert s.withheld_kinds == {"test": 0, "source": 2, "other": 3}
    assert "fine = 2" in s.diff
    names = ("src/app.py", "src/conf.py", "my_secret_notes", ".env", "blob_big_one")
    assert not any(n in s.diff for n in names)
    assert not any(n in s.manifest for n in names)
    assert "src/ok.py" in s.manifest
    # the same file under the real limit is no longer withheld: it is truncated, not named away
    again = cap(proj)
    assert again.withheld == 4 and again.withheld_by["size"] == 0
    entry = _manifest(again)["blob_big_one.txt"]  # one 70 KB line: it cannot be divided, so cut
    assert entry["kept"] in ("truncated", "cut") and again.cut >= 1
    st = tmp_path / "w.json"
    runstate.write_state(st, s)
    code, d = cli_run(capsys, "record", junit_file(tmp_path), "--state", st, "--key", "pr:3",
                      "--run-id", "3", "--repo", proj)  # fmt: skip
    assert code == 0 and d["change"]["withheld"] == 5
    everything = st.read_text() + Path(d["path"]).read_text()
    everything += next((proj / REL / "changes").iterdir()).read_text()
    assert not any(n in everything for n in names)  # the state file, the record and the diff


def test_source_fills_first_and_the_test_reserve_keeps_a_test_file(proj):
    write(
        proj,
        {
            "src/z_code.py": "z = 1\n" + "# pad\n" * 3000,
            "src/a_code.py": "a = 1\n" + "# pad\n" * 3000,
            "tests/test_b.py": "def test_b(): pass\n" + "# pad\n" * 3000,
            "tests/test_c.py": "def test_c(): pass\n" + "# pad\n" * 3000,
            "src/m_code.py": "m = 1\n" + "# pad\n" * 3000,
        },
    )
    s = cap(proj)
    order = [
        line[len("diff --git a/") :].split(" ")[0]
        for line in s.diff.splitlines()
        if line.startswith("diff --git")
    ]
    assert order[:3] == ["src/a_code.py", "src/m_code.py", "src/z_code.py"]
    assert s.bytes <= 64 * 1024 and len(s.diff.encode()) == s.bytes
    assert {"tests/test_b.py", "tests/test_c.py"} & set(order)  # the reserve keeps a test file
    assert s.fill == "tiers-shares/1" and s.truncated >= 1


def test_tier_order_when_everything_fits(proj):
    write(
        proj,
        {"src/z.py": "z = 1\n", "tests/test_a.py": "def test_a(): assert 0\n", "notes.md": "hi\n"},
    )
    order = [
        line.split(" ")[2][2:]
        for line in cap(proj).diff.splitlines()
        if line.startswith("diff --git")
    ]
    assert order == ["src/z.py", "tests/test_a.py", "notes.md"]


def test_an_empty_diff_is_none(proj):
    s = cap(proj)
    assert (s.diff, s.diff_hash, s.bytes, s.files) == (None, None, 0, 0)


# --- the state file -----------------------------------------------------------------------------
def test_state_file_round_trip(proj, tmp_path):
    write(proj, {"src/app.py": "x = 2\n"})
    s = cap(proj)
    path = runstate.write_state(tmp_path / "s.json", s)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    back, why = runstate.read_state(path)
    assert why is None and back == s
    assert back.manifest and back.fill == "tiers-shares/1" and back.target_source is None
    t = runstate.write_state(tmp_path / "t.json", cap(proj, target="main"))
    assert runstate.read_state(t)[0].target_source == "flag"
    assert runstate.write_state(tmp_path / "s.json", s) == path  # atomic replace


def _doc(path):
    return json.loads(Path(path).read_text())


def _write_doc(path, doc):
    Path(path).write_text(json.dumps(doc))


def _set_manifest(doc, text):
    doc["change"]["manifest"] = text
    doc["change"]["manifest_hash"] = hashlib.sha256(text.encode("utf-8")).hexdigest()


def _remanifest(doc, edit):
    m = json.loads(doc["change"]["manifest"])
    edit(m)
    text = json.dumps(m, sort_keys=True, ensure_ascii=True, separators=(",", ":")) + "\n"
    _set_manifest(doc, text)


def test_tampered_state_files_are_refused(proj, tmp_path):
    write(proj, {"src/app.py": "x = 2\n"})
    path = runstate.write_state(tmp_path / "s.json", cap(proj))
    good = _doc(path)

    def tampered(edit):
        doc = json.loads(json.dumps(good))
        edit(doc)
        p = tmp_path / "t.json"
        _write_doc(p, doc)
        return runstate.read_state(p)

    state, why = tampered(lambda d: d["change"].update(diff=d["change"]["diff"] + "+evil\n"))
    assert state is None and "hash" in why
    for edit, text in (
        (lambda d: d.update(extra=1), "unknown keys"),
        (lambda d: d.update(schema="doodlebug.runstate/1"), "not a doodlebug.runstate/2 file"),
        (lambda d: d.update(schema="doodlebug.runstate/3"), "not a"),
        (lambda d: d.update(target_source="flag"), "target_source"),
        (lambda d: d.pop("target_source"), "unknown keys"),
        (lambda d: d["change"].pop("manifest"), "bad `change`"),
        (lambda d: d["change"].update(manifest=None), "without its manifest"),
        (lambda d: d["change"].update(manifest_hash=None), "without its manifest"),
        (lambda d: d["change"].update(manifest_hash="0" * 64), "does not match its hash"),
        (lambda d: d["change"].update(manifest=d["change"]["manifest"] + " "), "hash"),
        (lambda d: d["change"].update(fill="path-order/1"), "fill"),
        (lambda d: d["change"].update(fill=None), "fill"),
        (lambda d: d["change"].update(truncated=1), "`truncated` does not match"),
        (lambda d: d["change"].update(truncated=-1), "truncated"),
        (lambda d: d["change"].update(withheld_by=None), "withheld_by"),
        (lambda d: d["change"]["withheld_by"].update(extra=0), "withheld_by"),
        (lambda d: d["change"]["withheld_by"].update(name=1), "does not sum"),
        (lambda d: d["change"]["withheld_by"].update(name=True), "withheld_by"),
        (lambda d: d["change"]["withheld_kinds"].update(source=-1), "withheld_kinds"),
        (lambda d: d["change"]["withheld_kinds"].pop("test"), "withheld_kinds"),
        (lambda d: d["change"]["withheld_kinds"].update(test=2), "does not sum"),
        (lambda d: d["change"].update(cut=3), "counts do not match"),
        (lambda d: _remanifest(d, lambda m: m.update(unlisted=4)), "counts do not match"),
        (lambda d: _remanifest(d, lambda m: m.update(diff="0" * 64)), "different diff"),
        (lambda d: _remanifest(d, lambda m: m.update(fill="x")), "wrong fill"),
        (lambda d: _remanifest(d, lambda m: m.update(entries=[])), "does not match the diff"),
        (lambda d: _remanifest(d, lambda m: m["entries"][0].update(path=".env")), "not allowed"),
        (
            lambda d: _remanifest(d, lambda m: m["entries"][0].update(path="AKIA" + "A" * 16)),
            "not allowed",
        ),
        (lambda d: _remanifest(d, lambda m: m["entries"][0].update(path="../x")), "path"),
        (
            lambda d: _remanifest(
                d, lambda m: m["entries"][0].update(kept="truncated", kept_lines=1)
            ),
            "`truncated` does not match",
        ),
        (
            lambda d: _remanifest(d, lambda m: m["entries"].append(m["entries"][0])),
            "strictly after",
        ),
        (lambda d: _remanifest(d, lambda m: m["entries"][0].update(kept="cut")), "does not match"),
        (lambda d: _set_manifest(d, " " * (change.MAX_MANIFEST + 1)), "over the size cap"),
        (lambda d: _set_manifest(d, "caf\u00e9"), "not ASCII"),
        (lambda d: _set_manifest(d, "not json"), "refused"),
        (
            lambda d: d["change"].update(diff=None, hash=None, bytes=0, files=0),
            "an empty change has a manifest",
        ),
        (lambda d: d.update(fingerprint="zz"), "fingerprint"),
        (lambda d: d["tests"].update({"../x": {"expensive": True, "members": ["a"]}}), "relative"),
        (lambda d: d["tests"].update({"/abs": {"expensive": True, "members": ["a"]}}), "relative"),
        (lambda d: d["change"].update(files=9), "files"),
        (lambda d: d["change"].update(bytes=3), "bytes"),
        (lambda d: d.update(dirty="yes"), "dirty"),
        (lambda d: d.update(created="yesterday"), "created"),
        (lambda d: d.update(captured="maybe"), "captured"),
    ):
        state, why = tampered(edit)
        assert state is None and text in why, (text, why)
    # a state with a target needs a source, and only one of the three
    withtarget = _doc(runstate.write_state(tmp_path / "w.json", cap(proj, target="main")))
    assert withtarget["target_source"] == "flag"
    for value in (None, "guess", 1):
        doc = json.loads(json.dumps(withtarget))
        doc["target_source"] = value
        _write_doc(tmp_path / "t.json", doc)
        state, why = runstate.read_state(tmp_path / "t.json")
        assert state is None and "target_source" in why
    for value in ("config", "inferred"):
        doc = json.loads(json.dumps(withtarget))
        doc["target_source"] = value
        _write_doc(tmp_path / "t.json", doc)
        assert runstate.read_state(tmp_path / "t.json")[0].target_source == value


def test_bad_state_files_never_raise(tmp_path):
    p = tmp_path / "s.json"
    assert runstate.read_state(tmp_path / "missing")[0] is None
    for data in (b"", b"[", b"\xff\xfe", b'{"a": NaN}', b'{"a":1,"a":2}', b"[" * 100000, b"3"):
        p.write_bytes(data)
        state, why = runstate.read_state(p)
        assert state is None and why
    p.write_bytes(b" " * (runstate.MAX_STATE_BYTES + 1))
    assert "larger" in runstate.read_state(p)[1]
    fifo = tmp_path / "f"
    os.mkfifo(fifo)
    assert "regular" in runstate.read_state(fifo)[1]  # opens without blocking
    assert runstate.read_state(tmp_path)[0] is None  # a directory


def test_writing_refuses_inside_the_tree_the_results_directory_symlinks_and_oversize(
    proj, tmp_path
):
    s = cap(proj)
    forbid = [proj, proj / REL]
    for bad in (proj / "s.json", proj / "sub" / "s.json", proj / REL / "s.json"):
        with pytest.raises(UsageError, match="outside"):
            runstate.write_state(bad, s, forbid=forbid)
    link = tmp_path / "link.json"
    link.symlink_to(tmp_path / "target.json")
    with pytest.raises(UsageError, match="symlink"):
        runstate.write_state(link, s, forbid=forbid)
    with pytest.raises(UsageError, match="outside"):
        runstate.write_state(tmp_path / "up" / ".." / "proj" / "s.json", s, forbid=forbid)
    huge = replace(s, notes=tuple("n" * 400 for _ in range(1)), tests={
        f"tests/t{i}.py": {"expensive": False, "members": [f"tests/t{i}.py"]} for i in range(120000)
    })  # fmt: skip
    with pytest.raises(UsageError, match="reads at most"):
        runstate.write_state(tmp_path / "huge.json", huge)
    assert not (tmp_path / "huge.json").exists()


def test_check_state_guards(proj, tmp_path):
    s = cap(proj)
    repo = open_(proj)
    created = datetime.strptime(s.created, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    assert runstate.check_state(repo, s)[0] == s
    late = runstate.check_state(repo, s, now=lambda: created + timedelta(hours=25))
    assert late[0] is None and "24 hours" in late[1][0]
    early = runstate.check_state(repo, s, now=lambda: created - timedelta(hours=1))
    assert early[0] is None and "future" in early[1][0]
    other = make_repo(tmp_path, "other")
    st, notes = runstate.check_state(open_(other), s)
    assert st is None and "another repository" in notes[0]
    gone = replace(s, commit="1" * 40)
    assert "not in this repository" in runstate.check_state(repo, gone)[1][0]
    unknown_base = replace(s, base="2" * 40)
    assert "base is not in this repository" in runstate.check_state(repo, unknown_base)[1][0]


def test_record_cli_complete_label_and_selection(proj, tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.delenv("DOODLEBUG_RUN_LABEL", raising=False)
    j = junit_file(tmp_path, passing=("tests/test_a.py",))
    argv = ["record", j, "--key", "pr:1", "--repo", proj, "--out", tmp_path / "out"]
    code, d = cli_run(capsys, *argv, "--run-id", "1", "--complete", "--label", "bad label")
    assert code == 0 and any("label was dropped" in n for n in d["notes"])
    rec = results.read(d["path"])
    assert rec.attempts[0].ran.complete is True
    assert rec.run.label is None and rec.run.selection is None
    code, d = cli_run(capsys, *argv, "--run-id", "2", "--label", "runner", "--selection=-k")
    rec = results.read(d["path"])
    assert rec.attempts[0].ran.complete is None
    assert (rec.run.label, rec.run.selection) == ("runner", ("-k",))


def _forge(s, extra_diff, extra_entries, unlisted_extra=0, drop_original=False):
    """A consistent state (diff, manifest, counts) that also carries `extra_diff`'s files."""
    base = "" if drop_original else s.diff
    text = base + extra_diff
    raw = text.encode()
    h = hashlib.sha256(raw).hexdigest()
    old = change.parse_manifest(s.manifest.encode(), s.diff_hash, lambda p: True)
    entries = [*(() if drop_original else old.entries), *extra_entries]
    mbytes = change.manifest_bytes(entries, h, unlisted_extra=unlisted_extra)
    return replace(
        s,
        diff=text,
        diff_hash=h,
        bytes=len(raw),
        files=s.files * (not drop_original) + len(extra_entries),
        manifest=mbytes.decode(),
        manifest_hash=hashlib.sha256(mbytes).hexdigest(),
    )


EVIL = (
    "diff --git a/my secret notes.txt b/my secret notes.txt\n"
    "new file mode 100644\nindex 0000000..e69de29\n--- /dev/null\n+++ b/my secret notes.txt\n"
    "@@ -0,0 +1 @@\n+hello\n"
)
LEAKY = (
    "diff --git a/conf.txt b/conf.txt\n"
    "new file mode 100644\nindex 0000000..e69de29\n--- /dev/null\n+++ b/conf.txt\n"
    "@@ -0,0 +1 @@\n+" + "AKIA" + "A" * 16 + "\n"
)


def test_a_file_withheld_only_at_record_time_is_dropped_from_a_tampered_state(proj):
    write(
        proj, {"src/app.py": "x = 2\n", "my notes.txt": "a note\n", "dir with space/id_rsa": "k\n"}
    )
    s = cap(proj)
    assert s.files == 2 and s.withheld == 1  # id_rsa is denied at capture
    # a hand-edited state that carries a denied file with a space in its name, and a manifest
    # that lists it, with 3 files already unlisted
    entry = change.Entry("my secret notes.txt", "A", "other", "uncommitted", 1, 0, "whole")
    forged = _forge(s, EVIL, [entry], unlisted_extra=3)
    leak = _forge(s, LEAKY, [change.Entry("conf.txt", "A", "other", "uncommitted", 1, 0, "whole")])
    both = _forge(leak, EVIL, [entry])
    back, notes = runstate.check_state(open_(proj), forged)
    assert back is not None and "my secret notes" not in back.diff
    assert back.withheld == s.withheld + 1 and back.files == s.files
    assert any("withheld at record" in n for n in notes)
    assert back.withheld_by["name"] == s.withheld_by["name"] + 1
    assert back.withheld_kinds["other"] == s.withheld_kinds["other"] + 1
    assert sum(back.withheld_by.values()) == back.withheld == sum(back.withheld_kinds.values())
    # the manifest names the new diff, drops the entry and keeps the unlisted count
    m = change.parse_manifest(back.manifest.encode(), back.diff_hash, lambda p: True)
    assert [e.path for e in m.entries] == sorted(_manifest(s)) and m.unlisted == 3
    assert back.manifest_hash == hashlib.sha256(back.manifest.encode()).hexdigest()
    assert back.diff_hash == hashlib.sha256(back.diff.encode()).hexdigest() != forged.diff_hash
    assert back.bytes == len(back.diff.encode()) and back.truncated == 0
    # a secret in the content is dropped with reason `secret`
    got, _ = runstate.check_state(open_(proj), leak)
    assert got.withheld_by["secret"] == s.withheld_by["secret"] + 1 and "conf.txt" not in got.diff
    assert "conf.txt" not in got.manifest and got.files == s.files
    twice, _ = runstate.check_state(open_(proj), both)
    assert twice.withheld == s.withheld + 2 and twice.diff == s.diff
    # nothing left kept: the diff and the manifest both go, the cut count stays
    only = _forge(s, EVIL, [entry], drop_original=True)
    only = replace(only, cut=2, truncated=0)
    gone, _ = runstate.check_state(open_(proj), only)
    assert (gone.diff, gone.diff_hash, gone.manifest, gone.manifest_hash, gone.fill) == (None,) * 5
    assert (gone.bytes, gone.files, gone.truncated, gone.cut) == (0, 0, 0, 2)
    assert gone.withheld == s.withheld + 1
    # a manifest that does not match the diff, or is missing, is not trusted
    assert runstate.check_state(open_(proj), replace(forged, manifest=None))[0] is None
    stale = replace(forged, manifest=s.manifest, manifest_hash=s.manifest_hash)
    assert runstate.check_state(open_(proj), stale)[0] is None
    unparseable = replace(forged, diff="diff --git nonsense\n", files=1)
    assert runstate.check_state(open_(proj), unparseable)[0] is None
    # an untouched state comes back as it was
    assert runstate.check_state(open_(proj), s)[0] == s


def test_a_header_with_a_quoted_name_parses(proj):
    write(proj, {"sp\tace.txt": "x\n", "uni é.txt": "y\n"})
    s = cap(proj)
    secs = runstate._sections(s.diff)
    assert sorted(p for p, _ in secs) == ["sp\tace.txt", "uni é.txt"]


# --- for_commit (CI) ----------------------------------------------------------------------------
def test_for_commit_diffs_base_to_commit(tmp_path):
    r = make_repo(tmp_path, "ci")
    git_(r, "checkout", "-q", "-b", "feat")
    commit_(r, {"src/new.py": "n = 1\n", "tests/test_n.py": "def test_n(): assert 0\n"})
    repo = open_(r)
    s = runstate.for_commit(repo, cfg_of(r), "HEAD", target="main")
    assert s.captured == "commit" and s.dirty is False and s.against == "base"
    assert s.fingerprint == git.tree_of(repo, "HEAD")
    assert s.base == git_(r, "rev-parse", "main").strip()
    assert [p for p, _ in runstate._sections(s.diff)] == ["src/new.py", "tests/test_n.py"]
    assert "tests/test_n.py" in s.tests
    nobase = runstate.for_commit(repo, cfg_of(r), "HEAD")
    assert nobase.against == "head" and nobase.diff is None
    assert any("no base" in n for n in nobase.notes)


# --- stored changes -----------------------------------------------------------------------------
def test_store_and_read_change(proj, tmp_path):
    write(proj, {"src/app.py": "x = 2\n"})
    s = cap(proj)
    d = tmp_path / "res"
    h, m = runstate.store_change(d, s)
    assert (h, m) == (s.diff_hash, s.manifest_hash)
    assert hashlib.sha256((d / "changes" / f"{h}.diff").read_bytes()).hexdigest() == h
    assert hashlib.sha256((d / "changes" / f"{m}.json").read_bytes()).hexdigest() == m
    assert (d / "changes" / f"{m}.json").stat().st_mode & 0o777 == 0o644
    assert runstate.read_change(d, h) == (s.diff, None)
    man, why = runstate.read_manifest(d, m, h)
    assert why is None and [e.path for e in man.entries] == ["src/app.py"]
    first = (d / "changes" / f"{h}.diff").stat().st_ino
    mfirst = (d / "changes" / f"{m}.json").stat().st_ino
    assert runstate.store_change(d, s) == (h, m)
    assert (d / "changes" / f"{h}.diff").stat().st_ino == first
    assert (d / "changes" / f"{m}.json").stat().st_ino == mfirst  # written only once
    (d / "changes" / f"{h}.diff").write_text("tampered")
    assert runstate.read_change(d, h) == (None, "corrupt")
    assert runstate.store_change(d, s) == (h, m)  # a corrupt diff is replaced, the manifest stays
    assert runstate.read_change(d, h) == (s.diff, None)
    assert (d / "changes" / f"{m}.json").stat().st_ino == mfirst
    (d / "changes" / f"{h}.diff").unlink()
    assert runstate.store_change(d, s) == (h, m) and runstate.read_change(d, h) == (s.diff, None)
    assert runstate.read_change(d, "f" * 64) == (None, "absent")
    assert runstate.read_change(d, "../x") == (None, "absent")
    (d / "changes" / f"{'e' * 64}.diff").mkdir()
    assert runstate.read_change(d, "e" * 64) == (None, "unreadable")
    assert runstate.store_change(d, cap(make_repo(tmp_path, "empty2"))) is None


def test_read_manifest_reasons(proj, tmp_path):
    write(proj, {"src/app.py": "x = 2\n"})
    s = cap(proj)
    d = tmp_path / "res"
    h, m = runstate.store_change(d, s)
    path = d / "changes" / f"{m}.json"
    assert runstate.read_manifest(d, "f" * 64, h) == (None, "absent")
    assert runstate.read_manifest(d, "../x", h) == (None, "absent")
    assert runstate.read_manifest(d, m, "0" * 64) == (None, "corrupt")  # another diff
    path.write_bytes(path.read_bytes() + b" ")
    assert runstate.read_manifest(d, m, h) == (None, "corrupt")  # not its hash
    big = b" " * (change.MAX_MANIFEST + 1)
    other = d / "changes" / f"{hashlib.sha256(big).hexdigest()}.json"
    other.write_bytes(big)
    assert runstate.read_manifest(d, hashlib.sha256(big).hexdigest(), h) == (None, "corrupt")
    junk = b'{"schema": 1}'
    jpath = d / "changes" / f"{hashlib.sha256(junk).hexdigest()}.json"
    jpath.write_bytes(junk)
    assert runstate.read_manifest(d, hashlib.sha256(junk).hexdigest(), h) == (None, "corrupt")
    (d / "changes" / f"{'e' * 64}.json").mkdir()
    assert runstate.read_manifest(d, "e" * 64, h) == (None, "unreadable")


def test_store_change_refuses_half_a_change(proj, tmp_path):
    write(proj, {"src/app.py": "x = 2\n"})
    s = cap(proj)
    d = tmp_path / "res"
    with pytest.raises(UsageError, match="no manifest"):
        runstate.store_change(d, replace(s, manifest=None, manifest_hash=None))
    with pytest.raises(UsageError, match="manifest does not match"):
        runstate.store_change(d, replace(s, manifest_hash="0" * 64))
    assert not (d / "changes").exists()  # nothing was stored


# --- dbug begin and record --state --------------------------------------------------------------
def test_begin_summary_and_refusal_inside_the_tree(proj, tmp_path, capsys):
    write(proj, {"tests/test_new.py": "def test_new(): assert 0\n"})
    code, d, st = begin(capsys, proj, tmp_path)
    assert code == 0 and st.is_file()
    assert set(d) == {"path", "fingerprint", "dirty", "captured", "against", "tests", "change",
                      "seconds", "notes"}  # fmt: skip
    assert d["dirty"] is True and d["tests"] == 2 and d["change"]["files"] == 1
    assert set(d["change"]) == {"bytes", "files", "withheld", "cut", "truncated", "withheld_by",
                                "withheld_kinds", "manifest_bytes"}  # fmt: skip
    assert d["change"]["manifest_bytes"] == len(_doc(st)["change"]["manifest"])
    assert d["change"]["withheld_by"] == {"name": 0, "size": 0, "secret": 0}
    assert d["change"]["withheld_kinds"] == {"test": 0, "source": 0, "other": 0}
    bad = proj / "inside.json"
    code, err = cli_run(capsys, "begin", "--out-state", bad, "--repo", proj)
    assert code == 2 and "outside" in err["error"] and not bad.exists()
    code, err = cli_run(capsys, "begin", "--out-state", proj / REL / "s.json", "--repo", proj)
    assert code == 2


def test_begin_refuses_a_bare_repository(proj, tmp_path, capsys):
    import subprocess

    bare = tmp_path / "b.git"
    subprocess.run(["git", "clone", "-q", "--bare", str(proj), str(bare)], check=True)
    code, err = cli_run(capsys, "begin", "--out-state", tmp_path / "s.json", "--repo", bare)
    assert code == 2 and "bare" in err["error"]


def test_begin_cleans_up_on_a_signal(proj, tmp_path, monkeypatch):
    seen = []
    original = runstate.capture

    def slow(*a, **kw):
        os.kill(os.getpid(), signal.SIGTERM)
        seen.append("not reached")
        return original(*a, **kw)

    monkeypatch.setattr(runstate, "capture", slow)
    before = signal.getsignal(signal.SIGTERM)
    with pytest.raises(SystemExit):
        cli.main(["begin", "--out-state", str(tmp_path / "s.json"), "--repo", str(proj)])
    assert not seen and signal.getsignal(signal.SIGTERM) == before


def test_a_red_first_run_of_a_new_uncommitted_test(proj, tmp_path, capsys):
    write(proj, {"tests/test_new.py": "def test_new():\n    assert 0\n", "src/app.py": "x = 2\n"})
    code, _, st = begin(capsys, proj, tmp_path)
    assert code == 0
    j = junit_file(tmp_path, failing=("tests/test_new.py", "tests/test_a.py"))
    code, d = cli_run(capsys, "record", j, "--state", st, "--key", "pr:5", "--run-id", "1",
                      "--repo", proj)  # fmt: skip
    assert code == 0 and d["mapped"] == 2 and d["unmapped"] == 0
    rec = results.read(d["path"])
    assert {e.id: e.new for e in rec.tests} == {"tests/test_new.py": True, "tests/test_a.py": False}
    assert rec.attempts[0].ran.tier == "all"  # both tests of the state ran
    assert rec.state.captured == "begin" and rec.state.dirty is True
    assert rec.state.changed_during_run is False and rec.state.record_fingerprint is None
    assert not any("after the run" in n for n in d["notes"])
    text, why = runstate.read_change(proj / REL, rec.change.hash)
    assert why is None and "tests/test_new.py" in text
    assert rec.change.files == 2 and rec.change.against == "head"


def test_new_is_decided_against_the_base_with_a_target_and_head_without(tmp_path, capsys):
    r = make_repo(tmp_path, "feat")
    git_(r, "checkout", "-q", "-b", "feat")
    commit_(
        r,
        {
            "tests/test_n.py": "def test_n(): assert 0\n",
            "tests/test_a.py": "def test_a(): pass\n# x\n",
        },
    )
    # a renamed test: its owner path is absent from the reference tree
    git_(r, "mv", "tests/test_a.py", "tests/test_renamed.py")
    j = junit_file(tmp_path, failing=("tests/test_n.py", "tests/test_renamed.py"))
    outs = {}
    for label, extra in (("target", ["--target", "main"]), ("head", [])):
        st = tmp_path / f"{label}.json"
        code, _ = cli_run(capsys, "begin", "--out-state", st, "--repo", r, *extra)
        assert code == 0
        code, d = cli_run(capsys, "record", j, "--state", st, "--key", f"pr:{len(outs) + 1}",
                          "--run-id", "1", "--repo", r, *extra)  # fmt: skip
        assert code == 0
        outs[label] = {e.id: e.new for e in results.read(d["path"]).tests}
        rec = results.read(d["path"])
        assert rec.change.against == ("base" if extra else "head")
    assert outs["target"] == {"tests/test_n.py": True, "tests/test_renamed.py": True}
    assert outs["head"] == {"tests/test_n.py": False, "tests/test_renamed.py": True}
    # tests/test_n.py is committed on feat: absent from main (new), present in HEAD
    # (for head the reference is HEAD's tree, where test_n.py exists).
    # recording without a state file captures at record time, with the same rule
    j = junit_file(tmp_path, failing=("tests/test_n.py",), name="j1.xml")
    res = {}
    for label, extra in (("head", []), ("base", ["--target", "main"])):
        code, d = cli_run(capsys, "record", j, "--key", f"branch:{label}", "--run-id", "1",
                          "--repo", r, *extra)  # fmt: skip
        assert code == 0
        res[label] = results.read(d["path"]).tests[0].new
    assert res == {"head": False, "base": True}


def test_a_new_sibling_next_to_an_existing_owner_is_not_new(tmp_path, capsys):
    toml = 'version = 1\n[[tests]]\npaths = ["tests/*.py"]\nsiblings = [".snap"]\n'
    files = {"doodlebug.toml": toml, "tests/test_a.py": "def test_a(): pass\n"}
    r = make_repo(tmp_path, "sib", files)
    write(r, {"tests/test_a.snap": "snapshot\n"})
    j = junit_file(tmp_path, failing=("tests/test_a.py",))
    code, d = cli_run(capsys, "record", j, "--key", "pr:1", "--run-id", "1", "--repo", r)
    assert results.read(d["path"]).tests[0].new is False


def test_stored_diffs_are_deduplicated_and_named_by_hash(proj, tmp_path, capsys):
    write(proj, {"src/app.py": "x = 2\n"})
    j = junit_file(tmp_path, failing=("tests/test_a.py",))
    hashes = set()
    for run_id in ("1", "2"):
        code, d = cli_run(capsys, "record", j, "--key", "pr:1", "--run-id", run_id,
                          "--repo", proj)  # fmt: skip
        assert code == 0
        hashes.add(results.read(d["path"]).change.hash)
    (h,) = hashes
    files = sorted((proj / REL / "changes").iterdir())
    m = results.read(d["path"]).change.manifest
    assert [f.name for f in files] == sorted([f"{h}.diff", f"{m}.json"])
    for f in files:
        assert hashlib.sha256(f.read_bytes()).hexdigest() == f.name.split(".")[0]


def test_diff_false_stores_nothing(tmp_path, capsys):
    r = make_repo(tmp_path, "nodiff", {"doodlebug.toml": CFG + "[results]\ndiff = false\n",
                                       "tests/test_a.py": "def test_a(): pass\n"})  # fmt: skip
    write(r, {"tests/test_a.py": "def test_a(): assert 0\n"})
    code, d, st = begin(capsys, r, tmp_path)
    assert d["change"]["files"] == 0
    j = junit_file(tmp_path, failing=("tests/test_a.py",))
    code, d = cli_run(capsys, "record", j, "--state", st, "--key", "pr:1", "--run-id", "1",
                      "--repo", r)  # fmt: skip
    rec = results.read(d["path"])
    assert rec.change is None and d["change"] is None and rec.state.dirty is True
    assert not (r / REL / "changes").exists()
    bad = config_mod.parse
    with pytest.raises(Exception, match="diff"):
        bad("version = 1\n[results]\ndiff = 'yes'\n")


def test_no_state_file_captures_at_record_time_with_a_note(proj, tmp_path, capsys):
    write(proj, {"tests/test_new.py": "def test_new(): assert 0\n"})
    j = junit_file(tmp_path)
    code, d = cli_run(capsys, "record", j, "--key", "pr:1", "--run-id", "1", "--repo", proj)
    assert code == 0 and d["state"]["captured"] == "record"
    assert "the tested state was captured after the run, not before" in d["notes"]
    rec = results.read(d["path"])
    assert rec.tests[0].new is True and rec.state.dirty


@pytest.mark.parametrize("why", ["other", "garbage", "v1"])
def test_a_bad_state_file_falls_back_with_a_note(proj, tmp_path, capsys, why):
    write(proj, {"src/app.py": "x = 2\n"})
    code, _, st = begin(capsys, proj, tmp_path)
    doc = _doc(st)
    if why == "other":
        doc["repo_id"] = "0" * 64
        _write_doc(st, doc)
    elif why == "v1":
        doc["schema"] = "doodlebug.runstate/1"
        _write_doc(st, doc)
    else:
        st.write_text("not json")
    j = junit_file(tmp_path, failing=("tests/test_a.py",))
    code, d = cli_run(capsys, "record", j, "--state", st, "--key", "pr:1", "--run-id", "1",
                      "--repo", proj)  # fmt: skip
    assert code == 0 and d["state"]["captured"] == "record"
    assert any("state file was not used" in n for n in d["notes"])
    assert any("after the run" in n for n in d["notes"])


def test_commit_not_head_without_state_uses_the_commits_tree(tmp_path, capsys):
    r = make_repo(tmp_path, "ci2")
    git_(r, "checkout", "-q", "-b", "feat")
    commit_(r, {"tests/test_n.py": "def test_n(): assert 0\n"})
    feat = git_(r, "rev-parse", "HEAD").strip()
    git_(r, "checkout", "-q", "main")
    write(r, {"scratch.txt": "uncommitted\n"})
    j = junit_file(tmp_path, failing=("tests/test_n.py",))
    code, d = cli_run(capsys, "record", j, "--commit", feat, "--target", "main", "--run-id", "1",
                      "--repo", r)  # fmt: skip
    assert code == 0 and d["state"]["captured"] == "commit" and d["state"]["dirty"] is False
    rec = results.read(d["path"])
    assert rec.state.fingerprint == git_(r, "rev-parse", f"{feat}^{{tree}}").strip()
    assert rec.key == {"commit": feat} and rec.tests[0].new is True and rec.change.files == 1
    text, _ = runstate.read_change(r / REL, rec.change.hash)
    assert "tests/test_n.py" in text and "scratch.txt" not in text


def test_an_explicit_commit_or_target_that_disagrees_refuses_the_state(proj, tmp_path, capsys):
    git_(proj, "branch", "feat")
    code, _, st = begin(capsys, proj, tmp_path)
    j = junit_file(tmp_path, failing=("tests/test_a.py",))
    first = git_(proj, "rev-parse", "HEAD").strip()
    commit_(proj, {"src/more.py": "m = 1\n"})
    code, d = cli_run(capsys, "record", j, "--state", st, "--commit", "HEAD", "--key", "pr:1",
                      "--run-id", "1", "--repo", proj)  # fmt: skip
    assert any("another commit" in n for n in d["notes"]) and d["state"]["captured"] == "record"
    code, d = cli_run(capsys, "record", j, "--state", st, "--target", "feat", "--key", "pr:2",
                      "--run-id", "1", "--repo", proj)  # fmt: skip
    assert any("--target differs" in n for n in d["notes"])
    # with no --commit the state stands even though HEAD moved on
    code, d = cli_run(capsys, "record", j, "--state", st, "--key", "pr:3", "--run-id", "1",
                      "--repo", proj)  # fmt: skip
    rec = results.read(d["path"])
    assert rec.commit == first and rec.key == {"pr": 3} and rec.state.captured == "begin"
    # and its default key is a commit key, since the state's commit is not HEAD
    code, d = cli_run(capsys, "record", j, "--state", st, "--run-id", "9", "--repo", proj)
    assert results.read(d["path"]).key == {"commit": first}


def test_a_change_during_the_run_keeps_both_fingerprints_and_the_begin_time_mapping(
    proj, tmp_path, capsys
):
    write(proj, {"tests/test_gone.py": "def test_gone(): assert 0\n"})
    code, _, st = begin(capsys, proj, tmp_path)
    begin_fp = _doc(st)["fingerprint"]
    (proj / "tests" / "test_gone.py").unlink()  # deleted after begin: it still maps
    write(proj, {"src/app.py": "x = 77\n"})
    j = junit_file(tmp_path, failing=("tests/test_gone.py",))
    code, d = cli_run(capsys, "record", j, "--state", st, "--key", "pr:1", "--run-id", "1",
                      "--repo", proj)  # fmt: skip
    assert code == 0 and d["mapped"] == 1
    rec = results.read(d["path"])
    assert rec.state.changed_during_run is True
    assert rec.state.fingerprint == begin_fp and rec.state.record_fingerprint not in (
        None,
        begin_fp,
    )
    assert rec.tests[0].id == "tests/test_gone.py"
    assert any("changed between begin and record" in n for n in d["notes"])


def test_run_artifacts_are_not_in_the_state_or_the_diff(proj, tmp_path, capsys):
    base = cap(proj).fingerprint
    write(proj, {"junit.xml": "<x/>", "a.junit.xml": "<x/>", ".coverage": "c", "coverage.xml": "c",
                 "run.log": "l", ".pytest_cache/v": "1", "test-results/r.xml": "r"})  # fmt: skip
    s = cap(proj)
    assert s.fingerprint == base and s.diff is None
    write(proj, {"custom-out.xml": "<x/>"})
    assert cap(proj).fingerprint != base
    assert cap(proj, artifacts=["custom-out.xml"]).fingerprint == base
    # written during the run, they are not a change
    write(proj, {"src/app.py": "x = 2\n"})
    j = junit_file(tmp_path, failing=("tests/test_a.py",))
    code, _, st = begin(capsys, proj, tmp_path)
    write(proj, {"test-results/a.xml": "x", "run.log": "more", f"{REL}/earlier.json": "{}"})
    code, d = cli_run(capsys, "record", j, "--state", st, "--key", "pr:1", "--run-id", "1",
                      "--repo", proj)  # fmt: skip
    assert results.read(d["path"]).state.changed_during_run is False
    # a junit file inside the repository is left out of the state when begin is told of it
    out = proj / "reports" / "out-1.xml"
    out.parent.mkdir()
    out.write_text(Path(j).read_text())
    code, _, st = begin(capsys, proj, tmp_path, name="s1.json")
    out.write_text(out.read_text() + "\n")  # rewritten by the run
    code, d = cli_run(capsys, "record", out, "--state", st, "--key", "pr:2", "--run-id", "1",
                      "--repo", proj)  # fmt: skip
    # at begin the file was an untracked, not-ignored file: it differs from record time
    assert results.read(d["path"]).state.changed_during_run is True
    code, _, st2 = begin(capsys, proj, tmp_path, "--junit", out, name="s2.json")
    out.write_text(out.read_text() + "\n")
    code, d = cli_run(capsys, "record", out, "--state", st2, "--key", "pr:3", "--run-id", "1",
                      "--repo", proj)  # fmt: skip
    assert results.read(d["path"]).state.changed_during_run is False


def test_a_second_attempt_keeps_the_first_state_and_change(proj, tmp_path, capsys):
    write(proj, {"src/app.py": "x = 2\n"})
    j = junit_file(tmp_path, failing=("tests/test_a.py",))
    code, d1 = cli_run(capsys, "record", j, "--key", "pr:1", "--run-id", "1", "--repo", proj)
    first = results.read(d1["path"])
    write(proj, {"src/app.py": "x = 3\n"})
    j2 = junit_file(tmp_path, failing=(), passing=("tests/test_a.py",), name="j2.xml")
    code, d2 = cli_run(capsys, "record", j2, "--key", "pr:1", "--run-id", "1", "--repo", proj)
    assert d2["attempt"] == 2 and any("different state" in n for n in d2["notes"])
    second = results.read(d2["path"])
    assert second.state == first.state and second.change == first.change
    assert len(list((proj / REL / "changes").iterdir())) == 2  # no orphan diff
    # a no-op leaves nothing new either
    code, d3 = cli_run(capsys, "record", j2, "--key", "pr:1", "--run-id", "1", "--repo", proj)
    assert d3["written"] is False and len(list((proj / REL / "changes").iterdir())) == 2


def test_a_timeout_fails_begin_with_a_clear_error(proj, tmp_path, capsys, monkeypatch):
    def slow(*a, **kw):
        raise GitError("git ls-files timed out")

    monkeypatch.setattr(runstate, "capture", slow)
    code, err = cli_run(capsys, "begin", "--out-state", tmp_path / "s.json", "--repo", proj)
    assert code == 2 and "timed out" in err["error"] and not (tmp_path / "s.json").exists()


# --- the record format, version 1 and rules -----------------------------------------------------
def test_version_1_records_reject_state_change_and_new(proj, tmp_path, capsys):
    j = junit_file(tmp_path, failing=("tests/test_a.py",))
    code, d = cli_run(capsys, "record", j, "--key", "pr:1", "--run-id", "1", "--repo", proj)
    doc = _doc(d["path"])
    v1 = json.loads(json.dumps(doc))
    v1["schema"] = "doodlebug.record/1"
    for a in v1["attempts"]:
        a.pop("ran", None)
        a.pop("fingerprint", None)
        a.pop("changed", None)
    for e in v1["tests"]:
        e.pop("new")
    v1.pop("state")
    v1.pop("change")
    assert results.loads(json.dumps(v1).encode()).version == 1
    for edit in (lambda v: v.update(state=doc["state"]), lambda v: v.update(change=doc["change"]),
                 lambda v: v["tests"][0].update(new=True)):  # fmt: skip
        bad = json.loads(json.dumps(v1))
        edit(bad)
        with pytest.raises(results.RecordError, match="version 1"):
            results.loads(json.dumps(bad).encode())
    # version 2 validation
    for edit, text in (
        (lambda v: v["state"].update(captured="x"), "captured"),
        (lambda v: v["state"].update(fingerprint="zz"), "fingerprint"),
        (lambda v: v["state"].update(changed_during_run=True), "record_fingerprint"),
        (lambda v: v["change"].update(hash="zz"), "hash"),
        (lambda v: v["change"].update(against="x"), "against"),
        (lambda v: v["change"].update(bytes=10**6), "bytes"),
        (lambda v: v["tests"][0].update(new="yes"), "new"),
    ):
        bad = json.loads(json.dumps(doc))
        edit(bad)
        with pytest.raises(results.RecordError, match=text):
            results.loads(json.dumps(bad).encode())
    assert results.dumps(results.read(d["path"])) == Path(d["path"]).read_text()
    # a version 1 record takes no state or change when another attempt is recorded
    d1 = d
    rec = results.read(d1["path"])
    old = replace(rec, version=1, state=None, change=None,
                  tests=tuple(replace(e, new=None) for e in rec.tests))  # fmt: skip
    old = replace(
        old,
        attempts=tuple(replace(a, ran=None, fingerprint=None, changed=False) for a in old.attempts),
    )
    results.write(old, d1["path"])
    write(proj, {"src/app.py": "x = 4\n"})
    j2 = junit_file(tmp_path, failing=("tests/test_a.py",), name="j2.xml")
    code, d2 = cli_run(capsys, "record", j2, "--key", "pr:1", "--run-id", "1", "--repo", proj)
    assert code == 0 and d2["schema"] == "doodlebug.record/1"
    again = results.read(d1["path"])
    assert again.version == 1 and again.state is None and again.change is None
    assert any("takes no state" in n for n in d2["notes"])
    assert not (proj / REL / "changes").exists()


# --- import rules -------------------------------------------------------------------------------
def _imports(mod):
    names = set()
    for node in ast.walk(ast.parse(Path(mod.__file__).read_text())):
        if isinstance(node, ast.Import):
            names |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            names.add(base)
            names |= {f"{base}.{a.name}" for a in node.names}
    return names


def test_runstate_imports_only_git_change_config_discover_and_errors():
    mine = {n for n in _imports(runstate) if n.startswith("doodlebug")}
    assert mine <= {
        "doodlebug",
        "doodlebug.git",
        "doodlebug.change",
        "doodlebug.config",
        "doodlebug.discover",
        "doodlebug.errors",
        "doodlebug.config.Config",
        "doodlebug.discover.discover",
        "doodlebug.errors.GitError",
        "doodlebug.errors.UsageError",
    }, mine
    banned = ("results", "mapping", "engine", "pipeline", "semantic", "cache")
    assert not any(p in banned for n in _imports(runstate) for p in n.split("."))


def test_patch_chunks_cover_every_file(proj, monkeypatch):
    monkeypatch.setattr(runstate, "CHUNK_PATHS", 2)
    write(proj, {f"src/f{i}.py": f"v = {i}\n" for i in range(5)})
    s = cap(proj)
    assert s.files == 5 and s.cut == 0
    assert sorted(p for p, _ in runstate._sections(s.diff)) == [f"src/f{i}.py" for i in range(5)]


def test_too_many_files_store_no_diff(proj, monkeypatch):
    monkeypatch.setattr(runstate, "MAX_DIFF_FILES", 1)
    write(proj, {"src/a.py": "a = 1\n", "src/b.py": "b = 1\n"})
    s = cap(proj)
    assert s.diff is None and s.dirty and any("no diff is stored" in n for n in s.notes)


def test_a_patch_that_does_not_match_the_file_list_stores_nothing(proj, monkeypatch):
    write(proj, {"src/a.py": "a = 1\n", "src/b.py": "b = 1\n"})
    real = runstate._sections
    monkeypatch.setattr(runstate, "_sections", lambda text: (real(text) or [])[:-1])
    s = cap(proj)
    assert s.diff is None and any("did not match" in n for n in s.notes)


def test_mapper_and_universe_from_a_stored_test_set():
    from doodlebug import mapping

    tests = {
        "tests/e2e/test_a.py": {"expensive": True, "members": ["tests/e2e/test_a.py"]},
        "tests/unit/test_a.py": {"expensive": False, "members": ["tests/unit/test_a.py"]},
        "tests/e2e/test_b.py": {"expensive": True, "members": ["tests/e2e/test_b.py", "x/b.snap"]},
    }
    mapper, ambiguous = mapping.mapper_for(tests)
    x = results.Execution(None, "t", "tests/e2e/test_b.py", "failed", None)
    assert mapper(x) == ("tests/e2e/test_b.py", True)
    assert mapper(results.Execution(None, "t", "test_a.py", "failed", None)) == (None, None)
    assert ambiguous() == 1  # test_a.py names two owners
    u = mapping.universe_for(tests)
    assert u["all"] == frozenset(tests)
    assert u["expensive"] == {"tests/e2e/test_a.py", "tests/e2e/test_b.py"}
    assert u["cheap"] == {"tests/unit/test_a.py"}


# --- the change on a branch: recency, run artifacts, the order a reader sees, DD3 ----------------
@pytest.fixture
def branchy(proj):
    """``main`` plus a branch with committed work, then uncommitted edits (one file is in both)."""
    git_(proj, "checkout", "-q", "-b", "feature")
    pad = "# pad\n" * 400
    commit_(
        proj,
        {
            "src/both.py": "b = 1\n" + pad,
            "src/old.py": "o = 1\n",
            "tests/test_c.py": "def test_c():\n    pass\n",
            "committed.md": "# plan\n" + "words\n" * 400,
            "junit.xml": "<testsuites/>",
        },
    )
    write(
        proj,
        {
            "src/both.py": "b = 2\n" + pad,
            "src/new.py": "n = 1\n" + pad,
            "tests/test_u.py": "def test_u():\n    pass\n",
            "fresh.md": "# fresh\n" + "words\n" * 400,
        },
    )
    return proj


def _manifest(s):
    return {e["path"]: e for e in json.loads(s.manifest)["entries"]}


def test_recency_artifacts_and_the_order_a_reader_sees(branchy):
    s = cap(branchy, target="main")
    m = _manifest(s)
    assert "junit.xml" not in m and "junit.xml" not in s.diff  # a committed run artifact
    assert {p: e["recency"] for p, e in m.items()} == {
        "src/both.py": "uncommitted",  # in both lists: uncommitted
        "src/old.py": "committed",
        "src/new.py": "uncommitted",
        "tests/test_c.py": "committed",
        "tests/test_u.py": "uncommitted",
        "committed.md": "committed",
        "fresh.md": "uncommitted",
    }
    assert {p: e["kind"] for p, e in m.items()}["tests/test_u.py"] == "test"
    assert list(m) == sorted(m)  # the manifest is by path
    order = [x.split(" ")[2][2:] for x in s.diff.splitlines() if x.startswith("diff --git")]
    assert order == [
        "src/both.py",
        "src/new.py",
        "src/old.py",
        "tests/test_u.py",
        "tests/test_c.py",
        "committed.md" if "committed.md" in order else "fresh.md",
    ][: len(order)] or order[:5] == [
        "src/both.py", "src/new.py", "src/old.py", "tests/test_u.py", "tests/test_c.py",
    ]  # fmt: skip
    assert s.manifest_hash == hashlib.sha256(s.manifest.encode()).hexdigest()
    assert json.loads(s.manifest)["diff"] == s.diff_hash
    # a small cap: the source and the reserved test come first, the prose is what is cut
    small = cap(branchy, target="main", cap=6000)
    sm = _manifest(small)
    assert small.bytes <= 6000 and sm["src/both.py"]["kept"] != "cut"
    assert sm["committed.md"]["kept"] == "cut" and sm["fresh.md"]["kept"] == "cut"
    assert small.cut >= 2 and "committed.md" not in small.diff
    # a commit run: nothing is uncommitted, and no second list is read
    c = runstate.for_commit(open_(branchy), cfg_of(branchy), "HEAD", target="main")
    cm = _manifest(c)
    assert {e["recency"] for e in cm.values()} == {"committed"}
    assert "junit.xml" not in cm and "src/old.py" in cm


def test_withholding_by_name_size_and_secret_on_a_branch(branchy, monkeypatch):
    commit_(branchy, {"data/huge_committed.txt": "z" * 120_000})
    write(
        branchy,
        {
            f"src/{AKIA}.py": "k = 1\n",  # a secret-shaped path
            "src/hides.py": "ok = 1\n",
            "data/untracked_big.txt": "u" * 101_000,
            "src/seventy.py": "x = 1\n" + "# pad\n" * 14000,  # 70 KB: no longer withheld
        },
    )
    monkeypatch.setattr(runstate, "BIG_FILE", 100_000)  # the untracked file is never stored
    s = cap(branchy, target="main", max_scan=100_000)
    names = (AKIA, "huge_committed", "untracked_big")
    everything = s.diff + s.manifest + "\n".join(s.notes)
    assert not any(n in everything for n in names)
    assert s.withheld_by["name"] == 1  # the secret-shaped path
    assert s.withheld_by["size"] >= 2  # a probed blob over max_scan, and a blob never stored
    assert sum(s.withheld_by.values()) == s.withheld == sum(s.withheld_kinds.values())
    m = _manifest(s)
    assert "src/seventy.py" in m and m["src/seventy.py"]["kept"] in ("whole", "truncated")


# --- the fill and the scan budget, over scripted git output -------------------------------------
class FakeGit:
    """A scripted ``run``: canned ``--raw`` and ``cat-file`` output, patches by path, no git."""

    def __init__(self, files, sizes=None):
        self.files = files  # path -> (status, patch text, numstat added, numstat removed)
        self.sizes = sizes or {}
        self.patched: list[list[str]] = []
        self.numstat_calls = 0

    def sha(self, path, new):
        return ("b" if new else "a") * 8 + hashlib.sha1(path.encode()).hexdigest()[:32]

    def __call__(self, *args, input=None):
        if "--raw" in args:
            out = b""
            for path, (status, *_rest) in self.files.items():
                old = "0" * 40 if status == "A" else self.sha(path, False)
                new = "0" * 40 if status == "D" else self.sha(path, True)
                out += f":100644 100644 {old} {new} {status}\0{path}\0".encode()
            return out
        if args[0] == "cat-file":
            lines = []
            for sha in git._text(input).split():
                size = self.sizes.get(sha, 300)
                lines.append(f"{sha} missing" if size is None else f"{sha} blob {size}")
            return git._bytes("\n".join(lines) + "\n")
        paths = [a.split(")", 1)[1] for a in args[args.index("--") + 1 :]]
        if "--numstat" in args:
            self.numstat_calls += 1
            return b"".join(
                f"{self.files[p][2]}\t{self.files[p][3]}\t{p}\0".encode().replace(b"None", b"-")
                for p in paths
            )
        self.patched.append(paths)
        return "".join(self.files[p][1] for p in paths[::-1]).encode()  # not in the asked order


def new_section(path, lines, text="line"):
    return (
        f"diff --git a/{path} b/{path}\nnew file mode 100644\nindex 0000000..1111111\n"
        f"--- /dev/null\n+++ b/{path}\n@@ -0,0 +1,{lines} @@\n" + f"+{text}\n" * lines
    )


def scripted(files, sizes=None, **kw):
    fake = FakeGit(files, sizes)
    kw.setdefault("notes", [])
    stored = runstate._build_diff(
        None,
        fake,
        "r" * 40,
        "t" * 40,
        results_rel=None,
        test_paths=frozenset({"tests/test_t.py"}),
        artifacts=frozenset(),
        filter_artifacts=False,
        **kw,
    )
    return fake, stored


def test_a_clean_tree_with_a_base_is_all_committed():
    files = {
        "src/a.py": ("A", new_section("src/a.py", 3), 3, 0),
        "tests/test_t.py": ("A", new_section("tests/test_t.py", 3), 3, 0),
    }

    def recency(**kw):
        _, st = scripted(files, **kw)
        return {e["path"]: e["recency"] for e in json.loads(st.manifest)["entries"]}

    both = {"src/a.py": "committed", "tests/test_t.py": "committed"}
    assert recency(head_tree="t" * 40) == both  # a base, and nothing moved since HEAD
    assert set(recency().values()) == {"uncommitted"}  # no base: the default
    assert set(recency(recency="committed").values()) == {"committed"}  # for_commit


def test_scan_budget_cuts_in_fill_order_and_never_stores_what_it_did_not_scan(monkeypatch):
    monkeypatch.setattr(runstate, "CHUNK_PATHS", 1)
    files = {  # given in an order unlike the fill order
        "notes.md": ("A", new_section("notes.md", 50), 50, 0),
        "tests/test_t.py": ("A", new_section("tests/test_t.py", 50), 50, 0),
        "src/z.py": ("A", new_section("src/z.py", 3000, "BBBB"), 3000, 0),
        "src/a.py": ("A", new_section("src/a.py", 3000, "AAAA"), 3000, 0),
    }
    notes: list[str] = []
    fake, st = scripted(files, scan_budget=30000, notes=notes)
    # a.py (tier 0, first by path) is read; z.py is read and discarded; nothing after is read
    assert fake.patched == [["src/a.py"], ["src/z.py"]]
    assert "BBBB" not in st.text and "AAAA" in st.text
    m = {e["path"]: e for e in json.loads(st.manifest)["entries"]}
    assert {p: m[p]["kept"] for p in ("src/z.py", "tests/test_t.py", "notes.md")} == {
        "src/z.py": "cut",
        "tests/test_t.py": "cut",  # a huge source tier scan-cuts the test file too
        "notes.md": "cut",
    }
    assert m["src/z.py"]["added"] == 3000 and m["src/z.py"]["removed"] == 0
    assert m["src/a.py"]["kept"] in ("whole", "truncated")
    assert fake.numstat_calls == 1 and st.cut == 3 and st.files == 1
    assert any("scan budget cut 3" in n for n in notes) and not any("z.py" in n for n in notes)


def test_numstat_marks_a_binary_file_null_and_chunks_follow_the_fill_order(monkeypatch):
    monkeypatch.setattr(runstate, "CHUNK_SCAN", 500)  # 2 blobs of 300 bytes: a chunk each
    files = {
        "d.md": ("A", new_section("d.md", 2), 2, 0),
        "tests/test_t.py": ("A", new_section("tests/test_t.py", 2), 2, 0),
        "src/z.py": ("A", new_section("src/z.py", 2), 2, 0),
        "src/a.py": ("A", new_section("src/a.py", 2), 2, 0),
        "img.bin": ("A", new_section("img.bin", 2), None, None),
    }
    fake, st = scripted(files, scan_budget=0)
    assert st.text is None and st.manifest is None and st.files == 0  # every file cut: no diff
    assert st.cut == 5
    fake, st = scripted(files)
    assert [p[0] for p in fake.patched] == [
        "src/a.py", "src/z.py", "tests/test_t.py", "d.md", "img.bin"
    ]  # fmt: skip
    assert st.cut == 0 and st.files == 5


def test_missing_and_oversized_blobs_are_withheld_before_anything_is_read(monkeypatch):
    files = {
        "src/ok.py": ("M", new_section("src/ok.py", 3), 3, 0),
        "src/gone.py": ("A", new_section("src/gone.py", 3), 3, 0),
        "tests/test_t.py": ("A", new_section("tests/test_t.py", 3), 3, 0),
    }
    fake = FakeGit(files)
    sizes = {fake.sha("src/gone.py", True): None, fake.sha("tests/test_t.py", True): 2_000_000}
    fake, st = scripted(files, sizes)
    assert fake.patched == [["src/ok.py"]]
    assert st.withheld_by == {"name": 0, "size": 2, "secret": 0}
    assert st.withheld_kinds == {"test": 1, "source": 1, "other": 0}


def test_a_secret_in_either_section_of_a_type_change_withholds_the_unit_once():
    clean = (
        "diff --git a/src/t.py b/src/t.py\ndeleted file mode 100644\nindex 1111111..0000000\n"
        "--- a/src/t.py\n+++ /dev/null\n@@ -1 +0,0 @@\n-x = 1\n"
    )
    dirty = new_section("src/t.py", 1, text=f"k = '{AKIA}'")
    files = {
        "src/t.py": ("T", clean + dirty, 1, 1),
        "src/ok.py": ("A", new_section("src/ok.py", 2), 2, 0),
    }
    _, st = scripted(files)
    assert st.withheld == 1 and st.withheld_by["secret"] == 1
    assert st.withheld_kinds["source"] == 1
    assert "src/t.py" not in st.manifest and st.files == 1


# --- the default target (Leg 5) --------------------------------------------------------------
def _origin_head(r, branch="main"):
    git_(r, "update-ref", f"refs/remotes/origin/{branch}", "HEAD")
    git_(r, "symbolic-ref", "refs/remotes/origin/HEAD", f"refs/remotes/origin/{branch}")


def test_begin_resolves_the_target_and_says_where_it_came_from(proj, tmp_path, capsys):
    code, d, st = begin(capsys, proj, tmp_path)
    assert d["against"] == "head" and not any("the target is" in n for n in d["notes"])
    assert _doc(st)["target_source"] is None
    _origin_head(proj)
    code, d, st = begin(capsys, proj, tmp_path)
    assert "the target is main (from origin/HEAD)" in d["notes"] and d["against"] == "base"
    assert _doc(st)["target"] == "main" and _doc(st)["target_source"] == "inferred"
    code, d, st = begin(capsys, proj, tmp_path, "--target", "main")
    assert _doc(st)["target_source"] == "flag"
    (proj / "doodlebug.toml").write_text(CFG + '[results]\ntarget = "main"\n')
    code, d, st = begin(capsys, proj, tmp_path)
    assert _doc(st)["target_source"] == "config" and any(
        "[results] target" in n for n in d["notes"]
    )


def test_a_record_without_a_state_infers_a_target_even_for_a_commit(proj, tmp_path, capsys):
    _origin_head(proj)
    first = git_(proj, "rev-parse", "HEAD").strip()
    git_(proj, "checkout", "-q", "-b", "feat")
    commit_(proj, {"src/more.py": "m = 1\n"})
    j = junit_file(tmp_path, failing=("tests/test_a.py",))
    code, d = cli_run(capsys, "record", j, "--key", "pr:1", "--run-id", "1", "--repo", proj)
    rec = results.read(d["path"])
    assert (rec.target, rec.target_source, rec.base) == ("main", "inferred", first)
    code, d = cli_run(capsys, "record", j, "--commit", "HEAD", "--key", "pr:2", "--run-id", "1",
                      "--repo", proj)  # fmt: skip
    rec = results.read(d["path"])  # a --commit record now gets a base where it had none
    assert (rec.target, rec.target_source, rec.base) == ("main", "inferred", first)
    assert rec.change.against == "base"


def test_a_state_decides_the_target_whatever_the_config_says_later(proj, tmp_path, capsys):
    code, _, st = begin(capsys, proj, tmp_path)  # no target resolved: against HEAD
    (proj / "doodlebug.toml").write_text(CFG + '[results]\ntarget = "main"\n')
    j = junit_file(tmp_path, failing=("tests/test_a.py",))
    code, d = cli_run(capsys, "record", j, "--state", st, "--key", "pr:1", "--run-id", "1",
                      "--repo", proj)  # fmt: skip
    rec = results.read(d["path"])
    assert (rec.target, rec.target_source, rec.base) == (None, None, None)
    assert rec.state.captured == "begin" and not any("not used" in n for n in d["notes"])
    # an explicit --target that matches a config-sourced state keeps the source
    code, _, st2 = begin(capsys, proj, tmp_path, name="s2.json")
    code, d = cli_run(capsys, "record", j, "--state", st2, "--target", "main", "--key", "pr:2",
                      "--run-id", "1", "--repo", proj)  # fmt: skip
    assert results.read(d["path"]).target_source == "config"


# --- [results] exclude (DD13) -------------------------------------------------------------------
def _crowded(r, n=12):
    """Source that needs the room, and a fixture directory of files that would fill it."""
    write(
        r,
        {
            "src/big_a.py": "x = 1\n" + "".join(f"y{i} = {i}\n" for i in range(1500)),
            "src/big_b.py": "o = 1\n" + "".join(f"z{i} = {i}\n" for i in range(1500)),
            "tests/test_a.py": "def test_a():\n    assert 0\n",
            **{f"fixtures/page{i:02d}.html": "<p>x</p>\n" * 2500 for i in range(n)},
        },
    )


def _cfg_ex(r, *globs):
    return replace(cfg_of(r), results_exclude=tuple(globs))


def _paths(s):
    return [p for p, _ in runstate._sections(s.diff)] if s.diff else []


def _kept_lines(s, path):
    out = 0
    for p, section in runstate._sections(s.diff):
        if p == path:
            out += sum(1 for ln in section.splitlines() if ln.startswith("+") and ln[1:2] != "+")
    return out


def test_exclude_leaves_paths_out_of_the_diff_manifest_and_budget(proj):
    _crowded(proj)
    repo = open_(proj)
    plain = runstate.capture(repo, cfg_of(proj), results_rel=REL)
    ex = runstate.capture(repo, _cfg_ex(proj, "fixtures/**"), results_rel=REL)
    assert any(p.startswith("fixtures/") for p in _paths(plain)) and plain.excluded == 0
    assert not any(p.startswith("fixtures/") for p in _paths(ex))
    assert ex.excluded == 12  # untracked files under an excluded path are counted too
    assert "fixtures/" not in json.dumps(json.loads(ex.manifest)) and "page0" not in ex.manifest
    assert ex.withheld == 0 and ex.cut == 0
    assert _kept_lines(ex, "src/big_a.py") > _kept_lines(plain, "src/big_a.py")  # the freed budget
    assert ex.fingerprint == plain.fingerprint  # the state is the same
    assert ex.tests == plain.tests  # and so is discovery


def test_exclude_unset_empty_or_matching_nothing_changes_nothing(proj):
    _crowded(proj, 3)
    repo = open_(proj)
    plain = runstate.capture(repo, cfg_of(proj), results_rel=REL)
    for globs in ((), ("nothing/**",)):
        s = runstate.capture(repo, _cfg_ex(proj, *globs), results_rel=REL)
        assert (s.diff, s.diff_hash, s.manifest, s.fingerprint, s.tests) == (
            plain.diff, plain.diff_hash, plain.manifest, plain.fingerprint, plain.tests
        )  # fmt: skip
        assert s.excluded == 0 and "excluded" not in runstate.to_json(s)["change"]
    s = runstate.capture(repo, _cfg_ex(proj, "tests/**"), results_rel=REL)  # a test file
    assert "tests/test_a.py" not in _paths(s) and s.excluded == 1
    assert "tests/test_a.py" in s.tests  # leaves the change, not discovery


def test_exclude_everything_still_says_how_many_and_skips_the_results_directory(proj):
    write(proj, {"fixtures/a.html": "a\n", "fixtures/b.html": "b\n", f"{REL}/r.json": "{}\n"})
    s = runstate.capture(open_(proj), _cfg_ex(proj, "**/*.json", "fixtures/**"), results_rel=REL)
    assert (s.diff, s.files) == (None, 0)
    assert s.excluded == 2  # the results directory is not counted
    assert runstate.to_json(s)["change"]["excluded"] == 2


def test_exclude_on_a_commit_and_across_a_rename(tmp_path):
    r = make_repo(tmp_path, "ci")
    commit_(r, {"fixtures/moved.html": "m\n" * 5, "fixtures/stay.html": "s\n"})
    git_(r, "checkout", "-q", "-b", "feat")
    git_(r, "mv", "fixtures/moved.html", "src/moved.html")
    commit_(r, {"fixtures/new.html": "n\n", "src/new.py": "n = 1\n"})
    repo = open_(r)
    plain = runstate.for_commit(repo, cfg_of(r), "HEAD", target="main")
    ex = runstate.for_commit(repo, _cfg_ex(r, "fixtures/**"), "HEAD", target="main")
    assert sorted(_paths(plain)) == [
        "fixtures/moved.html",
        "fixtures/new.html",
        "src/moved.html",
        "src/new.py",
    ]
    assert sorted(_paths(ex)) == ["src/moved.html", "src/new.py"]  # the kept side, added only
    assert ex.excluded == 2 and plain.excluded == 0
    assert ex.fingerprint == plain.fingerprint
    # the added side is a plain addition, with no rename header
    assert "rename" not in ex.diff and "new file mode" in ex.diff


def test_records_carry_excluded_on_a_failure_and_a_green_trace_names_none(
    proj, tmp_path, capsys, monkeypatch
):
    monkeypatch.delenv("CI", raising=False)
    _crowded(proj, 2)
    (proj / "doodlebug.toml").write_text(CFG + '[results]\nexclude = ["fixtures/**"]\n')
    out = tmp_path / "out"
    argv = ["--key", "pr:1", "--repo", proj, "--out", out]
    green = junit_file(tmp_path, failing=(), passing=("tests/test_a.py",))
    code, d = cli_run(capsys, "record", green, *argv, "--run-id", "1")
    rec = results.read(d["path"])
    assert code == 0 and rec.change is None  # a green run stores no change, so no `excluded`
    assert rec.trace is not None and not any("fixtures" in p for p in rec.trace.paths)
    assert (
        "fixtures" not in Path(d["path"]).read_text()
        and "excluded" not in Path(d["path"]).read_text()
    )
    code, d = cli_run(capsys, "record", junit_file(tmp_path, name="f.xml"), *argv, "--run-id", "2")
    rec = results.read(d["path"])
    assert rec.change is not None and rec.change.excluded == 2
    assert "fixtures" not in Path(d["path"]).read_text()
    assert not any("fixtures/page" in p.read_text() for p in (out / "changes").iterdir())


def test_state_file_carries_excluded_and_refuses_a_bad_one(proj, tmp_path):
    _crowded(proj, 3)
    s = runstate.capture(open_(proj), _cfg_ex(proj, "fixtures/**"), results_rel=REL)
    path = runstate.write_state(tmp_path / "s.json", s)
    back, why = runstate.read_state(path)
    assert why is None and back == s and back.excluded == 3
    for bad in (-1, 1.5, "3", True, None):
        doc = _doc(path)
        doc["change"]["excluded"] = bad
        _write_doc(tmp_path / "b.json", doc)
        got, why = runstate.read_state(tmp_path / "b.json")
        assert got is None and "excluded" in why
    doc = _doc(path)
    del doc["change"]["excluded"]  # absent is zero
    _write_doc(tmp_path / "c.json", doc)
    assert runstate.read_state(tmp_path / "c.json")[0].excluded == 0


def test_begin_reports_the_count_only_above_zero(proj, tmp_path, capsys):
    _crowded(proj, 3)
    code, d, _ = begin(capsys, proj, tmp_path)
    assert code == 0 and "excluded" not in d["change"]
    assert not any("left out by" in n for n in d["notes"])
    (proj / "doodlebug.toml").write_text(CFG + '[results]\nexclude = ["fixtures/**"]\n')
    code, d, st = begin(capsys, proj, tmp_path, name="s2.json")
    assert d["change"]["excluded"] == 3 and "3 files left out by [results] exclude" in d["notes"]
    assert runstate.read_state(st)[0].notes == ()  # nothing added to the state's own notes


# --- wider context (DD14) -----------------------------------------------------------------------
def _wide_repo(tmp_path):
    r = make_repo(tmp_path, "wide")
    git_(r, "config", "diff.fn.xfuncname", r"^(def .*)$")
    commit_(
        r,
        {
            "src/nonl.py": "".join(f"n{i}\n" for i in range(60)) + "last",
            "src/adj.py": "".join(f"a{i}\n" for i in range(100)),
            "src/ends.py": "".join(f"e{i}\n" for i in range(100)),
            "src/drv.py": "".join(f"def f{i}():\n    pass\n" for i in range(50)),
            ".gitattributes": "src/drv.py diff=fn\n",
        },
    )

    def edit(rel, fn):
        lines = (r / rel).read_text().split("\n")
        fn(lines)
        (r / rel).write_text("\n".join(lines))

    edit("src/nonl.py", lambda ls: (ls.__setitem__(30, "N30"), ls.__setitem__(60, "LAST")))
    edit("src/adj.py", lambda ls: (ls.__setitem__(40, "A40"), ls.__setitem__(52, "A52")))
    edit("src/ends.py", lambda ls: (ls.__setitem__(0, "E0"), ls.__setitem__(99, "E99")))
    edit("src/drv.py", lambda ls: ls.__setitem__(81, "    done"))
    return r


def _file_sections(s):
    return dict(runstate._sections(s.diff))


def _plain_diff(r, path, n):
    return git_(r, "diff", "HEAD", f"-U{n}", "--no-ext-diff", "--no-textconv", "--", path)


def test_widened_text_is_what_git_writes_at_each_level(tmp_path, monkeypatch):
    r = _wide_repo(tmp_path)
    repo = open_(r)
    for levels, n in (
        ((10,), 10),
        ((10, 25), 25),
        ((10, 25, 50), 50),
        (change.WIDEN_LEVELS, change.WHOLE_FILE),
    ):
        monkeypatch.setattr(change, "WIDEN_LEVELS", levels)
        s = runstate.capture(repo, cfg_of(r), results_rel=REL)
        got = _file_sections(s)
        assert sorted(got) == ["src/adj.py", "src/drv.py", "src/ends.py", "src/nonl.py"]
        for path, text in got.items():
            assert text == _plain_diff(r, path, n), (path, n)
        if n == 10:  # git's own function-context tail, read through the attribute
            assert "@@ def f" in got["src/drv.py"]
        man = json.loads(s.manifest)
        assert s.truncated == 0 and s.cut == 0 and man["fill"] == change.FILL
        assert all(e["kept"] == "whole" for e in man["entries"])


def test_widening_costs_at_most_eight_calls_per_chunk_and_none_when_full(tmp_path, monkeypatch):
    r = _wide_repo(tmp_path)
    repo = open_(r)
    calls: list = []
    real = runstate._Scratch.git

    def counting(self, *args, **kw):
        if args[:2] == ("diff-tree", "-p"):
            calls.append(args)
        return real(self, *args, **kw)

    monkeypatch.setattr(runstate._Scratch, "git", counting)
    runstate.capture(repo, cfg_of(r), results_rel=REL, widen_to=0)
    assert len(calls) == 1  # DD8: nothing extra when the target is already met
    calls.clear()
    runstate.capture(repo, cfg_of(r), results_rel=REL)
    assert 2 <= len(calls) <= 1 + 8  # source then test, up to four levels each (one chunk here)
    calls.clear()  # nothing is a candidate: only added files
    r2 = make_repo(tmp_path, "newonly")
    write(r2, {"src/only_new.py": "n = 1\n"})
    runstate.capture(open_(r2), cfg_of(r2), results_rel=REL)
    assert len(calls) == 1


def test_a_full_or_unwidenable_change_is_byte_identical_and_a_cap_holds(tmp_path):
    r = _wide_repo(tmp_path)
    repo = open_(r)
    none = runstate.capture(repo, cfg_of(r), results_rel=REL, widen_to=0)
    wide = runstate.capture(repo, cfg_of(r), results_rel=REL)
    assert wide.bytes > none.bytes and wide.manifest != none.manifest  # the manifest names the hash
    assert json.loads(wide.manifest)["entries"] == json.loads(none.manifest)["entries"]
    full = runstate.capture(repo, cfg_of(r), results_rel=REL, widen_to=none.bytes)
    assert (full.diff, full.diff_hash, full.manifest) == (none.diff, none.diff_hash, none.manifest)
    capped = runstate.capture(repo, cfg_of(r), results_rel=REL, cap=none.bytes + 700)
    assert none.bytes < capped.bytes <= none.bytes + 700
    # a change whose only file is truncated stays as it is
    commit_(r, {"src/big.py": "".join(f"b{i} = {i}\n" for i in range(3000))})
    write(r, {"src/big.py": "".join(f"b{i} = {i + (i % 7 == 0)}\n" for i in range(3000))})
    git_(r, "stash", "-q")
    git_(r, "stash", "pop", "-q")
    only = {"src/big.py"}
    for p in ("nonl", "adj", "ends", "drv"):
        git_(r, "checkout", "-q", "HEAD", "--", f"src/{p}.py")
    on = runstate.capture(repo, cfg_of(r), results_rel=REL)
    off = runstate.capture(repo, cfg_of(r), results_rel=REL, widen_to=0)
    assert set(_file_sections(on)) == only and on.truncated == 1
    assert (on.diff, on.diff_hash, on.manifest) == (off.diff, off.diff_hash, off.manifest)


def test_a_secret_beyond_ten_lines_stops_the_file_at_ten(tmp_path):
    r = make_repo(tmp_path, "sec")
    lines = [f"v{i} = {i}" for i in range(60)]
    lines[8] = f'key = "{AKIA}"'
    other = [f"w{i} = {i}" for i in range(60)]
    commit_(r, {"src/s.py": "\n".join(lines) + "\n", "src/o.py": "\n".join(other) + "\n"})
    lines[30] = "v30 = 'changed'"
    other[30] = "w30 = 'changed'"
    write(r, {"src/s.py": "\n".join(lines) + "\n", "src/o.py": "\n".join(other) + "\n"})
    repo = open_(r)
    s = runstate.capture(repo, cfg_of(r), results_rel=REL)
    got = _file_sections(s)
    assert got["src/s.py"] == _plain_diff(r, "src/s.py", 10)  # the last passing level
    assert got["src/o.py"] == _plain_diff(r, "src/o.py", change.WHOLE_FILE)  # others keep going
    assert AKIA not in s.diff and AKIA not in s.manifest
    plain = runstate.capture(repo, cfg_of(r), results_rel=REL, widen_to=0)
    assert (s.withheld, s.withheld_by, s.withheld_kinds) == (
        plain.withheld, plain.withheld_by, plain.withheld_kinds
    )  # fmt: skip


def test_a_widened_diff_applies_to_its_base(tmp_path):
    import subprocess

    r = _wide_repo(tmp_path)
    s = runstate.capture(open_(r), cfg_of(r), results_rel=REL)
    idx = tmp_path / "idx"
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["GIT_INDEX_FILE"] = str(idx)
    subprocess.run(["git", "-C", str(r), "read-tree", "HEAD"], env=env, check=True)
    out = subprocess.run(
        ["git", "-C", str(r), "apply", "--check", "--cached", "-"],
        input=s.diff.encode(), env=env, capture_output=True,
    )  # fmt: skip
    assert out.returncode == 0, out.stderr
