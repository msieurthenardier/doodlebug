"""``dbug train``: training examples from the results records, a comparison model trained on the
older records and scored against stock and keyword on the newer, and the model that ships
(Mission 02, Flight 4; DD6, DD7, DD9, DD10).

An example is one failing test of one case, shaped as the search shapes it: the anchor is the
primary query's piece (``semantic.query_pieces``) that the base model scores highest against the
label test's chunks, the positive is that chunk, and the hard negative is the best chunk of the
keyword search's highest test that no case of the key failed. ``fit`` is a plain torch loop (a
full fine-tune, AdamW, in-batch negatives plus the hard negative); ``train`` builds the sets, fits
the comparison model on the train side, scores it with ``measure.measure``, fits the shipped
model on every example when there are enough, and prunes old models.

torch, transformers and numpy are imported only inside functions. It runs in the foreground,
starts no process, and saves models only through ``models`` (outside every repository). The page
is rendered by ``cli.py``, never here.
"""

from __future__ import annotations

import contextlib
import gc
import hashlib
import os
import random
import shutil
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from doodlebug import active, discover, engine, git, keyword, measure, models, semantic, versions
from doodlebug.cache import CHILD_BUSY_TIMEOUT, Cache, busy_floor, models_dir
from doodlebug.config import Config, effective_scope
from doodlebug.discover import FoundTest
from doodlebug.errors import DoodlebugError, FitDropped, TrainingStopped, UsageError

TRAIN_MIN_EXAMPLES = 20  # DD9: the shipped model trains on at least this many examples
LR = 3e-5
EPOCHS = 4
BATCH = 16
SCALE = 20.0  # the loss's similarity scale (the research's multiple-negatives ranking loss)
WEIGHT_DECAY = 0.01
SEED = 20261221
KEEP = 2  # models kept per side by the prune
PRUNE_BUSY_TIMEOUT = 5.0  # seconds the prune waits for the cache
ANCHOR_MAX = 1024  # training length of a non-diff anchor (search encodes it at Q_MAX_A)
MIN_BATCH = 2  # the out-of-memory fallback halves the batch down to this
GROUPS = ("new", "existing")
DEVICES = ("auto", "cuda", "cpu")


# --- examples (DD6) ------------------------------------------------------------------------------
@dataclass
class Example:
    anchor: str
    anchor_max: int  # the token limit the anchor is encoded at
    positive: str
    negative: str | None
    group: str  # "new" | "existing"
    label: str = ""
    key_text: str = ""


@dataclass
class _Cand:
    dedupe: tuple[str, str, str]  # (sha256 of the primary query text, label id, label blobs)
    example: Example


@dataclass
class Built:
    all: list[Example] = field(default_factory=list)
    train: list[Example] = field(default_factory=list)
    eval: list[Example] = field(default_factory=list)
    skipped: dict[str, int] = field(default_factory=dict)
    overlap: list[str] = field(default_factory=list)
    seconds: float = 0.0
    memo_hits: int = 0
    memo_misses: int = 0
    notes: list[str] = field(default_factory=list)


def counts(examples: list[Example]) -> dict[str, int]:
    """``{"total", "new", "existing"}`` of a set of examples."""
    out = {"total": len(examples), "new": 0, "existing": 0}
    for e in examples:
        out[e.group] += 1
    return out


def _dedupe(cands: list[_Cand]) -> list[Example]:
    seen: set[tuple[str, str, str]] = set()
    out = []
    for c in cands:
        if c.dedupe not in seen:
            seen.add(c.dedupe)
            out.append(c.example)
    return out


class _Encoder:
    """The base model's vectors, memoised by text (and length), so a chunk is encoded once."""

    def __init__(self, model: semantic.Model):
        self.model = model
        self.memo: dict[tuple[str, int], Any] = {}
        self.hits = 0
        self.misses = 0

    def vectors(self, texts: list[str], max_len: int):
        import numpy as np

        keys = [(hashlib.sha256(t.encode("utf-8", "replace")).hexdigest(), max_len) for t in texts]
        todo: dict[tuple[str, int], str] = {}
        for k, t in zip(keys, texts, strict=True):
            if k in self.memo:
                self.hits += 1
            elif k not in todo:
                self.misses += 1
                todo[k] = t
            else:
                self.hits += 1
        if todo:
            vecs = self.model.encode(list(todo.values()), max_len)
            for k, v in zip(todo, vecs, strict=True):
                self.memo[k] = v.astype(np.float32)
        return np.stack([self.memo[k] for k in keys]) if keys else np.zeros((0, 1), np.float32)


def _primary_text(q: measure.Queries) -> str | None:
    """The text ``measure`` ranks as ``keyword/primary``: the diff when usable, else the paths."""
    if q.diff is not None and q.diff_no_query is None:
        return q.diff
    return q.paths


def _hard_negative(
    repo: git.Repo,
    config: Config,
    su: measure.Suite,
    text: str,
    excluded: set[str],
    scope: str | None,
) -> str | None:
    """The first test the keyword search ranks that is not in ``excluded``, or None."""
    res = engine.search(
        text,
        exact_model=True,
        repo=repo.root,
        config=config,
        rev=su.tree,
        budget=len(excluded) + 25,
        scope=scope,
        compact=True,
        keyword_only=True,
        refresh_budget=0,
        background=None,
        extra_tests=list(su.overlay.tests) if su.overlay and su.overlay.tests else None,
    )
    d = res.to_dict()
    if d.get("no_query"):
        return None
    for row in d["tests"]:
        if row["id"]["path"] not in excluded:
            return row["id"]["path"]
    return None


def build_examples(
    repo: git.Repo,
    config: Config,
    *,
    all_cases: tuple[measure.Case, ...],
    taken: list[measure.Case],
    directory,
    suite_of: dict[tuple[str, str], measure.Suite],
    train_keys: set[str],
    eval_keys: set[str],
    scope: str | None,
    base: tuple[str, str],
) -> Built:
    """The examples of the capped cases that have a tree (the all set), and its train and eval
    subsets by the split's keys, each deduplicated on its own."""
    import numpy as np

    started = time.perf_counter()
    out = Built()
    model = semantic.load(*base)
    enc = _Encoder(model)
    tok = model.tok
    labels_of_key: dict[str, set[str]] = {}
    for c in all_cases:
        labels_of_key.setdefault(c.key_text, set()).update(lb.id for lb in c.labels)
    found: dict[str, dict[str, FoundTest]] = {}
    blobs: dict[str, bytes] = {}

    def skip(reason: str, n: int = 1) -> None:
        out.skipped[reason] = out.skipped.get(reason, 0) + n

    def tests_of(su: measure.Suite) -> dict[str, FoundTest]:
        if su.tree not in found:
            found[su.tree] = discover.discover(repo, config, rev=su.tree).tests
        tree = found[su.tree]
        if not su.overlay:
            return tree
        return {**{t.id: t for t in su.overlay.tests}, **tree}  # a path in the tree wins

    def members_text(test: FoundTest) -> list[str] | None:
        """The chunk texts of every member of ``test``, or None (the reason counted)."""
        if any(m.source != "git" for m in test.members):
            skip("test not in git")
            return None
        want = {m.blob for m in test.members}
        have = git.present_blobs(repo, want, set())
        if want - have:
            skip("missing blobs")
            return None
        need = sorted(want - blobs.keys())
        blobs.update(git.read_blobs(repo, need))
        return [
            c.text
            for m in test.members
            for c in semantic.document_chunks(m.path, blobs[m.blob], tok)
        ]

    cands: list[tuple[str, _Cand]] = []
    negatives: dict[tuple[str, str, frozenset[str]], str | None] = {}
    for c in taken:
        su = suite_of[(c.key_text, c.state)]
        if su.error is not None:
            skip("tree error", len(c.labels))
            continue
        qs = measure.queries_for(c, directory, su.all_ids)
        text = _primary_text(qs)
        analysed = keyword.analyze(text, su.all_ids) if text is not None else None
        pieces: list[str] = []
        a_max = versions.DOC_MAX_LEN
        if text is not None and analysed is not None and analysed.no_query is None:
            diff = analysed.kind == "diff"
            pieces = semantic.query_pieces(
                analysed.kind, text, analysed.files, analysed.diff_lines, "b" if diff else "a",
                tok,
            )  # fmt: skip
            a_max = versions.DOC_MAX_LEN if diff else ANCHOR_MAX
        digest = hashlib.sha256((text or "").encode("utf-8", "replace")).hexdigest()
        tests = None
        for lb in c.labels:
            if lb.group not in GROUPS:
                skip("group unknown")
            elif lb.id not in su.in_scope:
                skip("label not rankable")
            elif not pieces:
                skip("no query")
            else:
                tests = tests if tests is not None else tests_of(su)
                test = tests.get(lb.id)
                if test is None:
                    skip("label test not found")
                    continue
                chunks = members_text(test)
                if chunks is None:
                    continue
                pv = enc.vectors(pieces, a_max)
                cv = enc.vectors(chunks, versions.DOC_MAX_LEN)
                i, j = np.unravel_index(int(np.argmax(pv @ cv.T)), (len(pieces), len(chunks)))
                excluded = set(labels_of_key.get(c.key_text, ())) | (
                    {t.id for t in su.overlay.tests} if su.overlay else set()
                )
                nk = (su.name, digest, frozenset(excluded))
                if nk not in negatives:
                    try:
                        negatives[nk] = _hard_negative(
                            repo, config, su, text or "", excluded, scope
                        )
                    except DoodlebugError as exc:
                        out.notes.append(f"hard negative search failed: {exc}")
                        negatives[nk] = None
                neg_text = None
                neg_id = negatives[nk]
                if neg_id is not None and neg_id in tests:
                    nchunks = members_text(tests[neg_id])
                    if nchunks:
                        nv = enc.vectors(nchunks, versions.DOC_MAX_LEN)
                        neg_text = nchunks[int(np.argmax(nv @ pv[i]))]
                label_blobs = "".join(m.blob for m in test.members)
                cands.append(
                    (
                        c.key_text,
                        _Cand(
                            (digest, lb.id, label_blobs),
                            Example(
                                pieces[i], a_max, chunks[j], neg_text, lb.group, lb.id, c.key_text
                            ),
                        ),
                    )
                )
    out.all = _dedupe([x for _, x in cands])
    out.train = _dedupe([x for k, x in cands if k in train_keys])
    out.eval = _dedupe([x for k, x in cands if k in eval_keys])
    ev_ids = {lb.id for c in taken if c.key_text in eval_keys for lb in c.labels}
    tr_ids = {lb.id for c in taken if c.key_text in train_keys for lb in c.labels}
    out.overlap = sorted(ev_ids & tr_ids)
    out.memo_hits, out.memo_misses = enc.hits, enc.misses
    out.seconds = time.perf_counter() - started
    del enc, model
    gc.collect()
    return out


# --- the loop (DD7) ------------------------------------------------------------------------------
def make_batches(examples: list[Example], epoch: int, batch: int) -> list[list[int]]:
    """The batches of one epoch, deterministic in (SEED, epoch): the examples are shuffled, each
    goes into the first batch with room (capacity ``min(batch, n)``) that holds none of its
    anchor, positive or negative texts in any role, then the batches are shuffled."""
    rng = random.Random(SEED + epoch)
    order = list(range(len(examples)))
    rng.shuffle(order)
    cap = min(batch, len(examples))
    batches: list[list[int]] = []
    used: list[set[str]] = []
    for i in order:
        ex = examples[i]
        texts = {ex.anchor, ex.positive} | ({ex.negative} if ex.negative is not None else set())
        for members, seen in zip(batches, used, strict=True):
            if len(members) < cap and not (texts & seen):
                members.append(i)
                seen |= texts
                break
        else:
            batches.append([i])
            used.append(set(texts))
    rng.shuffle(batches)
    return batches


def resolve_device(device: str) -> str:
    """``"cuda"`` or ``"cpu"`` for ``--device`` (``auto`` picks CUDA when torch has it)."""
    if device not in DEVICES:
        raise UsageError(f"bad --device {device!r}: use auto, cuda or cpu")
    import torch

    has = torch.cuda.is_available()
    if device == "cuda" and not has:
        raise UsageError("--device cuda: this torch build has no usable CUDA device")
    return "cuda" if device == "cuda" or (device == "auto" and has) else "cpu"


def _is_oom(exc: BaseException) -> bool:
    import torch

    return isinstance(exc, torch.OutOfMemoryError) or (
        isinstance(exc, RuntimeError) and "out of memory" in str(exc).lower()
    )


def _reset_peak(device: str) -> str:
    """Start measuring peak memory; returns the kind that ``_read_peak`` will report."""
    import torch

    if device == "cuda":
        torch.cuda.reset_peak_memory_stats()
        return "cuda max allocated"
    try:
        with open("/proc/self/clear_refs", "w") as f:
            f.write("5")
        return "process peak resident (VmHWM) since the fit began"
    except OSError:
        return "process high-water mark (not reset: /proc/self/clear_refs unavailable)"


def _read_peak(device: str, kind: str) -> int | None:
    import torch

    if device == "cuda":
        return int(torch.cuda.max_memory_allocated())
    try:
        with open("/proc/self/status") as f:
            for line in f:
                if line.startswith("VmHWM:"):
                    return int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        pass
    try:
        import resource

        return int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss) * 1024
    except (ImportError, OSError):
        return None


def _tensors(tok, texts: list[str], max_lens: list[int], device: str):
    """Right-padded ``input_ids`` and ``attention_mask``: each text encoded as the search does
    (special tokens, truncated at its own length), then padded to the longest."""
    import torch

    ids = [
        tok(t, add_special_tokens=True, truncation=True, max_length=m)["input_ids"]
        for t, m in zip(texts, max_lens, strict=True)
    ]
    width = max(len(i) for i in ids)
    pad = tok.pad_token_id if tok.pad_token_id is not None else 0
    input_ids = torch.tensor([i + [pad] * (width - len(i)) for i in ids], device=device)
    mask = torch.tensor([[1] * len(i) + [0] * (width - len(i)) for i in ids], device=device)
    return input_ids, mask


def _checkpointing(model, on: bool) -> bool:
    """Activation checkpointing on or off (the 5.x name, else the older one); whether it is on."""
    if on:
        enable = getattr(model, "activation_checkpointing_enable", None)
        if enable is not None:
            enable(activation_checkpointing_kwargs={"use_reentrant": False})
        else:
            model.gradient_checkpointing_enable(
                gradient_checkpointing_kwargs={"use_reentrant": False}
            )
        return True
    disable = getattr(model, "activation_checkpointing_disable", None)
    if disable is not None:
        disable()
    else:
        model.gradient_checkpointing_disable()
    return False


def _fit_once(examples: list[Example], path, device: str, batch: int, out_dir, check=None) -> dict:
    import torch

    semantic.no_hub_kernels()
    from transformers import AutoModel, AutoTokenizer

    torch.manual_seed(SEED)
    if device == "cuda":
        torch.cuda.manual_seed_all(SEED)
    kw = dict(local_files_only=True, trust_remote_code=False)
    tok = AutoTokenizer.from_pretrained(str(path), **kw)
    tok.padding_side = "right"  # CLS is index 0
    model = AutoModel.from_pretrained(str(path), dtype=torch.float32, use_safetensors=True, **kw)
    model.to(device)
    model.train()
    checkpointing = False
    if getattr(model, "supports_gradient_checkpointing", False):
        checkpointing = _checkpointing(model, True)
    opt = torch.optim.AdamW(model.parameters(), lr=LR, weight_decay=WEIGHT_DECAY)
    steps = skipped = 0
    epoch_loss: list[float | None] = []
    loop_started = time.perf_counter()
    try:
        for epoch in range(EPOCHS):
            losses = []
            for idx in make_batches(examples, epoch, batch):
                exs = [examples[i] for i in idx]
                negs = [e for e in exs if e.negative is not None]
                if len(exs) == 1 and not negs:
                    skipped += 1  # nothing to contrast with
                    continue
                if check is not None:
                    check()
                a_ids, a_mask = _tensors(
                    tok, [e.anchor for e in exs], [e.anchor_max for e in exs], device
                )
                d_texts = [e.positive for e in exs] + [e.negative for e in negs]  # type: ignore[misc]
                d_ids, d_mask = _tensors(
                    tok, d_texts, [versions.DOC_MAX_LEN] * len(d_texts), device
                )
                q = semantic.pool(model(input_ids=a_ids, attention_mask=a_mask).last_hidden_state)
                d = semantic.pool(model(input_ids=d_ids, attention_mask=d_mask).last_hidden_state)
                loss = torch.nn.functional.cross_entropy(
                    SCALE * (q @ d.T), torch.arange(len(exs), device=device)
                )
                opt.zero_grad(set_to_none=True)
                loss.backward()
                opt.step()
                losses.append(float(loss.detach()))
                steps += 1
            epoch_loss.append(sum(losses) / len(losses) if losses else None)
        loop_seconds = time.perf_counter() - loop_started
        if checkpointing:
            _checkpointing(model, False)
        model.eval()
        os.makedirs(out_dir, exist_ok=True)
        model.save_pretrained(str(out_dir), safe_serialization=True)
        tok.save_pretrained(str(out_dir))
    finally:
        del opt, model
        gc.collect()
        if device == "cuda":
            torch.cuda.empty_cache()
    return {
        "steps": steps,
        "skipped_steps": skipped,
        "batch_used": batch,
        "grad_checkpointing": checkpointing,
        "epoch_loss": epoch_loss,
        "seconds_per_step": (loop_seconds / steps) if steps else None,
    }


def fit(
    examples: list[Example],
    base_repo: str,
    base_revision: str,
    device: str,
    out_dir,
    *,
    check: Callable[[], None] | None = None,
    wait: Callable[[], None] | None = None,
) -> dict:
    """Fine-tune the base model on ``examples`` (fp32, AdamW, in-batch negatives plus the hard
    negative, activation checkpointing) and save it to ``out_dir`` (safetensors and tokenizer).
    A CUDA out-of-memory halves the batch and restarts from the base weights, down to 2.
    ``check`` is called before each step; when it raises ``FitDropped`` the fit is dropped, its
    memory freed, ``wait`` called, and the fit restarted from the base."""
    if not examples:
        return {"trained": False, "reason": "no examples"}
    dev = resolve_device(device)
    path = semantic.model_path(base_repo, base_revision)
    if path is None or semantic.is_local(base_repo):
        raise UsageError(f"the base model {base_repo}@{base_revision[:8]} is not a hub snapshot")
    kind = _reset_peak(dev)
    started = time.perf_counter()
    batch = min(BATCH, len(examples))
    while True:
        try:
            brake = {"check": check} if check is not None else {}
            got = _fit_once(examples, path, dev, batch, out_dir, **brake)
            break
        except FitDropped:
            pass  # waited for below, once the exception's traceback no longer holds the fit
        except (RuntimeError, MemoryError) as exc:
            if not _is_oom(exc) or batch <= MIN_BATCH:
                raise
            batch = max(MIN_BATCH, batch // 2)
            gc.collect()
            shutil.rmtree(out_dir, ignore_errors=True)
            continue
        gc.collect()
        if dev == "cuda":
            import torch

            torch.cuda.empty_cache()
        shutil.rmtree(out_dir, ignore_errors=True)
        if wait is not None:
            wait()
    seconds = time.perf_counter() - started
    return {
        "trained": True,
        "seconds": round(seconds, 3),
        "device": dev,
        "peak_memory_bytes": _read_peak(dev, kind),
        "peak_memory_kind": kind,
        "examples": len(examples),
        **got,
    }


# --- the run (DD9, DD10) -------------------------------------------------------------------------
def _split_keys(report: dict, side: str) -> list[str]:
    return [k["key_text"] for k in report["split"][side]["keys"]]


def _load_average() -> list[float] | None:
    try:
        return [round(x, 2) for x in os.getloadavg()]
    except OSError:
        return None


def _fit_and_save(
    project: str,
    side: str,
    examples: list[Example],
    base: tuple[str, str],
    device: str,
    meta: dict,
    control: dict,
) -> tuple[dict, str | None]:
    """Fit on ``examples`` in a temporary directory, save as ``side`` through ``models.save``,
    and return the meta this fit built (never read back) and the revision."""
    # under the models directory, so a killed fit's leftovers are this cache root's to sweep
    (models_dir() / project).mkdir(parents=True, exist_ok=True)
    out = tempfile.mkdtemp(prefix=".fit-", dir=models_dir() / project)
    try:
        got = fit(examples, base[0], base[1], device, out, **control)
        if not got.get("trained"):
            return got, None
        full = {**meta, **{k: v for k, v in got.items() if k not in ("trained", "examples")}}
        revision = models.save(project, side, out, full)
        return {**full, "trained": True, "revision": revision}, revision
    finally:
        shutil.rmtree(out, ignore_errors=True)


# --- the gate and the switch (Flight 5, DD1, DD2) ------------------------------------------------
GATE_BUDGETS = ("5%", "10%")


def gate(comparison: dict, valid: bool) -> dict:
    """Does the comparison support the trained model? All of: a valid comparison with a trained
    ranking; no eval-side case left out of the trained or stock ranking of its primary query; at
    least ``measure.MIN_KEYS`` paired keys; a mean recall difference of 0 or more at 5% and 10%.
    Not a significance test."""
    paired = (comparison.get("paired", {}).get("trained_minus_stock") or {}).get("all") or {}
    recall = {b: (paired.get("recall") or {}).get(b) for b in GATE_BUDGETS}
    keys, pairs = paired.get("keys", 0), paired.get("pairs", 0)
    boot = (paired.get("bootstrap") or {}).get("recall") or {}
    interval = None
    if boot.get("computed"):
        interval = {b: [boot["low"][b], boot["high"][b]] for b in GATE_BUDGETS}
    reasons = []
    if not valid:
        reasons.append("the comparison is not valid")
    if not paired:
        reasons.append("there is no comparison with a trained model")
    else:
        excluded = 0
        for case in comparison.get("cases", []):
            if case.get("side") != "eval":
                continue
            source = case["query_source"]
            runs = (case["runs"].get(f"{r}/{source}") for r in ("stock", "trained"))
            excluded += any(run and run["excluded"] is not None for run in runs)
        if excluded:
            reasons.append(f"{excluded} eval case(s) were left out of the stock or trained ranking")
        if keys < measure.MIN_KEYS:
            reasons.append(f"{keys} of {measure.MIN_KEYS} eval keys")
        for b, d in recall.items():
            # rounded: a mean of differences that cancel is not a loss
            if d is None or round(d, 9) < 0:
                shown = "not measured" if d is None else f"{d:+.3f}"
                reasons.append(f"recall at {b} against stock: {shown}")
    return {
        "passed": not reasons,
        "reasons": reasons,
        "keys": keys,
        "min_keys": measure.MIN_KEYS,
        "pairs": pairs,
        "recall": recall,
        "interval": interval,
    }


def _build_index(repo: git.Repo, config: Config, scope: str | None) -> tuple[dict, str | None]:
    """Index one scope with ``config``'s model, twice (the second pass picks up tests edited
    meanwhile): the summary, and why it is not complete and saved, else None."""
    passes = [
        engine.index(repo=repo.root, config=config, scope=scope, background=True, exact_model=True)
        for _ in range(2)
    ]
    # vectors left from an identical earlier model do not make a model that cannot run ready
    unusable = semantic.available(config.model_repo, config.model_revision)
    done = not unusable and any(not p["without_vectors"] and p["cache"]["saved"] for p in passes)
    last = passes[-1]
    out = {
        "scope": last["scope"],
        "tests": last["tests_in_scope"],
        "with_vectors": last["with_vectors"],
        "without_vectors": last["without_vectors"],
        "saved": last["cache"]["saved"],
    }
    if done:
        return out, None
    why = unusable or "; ".join(last["notes"]) or "no reason given"
    short = "not saved" if not last["without_vectors"] else f"{last['without_vectors']} left"
    return out, f"the index of scope {last['scope']} was incomplete ({short}): {why}"


def _switch(
    repo: git.Repo,
    config: Config,
    project: str,
    base: tuple[str, str],
    revision: str | None,
    verdict: dict,
    until: str | None = None,
) -> dict:
    """Index the new shipped model when ``use`` would select it, then move the pointer to it. Any
    failure leaves the pointer, and so the searches, as they were. A run with ``until`` saw only
    older records, so it neither indexes nor moves."""
    previous = (active.read_pointer(project)[0] or {}).get("revision")
    out: dict[str, Any] = {
        "use": config.model_use,
        "moved": False,
        "revision": revision,
        "previous": previous,
        "indexed": [],
        "reason": None,
        "failed": False,
    }
    if revision is None:
        out["reason"] = "no shipped model was trained: the pointer stays"
        return out
    if until is not None:
        out["reason"] = "a run with --until does not change the model searches use"
        return out
    try:
        if config.mode != "keyword" and active.would_select(config.model_use, verdict):
            # what searches use now, before the pointer moves: keep `all` searchable if it is
            now = engine.status(repo=repo.root, config=config, scope="all")
            every = now["tests_in_scope"]
            scopes: list[str | None] = [None]
            covered = every and 10 * now["with_vectors"] >= 9 * every
            if covered and effective_scope(config, None) != "all":
                scopes.append("all")
            new = active.trained_config(config, project, revision)
            for scope in scopes:
                summary, why = _build_index(repo, new, scope)
                out["indexed"].append(summary)
                if why:
                    out.update(reason=why, failed=True)
                    return out
        active.write_pointer(project, revision, base, verdict)
    except Exception as exc:  # noqa: BLE001 - the models are saved: report, never lose the run
        out.update(reason=f"the switch failed: {type(exc).__name__}: {exc}", failed=True)
        return out
    out["moved"] = True
    if not active.would_select(config.model_use, verdict):
        out["reason"] = (
            f'moved without an index: use = "{config.model_use}" keeps searches on the stock model'
        )
    return out


def plan(
    repo: git.Repo,
    config: Config,
    *,
    target: str | None = None,
    target_source: str | None = None,
    target_note: str | None = None,
    scope: str | None = None,
    until: str | None = None,
) -> tuple[dict, Built, float, list[str]]:
    """The pre-run measure (keyword only: the split and ``cases_digest``) and the examples built
    over the same cases: ``(pre report, examples, pre-run seconds, notes)``."""
    base = (config.model_repo, config.model_revision)
    until = measure.parse_until(until) if until is not None else None
    t = time.perf_counter()
    pre = measure.measure(
        repo,
        config,
        scope=scope,
        keyword_only=True,
        target=target,
        target_source=target_source,
        target_note=target_note,
        until=until,
    )
    pre_seconds = round(time.perf_counter() - t, 3)
    train_keys, eval_keys = set(_split_keys(pre, "train")), set(_split_keys(pre, "eval"))
    directory = measure.records_dir(repo, config)
    cs = measure.cases(repo, directory, until=until)
    taken, _ = measure.capped(cs.cases, measure.MAX_CASES)
    with_tree = [c for c in taken if c.tree is not None]
    ids_cache: dict[str, Any] = {}

    def ids_of(tree: str):
        if tree not in ids_cache:
            try:
                ids_cache[tree] = measure.test_ids_at(repo, config, tree, scope)
            except DoodlebugError as exc:
                ids_cache[tree] = exc
        if isinstance(ids_cache[tree], DoodlebugError):
            raise ids_cache[tree]
        return ids_cache[tree]

    suite_of, suite_notes = measure.suites(
        repo, config, with_tree, target=target, scope=scope, ids_of=ids_of
    )
    built = build_examples(
        repo,
        config,
        all_cases=cs.cases,
        taken=with_tree,
        directory=directory,
        suite_of=suite_of,
        train_keys=train_keys,
        eval_keys=eval_keys,
        scope=scope,
        base=base,
    )
    return pre, built, pre_seconds, list(suite_notes)


# --- attempts (Flight 5, DD7) --------------------------------------------------------------------
BACKGROUND_MIN_FREE_CUDA = 3 * 1024**3


def failures_seen(repo: git.Repo, config: Config) -> set[str]:
    """The distinct (key, test id) usable failures of the records, as hashes."""
    found = measure.cases(repo, measure.records_dir(repo, config))
    return {
        hashlib.sha256(f"{c.key_text}\0{lb.id}".encode("utf-8", "replace")).hexdigest()[:16]
        for c in found.cases
        for lb in c.labels
    }


def background_device() -> str:
    """CUDA only with at least 3 GB of it free, else the CPU."""
    import torch

    if torch.cuda.is_available() and torch.cuda.mem_get_info()[0] >= BACKGROUND_MIN_FREE_CUDA:
        return "cuda"
    return "cpu"


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def train(
    repo: git.Repo,
    config: Config,
    *,
    target: str | None = None,
    target_source: str | None = None,
    target_note: str | None = None,
    scope: str | None = None,
    until: str | None = None,
    device: str = "auto",
    check: Callable[[], None] | None = None,
    wait: Callable[[], None] | None = None,
    stop_below_minimum: bool = False,
    on_attempt: Callable[[], None] | None = None,
) -> dict:
    """Build the examples, train and score the comparison model, train the shipped model, judge
    the gate, index and switch to the shipped model (not with ``until``), prune, and return the
    ``doodlebug.train/1`` report. A run over all tests with no ``until`` is recorded as an attempt
    as it begins (nothing is trained if it cannot be) and completed however it ends; ``on_attempt``
    is told. The rest is the background training's: ``check`` and ``wait`` go to ``fit``, and with
    ``stop_below_minimum`` a run with too few examples ends after building them."""
    base = (config.model_repo, config.model_revision)
    if semantic.is_local(base[0]):
        raise UsageError("the base model must be a hub model, not a trained one")
    why = semantic.available(*base)
    if why:
        raise UsageError(f"cannot train: {why}")
    dev = resolve_device(device)
    project = models.project_id(repo)
    until = measure.parse_until(until) if until is not None else None
    control = {k: v for k, v in (("check", check), ("wait", wait)) if v is not None}

    with busy_floor(CHILD_BUSY_TIMEOUT):
        attempt = None
        if until is None and effective_scope(config, scope) == "all":
            attempt = {
                "started": _now(),
                "finished": None,
                "outcome": None,
                "failure": None,
                "seen": sorted(failures_seen(repo, config)),
            }
            try:
                active.write_attempt(project, attempt)
            except OSError as exc:
                raise DoodlebugError(
                    f"cannot record the attempt, so nothing is trained: {exc}"
                ) from None
            if on_attempt is not None:
                on_attempt()

        def finish(outcome: str, failure: str | None = None) -> None:
            if attempt is not None:
                done = {**attempt, "finished": _now(), "outcome": outcome, "failure": failure}
                with contextlib.suppress(OSError):
                    active.write_attempt(project, done)

        try:
            report = _run(
                repo, config, project, base, dev, control, stop_below_minimum,
                target=target, target_source=target_source, target_note=target_note,
                scope=scope, until=until,
            )  # fmt: skip
        except TrainingStopped:
            finish("stopped", "it did not finish within the time limit")
            raise
        except BaseException as exc:
            finish("failed", f"{type(exc).__name__}: {exc}")
            raise
        if report.get("stopped"):
            finish("too_few_examples")
        elif report["switch"]["failed"]:
            finish("failed", report["switch"]["reason"])
        else:
            finish("trained")
        return report


def _run(
    repo: git.Repo,
    config: Config,
    project: str,
    base: tuple[str, str],
    dev: str,
    control: dict,
    stop_below_minimum: bool,
    *,
    target: str | None,
    target_source: str | None,
    target_note: str | None,
    scope: str | None,
    until: str | None,
) -> dict:
    wall = time.perf_counter()
    started = _now()
    load_before = _load_average()
    repo_id = semantic.LOCAL_PREFIX + project
    notes: list[str] = []
    seconds: dict[str, float] = {}

    # 1 and 2. the pre-run (the split and the digest the comparison must match), the examples
    pre, built, pre_seconds, suite_notes = plan(
        repo,
        config,
        target=target,
        target_source=target_source,
        target_note=target_note,
        scope=scope,
        until=until,
    )
    seconds["pre_run"] = pre_seconds
    notes.extend(suite_notes)
    notes.extend(sorted(dict.fromkeys(built.notes)))
    seconds["examples"] = round(built.seconds, 3)
    n_all, n_train = counts(built.all), counts(built.train)
    if stop_below_minimum and n_all["total"] < TRAIN_MIN_EXAMPLES:
        return {
            "schema": versions.TRAIN_SCHEMA,
            "project": project,
            "examples": {"all": n_all, "minimum": TRAIN_MIN_EXAMPLES},
            "stopped": f"{n_all['total']} of {TRAIN_MIN_EXAMPLES} examples",
            "notes": sorted(dict.fromkeys(notes)),
        }

    # 3. the comparison model, on the train side (no minimum)
    cmp_meta = {
        "side": "compare",
        "base_repo": base[0],
        "base_revision": base[1],
        "examples": n_train,
        "cases_digest": pre["cases_digest"],
        "until": until,
        "seed": SEED,
        "lr": LR,
        "epochs": EPOCHS,
        "batch": BATCH,
    }
    t = time.perf_counter()
    if built.train:
        compare, cmp_rev = _fit_and_save(
            project, "compare", built.train, base, dev, cmp_meta, control
        )
    else:
        compare, cmp_rev = {"trained": False, "reason": "no examples on the train side"}, None
    seconds["compare_fit"] = round(time.perf_counter() - t, 3)

    # 4. score stock, keyword and trained on the same cases
    t = time.perf_counter()
    kw: dict[str, Any] = {}
    if cmp_rev is not None:
        kw = {"trained": (repo_id, cmp_rev), "trained_meta": compare}
    comparison = measure.measure(
        repo,
        config,
        scope=scope,
        keyword_only=False,
        target=target,
        target_source=target_source,
        target_note=target_note,
        until=until,
        score_side="eval",
        **kw,
    )
    seconds["score"] = round(time.perf_counter() - t, 3)
    valid = (
        comparison["cases_digest"] == pre["cases_digest"]
        and _split_keys(comparison, "train") == _split_keys(pre, "train")
        and _split_keys(comparison, "eval") == _split_keys(pre, "eval")
    )
    if not valid:
        notes.append(
            "the comparison is not valid: the cases or the split scored differ from the ones "
            "the examples were built for (records changed during the run?)"
        )
    if cmp_rev is None:
        notes.append(f"no comparison model was trained ({compare['reason']}): no trained row")

    # 5. the shipped model, on every example, when there are enough
    t = time.perf_counter()
    if n_all["total"] >= TRAIN_MIN_EXAMPLES:
        ship_meta = {**cmp_meta, "side": "shipped", "examples": n_all}
        shipped, _ = _fit_and_save(project, "shipped", built.all, base, dev, ship_meta, control)
    else:
        shipped = {
            "trained": False,
            "reason": f"{n_all['total']} of {TRAIN_MIN_EXAMPLES} examples",
        }
        notes.append(f"the shipped model was not trained: {shipped['reason']}")
    seconds["shipped_fit"] = round(time.perf_counter() - t, 3)

    # 6. the gate, then index and switch
    t = time.perf_counter()
    judged = gate(comparison, valid)
    revision = shipped.get("revision") if shipped["trained"] else None
    switch = _switch(repo, config, project, base, revision, judged, until)
    if switch["failed"]:
        notes.append(f"searches keep the model they had: {switch['reason']}")
    seconds["switch"] = round(time.perf_counter() - t, 3)

    # 7. prune, never the model the pointer names
    t = time.perf_counter()
    pointed = (active.read_pointer(project)[0] or {}).get("revision")
    pruned = models.prune(
        project, KEEP, Cache.open(busy_timeout=PRUNE_BUSY_TIMEOUT), protect=pointed
    )
    seconds["prune"] = round(time.perf_counter() - t, 3)
    notes.extend(pruned["notes"])
    seconds["total"] = round(time.perf_counter() - wall, 3)

    n_eval = counts(built.eval)
    paired = (comparison["paired"].get("trained_minus_stock") or {}).get("all")
    examples = {
        "all": n_all,
        "train": n_train,
        "eval": n_eval,
        "skipped": dict(sorted(built.skipped.items())),
        "minimum": TRAIN_MIN_EXAMPLES,
    }
    overlap = {"count": len(built.overlap), "labels": built.overlap}
    cost = {
        "seconds": seconds,
        "peak_memory": {
            "compare": _peak(compare),
            "shipped": _peak(shipped),
        },
        "example_build": {
            "seconds": round(built.seconds, 3),
            "encode_memo": {"hits": built.memo_hits, "misses": built.memo_misses},
        },
        "load_average": {"before": load_before, "after": _load_average()},
        "device": dev,
    }

    try:
        active.write_last_train(
            project,
            {
                "started": started,
                "finished": _now(),
                "scope": "all" if scope == "all" else effective_scope(config, scope),
                "until": until,
                "base": {"repo": base[0], "revision": base[1]},
                "examples": examples,
                "comparison": {
                    "valid": valid,
                    "cases": comparison["counts"].get("scored_eval"),
                    "keys": judged["keys"],
                    "pairs": judged["pairs"],
                    "verdict": comparison.get("verdict"),
                    "recall": judged["recall"],
                    "interval": judged["interval"],
                },
                "gate": judged,
                "shipped": switch["revision"],
                "switch": switch,
                "failure": switch["reason"] if switch["failed"] else None,
                "cost": cost,
            },
        )
    except OSError as exc:
        notes.append(f"last-train.json could not be written: {exc}")

    def brief(m: dict) -> str:
        return str(m["revision"])[:8] if m.get("trained") else str(m.get("reason"))

    return {
        "schema": versions.TRAIN_SCHEMA,
        "project": project,
        "examples": examples,
        "compare": compare,
        "shipped": shipped,
        "comparison": comparison,
        "comparison_valid": valid,
        "gate": judged,
        "switch": switch,
        "trained_minus_stock": paired,
        "overlap": overlap,
        "cost": cost,
        "prune": pruned,
        "notes": sorted(dict.fromkeys(notes)),
        "training": {
            "examples": examples,
            "minimum": TRAIN_MIN_EXAMPLES,
            "compare": brief(compare),
            "shipped": brief(shipped),
            "overlap": overlap["count"],
            "cost": {
                "device": dev,
                "seconds": seconds,
                "peak_memory": cost["peak_memory"],
                "steps": {"compare": compare.get("steps"), "shipped": shipped.get("steps")},
            },
            "comparison_valid": valid,
        },
    }


def _peak(meta: dict) -> dict | None:
    if not meta.get("trained"):
        return None
    return {"bytes": meta.get("peak_memory_bytes"), "kind": meta.get("peak_memory_kind")}
