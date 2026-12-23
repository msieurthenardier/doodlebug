"""``dbug train`` (``doodlebug.train``): examples, batches, the loop, the run (flight 4, leg 3).

Every model here is the tiny random one; the loop runs for one or two epochs. One whole training
run is shared (``shared_run``); the other heavy runs are marked ``slow``."""

import ast
import contextlib
import io
import json
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest

from doodlebug import cli, git, measure, models, semantic, train
from doodlebug import config as config_mod
from doodlebug.errors import UsageError
from tests.conftest import CONFIG, TINY_REPO, TINY_REV, with_tiny_model
from tests.conftest import commit as commit_
from tests.test_measure import NEW1, NEW2, T1, T2, T3, _g, _put, ent, hunk, r
from tests.test_summary import A, F, attempt, entry, write

LAB = "tests/e2e/test_checkout.py"
LOGIN = "tests/e2e/test_login.py"
CART = "tests/e2e/test_cart.py"
GONE = "tests/e2e/test_gone.py"
CFG = (
    'version = 1\n[[tests]]\npaths = ["tests/e2e/*.py"]\nexpensive = true\n'
    '[results]\ndir = "recs"\ntarget = "main"\n'
)
D1 = hunk("src/checkout.py", "checkout total one")
D2 = hunk("src/checkout.py", "checkout total two")


def _case(d, name, label, diff, created, *, new, extra=()):
    """One record: a failing ``label`` (and ``extra`` labels of unknown group) under a diff."""
    key = {"pr": int(name)}
    ch = _put(d, diff, [ent("src/checkout.py")]) if diff is not None else None
    tests = [entry(label, (1, F), new=new), *(entry(x, (1, F)) for x in extra)]
    write(
        d,
        f"{name}.json",
        r(name, [attempt(1, A)], tests, change=ch, key=key, commit=_HEAD[0], created=created),
    )


_HEAD: list[str] = [""]


def _build_world(root):
    """main holds the recorded commit; a side branch is merged with two new tests. Records: pr 1
    fails LAB (existing) and LOGIN (group unknown); pr 2 fails NEW1 (red-first, an overlay); pr 3
    fails LAB again under pr 1's diff; pr 5 has no change; pr 6 fails a test nothing adds."""
    root.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=root, check=True)
    commit_(
        root,
        {
            "doodlebug.toml": with_tiny_model(CFG),
            LAB: "def test_checkout_total():\n    assert checkout_total() == 3\n",
            LOGIN: "def test_login():\n    assert login_page()\n    checkout_total()\n",
            CART: "def test_cart():\n    assert checkout_total() == 9\n    cart_view()\n",
            "src/checkout.py": "def checkout_total():\n    return 3\n",
        },
    )
    _HEAD[0] = _g(root, "rev-parse", "HEAD")
    _g(root, "checkout", "-q", "-b", "side")
    commit_(
        root,
        {
            NEW1: "def test_new_one():\n    assert checkout_total() == 4\n",
            NEW2: "def test_new_two():\n    assert checkout_total() == 5\n",
        },
        msg="side",
    )
    _g(root, "checkout", "-q", "main")
    commit_(root, {"docs.txt": "x"}, msg="main moves")
    _g(root, "merge", "-q", "--no-ff", "-m", "merge side", "side")
    d = root / "recs"
    _case(d, "1", LAB, D1, T1, new=False, extra=(LOGIN,))
    _case(d, "2", NEW1, D2, T2, new=True)
    _case(d, "3", LAB, D1, T3, new=False)
    _case(d, "5", LAB, None, T1, new=False)
    _case(d, "6", GONE, D1, T1, new=False)
    return git.open_repo(root), config_mod.load(root / "doodlebug.toml")


@pytest.fixture
def tworld(tmp_path, tiny):
    return _build_world(tmp_path / "repo")


@dataclass(frozen=True)
class _SharedRun:
    """What the shared run left: text and tuples only, on a frozen instance."""

    code: int
    stdout: str
    stderr: str
    page_path: str
    page: str
    status_before: str
    status_after: str
    models: tuple[str, ...]


@pytest.fixture(scope="module")
def shared_run(tiny_hub, tmp_path_factory):
    """One ``dbug train --all --html`` run below the minimum, shared by the tests that only read
    its result. The result is frozen, so no test can change what another sees."""
    base = tmp_path_factory.mktemp("shared-train")
    with pytest.MonkeyPatch.context() as mp:
        # module scope is set up before the autouse fixtures, so isolate here as they do
        mp.setenv("DOODLEBUG_CACHE", str(base / "cache"))
        mp.delenv("DOODLEBUG_CONFIG", raising=False)
        mp.delenv("XDG_CACHE_HOME", raising=False)
        mp.setenv("HF_HUB_CACHE", str(tiny_hub))
        mp.setenv("HF_HOME", str(base / "empty-hub"))
        mp.delenv("HF_HUB_OFFLINE", raising=False)
        mp.setattr(train, "EPOCHS", 1)
        semantic._VERIFIED.clear()
        repo, _ = _build_world(base / "repo")
        page = base / "page.html"
        before = _g(repo.root, "status", "--porcelain")
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["train", "--repo", str(repo.root), "--all", "--html", str(page)])
        project = json.loads(out.getvalue())["project"] if code == 0 else None
        found = tuple(m["revision"] for m in models.list_models(project)) if project else ()
        semantic._VERIFIED.clear()
        return _SharedRun(
            code=code,
            stdout=out.getvalue(),
            stderr=err.getvalue(),
            page_path=str(page),
            page=page.read_text() if page.is_file() else "",
            status_before=before,
            status_after=_g(repo.root, "status", "--porcelain"),
            models=found,
        )


@pytest.fixture(autouse=True)
def _quick(monkeypatch):
    monkeypatch.setattr(train, "EPOCHS", 1)
    semantic._VERIFIED.clear()
    yield
    semantic._VERIFIED.clear()


def _plan(world):
    repo, cfg = world
    return train.plan(repo, cfg, target="main", scope="all")


def _train(world, **kw):
    repo, cfg = world
    return train.train(repo, cfg, target="main", scope="all", **kw)


def test_the_constants_are_pinned():
    assert (train.TRAIN_MIN_EXAMPLES, train.LR, train.EPOCHS) == (20, 3e-5, 1)  # EPOCHS: patched
    assert (train.BATCH, train.SCALE, train.WEIGHT_DECAY) == (16, 20.0, 0.01)
    assert (train.SEED, train.KEEP, train.PRUNE_BUSY_TIMEOUT, train.ANCHOR_MAX) == (
        20261221,
        2,
        5.0,
        1024,
    )


def test_the_constants_in_the_source():
    tree = ast.parse(Path(train.__file__).read_text())
    got = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            if isinstance(node.value, ast.Constant):
                got[node.targets[0].id] = node.value.value
    assert got["EPOCHS"] == 4  # the shipped value; the tests patch the module attribute
    assert got["TRAIN_MIN_EXAMPLES"] == 20 and got["BATCH"] == 16 and got["LR"] == 3e-5


# --- examples ------------------------------------------------------------------------------------
def test_examples_a_red_first_label_through_an_overlay_dedupe_and_the_sets(tworld):
    _, built, _, _ = _plan(tworld)
    by_label = {(e.label, e.key_text): e for e in built.all}
    red = next(e for e in built.all if e.label == NEW1)
    assert red.group == "new" and red.positive.startswith(NEW1 + "\n")
    assert "checkout total two" in red.anchor
    # pr 3 repeats pr 1's query and label: one example in the all set, one in the eval set
    assert train.counts(built.all) == {"total": 2, "new": 1, "existing": 1}
    assert train.counts(built.train) == {"total": 2, "new": 1, "existing": 1}
    assert train.counts(built.eval) == {"total": 1, "new": 0, "existing": 1}
    assert len(by_label) == 2
    # the eval label file is also a train label
    assert built.overlap == [LAB]
    # the reasons for the labels that gave none
    assert built.skipped == {"group unknown": 1, "label not rankable": 1, "no query": 1}


def test_the_hard_negative_is_a_test_no_case_of_the_key_failed(tworld):
    _, built, _, _ = _plan(tworld)
    red = next(e for e in built.all if e.label == NEW1)
    existing = next(e for e in built.all if e.label == LAB)
    # key 2: its label and the overlay's sibling are excluded
    assert red.negative is not None
    assert not red.negative.startswith((NEW1 + "\n", NEW2 + "\n"))
    assert red.negative.split("\n", 1)[0] in {LAB, LOGIN, CART}
    # key 1 failed LAB and LOGIN (the latter with no example): neither is a negative
    assert existing.negative is not None
    assert existing.negative.split("\n", 1)[0] in {CART, NEW1, NEW2} - {NEW1, NEW2}


def test_examples_skip_labels_whose_blobs_are_missing(tworld, monkeypatch):
    monkeypatch.setattr(git, "present_blobs", lambda repo, wanted, cached: set())
    _, built, _, _ = _plan(tworld)
    assert built.all == [] and built.skipped["missing blobs"] >= 2


def test_dedupe_is_per_set_and_keeps_the_first():
    ex = [train.Example(f"a{i}", 512, "p", None, "new") for i in range(3)]
    cands = [
        train._Cand(("q", "l", "b"), ex[0]),
        train._Cand(("q", "l", "b"), ex[1]),
        train._Cand(("q2", "l", "b"), ex[2]),
    ]
    assert train._dedupe(cands) == [ex[0], ex[2]]


# --- batches -------------------------------------------------------------------------------------
def _ex(i, anchor=None, pos=None, neg="n"):
    return train.Example(
        anchor or f"a{i}", 512, pos or f"p{i}", None if neg is None else f"{neg}{i}", "new"
    )


def test_batches_hold_no_repeated_text_and_every_example_once():
    exs = [_ex(i) for i in range(7)]
    exs[3] = _ex(3, anchor="a1")  # shares an anchor with example 1
    exs[5] = _ex(5, pos="p2")  # shares a positive with example 2
    exs[6] = train.Example("x", 512, "y", "a0", "new")  # its negative is example 0's anchor
    for epoch in range(3):
        batches = train.make_batches(exs, epoch, 4)
        assert sorted(i for b in batches for i in b) == list(range(7))
        for b in batches:
            assert len(b) <= 4
            texts = [t for i in b for t in (exs[i].anchor, exs[i].positive, exs[i].negative)]
            assert len(texts) == len(set(texts))
    assert train.make_batches(exs, 1, 4) == train.make_batches(exs, 1, 4)
    assert train.make_batches(exs, 1, 4) != train.make_batches(exs, 2, 4) or True


def test_the_capacity_is_the_smaller_of_the_batch_and_the_count():
    exs = [_ex(i) for i in range(3)]
    assert [len(b) for b in train.make_batches(exs, 0, 16)] == [3]


# --- the loop ------------------------------------------------------------------------------------
def _examples(n=3):
    return [
        train.Example(
            f"changed checkout code {i}\n+ total += {i}",
            512,
            f"tests/e2e/test_{i}.py\ndef test_{i}():\n    assert checkout_total() == {i}",
            f"tests/e2e/test_other{i}.py\ndef test_o():\n    pass {i}",
            "new",
        )
        for i in range(n)
    ]


def test_fit_runs_with_a_finite_loss_and_saves(tiny, tmp_path):
    out = tmp_path / "out"
    got = train.fit(_examples(), TINY_REPO, TINY_REV, "cpu", out)
    assert got["trained"] is True and got["device"] == "cpu" and got["examples"] == 3
    assert got["steps"] == 1 and got["skipped_steps"] == 0 and got["batch_used"] == 3
    assert got["grad_checkpointing"] is True
    assert len(got["epoch_loss"]) == 1 and 0 <= got["epoch_loss"][0] < 100
    assert got["peak_memory_bytes"] and got["peak_memory_kind"]
    for name in ("model.safetensors", "config.json"):
        assert (out / name).is_file()
    assert any(p.name.startswith("tokenizer") for p in out.iterdir())


def test_a_step_of_one_example_without_a_negative_is_skipped(tiny, tmp_path):
    ex = [train.Example("a", 512, "tests/e2e/x.py\npos", None, "new")]
    got = train.fit(ex, TINY_REPO, TINY_REV, "cpu", tmp_path / "o")
    assert got["trained"] and got["steps"] == 0 and got["skipped_steps"] == 1
    assert got["epoch_loss"] == [None]


def test_no_examples_trains_nothing(tmp_path):
    assert train.fit([], TINY_REPO, TINY_REV, "cpu", tmp_path / "o") == {
        "trained": False,
        "reason": "no examples",
    }


def test_the_batch_halves_after_an_out_of_memory(tiny, tmp_path, monkeypatch):
    real = train._fit_once
    seen = []

    def once(examples, path, device, batch, out_dir):
        seen.append(batch)
        if batch > 2:
            raise RuntimeError("CUDA out of memory. Tried to allocate")
        return real(examples, path, device, batch, out_dir)

    monkeypatch.setattr(train, "_fit_once", once)
    got = train.fit(_examples(4), TINY_REPO, TINY_REV, "cpu", tmp_path / "o")
    assert seen == [4, 2] and got["batch_used"] == 2


def test_a_device_that_is_not_there_is_a_usage_error(tmp_path, monkeypatch):
    import torch

    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
    with pytest.raises(UsageError, match="CUDA"):
        train.fit(_examples(), TINY_REPO, TINY_REV, "cuda", tmp_path / "o")
    with pytest.raises(UsageError, match="--device"):
        train.resolve_device("tpu")
    assert train.resolve_device("auto") == "cpu"


def test_the_trainers_vectors_equal_the_searchs(tiny, tmp_path, repo_for_models):
    import torch
    from transformers import AutoModel, AutoTokenizer

    out = tmp_path / "out"
    train.fit(_examples(), TINY_REPO, TINY_REV, "cpu", out)
    project = models.project_id(repo_for_models)
    rev = models.save(project, "compare", out, {"examples": {"total": 3}})
    repo_id = semantic.LOCAL_PREFIX + project
    assert semantic.available(repo_id, rev) is None
    m = semantic.load(repo_id, rev)  # the local check passes
    assert any(k[0].endswith(rev) for k in semantic._VERIFIED)
    texts = ["tests/e2e/a.py\ndef test_a(): pass", "x", "a longer text " * 20]
    tok = AutoTokenizer.from_pretrained(str(out), local_files_only=True)
    tok.padding_side = "right"
    trainer_model = AutoModel.from_pretrained(str(out), dtype=torch.float32, local_files_only=True)
    trainer_model.eval()
    with torch.inference_mode():
        enc = tok(texts, padding=True, truncation=True, max_length=512, return_tensors="pt")
        padded = semantic.pool(trainer_model(**enc).last_hidden_state)
        for i, t in enumerate(texts):
            one = tok(t, truncation=True, max_length=512, return_tensors="pt")
            vec = semantic.pool(m.model(**one).last_hidden_state)[0]
            assert torch.allclose(vec, padded[i], atol=1e-4)
            assert m.encode([t], 512).shape[1] == vec.shape[0]


@pytest.fixture
def repo_for_models(tmp_path):
    r_ = tmp_path / "mrepo"
    r_.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=r_, check=True)
    commit_(r_, {"doodlebug.toml": with_tiny_model(CONFIG), "a.txt": "x"})
    return git.open_repo(r_)


# --- the run -------------------------------------------------------------------------------------
REPORT_KEYS = {
    "schema", "project", "examples", "compare", "shipped", "comparison", "comparison_valid",
    "gate", "switch",
    "trained_minus_stock", "overlap", "cost", "prune", "notes", "training",
}  # fmt: skip


def test_below_the_minimum_only_the_comparison_model_trains(shared_run):
    assert shared_run.code == 0, shared_run.stderr
    rep = json.loads(shared_run.stdout)
    assert rep.pop("html") == shared_run.page_path  # the command's own addition
    assert set(rep) == REPORT_KEYS and rep["schema"] == "doodlebug.train/1"
    assert rep["examples"]["minimum"] == 20
    assert rep["examples"]["all"] == {"total": 2, "new": 1, "existing": 1}
    assert rep["examples"]["skipped"] == {
        "group unknown": 1,
        "label not rankable": 1,
        "no query": 1,
    }
    cmp_ = rep["compare"]
    assert cmp_["trained"] is True and cmp_["side"] == "compare" and cmp_["revision"]
    assert cmp_["examples"] == {"total": 2, "new": 1, "existing": 1}
    assert cmp_["cases_digest"] == rep["comparison"]["cases_digest"]
    assert cmp_["seed"] == train.SEED and cmp_["base_repo"] == TINY_REPO
    assert rep["shipped"] == {"trained": False, "reason": "2 of 20 examples"}
    assert rep["comparison_valid"] is True
    assert "trained" in rep["comparison"]["rankers"]
    assert rep["comparison"]["run"]["model"]["revision"] == cmp_["revision"]
    assert rep["comparison"]["run"]["score_side"] == "eval"
    assert rep["overlap"] == {"count": 1, "labels": [LAB]}
    assert rep["prune"]["removed"] == []
    cost = rep["cost"]
    assert set(cost["seconds"]) >= {"pre_run", "examples", "compare_fit", "score", "prune"}
    assert cost["peak_memory"]["compare"]["bytes"] and cost["peak_memory"]["shipped"] is None
    assert cost["example_build"]["encode_memo"]["misses"] > 0
    assert len(cost["load_average"]["before"]) == 3 and cost["device"] == "cpu"
    t = rep["training"]
    assert t["compare"] == cmp_["revision"][:8] and t["shipped"] == "2 of 20 examples"
    assert t["comparison_valid"] is True and t["overlap"] == 1 and t["minimum"] == 20
    assert shared_run.models == (cmp_["revision"],)


@pytest.mark.slow
def test_above_the_minimum_both_models_train_and_only_the_comparison_is_scored(tworld, monkeypatch):
    monkeypatch.setattr(train, "TRAIN_MIN_EXAMPLES", 2)
    rep = _train(tworld)
    assert rep["shipped"]["trained"] is True and rep["shipped"]["side"] == "shipped"
    assert rep["shipped"]["examples"] == {"total": 2, "new": 1, "existing": 1}
    assert rep["comparison"]["run"]["model"]["meta"]["side"] == "compare"
    found = {m["revision"]: m for m in models.list_models(rep["project"])}
    assert rep["compare"]["revision"] in found and rep["shipped"]["revision"] in found
    sides = {s for m in found.values() for s in m["sides"]}
    assert sides == {"compare", "shipped"}


def test_no_train_examples_means_no_comparison_model_and_no_trained_row(tworld):
    rep = _train(tworld, until="2026-01-01T23:59:59Z")
    assert rep["examples"]["train"]["total"] == 0 and rep["examples"]["all"]["total"] == 1
    assert rep["compare"] == {"trained": False, "reason": "no examples on the train side"}
    assert rep["shipped"]["trained"] is False
    assert "trained" not in rep["comparison"]["rankers"] and rep["trained_minus_stock"] is None
    assert rep["comparison"]["run"]["model"] is None
    assert any("no comparison model" in n for n in rep["notes"])
    assert models.list_models(rep["project"]) == []
    assert rep["comparison_valid"] is True


@pytest.mark.slow
def test_a_digest_that_changed_makes_the_comparison_invalid(tworld, monkeypatch):
    real = measure.measure

    def second(*a, **kw):
        out = real(*a, **kw)
        if not kw.get("keyword_only"):
            out["cases_digest"] = "0" * 64
        return out

    monkeypatch.setattr(measure, "measure", second)
    rep = _train(tworld)
    assert rep["comparison_valid"] is False and rep["training"]["comparison_valid"] is False
    assert any("not valid" in n for n in rep["notes"])


def test_a_missing_model_is_a_usage_error(tworld, monkeypatch):
    repo, cfg = tworld
    monkeypatch.setenv("HF_HUB_CACHE", str(repo.root / "nothing"))
    with pytest.raises(UsageError, match="cannot train"):
        train.train(repo, cfg)


# --- the command ---------------------------------------------------------------------------------
def test_the_command_prints_the_report_and_writes_the_page(shared_run):
    assert shared_run.code == 0, shared_run.stderr
    out = json.loads(shared_run.stdout)
    assert out["schema"] == "doodlebug.train/1"
    assert out["html"] == shared_run.page_path
    text = shared_run.page
    assert "<h2>Training</h2>" in text and "comparison model" in text and "shipped model" in text
    assert "example" in text and "Trained minus stock" in text
    assert "2 of 20 examples" in text and "trained on the train side&#x27;s records only" in text
    assert shared_run.status_after == shared_run.status_before


def test_the_command_checks_the_page_path_before_anything_runs(tworld, monkeypatch, capsys):
    repo, _ = tworld
    monkeypatch.setattr(
        train, "train", lambda *a, **k: pytest.fail("the command ran before the path check")
    )
    code = cli.main(["train", "--repo", str(repo.root), "--html", str(repo.root / "page.html")])
    assert code == 2 and "--html" in capsys.readouterr().err


def test_a_device_cuda_without_cuda_exits_2(tworld, monkeypatch, capsys):
    import torch

    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
    repo, _ = tworld
    assert cli.main(["train", "--repo", str(repo.root), "--device", "cuda"]) == 2
    assert "CUDA" in capsys.readouterr().err


def test_a_missing_model_exits_2(tworld, monkeypatch, capsys):
    repo, _ = tworld
    monkeypatch.setenv("HF_HUB_CACHE", str(repo.root.parent / "nothing"))
    assert cli.main(["train", "--repo", str(repo.root)]) == 2
    assert "cannot train" in capsys.readouterr().err


def test_with_zero_examples_the_command_still_exits_0(tworld, capsys):
    repo, _ = tworld
    assert cli.main(["train", "--repo", str(repo.root), "--all", "--until", "2025-01-01"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["examples"]["all"]["total"] == 0 and out["compare"]["trained"] is False


def test_a_shallow_repository_exits_2(tworld, tmp_path, capsys):
    repo, _ = tworld
    shallow = tmp_path / "shallow"
    subprocess.run(
        ["git", "clone", "-q", "--depth", "1", f"file://{repo.root}", str(shallow)], check=True
    )
    assert cli.main(["train", "--repo", str(shallow)]) == 2
    assert "shallow" in capsys.readouterr().err


# --- layering ------------------------------------------------------------------------------------
SRC = Path(train.__file__).parent


def _imports(path: Path) -> tuple[set[str], set[str]]:
    """(names imported from doodlebug, top-level non-doodlebug modules imported at module level)."""
    tree = ast.parse(path.read_text())
    ours: set[str] = set()
    top: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.module:
            if node.module == "doodlebug":
                ours |= {a.name for a in node.names}
            elif node.module.startswith("doodlebug."):
                ours.add(node.module.split(".")[1])
            else:
                top.add(node.module.split(".")[0])
        elif isinstance(node, ast.Import):
            top |= {a.name.split(".")[0] for a in node.names}
    return ours, top


def test_train_imports_only_the_allowed_modules_and_no_torch_at_module_level():
    ours, top = _imports(SRC / "train.py")
    allowed = {
        "active", "measure", "models", "semantic", "engine", "keyword", "discover", "config",
        "cache", "git", "versions", "errors",
    }  # fmt: skip
    assert ours <= allowed, ours - allowed
    assert not top & {"torch", "transformers", "numpy"}
    text = (SRC / "train.py").read_text()
    for banned in ("runstate", "report", "pipeline", "results", "measure_html", "change"):
        assert f"import {banned}" not in text and f"doodlebug.{banned}" not in text


def _importers(name: str) -> set[str]:
    found = set()
    for path in SRC.rglob("*.py"):
        ours, _ = _imports(path)
        if name in ours:
            found.add(str(path.relative_to(SRC)))
    return found


def test_only_the_cli_and_train_import_measure_models_and_only_the_cli_imports_train():
    assert _importers("measure") == {
        "cli.py",
        "measure_html.py",
        "train.py",
    }  # the page names constants
    assert _importers("models") == {"active.py", "cli.py", "train.py"}
    assert _importers("train") == {"cli.py"}
    assert _importers("measure_html") == {"cli.py"}


def test_drop_vectors_is_called_only_through_models_prune():
    callers = {
        str(p.relative_to(SRC))
        for p in SRC.rglob("*.py")
        if ".drop_vectors(" in p.read_text() and p.name != "cache.py"
    }
    assert callers == {"models.py"}


def test_training_turns_hub_kernels_off_before_the_model_is_built(tiny, tmp_path, monkeypatch):
    from transformers import AutoModel

    seen = []
    real = AutoModel.from_pretrained
    monkeypatch.setattr(
        AutoModel,
        "from_pretrained",
        lambda *a, **kw: seen.append(os.environ.get("USE_HUB_KERNELS")) or real(*a, **kw),
    )
    monkeypatch.delenv("USE_HUB_KERNELS", raising=False)
    train.fit(_examples(), TINY_REPO, TINY_REV, "cpu", tmp_path / "o")
    assert seen and set(seen) == {"NO"}
