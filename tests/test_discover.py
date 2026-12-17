import json
import os

import pytest

from doodlebug import git
from doodlebug.config import parse
from doodlebug.discover import discover
from tests.conftest import FILES, commit, dbug
from tests.conftest import git as git_


def found(repo, toml, rev=None):
    d = discover(git.open_repo(repo), parse(toml), rev)
    return d


def ids(repo, toml, rev=None):
    return sorted(found(repo, toml, rev).tests)


def one(glob, exclude=()):
    ex = f"exclude = {list(exclude)!r}\n" if exclude else ""
    return f"version = 1\n[[tests]]\npaths = [{glob!r}]\n{ex}".replace("'", '"')


@pytest.fixture
def tree(tmp_path):
    r = tmp_path / "globs"
    r.mkdir()
    git_(r, "init", "-q")
    paths = [
        "a.test.ts",
        "x/a.test.ts",
        "x/y/a.test.ts",
        "x/y/z/a.test.ts",
        ".hidden/a.test.ts",
        "x/.dot.test.ts",
        "x/A.test.ts",
        "e2e/one.ts",
        "e2e/deep/two.ts",
    ]
    commit(r, {p: p for p in paths})
    return r


@pytest.mark.parametrize(
    "glob, expected",
    [
        (
            "**/a.test.ts",
            [".hidden/a.test.ts", "a.test.ts", "x/a.test.ts", "x/y/a.test.ts", "x/y/z/a.test.ts"],
        ),
        ("e2e/**", ["e2e/deep/two.ts", "e2e/one.ts"]),
        ("x/**/a.test.ts", ["x/a.test.ts", "x/y/a.test.ts", "x/y/z/a.test.ts"]),
        ("x/*.test.ts", ["x/.dot.test.ts", "x/A.test.ts", "x/a.test.ts"]),
        ("x/a.test.ts", ["x/a.test.ts"]),
    ],
)
def test_glob_dialect(tree, glob, expected):
    # leading **/ and ** matching zero directories, trailing /**, * stopping at /, dotfiles, case
    got = ids(tree, one(glob))
    assert got == expected
    assert ids(tree, one(glob), rev="HEAD") == expected


def test_case_sensitive_and_exclude(tree):
    assert "x/A.test.ts" not in ids(tree, one("**/a.test.ts"))
    assert ids(tree, one("x/**/*.ts", ["x/y/**"])) == [
        "x/.dot.test.ts",
        "x/A.test.ts",
        "x/a.test.ts",
    ]


def test_unmatched_glob_is_reported(tree):
    d = found(tree, one("nothing/**"))
    assert d.tests == {} and d.unmatched_globs == ["nothing/**"]


def test_rev_and_working_tree_agree_on_a_clean_repo(repo):
    toml = FILES["doodlebug.toml"]
    assert ids(repo, toml) == ids(repo, toml, "HEAD") and len(ids(repo, toml)) == 4


def test_expensive_flag_any_entry_wins(repo):
    toml = (
        'version = 1\n[[tests]]\npaths = ["tests/e2e/**/*.py"]\n'
        '[[tests]]\npaths = ["tests/e2e/test_cart.py"]\nexpensive = true\n'
    )
    flags = {i: t.expensive for i, t in found(repo, toml).tests.items()}
    assert flags == {
        "tests/e2e/sub/test_search.py": False,
        "tests/e2e/test_cart.py": True,
        "tests/e2e/test_login.py": False,
    }


def test_working_tree_changes(repo):
    toml = FILES["doodlebug.toml"]
    before = found(repo, toml)
    (repo / "tests/e2e/test_cart.py").write_text(
        "def test_cart_flow(page):\n    changed_here(page)\n"
    )
    (repo / "tests/e2e/test_login.py").unlink()
    (repo / "tests/e2e/test_new.py").write_text("def test_new_one(page):\n    pass\n")
    (repo / "tests/e2e/ignored.py").write_text("x")
    (repo / ".gitignore").write_text("ignored.py\n")
    os.symlink("test_cart.py", repo / "tests/e2e/test_link.py")
    after = found(repo, toml)
    assert "tests/e2e/test_login.py" not in after.tests  # deleted: dropped
    assert "tests/e2e/ignored.py" not in after.tests and "tests/e2e/test_link.py" not in after.tests
    cart_before, cart_after = (
        before.tests["tests/e2e/test_cart.py"],
        after.tests["tests/e2e/test_cart.py"],
    )
    assert (
        cart_after.members[0].source == "disk"
        and cart_after.members[0].blob != cart_before.members[0].blob
    )
    expected = git_(repo, "hash-object", "tests/e2e/test_new.py").strip()
    assert after.tests["tests/e2e/test_new.py"].members[0].blob == expected
    assert ids(repo, toml, "HEAD") == sorted(before.tests)  # uncommitted edits play no part


def test_gitlink_and_skip_worktree(repo):
    sha = git_(repo, "rev-parse", "HEAD").strip()
    git_(repo, "update-index", "--add", "--cacheinfo", f"160000,{sha},tests/e2e/sub_module")
    git_(repo, "update-index", "--skip-worktree", "tests/e2e/test_cart.py")
    (repo / "tests/e2e/test_cart.py").unlink()
    got = found(repo, FILES["doodlebug.toml"]).tests
    assert "tests/e2e/sub_module" not in got
    assert got["tests/e2e/test_cart.py"].members[0].source == "git"  # the index's blob


def test_unmerged_path_is_one_test_hashed_from_disk(repo):
    git_(repo, "checkout", "-q", "-b", "other")
    commit(repo, {"tests/e2e/test_cart.py": "def test_cart_flow(page):\n    theirs(page)\n"})
    git_(repo, "checkout", "-q", "-")
    commit(repo, {"tests/e2e/test_cart.py": "def test_cart_flow(page):\n    ours(page)\n"})
    git_(repo, "merge", "other", check=False)
    assert "U" in git_(repo, "status", "--short").replace("UU", "U")
    t = found(repo, FILES["doodlebug.toml"]).tests["tests/e2e/test_cart.py"]
    assert len(t.members) == 1 and t.members[0].source == "disk"


SIB = 'version = 1\n[[tests]]\npaths = ["t/**/*.rs"]\nsiblings = [".stderr", ".stdout"]\n'


def test_siblings_join_owner_and_untouched_alone(tmp_path):
    r = tmp_path / "sib"
    r.mkdir()
    git_(r, "init", "-q")
    commit(
        r,
        {
            "t/a.rs": "fn a() {}",
            "t/a.stderr": "e1",
            "t/a.stdout": "o1",
            "t/b.rs": "fn b() {}",
            "t/c.stderr": "orphan",
            "t/d.rs": "fn d() {}",
            "t/d.stderr": "e",
        },
    )
    t = found(r, SIB).tests
    assert sorted(t) == ["t/a.rs", "t/b.rs", "t/d.rs"]  # an orphan sibling is not a test
    assert [m.path for m in t["t/a.rs"].members] == ["t/a.rs", "t/a.stderr", "t/a.stdout"]
    assert ids(r, SIB, "HEAD") == sorted(t)
    # modified, deleted and untracked siblings
    (r / "t/a.stderr").write_text("re-blessed")
    (r / "t/d.stderr").unlink()
    (r / "t/b.stdout").write_text("new output")
    t = found(r, SIB).tests
    members = {m.path: m for m in t["t/a.rs"].members}
    assert members["t/a.stderr"].source == "disk" and members["t/a.stdout"].source == "git"
    assert [m.path for m in t["t/d.rs"].members] == ["t/d.rs"]
    assert [m.path for m in t["t/b.rs"].members] == ["t/b.rs", "t/b.stdout"]


def test_odd_paths_and_vanished_files(repo):
    (repo / "tests/e2e/bad\nname.py").write_text("x = 1")
    d = found(repo, FILES["doodlebug.toml"])
    assert d.skipped_odd_paths == 1 and "tests/e2e/bad\nname.py" not in d.tests


def test_subdirectory_gives_the_same_answer(repo):
    a = dbug("query", "cart", "--compact", cwd=repo)
    b = dbug("query", "cart", "--compact", cwd=repo / "tests" / "e2e")
    assert a.returncode == b.returncode == 0
    assert json.loads(a.stdout)["tests"] == json.loads(b.stdout)["tests"]


def test_presence_reports_a_missing_loose_blob(tmp_path):
    r = tmp_path / "loose"
    r.mkdir()
    git_(r, "init", "-q")
    commit(r, {"a.txt": "aaa", "b.txt": "bbb"})
    shas = {n: git_(r, "rev-parse", f"HEAD:{n}").strip() for n in ("a.txt", "b.txt")}
    (r / ".git/objects" / shas["a.txt"][:2] / shas["a.txt"][2:]).unlink()
    repo = git.open_repo(r)
    present = git.present_blobs(repo, set(shas.values()), set())
    assert present == {shas["b.txt"]}
    assert git.present_blobs(repo, set(shas.values()), {shas["a.txt"]}) == set(
        shas.values()
    )  # cached: assumed


def test_presence_on_a_partial_clone_uses_one_listing(tmp_path):
    r = tmp_path / "promisor"
    r.mkdir()
    git_(r, "init", "-q")
    commit(r, {"a.txt": "aaa", "b.txt": "bbb"})
    shas = [git_(r, "rev-parse", f"HEAD:{n}").strip() for n in ("a.txt", "b.txt")]
    (r / ".git/objects" / shas[0][:2] / shas[0][2:]).unlink()
    git_(r, "config", "remote.origin.promisor", "true")
    repo = git.open_repo(r)
    assert git.is_partial_clone(repo)
    # cached or not, presence reflects this object store
    assert git.present_blobs(repo, set(shas), {shas[0]}) == {shas[1]}
