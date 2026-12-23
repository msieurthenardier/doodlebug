"""Semantic ranking: chunking, query shapes, fusion, vectors in the cache, the refresh budget and
the fallbacks. The tests use a tiny randomly initialised model (conftest) and need no network."""

import functools
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("torch", reason="the `semantic` extra is not installed")

from doodlebug import engine, git, keyword, semantic  # noqa: E402
from doodlebug.cache import Cache, cache_path  # noqa: E402
from doodlebug.errors import UsageError  # noqa: E402
from doodlebug.pipeline import refresh  # noqa: E402
from tests.conftest import (  # noqa: E402
    CONFIG,
    FILES,
    TINY_REPO,
    TINY_REV,
    commit,
    dbug,
    with_tiny_model,
)
from tests.conftest import git as git_  # noqa: E402


def search(repo, text="checkout_cart", **kw):
    d = engine.search(text, repo=repo, **kw).to_dict()
    d["index"]["refresh_seconds"] = 0
    return d


# --- availability and the model ----------------------------------------------------------------
def test_available_says_why_not(tiny, monkeypatch):
    assert semantic.available(TINY_REPO, TINY_REV) is None
    assert "not in the local cache" in semantic.available("other/model", TINY_REV)
    index = semantic.snapshot_dir(TINY_REPO, TINY_REV) / "model.safetensors.index.json"
    index.write_text(json.dumps({"weight_map": {"a": "model-00002-of-00002.safetensors"}}))
    try:
        assert semantic.snapshot_files(TINY_REPO, TINY_REV) is None  # a shard is missing
    finally:
        index.unlink()
    monkeypatch.setattr("importlib.util.find_spec", lambda name: None)
    assert semantic.available(TINY_REPO, TINY_REV) == semantic.NOT_INSTALLED


def test_load_is_local_only_and_sets_no_environment(tiny, monkeypatch):
    seen = {}
    from transformers import AutoModel

    real = AutoModel.from_pretrained
    monkeypatch.setattr(
        AutoModel, "from_pretrained", lambda *a, **kw: seen.update(kw) or real(*a, **kw)
    )
    semantic.load(TINY_REPO, TINY_REV)
    assert seen["local_files_only"] and seen["trust_remote_code"] is False
    assert seen["use_safetensors"] and seen["revision"] == TINY_REV
    assert "HF_HUB_OFFLINE" not in os.environ


def test_encode_is_batch_independent_by_construction(tiny):
    model = semantic.load(TINY_REPO, TINY_REV)
    calls = []
    inner = model.model

    def spy(**kw):
        calls.append((kw["input_ids"].shape[0], bool(kw["attention_mask"].all())))
        return inner(**kw)

    model.model = spy
    texts = ["short", "a much longer text " * 20, "mid sized text here"]
    together = model.encode(texts, 512)
    assert calls == [(1, True)] * 3  # every forward: one text, no padding
    assert [model.encode([t], 512)[0].tobytes() for t in texts] == [r.tobytes() for r in together]
    assert [r.tobytes() for r in model.encode(texts[::-1], 512)] == [
        r.tobytes() for r in together[::-1]
    ]


# --- chunks and query pieces -------------------------------------------------------------------
def test_chunking_follows_the_research(tiny):
    tok = semantic.load(TINY_REPO, TINY_REV).tok  # one token per byte
    text = "".join(chr(97 + i % 26) for i in range(1000))
    chunks = semantic.chunk("a/b.py", text, tok)
    assert [(c.start, c.end) for c in chunks] == [(0, 480), (416, 896), (832, 1000)]
    assert chunks[1].text == "a/b.py\n" + text[416:896]
    assert semantic.chunk("p.py", "", tok)[0].text == "p.py\n"  # empty: just the path line
    huge = "x" * (32 * 416 + 5000)
    capped = semantic.chunk("p.py", huge, tok)
    assert len(capped) == 32 and capped[-1].start == 31 * 416
    # a huge text is tokenized only as far as needed, with the same chunks
    assert semantic._offsets("y" * 3_000_000, tok, 100) == [(i, i + 1) for i in range(100)]


def test_query_pieces_shapes(tiny):
    tok = semantic.load(TINY_REPO, TINY_REV).tok
    diff = {"src/b.py": ["+  new   line  ", "-old"], "src/a.py": ["+x" + "y" * 400]}
    pieces = semantic.query_pieces("diff", "", ["src/b.py", "src/a.py"], diff, "b", tok)
    assert pieces[0].startswith("file: src/a.py\n+ x" + "y" * 100)
    assert pieces[1] == "file: src/b.py\n+ new   line\n- old"  # stripped, signed, one block
    assert len(pieces[0]) == len("file: src/a.py\n+ ") + 300  # a line is cut at 300 characters
    long = {"src/a.py": ["+" + "z" * 300] * 5}  # about 1,500 tokens: four pieces of <= 480
    cont = semantic.query_pieces("diff", "", ["src/a.py"], long, "b", tok)
    assert len(cont) == 4 and all(c.startswith("file: src/a.py\n") for c in cont)
    many = {f"f{i:02d}.py": ["+x"] for i in range(30)}
    assert len(semantic.query_pieces("diff", "", sorted(many), many, "b", tok)) == 16
    a = semantic.query_pieces("diff", "", ["src/b.py", "src/a.py"], diff, "a", tok)
    assert len(a) == 1 and a[0].startswith("changed files:\nsrc/a.py\nsrc/b.py\n\nfile: src/a.py\n")
    # no changed lines at all: an empty block per code file, in sorted order
    assert semantic.query_pieces("diff", "", ["z.py", "a.py"], {}, "b", tok) == [
        "file: a.py\n",
        "file: z.py\n",
    ]
    assert semantic.query_pieces("text", "free words", [], {}, "b", tok) == ["free words"]


def test_diff_lines_are_kept_with_their_sign():
    diff = "--- a/src/x.py\n+++ b/src/x.py\n@@ -1,2 +1,2 @@\n ctx\n-old_line\n+new_line\n"
    q = keyword.analyze(diff, [])
    assert q.diff_lines == {"src/x.py": ["-old_line", "+new_line"]}
    assert keyword.parse_diff(diff) == {"src/x.py": ["old_line", "new_line"]}


# --- fusion ------------------------------------------------------------------------------------
def test_fusion_complete_partial_and_imputed():
    ids = ["a", "b", "c", "d"]
    f_sp = [1.0, 2.5, 2.5, 4.0]
    # complete: the research's formula, semantic ties share the mean rank, ties by id
    sem = [0.1, 0.9, 0.9, 0.5]
    fused, final, srank = keyword.fuse_semantic(f_sp, sem, ids)
    fe = [4.0, 1.5, 1.5, 3.0]
    assert fused == [1 / (60 + e) + 1 / (60 + s) for e, s in zip(fe, f_sp, strict=True)]
    assert srank == [4, 1, 2, 3] and final == [3, 1, 2, 4]
    # partial: tests without vectors take their SP rank; embedded ranks rescale to the full set
    part, _, srank = keyword.fuse_semantic(f_sp, [None, 0.9, 0.2, None], ids)
    assert srank == [None, 1, 2, None]
    assert part[0] == 1 / (60 + 1.0) * 2 and part[3] == 1 / (60 + 4.0) * 2  # imputed: SP twice
    assert part[1] == 1 / (60 + 1.5) + 1 / (60 + 2.5)  # rank 1 of 2 embedded -> 1.5 of 4
    assert part[2] == 1 / (60 + 3.5) + 1 / (60 + 2.5)  # rank 2 of 2 embedded -> 3.5 of 4


# --- vectors in the cache ----------------------------------------------------------------------
def spec():
    return semantic.vector_spec(TINY_REPO, TINY_REV)


def test_vector_writes_are_one_transaction_and_keys_separate():
    cache = Cache.open()
    key = cache.vector_key(spec(), create=True)
    with pytest.raises(sqlite3.Error):
        cache.store_vectors(key, "b1", "p", [(0, 1, b"\0\0"), (1, 2, object())])  # the second fails
    cache.vector_scope([("b1", "p")])
    assert cache.vector_done(key) == set() and cache.load_vectors(key) == []
    cache.store_vectors(key, "b1", "p", [(0, 1, b"\0\0")])
    assert cache.vector_done(key) == {("b1", "p")}
    other = (TINY_REPO, "f" * 40, *spec()[2:])  # any key part changed: nothing under the new key
    assert cache.vector_key(other) is None and cache.vector_done(None) == set()
    other_key = cache.vector_key(other, create=True)
    assert cache.vector_done(other_key) == set() and cache.vectors_under_other_keys(other_key)
    cache.close()


def test_index_then_fused_query_with_passages(semrepo):
    idx = engine.index(repo=semrepo)
    assert idx["vectors"] == "complete" and idx["with_vectors"] == 3 and idx["chunks_embedded"] == 3
    d = search(semrepo)
    q = d["query"]
    assert (q["kind"], q["chars"], q["mode"], q["shape"], q["pieces"]) == (
        "text",
        13,
        "fused",
        "a",
        1,
    )
    assert (q["term_count"], q["unmatched_count"], q["unmatched_terms"]) == (1, 0, [])
    ix = d["index"]
    assert (ix["vectors"], ix["with_vectors"], ix["without_vectors"]) == ("complete", 3, 0)
    assert d["notes"] == [] and [t["rank"] for t in d["tests"]] == [1, 2, 3]
    scores = [t["score"] for t in d["tests"]]
    assert scores == sorted(scores, reverse=True)
    assert sorted(t["ranks"]["semantic"] for t in d["tests"]) == [1, 2, 3]
    by_path = {t["id"]["path"]: t for t in d["tests"]}
    t = by_path["tests/e2e/test_login.py"]
    assert t["passage"] == {
        "path": "tests/e2e/test_login.py",
        "start_line": 1,
        "end_line": 3,
        "text": FILES["tests/e2e/test_login.py"],
    }
    assert "semantic rank" in t["reason"] and "similarity" in t["reason"]
    assert search(semrepo) == d  # the same query on the same tree gives the same answer
    assert search(semrepo, compact=True)["tests"][0].keys() == {"id", "rank", "score"}


def test_diff_shapes_and_free_text_shape_note(semrepo):
    (semrepo / "src/app/cart.py").write_text(
        "def checkout_cart(items, coupon=None):\n    return total_price(items)\n"
    )
    (semrepo / "src/app/other.py").write_text("def other_thing():\n    return 1\n")
    git_(semrepo, "add", "-N", "src/app/other.py")
    diff = git_(semrepo, "diff")
    engine.index(repo=semrepo)
    b = search(semrepo, diff)["query"]
    assert (b["mode"], b["shape"], b["pieces"]) == ("fused", "b", 2)  # one piece per code file
    a = search(semrepo, diff, shape="a")["query"]
    assert (a["shape"], a["pieces"]) == ("a", 1)
    note = "--shape b applies to diff-shaped text only"
    assert any(note in n for n in search(semrepo, shape="b")["notes"])
    assert not any(note in n for n in search(semrepo, shape="a")["notes"])
    with pytest.raises(UsageError, match="bad shape"):
        engine.search("x", repo=semrepo, shape="c")


def test_keyword_only_and_config_mode_do_not_load_the_model(semrepo):
    engine.index(repo=semrepo)
    d = search(semrepo, keyword_only=True)
    assert d["query"]["mode"] == "keyword" and d["notes"] == []
    assert d["index"]["vectors"] == "complete"  # the true state, read without the model
    assert all(t["ranks"]["semantic"] is None for t in d["tests"])
    (semrepo / "doodlebug.toml").write_text(with_tiny_model(CONFIG + '[query]\nmode = "keyword"\n'))
    assert search(semrepo)["query"]["mode"] == "keyword"


# --- the refresh -------------------------------------------------------------------------------
def test_state_none_loads_no_model_and_the_core_imports_no_ml_libraries(semrepo):
    code = (
        "import sys, json, doodlebug, doodlebug.runstate, doodlebug.results, doodlebug.mapping\n"
        "bad = ('torch', 'transformers', 'numpy', 'mcp', 'anyio', 'pydantic')\n"
        "assert not [m for m in bad if m in sys.modules], 'import'\n"
        "from doodlebug import engine\n"
        "engine.search('checkout_cart', repo=sys.argv[1], keyword_only=True)\n"
        "assert not [m for m in bad if m in sys.modules], 'keyword-only query'\n"
        "d = engine.search('checkout_cart', repo=sys.argv[1]).to_dict()\n"
        "assert not [m for m in bad if m in sys.modules], 'state none'\n"
        "from doodlebug import report\n"
        "s = report.status(repo=sys.argv[1])\n"
        "assert not [m for m in bad if m in sys.modules], 'status'\n"
        "print(json.dumps([d['index']['vectors'], d['notes'], s['vectors']]))\n"
    )
    out = subprocess.run([sys.executable, "-c", code, str(semrepo)], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    vectors, notes, status_vectors = json.loads(out.stdout)
    assert (vectors, status_vectors) == ("none", "none")
    assert len(notes) == 1 and "run `dbug index`" in notes[0]


def test_refresh_budget_starts_a_blob_only_if_its_estimate_fits(tmp_path, tiny, monkeypatch):
    r = tmp_path / "budget"
    r.mkdir()
    git_(r, "init", "-q")
    commit(
        r,
        {
            "tests/e2e/test_a.py": "def test_a():\n    pass\n",
            "doodlebug.toml": with_tiny_model(CONFIG),
        },
    )
    engine.index(repo=r)  # test_a has vectors, so later queries find the state `partial`
    big = "\n".join(f"line_{i} = {i}" for i in range(800))  # about 10,000 bytes: 24 chunks
    files = {f"tests/e2e/test_{n}.py": f"def test_{n}():\n    pass\n" for n in "bc"}
    commit(r, {**files, "tests/e2e/test_big.py": big})

    clock = {"t": 0.0}
    real_encode = semantic.Model.encode

    def slow_encode(self, texts, max_len):  # every chunk "takes" one second
        clock["t"] += len(texts)
        return real_encode(self, texts, max_len)

    monkeypatch.setattr(semantic.Model, "encode", slow_encode)
    real = refresh._refresh_vectors
    monkeypatch.setattr(
        refresh, "_refresh_vectors", functools.partial(real, clock=lambda: clock["t"])
    )
    d = search(r, "nothing_matches_here", refresh_budget=3)
    # test_a already has vectors. b: 1 chunk at 0.2 fits (t=1); then the rate is 1 s per chunk;
    # big: 24 chunks do not fit and are skipped; c: 1 chunk fits (t=2). The query's own encoding
    # is not in the budget.
    assert d["index"]["embedded_blobs"] == 2
    assert (d["index"]["vectors"], d["index"]["without_vectors"]) == ("partial", 1)
    assert any("1 of 4 tests have no vectors" in n and "too large" in n for n in d["notes"])
    ranks = {t["id"]["path"]: t["ranks"]["semantic"] for t in d["tests"]}
    assert ranks["tests/e2e/test_big.py"] is None and ranks["tests/e2e/test_c.py"] is not None
    assert "semantic rank" not in next(
        t["reason"] for t in d["tests"] if t["id"]["path"] == "tests/e2e/test_big.py"
    )
    # a budget of 0 embeds nothing; `dbug index` has no budget and completes it
    clock["t"] = 0.0
    assert search(r, "x_y_z_marker", refresh_budget=0)["index"]["embedded_blobs"] == 0
    assert engine.index(repo=r)["vectors"] == "complete"


def test_a_spent_refresh_budget_stops_all_reads_and_chunking(tmp_path, tiny, monkeypatch):
    r = tmp_path / "spent"
    r.mkdir()
    git_(r, "init", "-q")
    commit(
        r,
        {
            "tests/e2e/test_a.py": "def test_a():\n    pass\n",
            "doodlebug.toml": with_tiny_model(CONFIG),
        },
    )
    engine.index(repo=r)
    names = "bcdefghijk"
    commit(r, {f"tests/e2e/test_{n}.py": f"def test_{n}():\n    pass\n" for n in names})

    clock = {"t": 0.0}
    real_encode = semantic.Model.encode

    def slow_encode(self, texts, max_len):  # every chunk "takes" one second
        clock["t"] += len(texts)
        return real_encode(self, texts, max_len)

    calls = {"read": 0, "chunk": 0}
    real_read, real_chunk = git.read_blobs, semantic.chunk

    def counting_read(*a, **kw):
        calls["read"] += 1
        return real_read(*a, **kw)

    def counting_chunk(*a, **kw):
        calls["chunk"] += 1
        return real_chunk(*a, **kw)

    inside = {}
    real = refresh._refresh_vectors

    def wrapped(*a, **kw):
        calls.update(read=0, chunk=0)
        out = real(*a, clock=lambda: clock["t"], **kw)
        inside.update(calls)
        return out

    monkeypatch.setattr(semantic.Model, "encode", slow_encode)
    monkeypatch.setattr(git, "read_blobs", counting_read)
    monkeypatch.setattr(semantic, "chunk", counting_chunk)
    monkeypatch.setattr(refresh, "READ_BATCH", 2)
    monkeypatch.setattr(refresh, "_refresh_vectors", wrapped)
    d = search(r, "nothing_matches_here", refresh_budget=3)
    # three one-chunk units fit the 3 s budget; then nothing more is read (the third batch of two
    # is never fetched) or chunked, although seven units are left
    assert d["index"]["embedded_blobs"] == 3
    assert inside == {"read": 2, "chunk": 3}
    assert d["index"]["without_vectors"] == len(names) - 3


def dump_vectors(path):
    db = sqlite3.connect(path)
    return {
        (b, p, i): (s, e, v)
        for b, p, i, s, e, v in db.execute(
            'SELECT blob, path, idx, start, "end", vec FROM vec_chunk'
        )
    }


def test_a_complete_refresh_gives_the_same_vectors_and_ranking_as_a_cold_build(
    semrepo, tmp_path, monkeypatch
):
    old = git_(semrepo, "rev-parse", "HEAD").strip()
    commit(
        semrepo,
        {
            "tests/e2e/test_cart.py": "def test_cart_flow(page):\n    brand_new_helper(page)\n",
            "tests/e2e/test_extra.py": "def test_extra(page):\n    " + "extra_step()\n    " * 90,
        },
    )
    monkeypatch.setenv("DOODLEBUG_CACHE", str(tmp_path / "cold"))
    engine.index(repo=semrepo)
    cold = search(semrepo, "cart helper steps")
    monkeypatch.setenv("DOODLEBUG_CACHE", str(tmp_path / "step"))
    engine.index(repo=semrepo, rev=old)  # an older tree's blobs are embedded first
    real = refresh._refresh_vectors
    monkeypatch.setattr(refresh, "_refresh_vectors", functools.partial(real, blob_limit=1))
    seen = []
    while not seen or seen[-1] != "complete":  # one blob per query, until complete
        d = search(semrepo, "cart helper steps")
        seen.append(d["index"]["vectors"])
        assert len(seen) < 10
    assert seen[0] == "partial" and d["index"]["embedded_blobs"] <= 1
    assert d["tests"] == cold["tests"] and d["index"] == cold["index"] | {"embedded_blobs": 1}
    stepped = dump_vectors(tmp_path / "step" / cache_path().name)
    cold_rows = dump_vectors(tmp_path / "cold" / cache_path().name)
    assert cold_rows and {k: stepped[k] for k in cold_rows} == cold_rows  # identical bytes


def test_an_unwritable_cache_uses_vectors_for_this_answer_only(semrepo):
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        pytest.skip("root ignores modes")
    engine.index(repo=semrepo)
    cache_dir = cache_path().parent
    cache_dir.chmod(0o500)
    for f in cache_dir.iterdir():
        f.chmod(0o400)
    try:
        (semrepo / "tests/e2e/test_login.py").write_text("def test_login(page):\n    renamed()\n")
        for _ in range(2):  # the new test is embedded each time: nothing was saved
            d = search(semrepo)
            assert (d["index"]["vectors"], d["index"]["embedded_blobs"]) == ("complete", 1)
            assert any("not saved" in n for n in d["notes"])
    finally:
        cache_dir.chmod(0o700)
        for f in cache_dir.iterdir():
            f.chmod(0o600)


# --- fallbacks and their order -----------------------------------------------------------------
def test_fallback_notes_are_in_a_fixed_order(semrepo, tmp_path, monkeypatch):
    sha = git_(semrepo, "rev-parse", "HEAD:tests/e2e/test_cart.py").strip()
    (semrepo / ".git/objects" / sha[:2] / sha[2:]).unlink()
    git_(semrepo, "update-index", "--assume-unchanged", "doodlebug.toml")
    monkeypatch.setattr(engine, "COLD_KEYWORD_SECONDS", -1.0)
    blocked = tmp_path / "file"
    blocked.write_text("x")
    monkeypatch.setenv("DOODLEBUG_CACHE", str(blocked / "sub"))  # not writable
    args = dict(repo=semrepo, rev="HEAD", config=semrepo / "doodlebug.toml")
    after = ["not writable", "not in this repository", "cold"]

    def check(first):
        notes = engine.search("submit_credentials", **args).to_dict()["notes"]
        assert len(notes) == 4 and first in notes[0]
        assert all(frag in n for frag, n in zip(after, notes[1:], strict=True))

    check("no vectors yet")  # the model is there, the tests have no vectors
    monkeypatch.setattr(semantic, "available", lambda *a: semantic.NOT_INSTALLED)
    check("semantic ranking is not installed")
    monkeypatch.undo()
    monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path / "nowhere"))
    monkeypatch.setenv("DOODLEBUG_CACHE", str(blocked / "sub"))
    monkeypatch.setattr(engine, "COLD_KEYWORD_SECONDS", -1.0)
    check("not in the local cache; run `dbug model fetch`")


def test_state_none_note_and_a_changed_model(semrepo, tiny, tmp_path, monkeypatch):
    d = search(semrepo)
    assert d["index"]["vectors"] == "none" and d["query"]["mode"] == "keyword"
    assert "run `dbug index`" in d["notes"][0] and "another model" not in d["notes"][0]
    engine.index(repo=semrepo)
    hub = tmp_path / "hub2"
    shutil.copytree(tiny, hub)
    snaps = hub / ("models--" + TINY_REPO.replace("/", "--")) / "snapshots"
    new_rev = "f" * 40
    shutil.copytree(snaps / TINY_REV, snaps / new_rev)
    monkeypatch.setenv("HF_HUB_CACHE", str(hub))
    text = CONFIG + f'\n[model]\nrepo = "{TINY_REPO}"\nrevision = "{new_rev}"\n'
    (semrepo / "doodlebug.toml").write_text(text)
    d = search(semrepo)
    assert d["index"]["vectors"] == "none" and "another model or settings" in d["notes"][0]
    assert engine.index(repo=semrepo)["vectors"] == "complete"  # a new key, all rebuilt


def test_extra_missing_in_a_subprocess_answers_keyword_only(semrepo, tmp_path):
    engine.index(repo=semrepo)  # vectors exist, so the query would load the model
    stub = tmp_path / "stub"
    stub.mkdir()
    (stub / "torch.py").write_text("raise ImportError('torch is broken here')\n")
    out = dbug("query", "cart", "--repo", str(semrepo), env={"PYTHONPATH": str(stub)})
    assert out.returncode == 0 and out.stderr == ""
    d = json.loads(out.stdout)
    assert d["query"]["mode"] == "keyword" and d["tests"]
    assert d["notes"][0].startswith("semantic ranking is not installed (import failed:")


# --- the CLI -----------------------------------------------------------------------------------
def test_cli_index_status_query_offline_with_empty_stderr(semrepo):
    (semrepo / "tests/e2e/test_long.py").write_text(
        "def test_long(page):\n" + "    step_number_one(page)\n" * 4000
    )
    unshare = shutil.which("unshare")
    probe = (
        unshare and subprocess.run([unshare, "-rn", "true"], capture_output=True).returncode == 0
    )
    prefix = [unshare, "-rn"] if probe else []  # else the CLI's own guard is the check
    py = [sys.executable, "-m", "doodlebug"]

    def run(*args):
        out = subprocess.run([*prefix, *py, *args], capture_output=True, text=True)
        assert out.returncode == 0 and out.stderr == "", out.stderr
        return json.loads(out.stdout)

    r = str(semrepo)
    assert run("status", "--repo", r)["vectors"] == "none"
    # The slow step, the first embedding, runs in-process (torch is already imported by the other
    # tests); the subprocess `index` is keyword-only, which proves the guard and the empty stderr
    # on the CLI's index path without a third torch import.
    idx = engine.index(repo=semrepo)
    assert idx["vectors"] == "complete" and idx["chunks_embedded"] > 4  # the long file: 32 chunks
    assert run("index", "--repo", r, "--keyword-only")["chunks_embedded"] == 0
    st = run("status", "--repo", r)
    assert (st["vectors"], st["with_vectors"], st["model"]["usable"]) == ("complete", 4, True)
    q = run("query", "step_number_one", "--repo", r, "--shape", "a", "--refresh-budget", "0")
    assert q["query"]["mode"] == "fused" and q["tests"][0]["ranks"]["semantic"]
    lib = (
        "import doodlebug,sys;"
        "print(doodlebug.search('step_number_one',repo=sys.argv[1]).to_dict()['query']['mode'])"
    )
    out = subprocess.run([*prefix, sys.executable, "-c", lib, r], capture_output=True, text=True)
    assert out.returncode == 0 and out.stdout.strip() == "fused" and out.stderr == ""


def test_bad_refresh_budget_is_a_usage_error(semrepo):
    out = dbug("query", "x", "--repo", str(semrepo), "--refresh-budget", "-1")
    assert out.returncode == 2 and "refresh budget" in json.loads(out.stdout)["error"]


# --- model fetch -------------------------------------------------------------------------------
class FakeHub:
    """Stands in for huggingface_hub's network calls (no network, no fake server)."""

    def __init__(self, monkeypatch, listing, tmp_path):
        self.calls = []
        import huggingface_hub

        def list_repo_files(_self, repo, revision=None, **kw):
            self.calls.append(("list", repo, revision))
            return listing

        def snapshot_download(repo, revision=None, cache_dir=None, allow_patterns=None, **kw):
            self.calls.append(("download", repo, revision, allow_patterns))
            snap = Path(cache_dir) / ("models--" + repo.replace("/", "--")) / "snapshots" / revision
            snap.mkdir(parents=True)
            for name in ("config.json", "model.safetensors", "tokenizer.json"):
                (snap / name).write_text("{}")

        monkeypatch.setattr(huggingface_hub.HfApi, "list_repo_files", list_repo_files)
        monkeypatch.setattr(huggingface_hub, "snapshot_download", snapshot_download)


def test_model_fetch_downloads_safetensors_only_and_short_circuits(tmp_path, monkeypatch):
    hub = FakeHub(monkeypatch, ["config.json", "model.safetensors", "tokenizer.json"], tmp_path)
    out = semantic.fetch("some/model", "a" * 40)
    assert out["fetched"] and out["revision"] == "a" * 40 and "model.safetensors" in out["files"]
    assert hub.calls[0] == ("list", "some/model", "a" * 40)
    assert "*.safetensors" in hub.calls[1][3] and "*.bin" not in hub.calls[1][3]
    assert Path(out["path"]).parent.name == "snapshots"
    hub.calls.clear()
    again = semantic.fetch("some/model", "a" * 40)
    assert not again["fetched"] and hub.calls == []  # already complete: the hub is not called


def test_model_fetch_refuses_pickle_only_weights(tmp_path, monkeypatch):
    FakeHub(monkeypatch, ["config.json", "pytorch_model.bin", "tokenizer.json"], tmp_path)
    with pytest.raises(UsageError, match="no safetensors"):
        semantic.fetch("pickle/model", "b" * 40)


def test_only_model_fetch_runs_without_the_offline_guard(tmp_path, monkeypatch):
    import socket

    from doodlebug import cli, report

    real_connect = socket.socket.connect
    seen = {}
    monkeypatch.setattr(
        semantic, "fetch", lambda r, v: seen.update(fetch=socket.socket.connect) or {}
    )
    monkeypatch.setattr(
        report, "status", lambda **kw: seen.update(status=socket.socket.connect) or {}
    )
    pin = tmp_path / "pin.toml"
    pin.write_text(f'version = 1\n[model]\nrepo = "some/model"\nrevision = "{"b" * 40}"\n')
    base = ["--config", str(pin), "--repo", str(tmp_path)]
    assert cli.main(["model", "fetch", *base]) == 0 and cli.main(["status", *base]) == 0
    assert seen["fetch"] is real_connect and seen["status"] is not real_connect
    assert socket.socket.connect is real_connect  # the guard was put back


# --- the real model ----------------------------------------------------------------------------
REAL_REPO, REAL_REV = (
    "ibm-granite/granite-embedding-small-english-r2",
    "2ab6fa8ea2d674564defd37171ae19079b864b33",
)


@pytest.fixture
def real_model(monkeypatch):
    hub = Path(os.environ.get("REAL_HF_HUB_CACHE", Path.home() / ".cache/huggingface/hub"))
    monkeypatch.setenv("HF_HUB_CACHE", str(hub))
    if semantic.available(REAL_REPO, REAL_REV):
        pytest.skip(f"the real model is not in {hub}; run `dbug model fetch`")


@pytest.mark.slow
def test_real_model_dimension_and_a_plausible_top_result(real_model, tmp_path):
    model = semantic.load(REAL_REPO, REAL_REV)
    assert model.encode(["hello world"], 512).shape == (1, 384)
    r = tmp_path / "real"
    r.mkdir()
    git_(r, "init", "-q")
    commit(
        r,
        {
            "doodlebug.toml": CONFIG,
            "tests/e2e/test_cart.py": "def test_add_item_to_shopping_cart(page):\n    pass\n",
            "tests/e2e/test_login.py": "def test_user_signs_in_with_password(page):\n    pass\n",
            "tests/e2e/test_search.py": "def test_search_box_returns_results(page):\n    pass\n",
        },
    )
    engine.index(repo=r)
    d = search(r, "a customer puts a product in the basket")
    assert d["query"]["mode"] == "fused"
    assert d["tests"][0]["id"]["path"] == "tests/e2e/test_cart.py"


@pytest.mark.slow
def test_real_model_vectors_do_not_depend_on_the_batch(real_model):
    model = semantic.load(REAL_REPO, REAL_REV)
    texts = [f"def test_{i}():\n" + "    step()\n" * (5 + 7 * i) for i in range(6)]
    together = model.encode(texts, 512)
    alone = [model.encode([t], 512)[0] for t in texts]
    assert all(a.tobytes() == b.tobytes() for a, b in zip(alone, together, strict=True))


def test_hub_kernels_are_off_before_the_model_is_built_and_an_operator_value_wins(
    tiny, monkeypatch
):
    from transformers import AutoModel

    seen = []
    real = AutoModel.from_pretrained
    monkeypatch.setattr(
        AutoModel,
        "from_pretrained",
        lambda *a, **kw: seen.append(os.environ.get("USE_HUB_KERNELS")) or real(*a, **kw),
    )
    monkeypatch.delenv("USE_HUB_KERNELS", raising=False)
    semantic.load(TINY_REPO, TINY_REV)
    assert seen == ["NO"]
    monkeypatch.setenv("USE_HUB_KERNELS", "YES")
    semantic.load(TINY_REPO, TINY_REV)
    assert seen == ["NO", "YES"]


def test_transformers_honours_no_hub_kernels(monkeypatch):
    """transformers' own reader, so a renamed variable fails here and not on a GPU."""
    pytest.importorskip("transformers")
    from transformers.integrations import hub_kernels

    monkeypatch.setenv("USE_HUB_KERNELS", "")  # so that teardown restores its absence
    monkeypatch.delenv("USE_HUB_KERNELS")
    assert hub_kernels._kernels_enabled() is True  # transformers' default is on
    semantic.no_hub_kernels()
    assert hub_kernels._kernels_enabled() is False
