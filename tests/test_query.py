import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import doodlebug
from doodlebug import engine, keyword
from doodlebug.cache import cache_filename, cache_path
from tests.conftest import FILES, commit, dbug
from tests.conftest import git as git_


def run_json(*args, **kw):
    out = dbug(*args, **kw)
    assert out.returncode == 0, out.stderr
    assert out.stderr == ""  # nothing on stderr on success
    return json.loads(out.stdout)


def test_query_output_shape_and_ranking(repo):
    d = run_json("query", "checkout_cart total price", "--repo", str(repo))
    assert list(d)[:3] == ["schema", "query", "repo"] and d["schema"] == "doodlebug.query/1"
    assert d["scope"] == "expensive" and d["total_tests"] == 3 and d["returned"] == 3
    assert d["query"] == {
        "kind": "text",
        "chars": 25,
        "mode": "keyword",
        "shape": None,
        "pieces": None,
        "term_count": 3,
        "unmatched_count": 2,
        "unmatched_terms": ["price", "total"],
    }
    assert d["index"]["vectors"] == "none" and d["index"]["keyword_complete"] is True
    assert d["config"]["model_source"] == "default" and d["no_query"] is None
    first = d["tests"][0]
    assert first["id"] == {"path": "tests/e2e/test_cart.py", "case": None} and first["rank"] == 1
    assert first["ranks"] == {"keyword": 1, "semantic": None}
    assert first["matched_terms"]["terms"][0]["term"] == "checkout_cart"
    assert (
        first["passage"]["path"] == "tests/e2e/test_cart.py" and first["passage"]["start_line"] == 1
    )
    assert "checkout_cart" in first["reason"]
    assert "not in the local cache; run `dbug model fetch`" in d["notes"][0]


def _term_repo(tmp_path):
    r = tmp_path / "terms"
    r.mkdir()
    git_(r, "init", "-q")
    files = {f"tests/e2e/test_{i:02d}.py": "def test_x():\n    shared_marker()\n" for i in range(9)}
    files["tests/e2e/test_widget_cart.py"] = "def test_w():\n    present_marker('Welcome back')\n"
    commit(
        r,
        {
            "doodlebug.toml": FILES["doodlebug.toml"].split('[[tests]]\npaths = ["tests/unit')[0],
            **files,
        },
    )
    return r


def test_unmatched_terms_are_reported(tmp_path):
    r = _term_repo(tmp_path)
    q = 'present_marker absent_marker widgetCartThing "Welcome back" "gone literal"'
    d = engine.search(q, repo=r, keyword_only=True).to_dict()
    info = d["query"]
    # `widgetCartThing` is in no test but its words `widget` and `cart` scored on a path; the
    # literal has no such rescue. `Welcome` (the literal's own word) is an identifier too.
    assert info["unmatched_terms"] == ['"gone literal"', "absent_marker", "literal"]
    assert (info["term_count"], info["unmatched_count"]) == (7, 3)
    assert d["notes"][-1] == (
        '3 of 7 query terms matched no test: "gone literal", absent_marker, literal'
    )
    # the internal literal prefix never reaches the JSON, matched or not
    assert "L:" not in json.dumps(d)
    c = engine.search(q, repo=r, keyword_only=True, compact=True).to_dict()
    assert c["query"]["unmatched_terms"] == info["unmatched_terms"]
    diff = "--- a/src/m.py\n+++ b/src/m.py\n@@ -1 +1 @@\n-x\n+absent_marker present_marker\n"
    d = engine.search(diff, repo=r, keyword_only=True).to_dict()
    assert d["query"]["unmatched_terms"] == ["absent_marker"]
    assert not any("matched no test" in n for n in d["notes"])


def test_nothing_matched_note_and_empty_scope_keys(tmp_path, repo):
    r = _term_repo(tmp_path)
    for q, count in (("absent_marker missing_thing", 2), ("foo bar", 0)):
        d = engine.search(q, repo=r, keyword_only=True).to_dict()
        assert d["query"]["term_count"] == count and d["query"]["unmatched_count"] == count
        assert d["notes"][-1] == "nothing in the query matched any test; the order is arbitrary"
    (repo / "doodlebug.toml").write_text('version = 1\n[[tests]]\npaths = ["zzz/**"]\n')
    d = engine.search("absent_marker", repo=repo).to_dict()
    assert d["tests"] == []
    assert [d["query"][k] for k in ("term_count", "unmatched_count", "unmatched_terms")] == [
        0,
        0,
        [],
    ]
    assert not any("query matched" in n for n in d["notes"])


def test_scope_budget_compact(repo):
    r = str(repo)
    assert run_json("query", "cart", "--all", "--repo", r)["total_tests"] == 4
    assert run_json("query", "cart", "--budget", "2", "--repo", r)["returned"] == 2
    d = run_json("query", "cart", "--budget", "34%", "--repo", r)
    assert (d["budget"]["kind"], d["returned"]) == ("fraction", 2)  # ceil(3 * 0.34)
    assert run_json("query", "cart", "--budget", "500", "--repo", r)["returned"] == 3
    c = run_json("query", "cart", "--compact", "--repo", r)
    assert set(c["tests"][0]) == {"id", "rank", "score"} and c["total_tests"] == 3
    for bad in ("0", "0%", "101%", "x"):
        out = dbug("query", "cart", "--budget", bad, "--repo", r)
        assert (
            out.returncode == 2 and json.loads(out.stdout)["error"] and out.stderr.count("\n") == 1
        )


def test_default_budget_comes_from_the_config(repo):
    (repo / "doodlebug.toml").write_text(FILES["doodlebug.toml"] + '[query]\nbudget = "1"\n')
    assert run_json("query", "cart", "--repo", str(repo))["returned"] == 1


def test_library_equals_cli(repo):
    cli = run_json("query", "login credentials", "--repo", str(repo), "--budget", "2")
    lib = doodlebug.search("login credentials", repo=repo, budget=2).to_dict()
    for d in (cli, lib):
        d["index"]["refresh_seconds"] = 0  # wall time differs between a cold and a warm call
    assert lib == cli
    rev = run_json("query", "login", "--repo", str(repo), "--rev", "HEAD", "--compact")
    rev["index"]["refresh_seconds"] = 0
    lib = doodlebug.search("login", repo=repo, rev="HEAD", compact=True).to_dict()
    lib["index"]["refresh_seconds"] = 0
    assert lib == rev


def test_a_query_under_a_results_target_answers_normally(repo, capsys):
    # DD12: the config is on the query path, so a valid `[results] target` must not disturb it
    (repo / "doodlebug.toml").write_text(FILES["doodlebug.toml"] + '[results]\ntarget = "main"\n')

    from doodlebug import cli

    base = run_json("query", "cart", "--repo", str(repo), "--keyword-only")
    assert base["schema"] == "doodlebug.query/1" and base["returned"] >= 1
    lib = engine.search("cart", repo=repo, keyword_only=True).to_dict()
    assert lib["schema"] == "doodlebug.query/1" and lib["returned"] == base["returned"]
    capsys.readouterr()
    assert cli.main(["query", "cart", "--repo", str(repo), "--keyword-only"]) == 0
    assert json.loads(capsys.readouterr().out)["schema"] == "doodlebug.query/1"


def test_diff_query_from_stdin(repo):
    (repo / "src/app/cart.py").write_text(
        "def checkout_cart(items, coupon=None):\n    return total_price(items)\n"
    )
    diff = git_(repo, "diff")
    d = run_json("query", "-", "--repo", str(repo), input=diff)
    assert d["query"]["kind"] == "diff" and d["query"]["files"] == ["src/app/cart.py"]
    assert {t["term"] for t in d["tests"][0]["matched_terms"]["terms"]} >= {"checkout_cart"}
    only_tests = "--- a/tests/e2e/test_cart.py\n+++ b/tests/e2e/test_cart.py\n@@ -1 +1 @@\n-x\n+y\n"
    d = run_json("query", "-", "--repo", str(repo), input=only_tests)
    assert d["tests"] == [] and "no code files" in d["no_query"]["reason"]
    assert run_json("query", "-", "--repo", str(repo), input="")["no_query"]["reason"]


def test_empty_and_no_expensive_notes(repo):
    (repo / "doodlebug.toml").write_text(
        'version = 1\n[[tests]]\npaths = ["tests/e2e/**", "nope/**"]\n'
    )
    d = run_json("query", "checkout_cart", "--repo", str(repo))
    assert d["scope"] == "all" and d["total_tests"] == 3
    assert d["notes"][1:] == [
        "globs that matched nothing: nope/**",
        "no [[tests]] entry is expensive; ranking all tests",
    ]


def test_missing_blob_skips_the_test_and_notes_come_in_a_fixed_order(repo, monkeypatch):
    sha = git_(repo, "rev-parse", "HEAD:tests/e2e/test_cart.py").strip()
    (repo / ".git/objects" / sha[:2] / sha[2:]).unlink()
    monkeypatch.setattr(engine, "COLD_KEYWORD_SECONDS", -1.0)
    (repo / "doodlebug.toml").write_text(
        FILES["doodlebug.toml"] + "\n[[tests]]\npaths = ['zzz/**']\n"
    )
    git_(repo, "update-index", "--assume-unchanged", "doodlebug.toml")
    d = engine.search("cart", repo=repo, rev="HEAD", config=repo / "doodlebug.toml").to_dict()
    assert d["total_tests"] == 2 and d["index"]["skipped_missing_blobs"] == 1
    n = d["notes"]
    assert [x.split(" ")[0] for x in n] == ["the", "1", "nothing", "globs", "keyword"]
    assert "not in the local cache" in n[0] and "not in this repository" in n[1]
    assert "nothing in the query" in n[2] and "cold" in n[4]


def test_passages_are_capped_at_fifty(tmp_path):
    r = tmp_path / "many"
    r.mkdir()
    git_(r, "init", "-q")
    files = {
        f"tests/e2e/test_{i:03d}.py": f"def test_{i:03d}_thing():\n    shared_marker()\n"
        for i in range(55)
    }
    commit(r, {"doodlebug.toml": FILES["doodlebug.toml"], **files})
    d = engine.search("shared_marker", repo=r, budget="100%").to_dict()
    assert d["returned"] == 55 and d["tests"][49]["passage"] and d["tests"][50]["passage"] is None
    assert any("first 50" in n for n in d["notes"])


def test_errors_are_json_exit_2_one_stderr_line(repo, tmp_path):
    cases = [
        (["query", "x", "--repo", str(tmp_path)], "not a git repository"),
        (["query", "x", "--repo", str(repo), "--rev", "nope"], "unknown revision"),
        (
            ["query", "x", "--repo", str(repo), "--config", str(tmp_path / "missing.toml")],
            "not found",
        ),
    ]
    for args, fragment in cases:
        out = dbug(*args)
        assert out.returncode == 2 and fragment in json.loads(out.stdout)["error"]
        assert len(out.stderr.strip().splitlines()) == 1
    (repo / "doodlebug.toml").write_text("version = 1\nwat = 1\n")
    assert dbug("status", "--repo", str(repo)).returncode == 2


# --- init ---------------------------------------------------------------------------------------
def test_init_prints_an_example_and_writes_it_commented_out(tmp_path):
    from doodlebug.config import parse

    printed = dbug("init", "--print", "--repo", str(tmp_path / "not_a_repo"))
    assert printed.returncode == 0 and len(parse(printed.stdout).tests) == 4  # no repo needed
    assert '# exclude = ["fixtures/**"]' in printed.stdout  # the [results] exclude example
    assert parse(printed.stdout).results_exclude == ()  # commented out
    r = tmp_path / "proj"
    r.mkdir()
    git_(r, "init", "-q")
    assert run_json("init", "--repo", str(r))["written"]
    text = (r / "doodlebug.toml").read_text()
    assert parse(text).tests == () and "# [[tests]]" in text
    again = dbug("init", "--repo", str(r))
    # DD6: init also creates the results directory, so a second init fails only because both the
    # config and the results README now exist.
    assert again.returncode == 2 and "already initialized" in again.stderr
    assert (r / ".doodlebug" / "results" / "README.md").is_file()
    out = dbug("query", "x", "--repo", str(r))
    assert out.returncode == 2
    assert (
        json.loads(out.stdout)["error"] == "no tests configured: edit [[tests]] in doodlebug.toml"
    )
    (r / "other.toml").write_text("version = 1\n")
    named = dbug("query", "x", "--repo", str(r), "--config", str(r / "other.toml"))
    assert json.loads(named.stdout)["error"] == "no tests configured: edit [[tests]] in other.toml"
    (r / "doodlebug.toml").unlink()
    err = json.loads(dbug("query", "x", "--repo", str(r)).stdout)["error"]
    assert "dbug init --print" in err and "README" in err


def _fresh(tmp_path, name="p"):
    r = tmp_path / name
    r.mkdir()
    git_(r, "init", "-q")
    return r


@pytest.mark.parametrize(
    ("config", "readme_dir", "readme", "exit_code", "written", "created"),
    [
        (False, False, False, 0, True, True),
        (True, False, False, 0, False, True),
        (False, True, False, 0, True, True),  # a results directory without a README
        (True, True, False, 0, False, True),
        (False, True, True, 0, True, False),  # a README but no config
        (True, True, True, 2, None, None),
    ],
)
def test_init_matrix(tmp_path, config, readme_dir, readme, exit_code, written, created):
    r = _fresh(tmp_path)
    mine = "version = 1  # mine\n"
    if config:
        (r / "doodlebug.toml").write_text(mine)
    if readme_dir:
        (r / ".doodlebug" / "results").mkdir(parents=True)
    if readme:
        (r / ".doodlebug" / "results" / "README.md").write_text("mine\n")
    out = dbug("init", "--repo", str(r))
    assert out.returncode == exit_code
    if exit_code:
        assert "already initialized" in json.loads(out.stdout)["error"]
        assert "doodlebug.toml" in out.stderr and "README.md" in out.stderr
    else:
        d = json.loads(out.stdout)
        assert d["written"] is written and d["results"]["created"] is created
        assert d["results"]["path"] == str(r / ".doodlebug" / "results")
    if config:
        assert (r / "doodlebug.toml").read_text() == mine  # an existing config is never touched
    if readme:
        assert (r / ".doodlebug" / "results" / "README.md").read_text() == "mine\n"


def test_init_readme_text_names_no_consumer_and_points_at_the_recipe(tmp_path):
    r = _fresh(tmp_path)
    run_json("init", "--repo", str(r))
    text = (r / ".doodlebug" / "results" / "README.md").read_text()
    assert "dbug tag" in text and "docs/ci-recipe.md" in text and "doodlebug.record/2" in text
    for name in ("the-one", "grafana", "discourse", "nextjs"):
        assert name not in text


def test_init_refuses_before_writing_anything(tmp_path):
    r = _fresh(tmp_path, "a")
    (r / ".doodlebug").write_text("a file\n")
    out = dbug("init", "--repo", str(r))
    assert out.returncode == 2 and "not a directory" in json.loads(out.stdout)["error"]
    assert not (r / "doodlebug.toml").exists()
    r2 = _fresh(tmp_path, "b")
    (r2 / ".doodlebug").mkdir()
    (r2 / ".doodlebug" / "results").write_text("a file\n")
    assert dbug("init", "--repo", str(r2)).returncode == 2
    assert not (r2 / "doodlebug.toml").exists()
    r3 = _fresh(tmp_path, "c")
    outside = tmp_path / "outside"
    outside.mkdir()
    (r3 / ".doodlebug").symlink_to(outside)
    out = dbug("init", "--repo", str(r3))
    assert out.returncode == 2 and "outside the repository" in json.loads(out.stdout)["error"]
    assert not (r3 / "doodlebug.toml").exists() and not (outside / "results").exists()
    r4 = _fresh(tmp_path, "d")  # a link that stays inside the root is accepted
    (r4 / "store").mkdir()
    (r4 / ".doodlebug").symlink_to(r4 / "store")
    assert dbug("init", "--repo", str(r4)).returncode == 0
    assert (r4 / "store" / "results" / "README.md").is_file()


def test_init_notes_a_different_results_dir_and_an_unreadable_config(tmp_path):
    r = _fresh(tmp_path)
    (r / "doodlebug.toml").write_text('version = 1\n[results]\ndir = "ci/records"\n')
    d = run_json("init", "--repo", str(r))
    assert d["written"] is False and d["results"]["created"] is True
    assert any("ci/records" in n and ".doodlebug/results" in n for n in d["notes"])
    same = _fresh(tmp_path, "same")
    (same / "doodlebug.toml").write_text('version = 1\n[results]\ndir = "./.doodlebug/results/"\n')
    assert not any("[results]" in n for n in run_json("init", "--repo", str(same))["notes"])
    bad = _fresh(tmp_path, "bad")
    (bad / "doodlebug.toml").write_text("not = [toml\n")
    d = run_json("init", "--repo", str(bad))
    assert any("could not be read" in n for n in d["notes"])
    assert (bad / ".doodlebug" / "results" / "README.md").is_file()


@pytest.mark.parametrize("pattern", [".doodlebug/", "/.doodlebug/results/"])
def test_init_notes_an_ignored_results_directory(tmp_path, pattern):
    r = _fresh(tmp_path)
    (r / ".gitignore").write_text(pattern + "\n")
    d = run_json("init", "--repo", str(r))
    assert any("ignored" in n and "cannot be committed" in n for n in d["notes"])
    assert not any(n.startswith("commit ") for n in d["notes"])
    clean = run_json("init", "--repo", str(_fresh(tmp_path, "clean")))
    assert not any("ignored" in n for n in clean["notes"])


# --- cache --------------------------------------------------------------------------------------
def test_second_query_tokenizes_nothing_and_edits_are_seen(repo, monkeypatch):
    calls = []
    real = keyword.count_terms
    monkeypatch.setattr(keyword, "count_terms", lambda t: calls.append(1) or real(t))
    engine.search("cart", repo=repo)
    first = len(calls)
    assert first == 3
    engine.search("cart", repo=repo)
    assert len(calls) == first
    (repo / "tests/e2e/test_cart.py").write_text(
        "def test_cart_flow(page):\n    brand_new_helper(page)\n"
    )
    d = engine.search("brand_new_helper", repo=repo).to_dict()
    assert len(calls) == first + 1 and d["tests"][0]["id"]["path"] == "tests/e2e/test_cart.py"


def test_nothing_is_written_into_the_repository(repo):
    def snapshot():
        return sorted((str(p), p.stat().st_mtime_ns) for p in (repo / ".git").rglob("*"))

    before = snapshot()
    run_json("index", "--repo", str(repo))
    run_json("query", "cart", "--repo", str(repo))
    run_json("status", "--repo", str(repo))
    assert snapshot() == before
    status = git_(repo, "status", "--porcelain")  # the fixture's own state: clean
    assert status == ""
    assert cache_path().is_file() and cache_path().parent == Path(cache_path().parent)


def test_cache_file_name_carries_the_format_version(monkeypatch):
    from doodlebug import versions

    name = cache_filename()
    monkeypatch.setattr(versions, "CACHE_FORMAT", versions.CACHE_FORMAT + 1)
    assert cache_filename() != name


def test_status_never_creates_the_cache(repo):
    d = run_json("status", "--repo", str(repo))
    assert d["with_keyword_entries"] == 0 and d["cache"]["exists"] is False
    assert not cache_path().parent.exists()
    run_json("index", "--repo", str(repo))
    assert run_json("status", "--repo", str(repo))["with_keyword_entries"] == 3


def test_corrupt_cache_is_set_aside_and_rebuilt(repo):
    cache_path().parent.mkdir(parents=True)
    cache_path().write_bytes(b"this is not a sqlite database" * 100)
    d = run_json("query", "checkout_cart", "--repo", str(repo))
    assert d["returned"] == 3 and any(
        p.name.startswith(cache_filename() + ".corrupt-") for p in cache_path().parent.iterdir()
    )
    assert len(d["notes"]) == 1 and "not in the local cache" in d["notes"][0]


@pytest.mark.skipif(
    hasattr(__import__("os"), "geteuid") and __import__("os").geteuid() == 0,
    reason="root ignores modes",
)
def test_unwritable_cache_still_answers_with_a_note(repo, tmp_path):
    run_json("index", "--repo", str(repo))
    cache_dir = cache_path().parent
    cache_dir.chmod(0o500)
    for f in cache_dir.iterdir():
        f.chmod(0o400)
    try:
        (repo / "tests/e2e/test_new.py").write_text("def test_new():\n    unseen_marker()\n")
        d = run_json("query", "unseen_marker", "--repo", str(repo))
        assert d["tests"][0]["id"]["path"] == "tests/e2e/test_new.py"
        assert any("not saved" in n for n in d["notes"])
        blocked = tmp_path / "file"
        blocked.write_text("x")
        d = run_json(
            "query", "cart", "--repo", str(repo), env={"DOODLEBUG_CACHE": str(blocked / "sub")}
        )
        assert d["returned"] == 4 and any("not writable" in n for n in d["notes"])
    finally:
        cache_dir.chmod(0o700)
        for f in cache_dir.iterdir():
            f.chmod(0o600)


def test_two_processes_can_index_at_once(repo):
    procs = [
        subprocess.Popen(
            [sys.executable, "-m", "doodlebug", "index", "--repo", str(repo)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        for _ in range(2)
    ]
    for p in procs:
        out, err = p.communicate(timeout=60)
        assert p.returncode == 0 and err == "" and json.loads(out)["tests_in_scope"] == 3


# --- offline and consumer-free ------------------------------------------------------------------
def test_query_answers_with_the_network_namespace_blocked(repo):
    unshare = shutil.which("unshare")
    probe = (
        unshare and subprocess.run([unshare, "-rn", "true"], capture_output=True).returncode == 0
    )
    code = (
        "import doodlebug,sys;"
        "print(doodlebug.search('cart',repo=sys.argv[1]).to_dict()['returned'])"
    )
    cli = [sys.executable, "-m", "doodlebug", "query", "cart", "--repo", str(repo), "--compact"]
    lib = [sys.executable, "-c", code, str(repo)]
    for cmd in (cli, lib):
        out = subprocess.run(
            [unshare, "-rn", *cmd] if probe else cmd, capture_output=True, text=True
        )
        assert out.returncode == 0, (
            out.stderr
        )  # when unshare is unavailable the CLI guard is the check
        assert out.stdout.strip()


def test_src_names_no_consumer():
    banned = [
        "the-one",
        "the_one",
        "calcom",
        "cal.com",
        "grafana",
        "discourse",
        "nextjs",
        "next.js",
        "rust-lang",
    ]
    src = Path(__file__).parent.parent / "src"
    for f in [*src.rglob("*.py"), *src.rglob("*.toml"), *src.rglob("*.txt")]:
        text = f.read_text().lower()
        assert not [b for b in banned if b in text], f


# --- extra_tests, for measure only (Mission 02, Flight 4, Leg 1) ------------------------------
def _overlay_world(tmp_path):
    from doodlebug import discover as discover_mod

    r = tmp_path / "ov"
    r.mkdir()
    git_(r, "init", "-q", "-b", "main")
    cfg = 'version = 1\n[[tests]]\npaths = ["tests/e2e/*.py", "flows/*.py"]\nexpensive = true\n'
    commit(r, {"doodlebug.toml": cfg, "tests/e2e/test_a.py": "def test_a():\n    alpha()\n"})
    first = git_(r, "rev-parse", "HEAD").strip()
    commit(
        r,
        {
            "tests/e2e/test_later.py": "def test_later():\n    zebra_marker()\n",
            "flows/flow.py": "def flow():\n    zebra_flow()\n",
        },
    )
    later = git_(r, "rev-parse", "HEAD").strip()
    from doodlebug import git as dgit

    repo = dgit.open_repo(r)
    from doodlebug.config import load

    found = discover_mod.discover(repo, load(r / "doodlebug.toml"), rev=later).tests
    return (
        r,
        first,
        found["tests/e2e/test_later.py"],
        found["tests/e2e/test_a.py"],
        found["flows/flow.py"],
    )


def test_an_overlay_test_is_searchable_countable_and_known_to_the_query(tmp_path):
    r, first, later, a, flow = _overlay_world(tmp_path)
    d = engine.search(
        "zebra_marker", repo=r, rev=first, keyword_only=True, extra_tests=[later]
    ).to_dict()
    assert d["tests"][0]["id"]["path"] == "tests/e2e/test_later.py"
    assert d["total_tests"] == 2
    ix = engine.index(repo=r, rev=first, keyword_only=True, extra_tests=[later])
    assert ix["tests_in_scope"] == 2
    assert engine.index(repo=r, rev=first, keyword_only=True)["tests_in_scope"] == 1
    # the tree wins over an overlay test of the same id, and a repeated id counts once
    assert (
        engine.index(repo=r, rev=first, keyword_only=True, extra_tests=[a, later, later])[
            "tests_in_scope"
        ]
        == 2
    )
    # a query that names the overlay test's path knows it is a test, not code to search for
    diff = (
        "diff --git a/flows/flow.py b/flows/flow.py\n"
        "--- a/flows/flow.py\n+++ b/flows/flow.py\n@@ -1 +1 @@\n-x\n+y\n"
    )
    ids = ["tests/e2e/test_a.py", "flows/flow.py"]
    assert keyword.analyze(diff, ids).no_query is not None
    assert keyword.analyze(diff, ids[:1]).no_query is None
    named = engine.search(diff, repo=r, rev=first, keyword_only=True, extra_tests=[flow])
    assert named.to_dict()["no_query"] is not None
    unnamed = engine.search(diff, repo=r, rev=first, keyword_only=True)
    assert unnamed.to_dict()["no_query"] is None


def test_extra_tests_none_is_the_same_as_omitting_it(tmp_path):
    r, first, *_ = _overlay_world(tmp_path)

    def run(**kw):
        d = engine.search("alpha", repo=r, rev=first, keyword_only=True, **kw).to_dict()
        d["index"]["refresh_seconds"] = 0
        return d

    assert run() == run(extra_tests=None)


def test_an_extra_test_must_be_read_from_git(tmp_path):
    from dataclasses import replace

    r, first, later, *_ = _overlay_world(tmp_path)
    disk = replace(later, members=[replace(later.members[0], source="disk")])
    with pytest.raises(ValueError):
        engine.search("x", repo=r, rev=first, keyword_only=True, extra_tests=[disk])


def test_the_query_path_never_passes_extra_tests():
    src = Path(doodlebug.__file__).parent
    for name in ("cli.py", "mcp_server.py", "report.py"):
        assert "extra_tests" not in (src / name).read_text(), name
