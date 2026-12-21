from pathlib import Path

import pytest

from doodlebug import config, git
from doodlebug.config import ConfigError, UsageError, parse, parse_budget
from tests.conftest import dbug
from tests.conftest import git as git_


def test_valid_config_with_defaults():
    cfg = parse(
        'version = 1\n[[tests]]\npaths = ["a/**"]\nsiblings = [".stderr"]\nexclude = ["a/x/**"]\n'
    )
    (entry,) = cfg.tests
    assert (entry.paths, entry.exclude, entry.siblings, entry.expensive) == (
        ("a/**",),
        ("a/x/**",),
        (".stderr",),
        False,
    )
    assert cfg.model_source == "default" and cfg.budget.value == 20 and cfg.refresh_budget == 3.0


def test_model_and_query_sections():
    rev = "a" * 40
    cfg = parse(
        f'version = 1\n[model]\nrepo = "o/m"\nrevision = "{rev}"\n'
        '[query]\nbudget = "5%"\nrefresh_budget = 1\n'
    )
    assert (cfg.model_source, cfg.model_revision, cfg.budget.kind, cfg.refresh_budget) == (
        "config",
        rev,
        "fraction",
        1.0,
    )
    assert parse("version = 1\n").tests == ()
    assert not parse("version = 1\n").auto_index  # off by default
    assert parse("version = 1\n[index]\nauto = true\n").auto_index


@pytest.mark.parametrize(
    "text, fragment",
    [
        ("[[tests]]\npaths = ['a']\n", "version"),
        ("version = 2\n", "version"),
        ("version = 1\nbogus = 1\n", "unknown key"),
        ("version = 1\n[[tests]]\nexpensive = true\n", "paths"),
        ("version = 1\n[[tests]]\npaths = ['a']\nfoo = 1\n", "unknown key"),
        ("version = 1\n[[tests]]\npaths = ['a']\nsiblings = ['stderr']\n", "siblings"),
        ('version = 1\n[model]\nrepo = "o/m"\nrevision = "main"\n', "40 or 64 hex"),
        ("version = 1\n[query]\nbudget = 0\n", "at least 1"),
        ("version = 1\n[query]\nrefresh_budget = nan\n", "refresh_budget"),
        ("version = 1\n[query]\nrefresh_budget = inf\n", "refresh_budget"),
        ("version = 1\n[query]\nrefresh_budget = -1\n", "refresh_budget"),
        ('version = 1\n[cache]\npath = "/x"\n', "DOODLEBUG_CACHE"),
        ("version = [\n", "invalid TOML"),
        ('version = 1\n[index]\nauto = "yes"\n', r"\[index\] `auto`"),
        ("version = 1\n[index]\nauto = true\nspeed = 1\n", "unknown key"),
        ("version = 1\n[results]\ndir = '../x'\n", r"\[results\] `dir`"),
        ("version = 1\n[results]\nfolder = 'x'\n", "unknown key"),
        ("version = 1\n[results]\ntarget = 3\n", r"\[results\] `target`"),
        ("version = 1\n[results]\ntarget = 'a:b'\n", r"\[results\] `target`"),
        ("version = 1\n[results]\ntarget = ''\n", r"\[results\] `target`"),
        ("version = 1\n[results]\nexclude = 'a'\n", "`exclude` in \\[results\\] must be a list"),
        ("version = 1\n[results]\nexclude = [1]\n", "must be a list of non-empty strings"),
        ("version = 1\n[results]\nexclude = ['']\n", "must be a list of non-empty strings"),
        (f"version = 1\n[results]\ntarget = '{'a' * 201}'\n", "200 characters"),
        *[
            (f'version = 1\n[model]\nrepo = "{r}"\nrevision = "{"a" * 40}"\n', "owner/name")
            for r in ("../x", "a/..", "o", "o/m/n", "-o/m")
        ],
    ],
)
def test_invalid_config_is_an_error(text, fragment):
    with pytest.raises(ConfigError, match=fragment):
        parse(text)


@pytest.mark.parametrize("bad", ["0", "-3", "0%", "101%", "abc", "2.5", "%", True])
def test_bad_budgets(bad):
    with pytest.raises(UsageError):
        parse_budget(bad)


def test_budget_resolution():
    assert parse_budget("5%").resolve(30) == 2
    assert parse_budget("1%").resolve(3) == 1
    assert parse_budget(20).resolve(5) == 5
    assert parse_budget("20").resolve(0) == 0


def test_locate_precedence(repo, tmp_path, monkeypatch):
    r = git.open_repo(repo)
    assert config.locate(r, None) == repo.resolve() / "doodlebug.toml"
    monkeypatch.setenv("DOODLEBUG_CONFIG", "/env.toml")
    assert config.locate(r, None) == Path("/env.toml")
    assert config.locate(r, "/flag.toml") == Path("/flag.toml")


def test_config_never_comes_from_a_rev_tree(repo, tmp_path):
    """A config committed in the tree is ignored under --rev when a working-tree one differs."""
    (repo / "doodlebug.toml").write_text(
        'version = 1\n[[tests]]\npaths = ["zzz/**"]\n'
    )  # uncommitted
    out = dbug("query", "cart", "--repo", str(repo), "--rev", "HEAD")
    assert out.returncode == 0 and '"total_tests": 0' in out.stdout


def test_bare_repo_needs_a_config(repo, tmp_path):
    bare = tmp_path / "bare.git"
    git_(tmp_path, "clone", "-q", "--bare", str(repo), str(bare))
    out = dbug("query", "cart", "--repo", str(bare), "--rev", "HEAD")
    assert out.returncode == 2 and "--config" in out.stderr
    assert out.stdout.startswith("{") and '"error"' in out.stdout
    ok = dbug(
        "query",
        "cart",
        "--repo",
        str(bare),
        "--rev",
        "HEAD",
        "--config",
        str(repo / "doodlebug.toml"),
    )
    assert ok.returncode == 0 and '"total_tests": 3' in ok.stdout


def test_model_pin_honours_env_config_outside_a_repository(tmp_path, monkeypatch):
    from doodlebug import engine

    cfg = tmp_path / "elsewhere.toml"
    pin = "a" * 40
    cfg.write_text(
        f'version = 1\n[[tests]]\npaths = ["t/**"]\n[model]\nrepo = "x/y"\nrevision = "{pin}"\n'
    )
    plain = tmp_path / "not-a-repo"
    plain.mkdir()
    assert engine.model_pin(plain, None) == (
        config.DEFAULT_MODEL_REPO,
        config.DEFAULT_MODEL_REVISION,
    )
    monkeypatch.setenv("DOODLEBUG_CONFIG", str(cfg))
    assert engine.model_pin(plain, None) == ("x/y", pin)


def test_results_target_is_read_validated_and_absent_by_default():
    assert parse("version = 1\n").results_target is None
    assert parse("version = 1\n[results]\ndir = 'x'\n").results_target is None
    assert parse("version = 1\n[results]\ntarget = 'release/1'\n").results_target == "release/1"
    assert parse(f"version = 1\n[results]\ntarget = '{'a' * 200}'\n").results_target == "a" * 200


def test_results_exclude_is_read_and_empty_by_default():
    assert parse("version = 1\n").results_exclude == ()
    assert parse("version = 1\n[results]\ndir = 'x'\n").results_exclude == ()
    cfg = parse("version = 1\n[results]\nexclude = ['fixtures/**', 'data/*.json']\n")
    assert cfg.results_exclude == ("fixtures/**", "data/*.json")
    assert parse("version = 1\n[results]\nexclude = []\n").results_exclude == ()


@pytest.mark.parametrize(
    ("expensive", "scope", "want"),
    [
        (True, "all", "all"),
        (False, None, "all"),
        (False, "expensive", "all"),
        (True, None, "expensive"),
        (True, "expensive", "expensive"),
    ],
)
def test_effective_scope(expensive, scope, want):
    entry = config.TestEntry(paths=("a/**",), expensive=expensive)
    assert config.effective_scope(config.Config(tests=(entry,)), scope) == want
