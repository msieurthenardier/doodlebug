import os
import subprocess
import sys
from pathlib import Path

import pytest

from doodlebug import background

GIT_ID = ["-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]


def git(repo, *args, check=True):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    return subprocess.run(
        ["git", *GIT_ID, "-C", str(repo), *args],
        capture_output=True,
        text=True,
        env=env,
        check=check,
    ).stdout


def write(repo, files):
    for rel, text in files.items():
        p = Path(repo, rel)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)


def commit(repo, files=None, msg="c"):
    write(repo, files or {})
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", msg)


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    """Every test gets its own cache and no inherited doodlebug environment."""
    monkeypatch.setenv("DOODLEBUG_CACHE", str(tmp_path / "cache"))
    monkeypatch.delenv("DOODLEBUG_CONFIG", raising=False)
    monkeypatch.delenv("XDG_CACHE_HOME", raising=False)
    # No test sees the user's real model (the `slow` tests opt in); the hub cache is empty.
    empty_hub = tmp_path / "empty-hub"
    monkeypatch.setenv("HF_HUB_CACHE", str(empty_hub))
    monkeypatch.setenv("HF_HOME", str(empty_hub))
    monkeypatch.delenv("HF_HUB_OFFLINE", raising=False)
    # No test starts a background training: the switch and CI are cleared, and the one spawn fails
    # the test (pytest.fail is not an Exception, so the starter cannot swallow it). A test that
    # runs `dbug` as a subprocess with the switch on must also set CI=1.
    monkeypatch.delenv("DOODLEBUG_AUTO_TRAIN", raising=False)
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.setattr(
        background, "spawn_training", lambda *a: pytest.fail("a test started a training child")
    )


CONFIG = """version = 1
[[tests]]
paths = ["tests/e2e/**/*.py"]
expensive = true
[[tests]]
paths = ["tests/unit/**/*.py"]
"""

FILES = {
    "doodlebug.toml": CONFIG,
    "src/app/cart.py": "def checkout_cart(items):\n    return total_price(items)\n",
    "tests/e2e/test_cart.py": (
        "def test_cart_flow(page):\n    page.goto('/cart/view')\n    checkout_cart(page)\n"
    ),
    "tests/e2e/test_login.py": (
        "def test_login_flow(page):\n    submit_credentials(page)\n"
        "    assert 'Welcome back' in page.text()\n"
    ),
    "tests/e2e/sub/test_search.py": (
        "def test_search_results(page):\n    run_search(page, 'widgets')\n"
    ),
    "tests/unit/test_total.py": "def test_total():\n    assert total_price([]) == 0\n",
}


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "repo"
    r.mkdir()
    git(r, "init", "-q")
    commit(r, FILES)
    return r


def dbug(*args, cwd=None, input=None, env=None):
    """Run the CLI in a subprocess (a real process: argv, stdout, stderr, exit code)."""
    e = {**os.environ, **(env or {})}
    return subprocess.run(
        [sys.executable, "-m", "doodlebug", *args],
        capture_output=True,
        text=True,
        input=input,
        cwd=cwd,
        env=e,
    )


# --- a tiny model, built once per session -----------------------------------------------------
TINY_REPO = "doodlebug-test/tiny"
TINY_REV = "0123456789abcdef0123456789abcdef01234567"


@pytest.fixture(scope="session")
def tiny_hub(tmp_path_factory):
    """A Hugging Face hub cache holding a tiny, randomly initialised ModernBERT (the real model's
    architecture) with a byte-level tokenizer: one token per byte, no network, fixed seed."""
    pytest.importorskip("torch")
    pytest.importorskip("transformers")
    import torch
    from tokenizers import Tokenizer, models, pre_tokenizers, processors
    from tokenizers.pre_tokenizers import ByteLevel
    from transformers import ModernBertConfig, ModernBertModel, PreTrainedTokenizerFast

    hub = tmp_path_factory.mktemp("tiny-hub")
    snap = hub / ("models--" + TINY_REPO.replace("/", "--")) / "snapshots" / TINY_REV
    snap.mkdir(parents=True)
    (snap.parent.parent / "refs").mkdir()
    (snap.parent.parent / "refs" / "main").write_text(TINY_REV)

    specials = ["[PAD]", "[CLS]", "[SEP]", "[UNK]"]
    alphabet = sorted(ByteLevel.alphabet())
    vocab = {tok: i for i, tok in enumerate(specials + alphabet)}
    tok = Tokenizer(models.BPE(vocab=vocab, merges=[], unk_token="[UNK]"))
    tok.pre_tokenizer = pre_tokenizers.ByteLevel(add_prefix_space=False)
    tok.post_processor = processors.TemplateProcessing(
        single="[CLS] $A [SEP]", special_tokens=[("[CLS]", 1), ("[SEP]", 2)]
    )
    fast = PreTrainedTokenizerFast(
        tokenizer_object=tok,
        cls_token="[CLS]",
        sep_token="[SEP]",
        pad_token="[PAD]",
        unk_token="[UNK]",
    )
    fast.save_pretrained(snap)

    torch.manual_seed(7)
    config = ModernBertConfig(
        vocab_size=len(vocab),
        hidden_size=32,
        intermediate_size=64,
        num_hidden_layers=2,
        num_attention_heads=2,
        max_position_embeddings=4096,
        pad_token_id=0,
        cls_token_id=1,
        sep_token_id=2,
        bos_token_id=1,
        eos_token_id=2,
        global_attn_every_n_layers=2,
        local_attention=16,
    )
    ModernBertModel(config).save_pretrained(snap, safe_serialization=True)
    return hub


@pytest.fixture
def tiny(tiny_hub, monkeypatch):
    """Point the hub cache at the tiny model (this test and the subprocesses it starts)."""
    monkeypatch.setenv("HF_HUB_CACHE", str(tiny_hub))
    return tiny_hub


def with_tiny_model(config_text: str) -> str:
    return config_text + f'\n[model]\nrepo = "{TINY_REPO}"\nrevision = "{TINY_REV}"\n'


@pytest.fixture
def semrepo(tmp_path, tiny):
    """A fixture repository whose config pins the tiny model."""
    r = tmp_path / "semrepo"
    r.mkdir()
    git(r, "init", "-q")
    commit(r, {**FILES, "doodlebug.toml": with_tiny_model(CONFIG)})
    return r


# --- recording this repository's own runs (see tests/recording.py) -----------------------------
REPO_ROOT = Path(__file__).resolve().parents[1]


class _RecordRuns:
    """The pytest side of the recorder: only a session rooted at this repository records."""

    def __init__(self, recorder):
        self.recorder = recorder

    def pytest_sessionstart(self, session):
        self.recorder.start()

    def pytest_deselected(self, items):
        self.recorder.deselect([i.nodeid for i in items])

    def pytest_runtest_logreport(self, report):
        self.recorder.report(report.nodeid, report.when, report.outcome, report.duration)

    @pytest.hookimpl(trylast=True)
    def pytest_sessionfinish(self, session, exitstatus):
        try:
            params = session.config.invocation_params
            self.recorder.invocation(list(params.args), params.dir)
            self.recorder.selection(
                list(session.config.args),
                bool(session.shouldstop or session.shouldfail or exitstatus == 2),
            )
            self.recorder.finish()
        except Exception as exc:  # noqa: BLE001 - recording never changes the run's outcome
            print(f"doodlebug: recording skipped: {' '.join(str(exc).split())}", file=sys.stderr)
        finally:
            background.remove_marker(self.recorder.marker)


def pytest_configure(config):
    if Path(str(config.rootpath)).resolve() != REPO_ROOT or hasattr(config, "workerinput"):
        return
    try:
        from tests.recording import Recorder

        collect_only = bool(config.getoption("collectonly", False))
        config.pluginmanager.register(
            _RecordRuns(Recorder(REPO_ROOT, collect_only=collect_only)), "doodlebug-record-runs"
        )
    except Exception as exc:  # noqa: BLE001 - recording must never fail the run
        print(f"doodlebug: recording skipped: {' '.join(str(exc).split())}", file=sys.stderr)
