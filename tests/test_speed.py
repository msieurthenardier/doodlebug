import importlib.util
import json
import sys
from pathlib import Path

from tests.conftest import commit, git

SPEC = importlib.util.spec_from_file_location(
    "speed", Path(__file__).parent.parent / "eval" / "speed.py"
)
speed = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(speed)


def test_nearest_rank():
    v = list(range(1, 51))
    assert speed.nearest_rank(v, 95) == 48
    assert speed.nearest_rank(v, 50) == 25


def test_summary_cells_and_n(tmp_path):
    repo = tmp_path / "r"
    repo.mkdir()
    git(repo, "init", "-q")
    commit(repo, {"tests/test_a.py": "def test_login():\n    pass\n", "tests/test_b.py": "x = 1\n"})
    cfg = tmp_path / "c.toml"
    cfg.write_text('version = 1\n[[tests]]\npaths = ["tests/**/*.py"]\n')
    q = tmp_path / "q1.txt"
    q.write_text("login")
    (tmp_path / "cache").mkdir()
    man = tmp_path / "m.json"
    cells = [
        {"name": "warm_text", "case": "warm", "tree": "HEAD", "queries": [str(q)],
         "cache": str(tmp_path / "cache")},
        {"name": "refresh_text", "case": "refresh", "tree": "HEAD", "queries": [str(q)],
         "cache": str(tmp_path / "cache")},
    ]  # fmt: skip
    man.write_text(json.dumps({"cells": cells}))
    bin_dir = Path(sys.executable).parent
    out = tmp_path / "out"
    rc = speed.main(
        ["--dbug", str(bin_dir / "dbug"), "--repo", str(repo), "--config", str(cfg),
         "--manifest", str(man), "--runs", "1", "--out", str(out), "--allow-network",
         "--no-warmup"]
    )  # fmt: skip
    assert rc == 0
    s = json.loads((out / "summary.json").read_text())
    assert [c["cell"] for c in s] == ["warm_text", "refresh_text"]
    assert all(c["n"] == 1 and c["errors"] == 0 and c["p95"] is not None for c in s)
