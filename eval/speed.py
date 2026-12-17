"""Speed protocol (DD10): fresh `dbug query` processes, network blocked, per-cell percentiles.

Names no repository. Everything comes from arguments and a JSON manifest:

    {"cells": [{"name": "warm_diff", "case": "warm", "tree": "<rev>",
                "queries": ["q/diff1.txt", ...], "cache": "<dir>"},
               {"name": "refresh_text", "case": "refresh", "tree": "<rev>",
                "queries": [...], "cache": "<template dir copied fresh for every run>"}]}

A query is a file path, or {"file": path, "tree": rev} to run it at its own tree (default: the
cell's `tree`). It is read and sent on stdin (`dbug query -`). For a `warm` cell `cache` is used
as is (DOODLEBUG_CACHE). For a `refresh` cell the template directory is copied to a fresh directory
before each run (the copy is not timed) and discarded afterwards. Each cell gets one untimed
warm-up run, then N timed runs, queries cycled round-robin. Wall time is measured outside the
process around `subprocess.run`.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def nearest_rank(values: list[float], p: float) -> float:
    s = sorted(values)
    return s[max(0, math.ceil(p / 100 * len(s)) - 1)]


def summarize(name: str, runs: list[dict]) -> dict:
    walls = [r["wall"] for r in runs]
    ok = [r for r in runs if r["rc"] == 0]
    out = {
        "cell": name,
        "n": len(runs),
        "p50": round(statistics.median(walls), 3) if walls else None,
        "p95": round(nearest_rank(walls, 95), 3) if walls else None,
        "max": round(max(walls), 3) if walls else None,
        "top3": [round(w, 3) for w in sorted(walls, reverse=True)[:3]],
        "share_over_10s": round(sum(w > 10 for w in walls) / len(walls), 4) if walls else None,
        "errors": len(runs) - len(ok),
        "no_query": sum(1 for r in ok if r.get("no_query")),
        "modes": {},
        "states": {},
    }
    for r in ok:
        out["modes"][r["mode"]] = out["modes"].get(r["mode"], 0) + 1
        out["states"][r["vectors"]] = out["states"].get(r["vectors"], 0) + 1
    per_q: dict[str, list[float]] = {}
    for r in runs:
        per_q.setdefault(r["query"], []).append(r["wall"])
    out["per_query_median"] = {q: round(statistics.median(v), 3) for q, v in per_q.items()}
    return out


def one_run(dbug, repo, config, cell, qfile, cache_root, block_network, threads) -> dict:
    tree = cell.get("tree")
    if isinstance(qfile, dict):
        tree, qfile = qfile.get("tree", tree), qfile["file"]
    text = Path(qfile).read_text()
    tmp = None
    if cell["case"] == "refresh":
        tmp = tempfile.mkdtemp(prefix="speed-refresh.", dir=cache_root)
        for f in Path(cell["cache"]).iterdir():
            if f.is_file() and not f.name.endswith(("-wal", "-shm")):
                shutil.copy2(f, tmp)
        os.sync()
        time.sleep(2)
        cache = tmp
    else:
        cache = cell["cache"]
    env = dict(os.environ, DOODLEBUG_CACHE=str(cache))
    if threads:
        env["OMP_NUM_THREADS"] = str(threads)
    cmd = [str(dbug), "query", "-", "--repo", str(repo), "--rev", tree]
    if config:
        cmd += ["--config", str(config)]
    if block_network:
        cmd = ["unshare", "-rn", *cmd]
    t0 = time.perf_counter()
    p = subprocess.run(cmd, input=text, capture_output=True, text=True, env=env)
    wall = time.perf_counter() - t0
    if tmp:
        shutil.rmtree(tmp, ignore_errors=True)
    rec = {
        "query": Path(qfile).name,
        "tree": tree,
        "wall": wall,
        "rc": p.returncode,
        "stderr": p.stderr[:200],
    }
    try:
        d = json.loads(p.stdout)
    except json.JSONDecodeError:
        return rec
    idx = d.get("index", {})
    rec.update(
        mode=d.get("query", {}).get("mode"),
        no_query=d.get("no_query"),
        vectors=idx.get("vectors"),
        with_vectors=idx.get("with_vectors"),
        without_vectors=idx.get("without_vectors"),
        refresh_seconds=idx.get("refresh_seconds"),
        returned=d.get("returned"),
        notes=d.get("notes"),
        query_bytes=len(text.encode()),
    )
    return rec


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dbug", required=True)
    ap.add_argument("--repo", required=True)
    ap.add_argument("--config")
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--runs", type=int, default=50)
    ap.add_argument("--out", required=True)
    ap.add_argument("--cell", action="append", help="only these cells (default: all)")
    ap.add_argument("--no-warmup", action="store_true")
    ap.add_argument("--allow-network", action="store_true", help="do not wrap in unshare -rn")
    ap.add_argument("--threads", type=int, help="OMP_NUM_THREADS (default: torch's own)")
    a = ap.parse_args(argv)
    cells = json.loads(Path(a.manifest).read_text())["cells"]
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    summary = []
    for cell in cells:
        if a.cell and cell["name"] not in a.cell:
            continue
        qs = cell["queries"]
        n = cell.get("runs", a.runs)
        load0 = os.getloadavg()[0]
        if not a.no_warmup:
            one_run(a.dbug, a.repo, a.config, cell, qs[0], out, not a.allow_network, a.threads)
        runs = []
        for i in range(n):
            r = one_run(
                a.dbug, a.repo, a.config, cell, qs[i % len(qs)], out,
                not a.allow_network, a.threads,
            )  # fmt: skip
            r["i"] = i
            runs.append(r)
        s = summarize(cell["name"], runs)
        s["load_before"] = round(load0, 2)
        s["load_after"] = round(os.getloadavg()[0], 2)
        summary.append(s)
        (out / f"{cell['name']}.runs.json").write_text(json.dumps(runs, indent=1))
        print(json.dumps(s), file=sys.stderr, flush=True)
    (out / "summary.json").write_text(json.dumps(summary, indent=1))
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
