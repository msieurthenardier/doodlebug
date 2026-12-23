"""The switch (Flight 5, DD1-DD4, DD10, DD11): which model searches use, the gate, the fallback,
train's index and pointer steps, and status. No test here fits a model: a saved copy of the tiny
model stands in for a trained one (its own vector key), and `train`'s fit is replaced."""

from __future__ import annotations

import ast
import json
import os
import shutil
import subprocess
from dataclasses import replace
from pathlib import Path

import pytest

from doodlebug import (
    active,
    background,
    cache,
    engine,
    git,
    measure,
    models,
    report,
    semantic,
    train,
)
from doodlebug import config as config_mod
from doodlebug.pipeline import vectors
from tests.conftest import CONFIG, TINY_REPO, TINY_REV, commit, with_tiny_model
from tests.conftest import git as run_git
from tests.test_train import _build_world

PASSED = {"passed": True, "reasons": []}
FAILED = {"passed": False, "reasons": ["3 of 8 eval keys"]}
BASE = (TINY_REPO, TINY_REV)


@pytest.fixture(autouse=True)
def _fresh_verification():
    semantic._VERIFIED.clear()
    yield
    semantic._VERIFIED.clear()


def _project(root) -> str:
    return models.project_id(git.open_repo(root))


def _save(root, tmp_path, *, variant: int = 0) -> str:
    """The tiny model saved as a trained one; a ``variant`` differs in one weight byte."""
    src = tmp_path / f"trained-{variant}"
    shutil.copytree(semantic.snapshot_dir(*BASE), src, dirs_exist_ok=True)
    if variant:
        raw = bytearray((src / "model.safetensors").read_bytes())
        raw[-variant] ^= 1
        (src / "model.safetensors").write_bytes(bytes(raw))
    return models.save(_project(root), "shipped", src, {})


def _point(root, revision, gate=PASSED, base=BASE) -> None:
    active.write_pointer(_project(root), revision, base, gate)


def _use(root, use: str, extra: str = "") -> config_mod.Config:
    (root / "doodlebug.toml").write_text(with_tiny_model(CONFIG) + f'use = "{use}"\n{extra}')
    return config_mod.load(root / "doodlebug.toml")


def _weights(root, revision) -> Path:
    return cache.models_dir() / _project(root) / revision / "model.safetensors"


def _search(root, text="checkout_cart", **kw) -> dict:
    return engine.search(text, repo=root, **kw).to_dict()


# --- config ------------------------------------------------------------------------------------
def test_use_needs_no_repo_and_rejects_other_values():
    head = 'version = 1\n[[tests]]\npaths = ["t/**"]\n[model]\n'
    cfg = config_mod.parse(head + 'use = "stock"\n')
    assert (cfg.model_use, cfg.model_source) == ("stock", "default")
    assert cfg.model_repo == config_mod.DEFAULT_MODEL_REPO
    assert config_mod.parse("version = 1\n").model_use == "auto"
    for bad, why in (
        ('use = "best"\n', "`use` must be"),
        ('use = "auto"\nrepo = "a/b"\n', "exact"),
    ):
        with pytest.raises(config_mod.ConfigError, match=why):
            config_mod.parse(head + bad)


# --- selection ---------------------------------------------------------------------------------
def test_select_by_use_gate_pointer_and_base(semrepo, tmp_path):
    repo = git.open_repo(semrepo)
    rev = _save(semrepo, tmp_path)

    def pick(use):
        return active.select(repo, _use(semrepo, use))

    none = pick("auto")  # no pointer
    assert not none.trained and none.problem is None
    _point(semrepo, rev)
    for use in ("auto", "trained"):
        s = pick(use)
        assert s.trained and s.config.model_revision == rev and s.config.model_source == "local"
        assert s.stock.model_repo == TINY_REPO
    s = pick("stock")
    assert not s.trained and s.problem is None
    _point(semrepo, rev, gate=FAILED)
    assert pick("trained").trained
    s = pick("auto")
    assert (s.trained, s.kind) == (False, "gate") and "3 of 8 eval keys" in s.problem
    for gate in ("yes", [1]):  # a hand-edited gate has not passed, and fails no search
        _point(semrepo, rev, gate=gate)
        assert pick("auto").kind == "gate", gate
    _point(semrepo, rev, base=("other/model", "a" * 40))
    s = pick("trained")
    assert (s.trained, s.kind) == (False, "base") and "other/model" in s.problem
    _point(semrepo, "b" * 64)
    s = pick("trained")
    assert (s.trained, s.kind) == (False, "missing") and "missing" in s.problem
    pointer = cache.models_dir() / _project(semrepo) / active.POINTER
    for text in ("{", "[]", '{"revision": "../x", "base": {}}', f'{{"revision": "{rev}"}}'):
        pointer.write_text(text)
        s = pick("trained")
        assert (s.trained, s.kind) == (False, "pointer") and s.problem, text
    local = active.trained_config(_use(semrepo, "auto"), "c" * 40, "d" * 64)
    s = active.select(repo, local)
    assert s.config is local and not s.trained


def test_select_never_fails_and_makes_no_git_call_without_need(semrepo, tmp_path, monkeypatch):
    repo = git.open_repo(semrepo)
    real = models.project_id
    monkeypatch.setattr(models, "project_id", lambda r: pytest.fail("a git call"))
    assert active.select(repo, _use(semrepo, "trained")).problem is None  # no models directory
    assert active.records(repo) == (None, None)
    monkeypatch.setattr(models, "project_id", real)
    _point(semrepo, _save(semrepo, tmp_path))
    monkeypatch.setattr(models, "project_id", lambda r: pytest.fail("a git call"))
    assert active.select(repo, _use(semrepo, "stock")).problem is None
    monkeypatch.setattr(models, "project_id", real)
    shallow = tmp_path / "shallow"
    commit(semrepo, {"x.txt": "x"})
    subprocess.run(
        ["git", "clone", "-q", "--depth", "1", f"file://{semrepo}", str(shallow)], check=True
    )
    s = active.select(git.open_repo(shallow), _use(semrepo, "trained"))
    assert (s.trained, s.kind) == (False, "git") and "shallow" in s.problem

    def broken(r):
        raise OSError("git went away")

    monkeypatch.setattr(models, "project_id", broken)
    s = active.select(repo, _use(semrepo, "trained"))
    assert s.kind == "git" and "git went away" in s.problem


# --- the gate ----------------------------------------------------------------------------------
def _comparison(keys=8, at5=0.0, at10=0.0, excluded=None):
    def case(side):
        runs = {
            f"{r}/diff": {"excluded": "error" if excluded == (side, r) else None}
            for r in ("stock", "trained")
        }
        return {"side": side, "query_source": "diff", "runs": runs}

    return {
        "paired": {
            "trained_minus_stock": {
                "all": {
                    "pairs": keys,
                    "keys": keys,
                    "recall": {"5%": at5, "10%": at10},
                    "bootstrap": {
                        "recall": {
                            "computed": True,
                            "low": {"5%": -0.1, "10%": -0.2},
                            "high": {"5%": 0.1, "10%": 0.2},
                        }
                    },
                }
            }
        },
        "cases": [case("train"), case("eval")],
    }


def test_the_gate_passes_only_when_every_condition_holds():
    good = train.gate(_comparison(), True)
    assert good["passed"] and good["reasons"] == [] and good["keys"] == good["min_keys"] == 8
    assert good["pairs"] == 8 and good["recall"] == {"5%": 0.0, "10%": 0.0}
    assert good["interval"] == {"5%": [-0.1, 0.1], "10%": [-0.2, 0.2]}
    assert train.gate(_comparison(excluded=("train", "stock")), True)["passed"]
    for comparison, valid, why in (
        (_comparison(), False, "not valid"),
        ({"paired": {}, "cases": []}, True, "no comparison"),
        (_comparison(keys=7), True, "7 of 8"),
        (_comparison(at5=-0.01), True, "recall at 5%"),
        (_comparison(at10=-0.01), True, "recall at 10%"),
        (_comparison(excluded=("eval", "stock")), True, "left out"),
        (_comparison(excluded=("eval", "trained")), True, "left out"),
    ):
        got = train.gate(comparison, valid)
        assert not got["passed"] and why in "; ".join(got["reasons"]), why


# --- the engine and the fallback ---------------------------------------------------------------
def _tests(n: int, start: int = 0) -> dict:
    return {
        f"tests/e2e/test_n{i}.py": f"def test_n{i}():\n    checkout_cart({i})\n"
        for i in range(start, n)
    }


@pytest.fixture
def switched(semrepo, tmp_path):
    """A repository switched to a trained model that has no vectors yet; stock is indexed."""
    rev = _save(semrepo, tmp_path)
    engine.index(repo=semrepo, exact_model=True)
    _point(semrepo, rev)
    return semrepo, rev


def test_the_coverage_fallback_asks_for_the_trained_model_once(switched, monkeypatch):
    root, rev = switched
    name = f"local/{_project(root)}"
    monkeypatch.setenv("DOODLEBUG_AUTO_INDEX", "1")
    asked = []

    def hook(req):
        asked.append(req)
        return background.Info("started", "log")

    d = _search(root, background=hook)
    assert d["config"]["model"] == {"repo": TINY_REPO, "revision": TINY_REV}
    assert d["config"]["model_source"] == "config" and d["query"]["mode"] == "fused"
    assert d["index"]["with_vectors"] == 3 and d["index"]["background"] == "started"
    assert "under 90%" in d["notes"][0] and "being built" in d["notes"][0]
    assert [(r.model, r.vectors, r.with_vectors) for r in asked] == [((name, rev), "none", 0)]
    # no vectors ranked: the same model as status, no hook, no note
    for kw in ({"keyword_only": True}, {"text": "  "}):
        d = _search(root, background=hook, **kw)
        assert d["config"]["model"]["repo"] == TINY_REPO and d["index"]["with_vectors"] == 3
        assert not any("trained" in n for n in d["notes"])
    keyword = replace(config_mod.load(root / "doodlebug.toml"), mode="keyword")
    d = _search(root, background=hook, config=keyword)
    assert d["config"]["model"]["repo"] == TINY_REPO and d["notes"] == []
    assert len(asked) == 1
    monkeypatch.delenv("DOODLEBUG_AUTO_INDEX")
    d = _search(root, background=hook)
    assert len(asked) == 1 and "run `dbug index`" in d["notes"][0]

    # status: the served model's counts, the trained model's background build
    held = background.acquire_lock(background.paths_for(asked[0]).lock)
    try:
        monkeypatch.setattr(semantic, "load", lambda *a: pytest.fail("status loaded a model"))
        st = engine.status(repo=root)
    finally:
        os.close(held)
    assert st["model"]["repo"] == TINY_REPO and st["with_vectors"] == 3
    assert st["background"]["state"] == "running"
    assert st["training"]["model"]["kind"] == "stock" and "under 90%" in st["training"]["reason"]
    assert st["training"]["pointer"]["revision"] == rev and st["training"]["latest"] is None


def test_index_builds_the_trained_model_and_searches_then_use_it(switched):
    root, rev = switched
    assert engine.index(repo=root)["blobs_embedded"] == 3
    d = _search(root)
    assert d["config"]["model"]["revision"] == rev and d["config"]["model_source"] == "local"
    assert d["query"]["mode"] == "fused" and d["notes"] == []
    st = engine.status(repo=root)
    assert st["model"]["source"] == "local" and st["training"]["model"]["kind"] == "trained"
    assert st["training"]["reason"] == "the trained model's gate passed"
    # the pointer is read on every call
    _point(root, rev, gate=FAILED)
    assert _search(root)["config"]["model"]["repo"] == TINY_REPO
    assert "gate did not pass" in engine.status(repo=root)["training"]["reason"]
    assert not any("trained" in n for n in _search(root)["notes"])


def test_the_fallback_starts_under_90_percent_and_only_to_a_usable_stock(
    semrepo, tmp_path, monkeypatch
):
    rev = _save(semrepo, tmp_path)
    _point(semrepo, rev)
    shutil.rmtree(semrepo / "tests")
    commit(semrepo, _tests(9))
    assert _search(semrepo)["config"]["model"]["revision"] == rev  # neither has vectors
    engine.index(repo=semrepo)
    commit(semrepo, _tests(10, 9))
    engine.index(repo=semrepo, exact_model=True)
    d = _search(semrepo, refresh_budget=0)
    assert d["config"]["model"]["revision"] == rev and d["index"]["with_vectors"] == 9
    commit(semrepo, _tests(11, 10))
    engine.index(repo=semrepo, exact_model=True)
    d = _search(semrepo, refresh_budget=0)
    assert d["config"]["model"]["repo"] == TINY_REPO and d["index"]["with_vectors"] == 11
    assert "9 tests, under 90% of the stock model's 11" in d["notes"][0]
    monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path / "gone"))  # the base has left the hub cache
    d = _search(semrepo, refresh_budget=0)
    assert d["config"]["model"]["revision"] == rev and d["query"]["mode"] == "fused"


def test_a_trained_model_that_cannot_load_gives_a_fused_stock_answer(switched):
    root, rev = switched
    engine.index(repo=root)
    commit(root, _tests(1))  # a test neither model has
    weights = _weights(root, rev)
    raw = bytearray(weights.read_bytes())
    raw[-1] ^= 0xFF
    weights.write_bytes(bytes(raw))
    pointer = (weights.parents[1] / active.POINTER).read_bytes()
    d = _search(root, refresh_budget=0)
    assert d["config"]["model"]["repo"] == TINY_REPO and d["query"]["mode"] == "fused"
    assert "does not match" in d["notes"][0] and "with the stock model" in d["notes"][0]
    partial = next(n for n in d["notes"] if "under the stock model" in n)
    assert "dbug index" not in partial and not any("keywords only" in n for n in d["notes"][:1])
    assert (weights.parents[1] / active.POINTER).read_bytes() == pointer


def test_a_missing_trained_model_says_so_in_the_query(switched):
    root, rev = switched
    _weights(root, rev).unlink()
    d = _search(root)
    assert d["config"]["model"]["repo"] == TINY_REPO and d["query"]["mode"] == "fused"
    assert d["notes"][0].startswith(f"the trained model {rev[:8]} is missing or incomplete")
    assert not any("trained" in n for n in _search(root, keyword_only=True)["notes"])
    assert "missing" in engine.status(repo=root)["training"]["reason"]


def test_measure_ranks_stock_with_the_configured_model(tmp_path, tiny, monkeypatch):
    repo, cfg = _build_world(tmp_path / "world")
    _point(repo.root, _save(repo.root, tmp_path))
    cfg = replace(cfg, model_use="trained")
    ranked = []
    real = vectors._vector_state

    def spy(p, c):
        ranked.append(p.config.model_repo)
        return real(p, c)

    monkeypatch.setattr(vectors, "_vector_state", spy)
    rep = measure.measure(repo, cfg, target="main", scope="all")
    assert rep["counts"]["stock_calls"] and set(ranked) == {TINY_REPO}


# --- the switch --------------------------------------------------------------------------------
def _switch(root, cfg, revision, verdict=PASSED):
    return train._switch(git.open_repo(root), cfg, _project(root), BASE, revision, verdict)


def _pointed(root):
    return (active.read_pointer(_project(root))[0] or {}).get("revision")


def test_the_switch_indexes_then_moves_and_searches_keep_the_old_model_meanwhile(
    semrepo, tmp_path, monkeypatch
):
    old, new = _save(semrepo, tmp_path), _save(semrepo, tmp_path, variant=1)
    cfg = _use(semrepo, "auto")
    _point(semrepo, old)
    engine.index(repo=semrepo, scope="all")  # the model in use covers `all`
    seen = []
    real = engine.index

    def spied(**kw):
        seen.append(_search(semrepo, keyword_only=True)["config"]["model"]["revision"])
        return real(**kw)

    monkeypatch.setattr(engine, "index", spied)
    got = _switch(semrepo, cfg, new)
    assert got["moved"] and not got["failed"] and got["previous"] == old and got["reason"] is None
    assert [(s["scope"], s["with_vectors"], s["saved"]) for s in got["indexed"]] == [
        ("expensive", 3, True),
        ("all", 4, True),
    ]
    assert seen == [old] * 4 and _pointed(semrepo) == new
    assert _search(semrepo, scope="all")["index"]["with_vectors"] == 4


@pytest.mark.parametrize(
    ("use", "mode", "verdict"),
    [("auto", "fused", FAILED), ("stock", "fused", PASSED), ("trained", "keyword", PASSED)],
)
def test_the_switch_moves_without_an_index_when_none_is_needed(
    semrepo, tmp_path, monkeypatch, use, mode, verdict
):
    new = _save(semrepo, tmp_path)
    cfg = _use(semrepo, use, f'[query]\nmode = "{mode}"\n')
    monkeypatch.setattr(engine, "index", lambda **kw: pytest.fail("indexed"))
    got = _switch(semrepo, cfg, new, verdict)
    assert got["moved"] and got["indexed"] == [] and _pointed(semrepo) == new


def test_a_failed_or_unsaved_index_leaves_the_pointer(semrepo, tmp_path, monkeypatch):
    old, new = _save(semrepo, tmp_path), _save(semrepo, tmp_path, variant=1)
    cfg = _use(semrepo, "trained")
    _point(semrepo, old)
    none = _switch(semrepo, cfg, None)
    assert not none["moved"] and "no shipped model" in none["reason"] and _pointed(semrepo) == old
    real = engine.index

    def unsaved(**kw):
        out = real(**kw)
        out["cache"]["saved"] = False
        return out

    monkeypatch.setattr(engine, "index", unsaved)
    got = _switch(semrepo, cfg, new)
    assert got["failed"] and "not saved" in got["reason"] and _pointed(semrepo) == old
    assert [s["scope"] for s in got["indexed"]] == ["expensive"]  # `all` was not covered
    monkeypatch.setattr(engine, "index", real)
    _weights(semrepo, new).write_bytes(b"not a model")
    got = _switch(semrepo, cfg, new)
    assert got["failed"] and "incomplete" in got["reason"] and _pointed(semrepo) == old

    def killed(*a):
        raise KeyboardInterrupt

    newer = _save(semrepo, tmp_path, variant=2)
    monkeypatch.setattr(active, "write_pointer", killed)
    with pytest.raises(KeyboardInterrupt):
        _switch(semrepo, cfg, newer)
    assert _pointed(semrepo) == old
    assert active.select(git.open_repo(semrepo), cfg).config.model_revision == old


def test_prune_never_removes_the_pointed_model(semrepo, tmp_path):
    revs = [_save(semrepo, tmp_path, variant=v) for v in (1, 2, 3)]
    project = _project(semrepo)
    assert models.prune(project, keep=2, protect=revs[0])["removed"] == []
    assert models.prune(project, keep=2)["removed"] == [revs[0]]


def fake_fit(examples, base_repo, base_revision, device, out_dir, **brakes):
    """``train.fit`` without the fitting: the base model saved as the trained one."""
    shutil.copytree(semantic.snapshot_dir(*BASE), out_dir, dirs_exist_ok=True)
    return {"trained": True, "examples": len(examples), "device": "cpu"}


def test_train_judges_switches_and_records_and_status_says_so(tmp_path, tiny, monkeypatch):
    repo, cfg = _build_world(tmp_path / "world")
    cfg = replace(cfg, model_use="trained")

    monkeypatch.setattr(train, "fit", fake_fit)
    monkeypatch.setattr(train, "TRAIN_MIN_EXAMPLES", 2)
    order = []
    for module, name in ((train, "gate"), (engine, "index"), (active, "write_pointer"),
                         (models, "prune")):  # fmt: skip
        real = getattr(module, name)

        def spy(*a, _real=real, _name=name, **kw):
            if _name != "index" or kw.get("background"):  # measure's indexing is not the switch
                order.append(_name)
            return _real(*a, **kw)

        monkeypatch.setattr(module, name, spy)
    rep = train.train(repo, cfg, target="main")
    assert order[0] == "gate" and order[-2:] == ["write_pointer", "prune"]
    assert set(order[1:-2]) == {"index"}
    assert rep["gate"]["passed"] is False and "eval keys" in "; ".join(rep["gate"]["reasons"])
    assert rep["switch"]["moved"] and rep["switch"]["revision"] == rep["shipped"]["revision"]
    last = json.loads((cache.models_dir() / rep["project"] / active.LAST_TRAIN).read_text())
    assert {"started", "finished", "until", "examples", "gate", "switch", "failure"} <= set(last)
    assert last["cost"] == rep["cost"] and last["cost"]["seconds"]["total"] > 0
    assert {"seconds", "peak_memory", "load_average", "device"} <= set(last["cost"])
    assert last["scope"] == "expensive" and last["base"]["repo"] == TINY_REPO
    assert set(last["comparison"]) == {
        "valid", "cases", "keys", "pairs", "verdict", "recall", "interval",
    }  # fmt: skip
    monkeypatch.setattr(semantic, "load", lambda *a: pytest.fail("status loaded a model"))
    training = engine.status(repo=repo.root, config=cfg)["training"]
    assert report.status(repo=repo.root, config=cfg)["training"] == training  # CLI and MCP
    assert training["use"] == "trained" and training["model"]["kind"] == "trained"
    latest = training["latest"]
    assert set(latest) == {  # the file's cost is not part of status
        "finished", "scope", "until", "base", "examples", "comparison", "failure",
        "gate", "summary", "gate_scored",
    }  # fmt: skip
    assert latest["summary"] == f"{rep['gate']['keys']} of 8 eval keys; the gate did not pass"
    assert latest["gate_scored"] == "the comparison model, not the shipped one"
    assert latest["scope"] == "expensive" and latest["failure"] is None


@pytest.mark.slow
def test_train_until_leaves_the_pointer_and_indexes_nothing_for_it(tmp_path, tiny, monkeypatch):
    repo, cfg = _build_world(tmp_path / "world")
    cfg = replace(cfg, model_use="trained")
    old = _save(repo.root, tmp_path, variant=1)
    _point(repo.root, old)
    pointer = cache.models_dir() / _project(repo.root) / active.POINTER
    before = pointer.read_bytes()
    monkeypatch.setattr(train, "fit", fake_fit)
    monkeypatch.setattr(train, "TRAIN_MIN_EXAMPLES", 2)
    real = engine.index

    def spied(*a, **kw):
        assert not kw.get("background"), "indexed for the switch"  # measure's is not
        return real(*a, **kw)

    monkeypatch.setattr(engine, "index", spied)
    rep = train.train(repo, cfg, target="main", until="2099-01-01")
    switch = rep["switch"]
    assert pointer.read_bytes() == before
    assert not switch["moved"] and not switch["failed"] and switch["indexed"] == []
    assert switch["revision"] == rep["shipped"]["revision"] != old
    assert "--until" in switch["reason"]


# --- layering ----------------------------------------------------------------------------------
SRC = Path(active.__file__).parent


def _ours(path: Path) -> set[str]:
    names = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.ImportFrom) and node.module:
            if node.module == "doodlebug":
                names |= {a.name for a in node.names}
            elif node.module.startswith("doodlebug."):
                names.add(node.module.split(".")[1])
    return names


def test_active_imports_only_the_allowed_modules_and_has_few_importers():
    assert _ours(SRC / "active.py") <= {"models", "semantic", "git", "cache", "config", "errors"}
    assert "torch" not in (SRC / "active.py").read_text().replace("loads no torch", "")
    importers = {p.name for p in SRC.rglob("*.py") if "active" in _ours(p)}
    assert importers <= {"engine.py", "train.py", "report.py", "cli.py", "mcp_server.py"}


def test_a_keyword_query_with_a_pointer_loads_nothing_heavy(switched):
    root, _ = switched
    run_git(root, "status")
    code = (
        "import sys\nfrom doodlebug import engine\n"
        "engine.search('cart', repo=sys.argv[1], keyword_only=True)\n"
        "engine.status(repo=sys.argv[1])\n"
        "assert not [m for m in ('torch', 'transformers', 'numpy') if m in sys.modules]\n"
    )
    import sys

    out = subprocess.run([sys.executable, "-c", code, str(root)], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
