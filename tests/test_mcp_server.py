"""The MCP server: tools equal the commands, errors come back as data, stdio really works."""

import asyncio
import contextlib
import json
import os
import queue
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

pytest.importorskip("mcp", reason="the `mcp` extra is not installed")

from mcp import Client  # noqa: E402

from doodlebug import engine, mcp_server  # noqa: E402
from tests.conftest import dbug  # noqa: E402


def call(repo, tool, args, *, config=None):
    """One tool call through the in-memory client; the result object."""

    async def go():
        async with Client(mcp_server.build(str(repo), config)) as c:
            return await c.call_tool(tool, args)

    return asyncio.run(go())


def untimed(d):
    """The result without its wall-clock field, the one value two runs never share."""
    d = json.loads(json.dumps(d))
    d["index"].pop("refresh_seconds", None)
    return d


def test_the_server_lists_exactly_two_tools_and_only_status_is_read_only(repo):
    async def go():
        async with Client(mcp_server.build(str(repo), None)) as c:
            return (await c.list_tools()).tools

    tools = {t.name: t for t in asyncio.run(go())}
    assert set(tools) == {"search_tests", "index_status"}
    assert tools["index_status"].annotations.read_only_hint is True
    search = tools["search_tests"]
    assert not (search.annotations and search.annotations.read_only_hint)
    props = search.input_schema["properties"]
    assert set(props) == {
        "query", "budget", "all", "rev", "shape", "compact", "keyword_only", "refresh_budget",
        "repo",
    }  # fmt: skip
    assert search.input_schema["required"] == ["query"]


def test_the_description_says_the_change_goes_in_query_and_rev_is_not_the_change(repo):
    async def go():
        async with Client(mcp_server.build(str(repo), None)) as c:
            return (await c.list_tools()).tools

    tools = {t.name: t for t in asyncio.run(go())}
    text = " ".join(tools["search_tests"].description.split())
    assert "`query` must carry the change itself" in text
    assert "bare commit id" in text
    assert "does not select or diff a change" in text


def test_search_tests_equals_the_engine_and_the_command(repo):
    # The first call builds the keyword cache and reports it, so every comparison runs warm.
    expected = engine.search("checkout cart", repo=str(repo), keyword_only=True).to_dict()
    r = call(repo, "search_tests", {"query": "checkout cart", "keyword_only": True})
    assert not r.is_error
    assert untimed(r.structured_content) == untimed(expected)
    out = dbug("query", "checkout cart", "--keyword-only", "--repo", str(repo))
    assert out.returncode == 0
    assert untimed(r.structured_content) == untimed(json.loads(out.stdout))
    # The text is the CLI's stdout format: indent-2 JSON, here without the final newline.
    assert r.content[0].text == json.dumps(r.structured_content, indent=2)
    assert out.stdout == json.dumps(json.loads(out.stdout), indent=2) + "\n"
    assert len(r.content) == 1


def test_a_fused_call_on_the_tiny_model(semrepo):
    engine.search("checkout cart", repo=str(semrepo))  # warm: the first call embeds and reports
    r = call(semrepo, "search_tests", {"query": "checkout cart"})
    assert not r.is_error
    expected = engine.search("checkout cart", repo=str(semrepo)).to_dict()
    assert untimed(r.structured_content) == untimed(expected)


def test_argument_mapping(repo, monkeypatch):
    seen = {}

    class Fake:
        def to_dict(self):
            return {"ok": True}

    def fake(text, **kw):
        seen.update(text=text, **kw)
        return Fake()

    monkeypatch.setattr(engine, "search", fake)
    r = call(
        repo, "search_tests",
        {"query": "-", "budget": "5%", "all": True, "shape": "B", "compact": True,
         "rev": "HEAD", "refresh_budget": 0, "keyword_only": True},
        config="x.toml",
    )  # fmt: skip
    assert r.structured_content == {"ok": True}
    assert seen["text"] == "-"  # plain text, never stdin
    assert (seen["budget"], seen["scope"], seen["shape"]) == ("5%", "all", "b")
    assert seen["compact"] is True
    assert (seen["rev"], seen["refresh_budget"], seen["keyword_only"]) == ("HEAD", 0, True)
    assert seen["repo"] == str(repo) and seen["config"] == "x.toml"
    call(repo, "search_tests", {"query": "q", "budget": 3, "repo": "/elsewhere"})
    assert seen["budget"] == 3 and seen["scope"] is None and seen["shape"] is None
    assert seen["repo"] == "/elsewhere"


def test_index_status_equals_the_command(repo):
    from tests.test_summary import _put_records

    _put_records(repo / ".doodlebug" / "results")  # the results summary rides along
    engine.search("cart", repo=str(repo), keyword_only=True)
    r = call(repo, "index_status", {})
    assert not r.is_error
    assert r.structured_content["results"]["records"] == 2
    out = dbug("status", "--repo", str(repo))
    assert r.structured_content == json.loads(out.stdout)
    assert r.content[0].text + "\n" == out.stdout
    r = call(repo, "index_status", {"all": True})
    assert r.structured_content == json.loads(dbug("status", "--all", "--repo", str(repo)).stdout)


def test_errors_are_data_and_the_server_keeps_serving(repo, tmp_path, monkeypatch):
    nocfg = tmp_path / "nocfg"
    nocfg.mkdir()
    subprocess.run(["git", "init", "-q", str(nocfg)], check=True)
    real = engine.search

    async def go():
        async with Client(mcp_server.build(str(repo), None)) as c:
            first = await c.call_tool("search_tests", {"query": "x", "repo": str(nocfg)})
            monkeypatch.setattr(engine, "search", lambda *a, **k: 1 / 0)
            second = await c.call_tool("search_tests", {"query": "x"})
            monkeypatch.setattr(engine, "search", real)
            third = await c.call_tool("search_tests", {"query": "cart", "keyword_only": True})
            bad = await c.call_tool("search_tests", {"query": "x", "budget": [1]})
            return first, second, third, bad

    first, second, third, bad = asyncio.run(go())
    assert first.is_error and first.structured_content["error"]
    assert json.loads(first.content[0].text) == first.structured_content
    assert second.is_error
    assert second.structured_content == {"error": "ZeroDivisionError: division by zero"}
    assert not third.is_error and third.structured_content["tests"]
    assert bad.is_error and bad.structured_content is None  # the SDK's own plain-text error


# --- real stdio --------------------------------------------------------------------------------
WRAPPER = """
import socket, sys
from doodlebug import cli, engine

real = engine.search

def search(*a, **k):
    res = real(*a, **k)
    try:
        socket.create_connection(("127.0.0.1", 9), timeout=1)
        blocked = None
    except Exception as exc:
        blocked = type(exc).__name__
    d = res.to_dict()
    d["blocked"] = blocked

    class R:
        def to_dict(self):
            return d

    return R()

engine.search = search
sys.exit(cli.main(["mcp", "--repo", sys.argv[1]]))
"""


def _rpc(i, method, params=None):
    msg = {"jsonrpc": "2.0", "id": i, "method": method}
    if params is not None:
        msg["params"] = params
    return json.dumps(msg) + "\n"


def test_a_real_stdio_round_trip_under_the_offline_guard(repo, tmp_path):
    script = tmp_path / "wrapper.py"
    script.write_text(WRAPPER)
    proc = subprocess.Popen(
        [sys.executable, str(script), str(repo)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, env=os.environ.copy(),
    )  # fmt: skip
    lines: queue.Queue = queue.Queue()
    raw: list[str] = []

    def pump():
        for line in proc.stdout:
            raw.append(line)
            lines.put(line)
        lines.put(None)

    threading.Thread(target=pump, daemon=True).start()

    def read(i):
        while True:
            line = lines.get(timeout=60)  # bounded: queue.Empty fails the test
            assert line is not None, "server closed stdout early"
            msg = json.loads(line)
            if msg.get("id") == i:
                return msg

    def send(text):
        proc.stdin.write(text)
        proc.stdin.flush()

    try:
        send(_rpc(1, "initialize", {
            "protocolVersion": "2025-06-18", "capabilities": {},
            "clientInfo": {"name": "t", "version": "0"}}))  # fmt: skip
        send(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n")
        assert read(1)["result"]["serverInfo"]["name"] == "doodlebug"
        send(_rpc(2, "tools/list"))
        assert {t["name"] for t in read(2)["result"]["tools"]} == {"search_tests", "index_status"}
        send(_rpc(3, "tools/call", {
            "name": "search_tests",
            "arguments": {"query": "checkout cart", "keyword_only": True}}))  # fmt: skip
        result = read(3)["result"]
        assert not result.get("isError")
        assert result["structuredContent"]["blocked"] == "NetworkBlocked"  # the guard is on
        assert result["structuredContent"]["tests"]
        proc.stdin.close()  # only now: EOF would drop an in-flight call
        assert proc.wait(timeout=30) == 0
    finally:
        proc.kill()  # a no-op after a clean exit; on a failure or timeout it ends the server
        proc.wait()
    for line in raw:
        assert json.loads(line)["jsonrpc"] == "2.0"  # stdout carries only JSON-RPC
    assert "Traceback" not in proc.stderr.read()


def test_a_background_build_from_the_server_completes_without_touching_the_stream(semrepo):
    """With automatic indexing on, `search_tests` starts a detached `dbug index` (tiny model,
    scratch cache): it completes, stdout stays JSON-RPC and the child is not left a zombie."""
    env = {**os.environ, "DOODLEBUG_AUTO_INDEX": "1"}
    proc = subprocess.Popen(
        [sys.executable, "-m", "doodlebug", "mcp", "--repo", str(semrepo)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, env=env,
    )  # fmt: skip
    lines: queue.Queue = queue.Queue()
    raw: list[str] = []

    def pump():
        for line in proc.stdout:
            raw.append(line)
            lines.put(line)
        lines.put(None)

    threading.Thread(target=pump, daemon=True).start()

    def rpc(i, method, params=None):
        proc.stdin.write(_rpc(i, method, params))
        proc.stdin.flush()
        while True:
            line = lines.get(timeout=60)
            assert line is not None, "server closed stdout early"
            msg = json.loads(line)
            if msg.get("id") == i:
                return msg

    def search(i):
        msg = rpc(i, "tools/call", {"name": "search_tests", "arguments": {"query": "cart"}})
        assert not msg["result"].get("isError"), msg
        return msg["result"]["structuredContent"]

    pid = None
    try:
        rpc(1, "initialize", {
            "protocolVersion": "2025-06-18", "capabilities": {},
            "clientInfo": {"name": "t", "version": "0"}})  # fmt: skip
        proc.stdin.write(
            json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n"
        )
        proc.stdin.flush()
        first = search(2)
        assert first["index"]["background"] == "started" and first["index"]["vectors"] == "none"
        deadline = time.monotonic() + 60
        again = first
        while time.monotonic() < deadline and again["index"]["vectors"] != "complete":
            time.sleep(0.5)
            again = search(3)
        assert again["index"]["vectors"] == "complete" and again["query"]["mode"] == "fused"
        status = rpc(4, "tools/call", {"name": "index_status", "arguments": {}})
        assert not status["result"].get("isError")
        # The build's own record: it finished cleanly, and its process is gone, not a zombie.
        autos = list(Path(os.environ["DOODLEBUG_CACHE"]).rglob("auto/*"))
        states = [json.loads(f.read_text()) for f in autos if f.suffix == ".json"]
        assert states and states[0]["exit"] == 0
        pid = states[0]["pid"]
        for _ in range(100):  # the server may reap it only on its next spawn: give it a moment
            stat = Path(f"/proc/{pid}/stat")
            if not stat.exists() or stat.read_text().rsplit(") ", 1)[1].split()[0] != "Z":
                break
            time.sleep(0.1)
        assert not stat.exists() or stat.read_text().rsplit(") ", 1)[1].split()[0] != "Z", (
            "the finished background build is a zombie child of the server"
        )
        proc.stdin.close()
        assert proc.wait(timeout=30) == 0
    finally:
        proc.kill()
        proc.wait()
        if pid is not None:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(pid, signal.SIGKILL)
    for line in raw:
        assert json.loads(line)["jsonrpc"] == "2.0"  # the build never wrote to the protocol stream
    assert "Traceback" not in proc.stderr.read()


def test_without_the_extra_the_command_says_so(repo):
    code = (
        "import sys\n"
        "class Block:\n"
        "    def find_spec(self, name, path=None, target=None):\n"
        "        if name.split('.')[0] == 'mcp':\n"
        "            raise ModuleNotFoundError(f'No module named {name!r}', name=name)\n"
        "sys.meta_path.insert(0, Block())\n"
        "from doodlebug import cli\n"
        "sys.exit(cli.main(['mcp', '--repo', sys.argv[1]]))\n"
    )
    p = subprocess.run(
        [sys.executable, "-c", code, str(repo)], capture_output=True, text=True, timeout=60
    )
    assert p.returncode == 2
    assert "doodlebug[mcp]" in json.loads(p.stdout)["error"]


def test_a_bad_auto_index_switch_is_refused_before_serving(repo):
    p = dbug("mcp", "--repo", str(repo), env={"DOODLEBUG_AUTO_INDEX": "bad"}, input="")
    assert p.returncode == 2
    assert "DOODLEBUG_AUTO_INDEX" in json.loads(p.stdout)["error"]
