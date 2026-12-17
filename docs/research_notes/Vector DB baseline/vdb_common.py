"""Shared pieces of the plain-vector-database baseline (Chroma, default embedding function, default collection).

Nothing here is tuned: the collection is created with no configuration, documents are the raw test texts, ids are test
paths.  Chroma's default embedding function (all-MiniLM-L6-v2, ONNX, CPU) truncates every document and every query to
its first 256 tokens; that is kept.
"""
import os
import subprocess
import time

import numpy as np

os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")
import chromadb  # noqa: E402

MAX_DIFF_CHARS = 200_000     # only to bound tokenizer work: the model sees the first 256 tokens anyway
PIECE_TOK = 254              # variant B pieces: model window 256 minus [CLS] and [SEP]
MAX_PIECES = 16              # as the rung's variant B
BATCH = 4000                 # below Chroma's max batch size (5461)


def new_collection(name="tests"):
    client = chromadb.EphemeralClient()
    try:
        client.delete_collection(name)
    except Exception:
        pass
    return client, client.create_collection(name)   # NO configuration: default space (l2), default HNSW, default EF


def tokenizer(col):
    from tokenizers import Tokenizer
    col.count()
    tk = Tokenizer.from_file(os.path.expanduser("~/.cache/chroma/onnx_models/all-MiniLM-L6-v2/onnx/tokenizer.json"))
    tk.no_truncation()
    tk.no_padding()
    return tk


def raw_diff(repo, parent, c, code):
    """The raw unified diff of the code files, as a naive user would paste it (git default context, no colour)."""
    out = []
    cf = sorted(code)
    for i in range(0, len(cf), 300):
        p = subprocess.run(["git", "-C", repo, "diff", "--no-color", "--no-renames", "--no-ext-diff", parent, c, "--",
                            *cf[i:i + 300]], capture_output=True)
        out.append(p.stdout.decode("utf-8", "replace"))
    return "".join(out)[:MAX_DIFF_CHARS]


def file_block(path, lines):
    return "file: " + path + "\n" + "\n".join(lines)


def pieces_B(diff_lines, code, tk):
    """The rung's variant B construction (per-file text 'file: path' + +/- lines, cut into pieces of at most PIECE_TOK
    tokens of the DB's own model, at most MAX_PIECES), only with the piece size set to the model window."""
    pieces = []
    for p in sorted(diff_lines) if diff_lines else sorted(code):
        txt = file_block(p, diff_lines.get(p, []))
        offs = tk.encode(txt, add_special_tokens=False).offsets
        if not offs:
            continue
        for s in range(0, len(offs), PIECE_TOK):
            seg = offs[s:s + PIECE_TOK]
            body = txt[seg[0][0]:seg[-1][1]]
            pieces.append(body if s == 0 else "file: " + p + "\n" + body)
            if len(pieces) >= MAX_PIECES:
                return pieces
    if not pieces:
        pieces = ["changed files:\n" + "\n".join(sorted(code))]
    return pieces


def sync(col, state, universe):
    """Make the collection hold exactly `universe` (path -> text, content key).  state: path -> key currently stored.
    Returns (seconds, n_documents_embedded)."""
    t = time.perf_counter()
    up = [(p, k, txt) for p, (k, txt) in universe.items() if state.get(p) != k]
    gone = [p for p in state if p not in universe]
    for i in range(0, len(up), BATCH):
        b = up[i:i + BATCH]
        col.upsert(ids=[x[0] for x in b], documents=[x[2] for x in b])
    for i in range(0, len(gone), BATCH):
        col.delete(ids=gone[i:i + BATCH])
    for p in gone:
        del state[p]
    for p, k, _ in up:
        state[p] = k
    return time.perf_counter() - t, len(up)


def query_scores(col, texts, paths):
    """Score of every path = max over query texts of -distance, from a query for ALL documents (n_results = count).
    Tests Chroma does not return get -inf (counted).  Returns (scores float64, n_missing, seconds)."""
    n = col.count()
    t = time.perf_counter()
    r = col.query(query_texts=texts, n_results=n, include=["distances"])
    dt = time.perf_counter() - t
    pos = {p: i for i, p in enumerate(paths)}
    sc = np.full(len(paths), -np.inf)
    for ids, ds in zip(r["ids"], r["distances"]):
        for i, d in zip(ids, ds):
            j = pos[i]
            if -d > sc[j]:
                sc[j] = -d
    miss = int(np.isinf(sc).sum())
    return sc, miss, dt


_EF = None
_CACHE = {}      # content key -> embedding (default embedding function output, unchanged)
_SEQ = [0]


def build_fresh(client, universe, prev=None):
    """Fresh default collection holding exactly `universe` (path -> (key, text)).  Embeddings come from Chroma's own
    default embedding function (cached per content key, so unchanged tests are not re-embedded) and are passed to
    add(); everything else (space, HNSW parameters, query-time embedding of the query text) is Chroma's default.
    Returns (collection, seconds_embedding_new_docs, n_new, seconds_building_collection)."""
    global _EF
    if _EF is None:
        from chromadb.utils.embedding_functions import DefaultEmbeddingFunction
        _EF = DefaultEmbeddingFunction()
    t = time.perf_counter()
    new = {}
    for p, (k, txt) in universe.items():
        if k not in _CACHE and k not in new:
            new[k] = txt
    ks = list(new)
    for i in range(0, len(ks), 512):
        vs = _EF([new[k] for k in ks[i:i + 512]])
        for k, v in zip(ks[i:i + 512], vs):
            _CACHE[k] = v
    t_emb = time.perf_counter() - t
    t = time.perf_counter()
    if prev is not None:
        client.delete_collection(prev.name)
    _SEQ[0] += 1
    col = client.create_collection(f"tests{_SEQ[0]}")
    ids = list(universe)
    for i in range(0, len(ids), BATCH):
        b = ids[i:i + BATCH]
        col.add(ids=b, documents=[universe[p][1] for p in b], embeddings=[_CACHE[universe[p][0]] for p in b])
    return col, t_emb, len(ks), time.perf_counter() - t
