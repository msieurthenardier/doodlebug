"""Shared pieces of the embedding rung: model table, query and document text, encoder, test-level scoring."""
import json
import os
import time

os.environ["USE_HUB_KERNELS"] = "NO"   # never download kernel code from the Hub
os.environ.setdefault("HF_HUB_OFFLINE", "1")

import numpy as np  # noqa: E402
import torch  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
OUTD = os.path.join(HERE, "out")
REPOS = ["the-one", "calcom", "grafana", "discourse", "nextjs", "rust"]
LABEL = {"the-one": "the-one", "calcom": "cal.com", "grafana": "grafana", "discourse": "discourse",
         "nextjs": "next.js", "rust": "rust"}

QWEN_TASK = ("Given a code change (changed file paths and added/removed lines), retrieve the end-to-end test "
             "files that exercise the changed code")
MODELS = {
    "qwen": dict(rid="Qwen/Qwen3-Embedding-0.6B", rev="97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3", pool="last",
                 qprefix="Instruct: " + QWEN_TASK + "\nQuery:", tok_batch=16384),
    "granite": dict(rid="ibm-granite/granite-embedding-small-english-r2", rev="2ab6fa8ea2d674564defd37171ae19079b864b33",
                    pool="cls", qprefix="", tok_batch=65536),
    "coderank": dict(rid="nomic-ai/CodeRankEmbed", rev="3c4b60807d71f79b43f3c4363786d9493691f8b1", pool="cls",
                     qprefix="Represent this query for searching relevant code: ", tok_batch=32768),
}

DOC_WIN, DOC_STRIDE, DOC_MAXCH = 480, 416, 32      # tokens per chunk (plus path line), overlap 64, cap per test
Q_MAX_A = 2048                                      # variant A: one query, truncated to 2048 tokens
Q_PIECE, Q_MAXPIECES = 480, 16                      # variant B: per-file pieces of <=480 tokens, at most 16


def file_block(path, lines):
    return "file: " + path + "\n" + "\n".join(lines)


def query_text_A(diff, code):
    files = sorted(diff) if diff else sorted(code)
    head = "changed files:\n" + "\n".join(sorted(code)) + "\n\n"
    return head + "\n\n".join(file_block(p, diff.get(p, [])) for p in files)


def query_pieces_B(diff, code, tok):
    pieces = []
    for p in sorted(diff) if diff else sorted(code):
        ids = tok(file_block(p, diff.get(p, [])), add_special_tokens=False, return_offsets_mapping=True)
        txt = file_block(p, diff.get(p, []))
        offs = ids["offset_mapping"]
        if not offs:
            continue
        for s in range(0, len(offs), Q_PIECE):
            seg = offs[s:s + Q_PIECE]
            body = txt[seg[0][0]:seg[-1][1]]
            pieces.append(body if s == 0 else "file: " + p + "\n" + body)
            if len(pieces) >= Q_MAXPIECES:
                return pieces
    if not pieces:
        pieces = ["changed files:\n" + "\n".join(sorted(code))]
    return pieces


def chunk_doc(path, text, tok):
    enc = tok(text, add_special_tokens=False, return_offsets_mapping=True)
    offs = enc["offset_mapping"]
    if not offs:
        return [path + "\n"]
    out = []
    for s in range(0, len(offs), DOC_STRIDE):
        seg = offs[s:s + DOC_WIN]
        out.append(path + "\n" + text[seg[0][0]:seg[-1][1]])
        if s + DOC_WIN >= len(offs) or len(out) >= DOC_MAXCH:
            break
    return out


class Encoder:
    """AutoModel + pooling + L2 norm, length-sorted token-budget batches.  No remote code, ever."""

    def __init__(self, name, device="cuda", path=None, adapter=None, dtype=torch.bfloat16):
        from transformers import AutoModel, AutoTokenizer
        cfg = MODELS[name]
        self.name, self.cfg, self.device = name, cfg, device
        self.tok = AutoTokenizer.from_pretrained(cfg["rid"], revision=cfg["rev"], trust_remote_code=False)
        if cfg["pool"] == "last":
            self.tok.padding_side = "left"
        if adapter:
            from peft import PeftModel
            m = AutoModel.from_pretrained(cfg["rid"], revision=cfg["rev"], trust_remote_code=False, dtype=dtype)
            m = PeftModel.from_pretrained(m, adapter).merge_and_unload()
        elif path:
            m = AutoModel.from_pretrained(path, trust_remote_code=False, dtype=dtype)
        else:
            m = AutoModel.from_pretrained(cfg["rid"], revision=cfg["rev"], trust_remote_code=False, dtype=dtype)
        self.model = m.to(device).eval()

    @torch.inference_mode()
    def encode(self, texts, max_len, prefix=""):
        if not texts:
            return np.zeros((0, 1), dtype=np.float16)
        texts = [prefix + t for t in texts]
        enc = self.tok(texts, add_special_tokens=True, truncation=True, max_length=max_len)
        lens = np.array([len(x) for x in enc["input_ids"]])
        order = np.argsort(-lens, kind="stable")
        out = [None] * len(texts)
        i = 0
        budget = self.cfg["tok_batch"]
        while i < len(order):
            L = lens[order[i]]
            bs = max(1, budget // max(L, 1))
            idx = order[i:i + bs]
            batch = self.tok.pad({"input_ids": [enc["input_ids"][j] for j in idx],
                                  "attention_mask": [enc["attention_mask"][j] for j in idx]}, return_tensors="pt")
            batch = {k: v.to(self.device) for k, v in batch.items()}
            h = self.model(**batch).last_hidden_state
            if self.cfg["pool"] == "cls":
                e = h[:, 0]
            else:  # left padding: last position is the last real token
                e = h[:, -1]
            e = torch.nn.functional.normalize(e.float(), dim=-1).cpu().numpy().astype(np.float16)
            for j, v in zip(idx, e):
                out[j] = v
            i += bs
        return np.stack(out)


def sync():
    if torch.cuda.is_available():
        torch.cuda.synchronize()


def now():
    sync()
    return time.perf_counter()


def test_scores(qemb, cemb, owner_starts, n_tests):
    """qemb (q x d), cemb (chunks x d) ordered by test, owner_starts: start index of each test's chunks.
    score = max over query pieces and chunks."""
    sims = qemb.astype(np.float32) @ cemb.astype(np.float32).T  # q x chunks
    m = sims.max(axis=0)
    return np.maximum.reduceat(m, owner_starts)[:n_tests]


def load_models_meta():
    return json.load(open(os.path.join(HERE, "models.json")))
