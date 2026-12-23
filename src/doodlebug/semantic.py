"""Semantic ranking: the embedding model, chunking, query shapes and vector scoring.

torch, transformers and numpy are imported lazily, inside functions, so the core stays importable
(and keyword-only queries stay fast) without the ``semantic`` extra. The model is loaded from the
local Hugging Face cache only; ``fetch`` is the one function that uses the network and only the
CLI's ``model fetch`` calls it.

Chunking, pooling and query shapes follow the research (a chunk is ``<member path>\\n<text
slice>``, windows of 480 tokens with stride 416, at most 32 per blob, CLS pooling, L2 normalised,
stored as float16). Offsets and passages are over ``keyword.normalize``d text, which the research
did not normalise.

**Batch independence.** A chunk's vector must not depend on what else was encoded with it:
padding and batch shape change float results (measured on the real model: 33 of 40 float16 rows
differ under padded batches of 8). ``Model.encode`` therefore runs every text alone, unpadded
(batch size 1). A cold build and an incremental refresh then store identical bytes.

**Local models.** A repo ``local/<project>`` names a model trained by doodlebug, stored by
``models.py`` under ``cache.models_dir()``; ``model_path`` is the one resolver, and a local model
never falls through to the hub. Its weights are checked against the revision (their SHA-256) once
per process before loading.
"""

from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import json
import logging
import os
import re
import warnings
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path

from doodlebug import keyword, versions
from doodlebug.cache import VectorSpec, models_dir

REQUIRED_MODULES = ("torch", "transformers", "huggingface_hub", "safetensors", "numpy")
# Files fetched (and the definition of "complete"): weights as safetensors, config, tokenizer.
FETCH_PATTERNS = [
    "*.safetensors",
    "model.safetensors.index.json",
    "config.json",
    "tokenizer*",
    "special_tokens_map.json",
    "vocab*",
    "merges.txt",
    "added_tokens.json",
]
NOT_INSTALLED = "semantic ranking is not installed; ranked on keywords only"


# --- where the model lives ---------------------------------------------------------------------
def hub_cache() -> Path:
    """The Hugging Face hub cache, resolved on every call (huggingface_hub freezes its own at
    import): HF_HUB_CACHE, else HF_HOME/hub, else the user's default."""
    env = os.environ.get("HF_HUB_CACHE")
    if env:
        return Path(env)
    home = os.environ.get("HF_HOME")
    if home:
        return Path(home) / "hub"
    xdg = os.environ.get("XDG_CACHE_HOME")
    return (Path(xdg) if xdg else Path.home() / ".cache") / "huggingface" / "hub"


def snapshot_dir(repo: str, revision: str) -> Path:
    return hub_cache() / ("models--" + repo.replace("/", "--")) / "snapshots" / revision


LOCAL_PREFIX = "local/"
LOCAL_META = "doodlebug-train.json"
_PROJECT = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})")
_REVISION = re.compile(r"[0-9a-f]{64}")
# (path, size, mtime_ns) of a local model's weights already hashed to their revision this process.
_VERIFIED: set[tuple[str, int, int]] = set()


def is_local(repo: str) -> bool:
    return repo.startswith(LOCAL_PREFIX)


def model_path(repo: str, revision: str) -> Path | None:
    """The one resolver: the directory of a model. A ``local/<project>`` model is
    ``models_dir()/<project>/<revision>`` (None when either part is not lowercase hex of the right
    length: a bad value never forms a path, and never falls through to the hub); any other repo
    is its hub snapshot."""
    if not is_local(repo):
        return snapshot_dir(repo, revision)
    project = repo[len(LOCAL_PREFIX) :]
    if not _PROJECT.fullmatch(project) or not _REVISION.fullmatch(revision):
        return None
    return (models_dir() / project / revision).absolute()


def _local_meta(d: Path) -> dict | None:
    try:
        meta = json.loads((d / LOCAL_META).read_text())
    except (OSError, ValueError):
        return None
    return meta if isinstance(meta, dict) else None


def _local_problem(d: Path) -> str | None:
    """Why a local model directory cannot be loaded (cheap: no hashing), else None."""
    meta = _local_meta(d)
    weights = d / "model.safetensors"
    if meta is None or not weights.is_file() or (d / "model.safetensors.index.json").exists():
        return "incomplete"
    try:
        size = weights.stat().st_size
    except OSError:
        return "incomplete"
    if meta.get("size") != size:
        return "its weights changed size"
    return None


def _verify_local(path: Path) -> None:
    """Refuse (ValueError) a local model whose weights are not the revision they are named by:
    a size different from the metadata at once, else a hash, once per (path, size, mtime_ns)."""
    problem = _local_problem(path)
    if problem:
        raise ValueError(f"the trained model {path.name[:8]} is unusable: {problem}")
    st = (path / "model.safetensors").stat()
    key = (str(path), st.st_size, st.st_mtime_ns)
    if key in _VERIFIED:
        return
    h = hashlib.sha256()
    with open(path / "model.safetensors", "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    if h.hexdigest() != path.name:
        raise ValueError(f"the trained model {path.name[:8]} does not match its revision")
    _VERIFIED.add(key)


def snapshot_files(repo: str, revision: str) -> list[str] | None:
    """The files of a complete local snapshot, or None when it is incomplete or absent: a config,
    at least one safetensors weight (every shard, if there is an index) and a tokenizer."""
    d = model_path(repo, revision)
    if d is None:
        return None
    if is_local(repo) and _local_problem(d):
        return None
    if not (d / "config.json").is_file():
        return None
    weights = sorted(p.name for p in d.glob("*.safetensors") if p.is_file())
    index = d / "model.safetensors.index.json"
    if index.is_file():
        try:
            shards = set(json.loads(index.read_text())["weight_map"].values())
        except (OSError, ValueError, KeyError, AttributeError):
            return None
        if not shards or not all((d / s).is_file() for s in shards):
            return None
    elif not weights:
        return None
    if not any((d / n).is_file() for n in ("tokenizer.json", "tokenizer.model", "vocab.txt")):
        if not any(d.glob("vocab*")):
            return None
    return sorted(p.name for p in d.iterdir() if p.is_file())


def available(repo: str, revision: str) -> str | None:
    """None when semantic ranking can run, else the one-line reason. Cheap: it does not import
    torch (a broken install is found when the model is loaded)."""
    missing = [m for m in REQUIRED_MODULES if importlib.util.find_spec(m) is None]
    if missing:
        return NOT_INSTALLED
    if snapshot_files(repo, revision) is None:
        if is_local(repo):
            return (
                f"the trained model {repo}@{revision[:8]} is missing or incomplete "
                "(it cannot be fetched); ranked on keywords only"
            )
        return (
            f"the model {repo}@{revision[:8]} is not in the local cache; "
            "run `dbug model fetch`; ranked on keywords only"
        )
    return None


def vector_spec(repo: str, revision: str) -> VectorSpec:
    return (
        repo,
        revision,
        versions.CHUNKING,
        versions.DEVICE,
        versions.DTYPE,
        versions.VECTOR_FORMAT,
    )


# --- the one function that uses the network ----------------------------------------------------
def fetch(repo: str, revision: str) -> dict:
    """Download the pinned revision's safetensors, config and tokenizer files into the hub cache.
    Returns without touching the hub when the local snapshot is already complete."""
    from doodlebug.errors import DoodlebugError, UsageError

    if is_local(repo):
        raise UsageError(f"{repo} is a trained model: nothing to fetch")
    files = snapshot_files(repo, revision)
    fetched = False
    if files is None:
        try:
            with _quiet():
                from huggingface_hub import HfApi, snapshot_download

                listed = HfApi().list_repo_files(repo, revision=revision)
                if not any(f.endswith(".safetensors") for f in listed):
                    raise UsageError(
                        f"{repo}@{revision[:8]} has no safetensors weights; "
                        "doodlebug never loads pickle weights"
                    )
                snapshot_download(
                    repo,
                    revision=revision,
                    cache_dir=hub_cache(),
                    allow_patterns=FETCH_PATTERNS,
                )
        except DoodlebugError:
            raise
        except Exception as exc:  # network, auth, a missing repository or revision
            raise DoodlebugError(f"could not fetch {repo}@{revision[:8]}: {exc}") from None
        fetched = True
        files = snapshot_files(repo, revision)
        if files is None:
            raise DoodlebugError(f"the downloaded snapshot of {repo}@{revision[:8]} is incomplete")
    return {
        "repo": repo,
        "revision": revision,
        "path": str(snapshot_dir(repo, revision)),
        "files": files,
        "fetched": fetched,
    }


def no_hub_kernels() -> None:
    """Keep transformers from fetching hub kernels (e.g. `kernels-community/rotary`, loaded when a
    model is put in training mode on CUDA): selection and training are offline. transformers reads
    `USE_HUB_KERNELS` at call time, so setting it before the model is built or `train()` is called
    is enough; an operator's explicit value is respected. Call it just before importing
    transformers."""
    os.environ.setdefault("USE_HUB_KERNELS", "NO")


@contextlib.contextmanager
def _quiet() -> Iterator[None]:
    """Silence the model libraries' warnings, logging and progress bars around our own calls, and
    put everything back afterwards."""
    names = ("transformers", "huggingface_hub")
    saved = {n: logging.getLogger(n).level for n in names}
    for n in names:
        logging.getLogger(n).setLevel(logging.ERROR)
    bars: bool | None = None
    try:
        from huggingface_hub.utils import are_progress_bars_disabled, disable_progress_bars

        bars = are_progress_bars_disabled()
        disable_progress_bars()
    except ImportError:
        pass
    tf_bars: bool | None = None
    try:
        from transformers.utils import logging as tf_logging

        tf_bars = tf_logging.is_progress_bar_enabled()
        tf_logging.disable_progress_bar()
    except ImportError:
        pass
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            yield
    finally:
        if tf_bars:
            tf_logging.enable_progress_bar()
        for n, level in saved.items():
            logging.getLogger(n).setLevel(level)
        if bars is False:
            from huggingface_hub.utils import enable_progress_bars

            enable_progress_bars()


# --- the model ---------------------------------------------------------------------------------
_pacer: Callable[[], None] | None = None


def set_pacer(pacer: Callable[[], None] | None) -> None:
    """Call ``pacer`` before each text any model in this process encodes (None: nothing). Only the
    background training sets it, to wait while the machine is busy."""
    global _pacer
    _pacer = pacer


def pool(hidden):
    """CLS pooling, L2 normalised in float32: the one encoding step (the search and the trainer)."""
    import torch

    return torch.nn.functional.normalize(hidden[:, 0].float(), dim=-1)


class Model:
    """A loaded tokenizer and encoder: CPU, float32, safetensors, no remote code, local files."""

    def __init__(self, repo: str, revision: str):
        with _quiet():
            import numpy as np
            import torch

            no_hub_kernels()
            from transformers import AutoModel, AutoTokenizer

            if is_local(repo):
                path = model_path(repo, revision)
                if path is None:
                    raise ValueError(f"{repo}@{revision[:8]} is not a valid trained model")
                _verify_local(path)
                where = str(path)
                kw = dict(local_files_only=True, trust_remote_code=False)
            else:
                where = repo
                kw = dict(
                    revision=revision,
                    cache_dir=str(hub_cache()),
                    local_files_only=True,
                    trust_remote_code=False,
                )
            self.tok = AutoTokenizer.from_pretrained(where, **kw)
            self.model = AutoModel.from_pretrained(
                where, dtype=torch.float32, use_safetensors=True, **kw
            ).eval()
        self._torch, self._np = torch, np

    def encode(self, texts: Sequence[str], max_len: int):
        """float16 unit vectors, one row per text (CLS pooling, L2 normalised in float32). Each
        text is its own batch of one, unpadded, so a vector never depends on its neighbours."""
        torch, np = self._torch, self._np
        out = []
        with _quiet(), torch.inference_mode():
            for text in texts:
                if _pacer is not None:
                    _pacer()
                enc = self.tok(
                    text, add_special_tokens=True, truncation=True, max_length=max_len,
                    return_tensors="pt",
                )  # fmt: skip
                hidden = self.model(
                    input_ids=enc["input_ids"], attention_mask=enc["attention_mask"]
                ).last_hidden_state
                vec = pool(hidden)
                out.append(vec[0].numpy().astype(np.float16))
        if not out:
            return np.zeros((0, 1), dtype=np.float16)
        return np.stack(out)


def load(repo: str, revision: str) -> Model:
    return Model(repo, revision)


# --- chunks and query pieces -------------------------------------------------------------------
@dataclass
class Chunk:
    text: str  # the path line and the text slice: what is embedded
    start: int  # the slice's character offsets in the (normalised) member text
    end: int


def _offsets(text: str, tok, limit: int) -> list[tuple[int, int]]:
    """Token offsets of at most the first ``limit`` tokens, tokenizing only a prefix of a huge
    text (a prefix long enough that its last tokens cannot differ from the whole text's)."""
    cap = 400_000
    while True:
        prefix = text[:cap]
        enc = tok(
            prefix,
            add_special_tokens=False,
            return_offsets_mapping=True,
            truncation=True,
            max_length=limit + 16,
        )
        offs = enc["offset_mapping"]
        if len(prefix) == len(text) or len(offs) >= limit + 16:
            return [tuple(o) for o in offs[:limit]]
        cap *= 4


def chunk(path: str, text: str, tok) -> list[Chunk]:
    """The research's ``chunk_doc``: windows of 480 tokens, stride 416, at most 32; an empty text
    gives one chunk of just the path line. Tokenizes at most ``32 * 416 + 64`` tokens."""
    win, stride, most = versions.DOC_WIN, versions.DOC_STRIDE, versions.DOC_MAXCH
    offs = _offsets(text, tok, most * stride + (win - stride))
    if not offs:
        return [Chunk(path + "\n", 0, 0)]
    out = []
    for s in range(0, len(offs), stride):
        seg = offs[s : s + win]
        a, b = seg[0][0], seg[-1][1]
        out.append(Chunk(path + "\n" + text[a:b], a, b))
        if s + win >= len(offs) or len(out) >= most:
            break
    return out


def document_chunks(path: str, data: bytes, tok) -> list[Chunk]:
    """The chunks of one member's bytes: the one place a document's text is shaped (the index and
    the trainer both call it)."""
    return chunk(keyword.json_text(path), keyword.normalize(data) or "", tok)


def _file_block(path: str, lines: Sequence[str]) -> str:
    return "file: " + path + "\n" + "\n".join(lines)


def _signed(lines: Sequence[str]) -> list[str]:
    """A changed line as ``<+|-> <content stripped, at most 300 characters>``."""
    return [ln[0] + " " + ln[1:].strip()[:300] for ln in lines]


def query_pieces(
    kind: str, text: str, files: Sequence[str], diff_lines: dict[str, list[str]], shape: str, tok
) -> list[str]:
    """The text(s) to embed for a query. Free text is one query of at most 2048 tokens (the
    encoder truncates). A diff is shape B (per-file pieces of at most 480 tokens, a continuation
    starting again with ``file: <path>``, at most 16) or shape A (the changed files and the
    file blocks as one query, truncated at 2048 tokens)."""
    if kind != "diff":
        return [text[: versions.Q_MAX_A * 64]] if text.strip() else []
    code = sorted(files)
    names = sorted(diff_lines) if diff_lines else code
    blocks = {p: _file_block(p, _signed(diff_lines.get(p, []))) for p in names}
    if shape == "a":
        head = "changed files:\n" + "\n".join(code) + "\n\n"
        return [head + "\n\n".join(blocks[p] for p in names)]
    pieces: list[str] = []
    for p in names:
        block = blocks[p]
        offs = _offsets(block, tok, versions.Q_PIECE * versions.Q_MAXPIECES)
        for s in range(0, len(offs), versions.Q_PIECE):
            seg = offs[s : s + versions.Q_PIECE]
            body = block[seg[0][0] : seg[-1][1]]
            pieces.append(body if s == 0 else "file: " + p + "\n" + body)
            if len(pieces) >= versions.Q_MAXPIECES:
                return pieces
    return pieces or ["changed files:\n" + "\n".join(code)]


# --- scoring -----------------------------------------------------------------------------------
@dataclass
class Scored:
    """Per (blob, path) unit: its best similarity and the chunk that gave it."""

    best: dict[tuple[str, str], tuple[float, int, int, int]]  # -> (sim, idx, start, end)


def score_units(rows: Sequence[tuple], qvecs, block: int = 20000) -> Scored:
    """Similarity of every stored chunk to the query pieces (cosine on unit vectors, float32
    from the stored float16, the best piece per chunk) and the best chunk of each unit."""
    import numpy as np

    best: dict[tuple[str, str], tuple[float, int, int, int]] = {}
    if not rows:
        return Scored(best)
    dim = len(rows[0][5]) // 2
    q = qvecs.astype(np.float32)
    sims = np.empty(len(rows), dtype=np.float32)
    for lo in range(0, len(rows), block):
        part = rows[lo : lo + block]
        mat = np.frombuffer(b"".join(r[5] for r in part), dtype=np.float16).reshape(-1, dim)
        sims[lo : lo + len(part)] = (q @ mat.astype(np.float32).T).max(axis=0)
    for r, sim in zip(rows, sims.tolist(), strict=True):
        unit = (r[0], r[1])
        cur = best.get(unit)
        if cur is None or sim > cur[0]:  # rows are in idx order: a tie keeps the first chunk
            best[unit] = (sim, r[2], r[3], r[4])
    return Scored(best)
