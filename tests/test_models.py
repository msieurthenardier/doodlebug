"""Trained models (``doodlebug.models``): saving, identity, loading, retention (flight 4, leg 2)."""

import ast
import hashlib
import json
import os
import subprocess
from dataclasses import replace
from pathlib import Path

import pytest

import doodlebug
from doodlebug import cache as cache_mod
from doodlebug import config as config_mod
from doodlebug import engine, git, models, semantic
from doodlebug.cache import Cache
from doodlebug.errors import UsageError
from tests.conftest import FILES, TINY_REPO, TINY_REV, commit, dbug
from tests.conftest import git as run_git


@pytest.fixture(autouse=True)
def _fresh_verification():
    semantic._VERIFIED.clear()
    yield
    semantic._VERIFIED.clear()


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "proj"
    r.mkdir()
    run_git(r, "init", "-q")
    commit(r, FILES)
    return git.open_repo(r)


def _src(tmp_path, name="src", weights=b"weights-1"):
    """A fake model directory (the saved files need not be a real model)."""
    d = tmp_path / name
    d.mkdir()
    (d / "config.json").write_text("{}")
    (d / "model.safetensors").write_bytes(weights)
    (d / "tokenizer.json").write_text("{}")
    (d / "special_tokens_map.json").write_text("{}")
    (d / "modules.json").write_text("[]")
    (d / "sentence_bert_config.json").write_text("{}")
    (d / "1_Pooling").mkdir()
    (d / "1_Pooling" / "config.json").write_text("{}")
    (d / "pytorch_model.bin").write_bytes(b"pickle")
    return d


STAMP = "2026-01-01T00:00:00.000001+00:00"


def _at(day):
    return day + "T00:00:00.000000+00:00"


def _proj(n="a"):
    return n * 40


def test_the_one_pooling_function_and_models_dir():
    assert cache_mod.models_dir() == cache_mod.cache_dir() / "models"
    import torch

    h = torch.arange(24, dtype=torch.float16).reshape(2, 3, 4) + 1
    v = semantic.pool(h)
    assert v.dtype == torch.float32 and torch.allclose(v.norm(dim=-1), torch.ones(2))


def test_project_id_is_the_first_sorted_root(tmp_path, repo):
    root = run_git(repo.root, "rev-list", "--max-parents=0", "HEAD").strip()
    assert models.project_id(repo) == root
    # a second root (an unrelated history merged in): the smaller id wins, deterministically
    first = run_git(repo.root, "branch", "--show-current").strip()
    run_git(repo.root, "checkout", "-q", "--orphan", "other")
    commit(repo.root, {"x.txt": "x"}, "second root")
    run_git(repo.root, "checkout", "-q", first)
    run_git(repo.root, "merge", "-q", "--allow-unrelated-histories", "-m", "m", "other")
    roots = run_git(repo.root, "rev-list", "--max-parents=0", "HEAD").split()
    assert len(roots) == 2 and models.project_id(repo) == min(roots)
    assert git.root_commits(repo) == sorted(roots)


def test_project_id_refuses_a_shallow_clone_and_an_unborn_head(tmp_path, repo):
    commit(repo.root, {"y.txt": "y"}, "two")
    clone = tmp_path / "shallow"
    subprocess.run(
        ["git", "clone", "-q", "--depth", "1", f"file://{repo.root}", str(clone)], check=True
    )
    with pytest.raises(UsageError, match="history is shallow"):
        models.project_id(git.open_repo(clone))
    empty = tmp_path / "empty"
    empty.mkdir()
    run_git(empty, "init", "-q")
    with pytest.raises(UsageError, match="cannot name the project"):
        models.project_id(git.open_repo(empty))


def test_save_copies_the_allowlist_hashes_and_writes_the_metadata(tmp_path):
    src = _src(tmp_path)
    rev = models.save(_proj(), "compare", src, {"examples": {"new": 2}}, saved=STAMP)
    assert rev == hashlib.sha256(b"weights-1").hexdigest()
    d = cache_mod.models_dir() / _proj() / rev
    assert sorted(p.name for p in d.iterdir()) == [
        "config.json",
        "doodlebug-train.json",
        "model.safetensors",
        "special_tokens_map.json",
        "tokenizer.json",
    ]
    meta = json.loads((d / "doodlebug-train.json").read_text())
    st = (d / "model.safetensors").stat()
    assert meta["sides"] == ["compare"] and meta["revision"] == rev
    assert meta["size"] == st.st_size and meta["mtime_ns"] == st.st_mtime_ns
    assert meta["saved"] == STAMP and meta["examples"] == {"new": 2}
    assert not any(p.name.startswith(".tmp-") for p in d.parent.iterdir())
    assert [m["revision"] for m in models.list_models(_proj())] == [rev]


def test_save_follows_symlinks_and_never_links(tmp_path):
    src = _src(tmp_path)
    real = tmp_path / "blob"
    real.write_bytes(b"linked-weights")
    (src / "model.safetensors").unlink()
    (src / "model.safetensors").symlink_to(real)
    rev = models.save(_proj(), "shipped", src, {})
    f = cache_mod.models_dir() / _proj() / rev / "model.safetensors"
    assert not f.is_symlink() and f.read_bytes() == b"linked-weights"
    assert f.stat().st_nlink == 1


def test_a_crash_before_the_rename_leaves_only_a_tmp_directory(tmp_path, monkeypatch):
    def boom(a, b):
        raise OSError("disk went away")

    monkeypatch.setattr(os, "rename", boom)
    with pytest.raises(OSError):
        models.save(_proj(), "compare", _src(tmp_path), {})
    assert models.list_models(_proj()) == []
    left = list((cache_mod.models_dir() / _proj()).iterdir())
    assert not any(not p.name.startswith(".") for p in left)
    # a leftover .tmp or .tomb directory is never listed or resolved
    for n in (".tmp-abc", f".tomb-{'1' * 64}-x"):
        (cache_mod.models_dir() / _proj() / n).mkdir()
    assert models.list_models(_proj()) == []


def test_identical_weights_add_a_side_and_a_lost_race_does_too(tmp_path, monkeypatch):
    rev = models.save(_proj(), "compare", _src(tmp_path), {"a": 1})
    again = models.save(_proj(), "shipped", _src(tmp_path, "src2"), {"a": 2})
    assert again == rev
    (m,) = models.list_models(_proj())
    assert m["sides"] == ["compare", "shipped"] and m["a"] == 1
    # a rename that loses a race (the target appears first)
    src3 = _src(tmp_path, "src3", weights=b"other")
    other = hashlib.sha256(b"other").hexdigest()
    src4 = _src(tmp_path, "src4", weights=b"other")
    real_rename, fired = os.rename, []

    def racing(a, b):
        if Path(b).name == other and not fired:
            fired.append(1)
            models.save(_proj(), "shipped", src4, {"r": 1})
        return real_rename(a, b)

    monkeypatch.setattr(os, "rename", racing)
    assert models.save(_proj(), "compare", src3, {"r": 2}) == other
    got = next(m for m in models.list_models(_proj()) if m["revision"] == other)
    assert got["sides"] == ["shipped", "compare"] and got["r"] == 1
    assert not any(p.name.startswith(".tmp-") for p in (cache_mod.models_dir() / _proj()).iterdir())


def test_list_models_orders_and_skips_the_incomplete(tmp_path):
    revs = []
    for i in range(3):
        revs.append(
            models.save(
                _proj(),
                "compare",
                _src(tmp_path, f"s{i}", weights=b"w%d" % i),
                {},
                saved=_at(f"2026-01-0{i + 1}"),
            )
        )
    root = cache_mod.models_dir() / _proj()
    (root / revs[1] / "doodlebug-train.json").write_text("not json")
    (root / revs[2] / "tokenizer.json").unlink()
    (root / revs[2] / "special_tokens_map.json").unlink()
    assert [m["revision"] for m in models.list_models(_proj())] == [revs[0]]
    assert models.list_models("f" * 40) == []


def test_resolve_takes_a_full_revision_or_a_unique_prefix(tmp_path, repo):
    project = models.project_id(repo)
    rev = models.save(project, "compare", _src(tmp_path), {})
    assert models.resolve(repo, rev) == (f"local/{project}", rev, models.list_models(project)[0])
    assert models.resolve(repo, rev[:8])[1] == rev
    for bad, why in (("0" * 12, "unknown"), (rev[:7], "too short"), ("", "too short")):
        with pytest.raises(UsageError, match=why) as e:
            models.resolve(repo, bad)
        assert rev[:12] in str(e.value)
    # another project's model is unknown here
    models.save("b" * 40, "compare", _src(tmp_path, "o", weights=b"zzz"), {})
    with pytest.raises(UsageError, match="unknown"):
        models.resolve(repo, hashlib.sha256(b"zzz").hexdigest())


def test_resolve_names_an_ambiguous_prefix(tmp_path, repo):
    project = models.project_id(repo)
    base = cache_mod.models_dir() / project
    for tail in ("a", "b"):
        d = base / (("c" * 8) + tail * 56)
        d.mkdir(parents=True)
        for n in ("config.json", "model.safetensors", "tokenizer.json"):
            (d / n).write_text("x")
        (d / "doodlebug-train.json").write_text(json.dumps({"saved": tail, "sides": []}))
    with pytest.raises(UsageError, match="ambiguous"):
        models.resolve(repo, "c" * 8)


def test_model_path_validates_both_parts_and_never_falls_through_to_the_hub():
    rev = "a" * 64
    p = semantic.model_path(f"local/{'b' * 40}", rev)
    assert p == (cache_mod.models_dir() / ("b" * 40) / rev).absolute() and p.is_absolute()
    assert semantic.model_path(f"local/{'b' * 64}", rev) is not None
    for repo, r in (
        ("local/..", rev),
        ("local/" + "b" * 39, rev),
        ("local/" + "B" * 40, rev),
        ("local/" + "b" * 40 + "/x", rev),
        ("local/" + "b" * 40, "a" * 63),
        ("local/" + "b" * 40, "../" + "a" * 61),
        ("local/" + "b" * 40, "A" * 64),
    ):
        assert semantic.model_path(repo, r) is None
        assert semantic.snapshot_files(repo, r) is None
    assert semantic.model_path("o/n", "rev") == semantic.snapshot_dir("o/n", "rev")


def test_fetch_refuses_a_trained_model():
    with pytest.raises(UsageError, match="is a trained model: nothing to fetch"):
        semantic.fetch("local/" + "b" * 40, "a" * 64)


def test_config_refuses_a_local_repo_before_the_pattern(tmp_path):
    text = (
        'version = 1\n[[tests]]\npaths = ["tests/**/*.py"]\n'
        f'[model]\nrepo = "local/{"b" * 40}"\nrevision = "{"a" * 40}"\n'
    )
    with pytest.raises(config_mod.ConfigError) as e:
        config_mod.parse(text)
    assert str(e.value).endswith(
        "[model] repo: a trained model (local/...) cannot be named: it exists on one machine "
        'only; `[model] use = "trained"` searches with the one `dbug train` switched to'
    )


# --- loading: the check ------------------------------------------------------------------------
@pytest.fixture
def saved(tmp_path, tiny):
    """A tiny model saved as a trained model: (repo name, revision, directory)."""
    snap = semantic.snapshot_dir(TINY_REPO, TINY_REV)
    rev = models.save(_proj(), "compare", snap, {"base": TINY_REPO})
    return f"local/{_proj()}", rev, cache_mod.models_dir() / _proj() / rev


def test_a_saved_model_loads_and_encodes_like_its_source(saved, tiny):
    repo, rev, _ = saved
    assert semantic.available(repo, rev) is None
    a = semantic.load(repo, rev).encode(["def test_x():\n    pass\n"], 64)
    b = semantic.load(TINY_REPO, TINY_REV).encode(["def test_x():\n    pass\n"], 64)
    assert a.tobytes() == b.tobytes()


def test_a_flipped_byte_with_the_size_kept_is_refused(saved):
    repo, rev, d = saved
    f = d / "model.safetensors"
    raw = bytearray(f.read_bytes())
    raw[-1] ^= 0xFF
    f.write_bytes(bytes(raw))
    assert semantic.available(repo, rev) is None  # available() never hashes
    with pytest.raises(ValueError, match="does not match"):
        semantic.load(repo, rev)
    assert not semantic._VERIFIED


def test_only_the_mtime_touched_is_accepted_after_one_hash(saved, monkeypatch):
    repo, rev, d = saved
    semantic.load(repo, rev)
    assert len(semantic._VERIFIED) == 1
    f = d / "model.safetensors"
    os.utime(f, ns=(1_000_000_000, 1_000_000_000))
    calls = []
    real = hashlib.sha256
    monkeypatch.setattr(semantic.hashlib, "sha256", lambda *a: calls.append(1) or real(*a))
    semantic.load(repo, rev)  # a new (path, size, mtime): hashed once, accepted
    semantic.load(repo, rev)  # now memoised
    assert len(calls) == 1 and len(semantic._VERIFIED) == 2


def test_a_changed_size_is_refused_without_hashing(saved, monkeypatch):
    repo, rev, d = saved
    with open(d / "model.safetensors", "ab") as f:
        f.write(b"x")
    monkeypatch.setattr(
        semantic.hashlib, "sha256", lambda *a: pytest.fail("hashed a wrong-size file")
    )
    with pytest.raises(ValueError, match="unusable"):
        semantic.load(repo, rev)
    reason = semantic.available(repo, rev)
    assert reason and "missing or incomplete" in reason


def test_available_says_a_local_model_cannot_be_fetched(tiny):
    reason = semantic.available(f"local/{_proj()}", "c" * 64)
    assert reason == (
        f"the trained model local/{_proj()}@cccccccc is missing or incomplete "
        "(it cannot be fetched); ranked on keywords only"
    )
    assert "dbug model fetch" not in reason


def test_a_missing_file_makes_it_unavailable(saved):
    repo, rev, d = saved
    (d / "config.json").unlink()
    assert "missing or incomplete" in (semantic.available(repo, rev) or "")


def test_status_reports_a_local_model_source(saved, tmp_path):
    repo, rev, d = saved
    root = tmp_path / "proj2"
    root.mkdir()
    run_git(root, "init", "-q")
    commit(root, FILES)
    cfg = config_mod.load(root / "doodlebug.toml")
    cfg = replace(cfg, model_repo=repo, model_revision=rev, model_source="local")
    model = engine.status(repo=root, config=cfg)["model"]
    assert model["source"] == "local" and model["usable"] is True
    (d / "model.safetensors").unlink()
    assert engine.status(repo=root, config=cfg)["model"]["usable"] is False


# --- the cache and retention -------------------------------------------------------------------
def _store(c, spec, n=2):
    key = c.vector_key(spec, create=True)
    c.vector_scope([])
    for i in range(n):
        c.store_vectors(key, f"blob{i}", "t.py", [(0, 1, b"\x00\x01")])
    return key


def test_drop_vectors_removes_one_key_in_one_transaction(tmp_path):
    c = Cache.open()
    a = semantic.vector_spec("local/" + "b" * 40, "a" * 64)
    b = semantic.vector_spec("local/" + "b" * 40, "c" * 64)
    ka, kb = _store(c, a), _store(c, b)
    assert c.drop_vectors(a) == 2 + 2 + 1
    assert c.vector_key(a) is None and c.vector_key(b) == kb
    c.vector_scope([("blob0", "t.py"), ("blob1", "t.py")])
    assert len(c.load_vectors(kb)) == 2 and c.vector_done(kb) == {
        ("blob0", "t.py"),
        ("blob1", "t.py"),
    }
    assert c.drop_vectors(a) is None  # absent
    assert ka != -1


def test_drop_vectors_leaves_a_locked_or_degraded_cache_alone(tmp_path):
    c = Cache.open()
    spec = semantic.vector_spec("local/" + "b" * 40, "a" * 64)
    _store(c, spec)
    other = Cache.open()
    other.conn.execute("BEGIN IMMEDIATE")
    short = Cache.open(busy_timeout=0.05)
    assert short.drop_vectors(spec) is None and short.degraded is None
    other.conn.execute("ROLLBACK")
    assert c.drop_vectors(spec) == 5
    mem = Cache._memory()
    assert mem.drop_vectors(spec) is None


def test_prune_keeps_the_newest_of_each_side_with_their_vectors(tmp_path):
    p = _proj()
    revs = []
    for i in range(3):
        revs.append(
            models.save(
                p,
                "compare",
                _src(tmp_path, f"c{i}", weights=b"c%d" % i),
                {},
                saved=_at(f"2026-01-0{i + 1}"),
            )
        )
    sh = models.save(p, "shipped", _src(tmp_path, "s0", weights=b"s0"), {}, saved=_at("2026-01-09"))
    c = Cache.open(busy_timeout=5.0)
    for rev in [*revs, sh]:
        _store(c, semantic.vector_spec(f"local/{p}", rev))
    out = models.prune(p, keep=2, cache=c)
    assert out["removed"] == [revs[0]] and out["vector_rows"] == 5 and out["notes"] == []
    assert sorted(m["revision"] for m in models.list_models(p)) == sorted([revs[1], revs[2], sh])
    assert c.vector_key(semantic.vector_spec(f"local/{p}", revs[0])) is None
    for rev in (revs[1], revs[2], sh):
        assert c.vector_key(semantic.vector_spec(f"local/{p}", rev)) is not None
    assert not any(x.name.startswith(".tomb-") for x in (cache_mod.models_dir() / p).iterdir())
    out = models.prune(p, keep=0, cache=c)
    assert len(out["removed"]) == 3 and models.list_models(p) == []


def test_prune_keeps_a_model_any_side_keeps_and_notes_a_degraded_cache(tmp_path):
    p = _proj()
    both = models.save(
        p, "compare", _src(tmp_path, "a", weights=b"same"), {}, saved=_at("2026-01-01")
    )
    models.save(p, "shipped", _src(tmp_path, "b", weights=b"same"), {})
    old = models.save(
        p, "compare", _src(tmp_path, "c", weights=b"old"), {}, saved=_at("2025-01-01")
    )
    out = models.prune(p, keep=1, cache=Cache._memory())
    assert out["removed"] == [old] and out["notes"] and out["vector_rows"] == 0
    assert [m["revision"] for m in models.list_models(p)] == [both]


def test_prune_keeps_a_model_one_side_would_drop_while_another_keeps_it(tmp_path):
    p = _proj()

    def save(side, name, day):
        src = _src(tmp_path, name, weights=name.encode())
        return models.save(p, side, src, {}, saved=_at(day))

    both = save("compare", "both", "2026-01-01")
    assert models.save(p, "shipped", _src(tmp_path, "again", weights=b"both"), {}) == both
    middle = save("compare", "middle", "2026-01-02")
    newest = save("compare", "newest", "2026-01-03")
    # compare alone would drop `both`; shipped keeps it
    assert models.prune(p, keep=1)["removed"] == [middle]
    assert sorted(m["revision"] for m in models.list_models(p)) == sorted([both, newest])


def test_prune_treats_a_vanished_directory_as_removed(tmp_path, monkeypatch):
    p = _proj()
    rev = models.save(p, "compare", _src(tmp_path), {})

    def gone(a, b):
        raise FileNotFoundError(a)

    monkeypatch.setattr(os, "rename", gone)
    assert models.prune(p, keep=0)["removed"] == [rev]
    with pytest.raises(ValueError):
        models.prune(p, keep=-1)


# --- layering ----------------------------------------------------------------------------------
def _imports(path):
    names = set()
    for node in ast.walk(ast.parse(Path(path).read_text())):
        if isinstance(node, ast.Import):
            names |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            names.add(base)
            names |= {f"{base}.{a.name}" if base else a.name for a in node.names}
    return names


def test_models_imports_only_the_allowed_modules_and_only_the_cli_and_train_import_it():
    src = Path(doodlebug.__file__).parent
    allowed = {"cache", "git", "errors", "semantic"}
    for n in _imports(src / "models.py"):
        parts = n.split(".")
        if parts[0] == "doodlebug":
            assert len(parts) == 1 or parts[1] in allowed, n
        assert parts[0] not in ("torch", "transformers", "numpy"), n
    assert "models" not in {p for n in _imports(src / "semantic.py") for p in n.split(".")}
    assert "models" not in {p for n in _imports(src / "measure.py") for p in n.split(".")}
    importers = set()
    for f in sorted(src.rglob("*.py")):
        if f.name == "models.py":
            continue
        for n in _imports(f):
            if n == "doodlebug.models" or n.endswith(".models") or n == "doodlebug":
                if n == "doodlebug.models":
                    importers.add(f.name)
        text = f.read_text()
        if "from doodlebug import" in text and "models" in text:
            for node in ast.walk(ast.parse(text)):
                if isinstance(node, ast.ImportFrom) and node.module == "doodlebug":
                    if any(a.name == "models" for a in node.names):
                        importers.add(f.name)
    assert importers == {"active.py", "cli.py", "train.py"}


def test_the_cli_refuses_an_unknown_model_and_keyword_only(tmp_path, repo):
    cfgfile = repo.root / "doodlebug.toml"
    assert cfgfile.is_file()
    out = dbug("measure", "--repo", str(repo.root), "--model", "deadbeef")
    assert out.returncode == 2 and "unknown" in out.stderr
    out = dbug("measure", "--repo", str(repo.root), "--model", "deadbeef", "--keyword-only")
    assert out.returncode == 2 and "--keyword-only" in out.stderr
