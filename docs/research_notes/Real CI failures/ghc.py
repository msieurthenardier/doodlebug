"""Cached, rate-limit-aware read-only GitHub API access via the gh CLI (GET only)."""
import gzip
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = os.environ.get("RF_DATA", str(Path(__file__).resolve().parents[3] / "eval/cases/real-ci/raw"))
CALLS = [0]


def _path(kind, key):
    h = hashlib.sha1(key.encode()).hexdigest()
    d = os.path.join(ROOT, kind, h[:2])
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, h + ".gz")


def _gh(args, binary=False, tries=8):
    delay = 5
    for attempt in range(tries):
        r = subprocess.run(["gh", "api", "-X", "GET", *args], capture_output=True)
        CALLS[0] += 1
        if r.returncode == 0:
            return r.stdout
        err = r.stderr.decode("utf-8", "replace")
        if "HTTP 404" in err or "HTTP 410" in err:
            return None
        if "rate limit" in err.lower() or "HTTP 403" in err or "HTTP 429" in err:
            wait_rate()
            continue
        sys.stderr.write(f"gh error ({attempt}): {err[:300]}\n")
        time.sleep(delay)
        delay = min(delay * 2, 120)
    raise RuntimeError("gh failed: " + " ".join(args))


def wait_rate(min_left=300):
    while True:
        r = subprocess.run(["gh", "api", "rate_limit"], capture_output=True)
        if r.returncode != 0:
            time.sleep(30)
            continue
        core = json.loads(r.stdout)["resources"]["core"]
        if core["remaining"] > min_left:
            return core["remaining"]
        w = max(10, core["reset"] - time.time() + 5)
        sys.stderr.write(f"rate limit low ({core['remaining']}); sleeping {w:.0f}s\n")
        time.sleep(w)


def get(url, kind="api", tries=8):
    """JSON GET, cached forever."""
    p = _path(kind, url)
    if os.path.exists(p):
        with gzip.open(p, "rb") as f:
            return json.loads(f.read())
    if CALLS[0] % 200 == 0:
        wait_rate()
    out = _gh([url], tries=tries)
    data = json.loads(out) if out is not None else None
    with gzip.open(p, "wb") as f:
        f.write(json.dumps(data).encode())
    return data


def get_text(url, kind="logs"):
    p = _path(kind, url)
    if os.path.exists(p):
        with gzip.open(p, "rb") as f:
            b = f.read()
        return None if b == b"\x00MISSING" else b.decode("utf-8", "replace")
    if CALLS[0] % 200 == 0:
        wait_rate()
    out = _gh([url])
    with gzip.open(p, "wb") as f:
        f.write(out if out is not None else b"\x00MISSING")
    return None if out is None else out.decode("utf-8", "replace")


def cached(url, kind="api"):
    return os.path.exists(_path(kind, url))
