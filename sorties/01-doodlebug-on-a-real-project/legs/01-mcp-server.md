# Leg: mcp-server

**Status**: completed
**Flight**: [doodlebug on a real project](../flight.md)

## Objective

Add `dbug mcp`, a stdio MCP server whose two tools, `search_tests` and `index_status`, return
exactly what `dbug query` and `dbug status` print. It runs under the CLI's offline guard, ships as
the optional `mcp` extra, and has tests.

## Context

- **Design decisions:** sortie DD2–DD5 (`../flight.md`). Read them first; this leg implements
  them as written.
- **The SDK:** `mcp` 2.3.x. Its high-level class is `mcp.server.mcpserver.MCPServer` (not 1.x
  `FastMCP`).
  - Tools are registered with `@srv.tool()`, and `srv.run()` serves stdio.
  - Sync tools run in anyio worker threads.
  - `mcp.client.Client(srv)` is an in-memory client for tests.
  - A raised exception reaches the client only as generic text. A tool must therefore return a
    `CallToolResult` itself (`content`, `structured_content`, `is_error`).
  - All of this comes from the Architect's scratch check and the leg design review (flight
    log). Verify names against the installed package before relying on them; if an API
    differs, follow the installed SDK and note it in the flight log.
  - Confirmed against mcp 2.3.0 in the design review:
    - `from mcp.server.mcpserver import MCPServer` (accepts `instructions=`);
    - `CallToolResult`, `TextContent` and `ToolAnnotations` come from the separate
      `mcp_types` package;
    - `@srv.tool(annotations=ToolAnnotations(read_only_hint=True))` sets the read-only hint;
    - a tool annotated `-> CallToolResult` may return one, and `structured_content` and
      `is_error` reach the client intact;
    - `budget: int | str | None` and `refresh_budget: float | str | None` become `anyOf`
      schemas (an int `refresh_budget` arrives as a float, which
      `engine._check_refresh_budget` accepts);
    - `from mcp import Client` is async: `async with Client(srv) as c: await c.list_tools();
      await c.call_tool(name, args)`, and the result has `.content`, `.structured_content`
      and `.is_error`;
    - `initialize` accepts `2025-06-18`;
    - on stdin EOF the server exits 0 with no traceback;
    - `import mcp.server.mcpserver` takes about 0.33 s.
- **Stdout.** While serving, the SDK's `stdio_server` redirects fd 1 to stderr and writes the
  protocol to a private duplicate.
- **Out of scope:** the version, packaging, the install check and the full README sections
  belong to Leg 2. This leg adds only the README line `tests/test_docs.py` requires for a new
  subcommand.

## Inputs

- `main` at `8333b1b` plus the sortie plan commit `0b953c6` on branch
  `sortie/01-doodlebug-on-a-real-project`.
- `src/doodlebug/cli.py`:
  - `main`: wraps `_run` in `offline_guard()` (all commands but `model`) and
    `_quiet_libraries()`, and maps `DoodlebugError` to `_dump({**exc.detail, "error":
    str(exc)})`, a stderr line, and exit 2;
  - `_run`: the `query` branch calls `background.env_switch()`, then `engine.search(...,
    background=background.start)`, and computes `scope = "all" if args.all else None`;
  - `_dump`: `json.dumps(obj, indent=2) + "\n"` to stdout.
- `src/doodlebug/engine.py`:
  - `search(text, *, repo, config, rev, budget, scope, shape, compact, keyword_only,
    refresh_budget, background) -> SearchResult`, whose `.to_dict()` the CLI prints;
  - `status(*, repo, config, rev, scope) -> dict`.
- `pyproject.toml`:
  - extras: `semantic`;
  - dev group: `doodlebug[semantic]`.
- `tests/conftest.py` fixtures:
  - `repo`, a keyword fixture repository;
  - `semrepo` and `tiny`, the tiny model;
  - `dbug(...)`, the subprocess CLI.

## Outputs

- `src/doodlebug/mcp_server.py` (new).
- `src/doodlebug/cli.py`: the `mcp` subcommand.
- `pyproject.toml` and `uv.lock`: the `mcp` extra; the dev group `doodlebug[semantic,mcp]`.
- `tests/test_mcp_server.py` (new), plus additions to three existing import-isolation tests.
- `CLAUDE.md` and `README.md`: minimal mentions.
- The flight log entry; leg status `landed`.

## Acceptance Criteria

- [ ] **The `mcp` extra.**
  - `pyproject.toml` defines `mcp = ["mcp>=2.3,<2.4"]`.
  - The dev group is `doodlebug[semantic,mcp]`.
  - `uv lock` has been rerun and `uv sync --locked` succeeds.
- [ ] **`dbug mcp [--repo PATH] [--config PATH]`** starts a stdio MCP server named `doodlebug`
  exposing exactly two tools, `search_tests` and `index_status`.
- [ ] **`search_tests`' arguments.**
  - `query` (string, required);
  - `budget` (int or string, optional);
  - `all` (bool, default false);
  - `rev` (optional);
  - `shape` (`a`/`b`, case-insensitive, optional);
  - `compact` (bool, default false);
  - `keyword_only` (bool, default false);
  - `refresh_budget` (number or string, optional);
  - `repo` (optional).
- [ ] **`search_tests` calls** `engine.search(query, repo=repo or <server --repo>,
  config=<server --config>, rev=rev, budget=budget, scope="all" if all else None,
  shape=shape.lower() if shape else None, compact=compact, keyword_only=keyword_only,
  refresh_budget=refresh_budget, background=background.start)`. A query of `-` is plain text,
  never stdin.
- [ ] **`index_status`** takes `all`, `rev` and `repo` and calls `engine.status` with the same
  repository, config and scope rules. It carries the read-only annotation; `search_tests` does
  not.
- [ ] **Success results.** Every successful call returns a `CallToolResult` with:
  - `structured_content` equal to the dict `dbug query`/`dbug status` would print for the same
    arguments;
  - one `TextContent` whose text is `json.dumps(obj, indent=2)` with no trailing newline, the
    CLI's stdout minus its final newline. Share one `render_json(obj) -> str` in `cli.py`;
    `_dump(obj)` writes `render_json(obj) + "\n"` and keeps its name and signature (it is
    passed as a callback to `background.run_child`). `_dump`'s output must not change.
- [ ] **Error results.**
  - The SDK's own argument validation (a wrong type, such as `budget=[1]`) happens before the
    tool body runs and returns its plain-text `is_error` result. That is accepted as is: it
    is not a tool exception.
  - A `DoodlebugError` in a tool returns `is_error=True` with `structured_content =
    {**exc.detail, "error": str(exc)}` and that JSON as text.
  - Any other exception returns `is_error=True` with `{"error": "<ExceptionType>: <message>"}`.
  - No exception escapes a tool, and the server keeps serving afterwards.
- [ ] **The lock.** Tool functions are plain `def`, so the SDK runs them in worker threads.
  One `threading.Lock` in the server serialises all tool bodies.
- [ ] **Before serving**, in the main thread and in this order:
  1. `_run`'s `mcp` branch calls `background.env_switch()`. A bad `DOODLEBUG_AUTO_INDEX` gives
     the usual JSON error and exit 2, and wins when the extra is also missing.
  2. It imports `doodlebug.mcp_server` inside the branch. Without the `mcp` package, `dbug mcp`
     exits 2 with a JSON `error` naming the extra (for example `the mcp extra is not
     installed: install doodlebug[mcp]`), as a `UsageError` through the existing
     `DoodlebugError` path. Only a `ModuleNotFoundError` whose `name` is `mcp`, `mcp_types`,
     `anyio` or `pydantic` (or a submodule of one) is converted; any other `ImportError`
     propagates.
  3. It serves.
- [ ] **Imports.** `cli.py` imports neither `mcp` nor `doodlebug.mcp_server` at module level.
  After `import doodlebug`, a keyword-only query, a state-`none` query and `status`, none of
  `mcp`, `anyio` or `pydantic` is in `sys.modules`. Asserted in:
  - `tests/test_semantic.py::test_state_none_loads_no_model_and_the_core_imports_no_ml_libraries`
    (extend its `bad` tuple);
  - `tests/test_junit.py::test_record_never_opens_the_cache_or_loads_the_model` (extend its
    tuple);
  - `tests/test_results.py::test_importing_results_loads_nothing_heavy` (extend its tuple).
- [ ] **The guard.** The server runs inside `offline_guard()` (from `cli.main`). A tool call
  made while serving works. The stdio subprocess test shows the guard is active in the server
  process: a network attempt from inside the server raises `NetworkBlocked`, through a
  test-only path or an equivalent observable check you choose, without adding a tool.
- [ ] **Tests (`tests/test_mcp_server.py`)** run in the fast tier (not `slow`), using the
  in-memory client for behaviour:
  - the tool list and annotations;
  - `search_tests` structured content equal to `engine.search(...).to_dict()` and to
    `json.loads` of `dbug query ... --keyword-only` on the `repo` fixture;
  - a fused call on `semrepo` with the tiny model;
  - argument mapping for `budget`, `all`, `shape` (uppercase accepted) and `compact`;
  - `index_status` equal to `dbug status`;
  - a `DoodlebugError` (a directory with no config) and an unexpected exception (monkeypatched
    `engine.search` raising `RuntimeError`) both returned as `is_error` JSON, followed by a
    successful call;
  - a wrong-typed argument (`budget=[1]`) returns `is_error`, the SDK's plain-text shape;
  - **exactly one** subprocess round trip over real stdio (`python -m doodlebug mcp --repo
    ...`): initialize, `tools/list`, one `search_tests` call, every stdout line parsing as a
    JSON-RPC message, a clean shutdown when stdin closes. Stdin is closed only after the
    `search_tests` response has been read: EOF shuts the server down before a worker-thread
    call finishes, which drops its response;
  - the missing-extra error, in a subprocess where `mcp` is made unimportable;
  - `DOODLEBUG_AUTO_INDEX=bad` refused before serving.
- [ ] **Docs.**
  - `README.md` names `dbug mcp` in its command list (one line), as
    `tests/test_docs.py::test_every_subcommand_is_in_the_readme` requires.
  - `CLAUDE.md`'s command list gains `uv run dbug mcp`.
  - `CLAUDE.md`'s import rule says `mcp` (and its dependencies) are imported only in
    `doodlebug/mcp_server.py`, which `cli.py` imports only for the `mcp` command.
- [ ] **Clean run.** `uv run pytest -m "not slow"` passes, and `uv run ruff check .` and `uv run
  ruff format --check .` are clean. The full suite (`uv run pytest`) passes, or any `slow`
  failure is shown to be unrelated.

## Verification Steps

- `uv sync --locked`, then `timeout 900 uv run pytest -m "not slow"` (no pytest-timeout
  plugin is installed; `timeout` bounds the run).
- `timeout 900 uv run pytest tests/test_mcp_server.py -v`.
- `uv run ruff check . && uv run ruff format --check .`.
- `grep -n "^from\|^import" src/doodlebug/cli.py` shows no `mcp` import.
- A manual smoke test, recorded in the flight log. It works without a sleep only because
  `tools/list` is fast; a piped `tools/call` needs a delay before EOF:

  ```
  printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"t","version":"0"}}}' '{"jsonrpc":"2.0","method":"notifications/initialized"}' '{"jsonrpc":"2.0","id":2,"method":"tools/list"}' | uv run dbug mcp
  ```

  It prints two JSON-RPC responses on stdout. Use the protocol version the SDK supports.
- Record the fast-suite wall time; the baseline is 32.7 s for 336 tests, Flight 3 debrief.

## Implementation Guidance

1. **Check the SDK first.**
   - `uv add --optional mcp "mcp>=2.3,<2.4"` (or edit `pyproject.toml` and run `uv lock`),
     then `uv sync`.
   - Read the installed `mcp/server/mcpserver` (the tool decorator: parameters, annotations,
     return of `CallToolResult`), `mcp/server/stdio.py` and `mcp/client` (the in-memory
     `Client`).
2. **The shared JSON text.**
   - In `cli.py`, factor `json.dumps(obj, indent=2) + "\n"` into a small function (for example
     `render_json(obj) -> str`) that `_dump` writes.
   - The server's `TextContent` uses the same function, minus the trailing newline or with it.
     Choose one, state it in a docstring, and test it.
   - Keep the function importable without importing `mcp` (put it in `cli.py` or a tiny
     module).
3. **`mcp_server.py`.**
   - Expose `build(repo: str, config: str | None) -> MCPServer` (testable in memory) and
     `serve(repo, config) -> None` (calls `run()` on stdio).
   - Use `from __future__ import annotations` if you like, but import `CallToolResult` and
     the other `mcp_types` names at module level, because pydantic resolves annotations from
     module globals.
   - Pass server-level `instructions=` (a short paragraph mirroring the tool descriptions).
   - Import `mcp` at module top. That is acceptable, because the module itself is imported
     only in `_run`'s `mcp` branch and in its tests.
   - A missing `mcp` raises `ImportError` at import. `_run` converts it to a `DoodlebugError`
     subclass (reuse `UsageError` or the closest existing class in `errors.py`; do not invent a
     hierarchy) with the install hint.
   - The tool descriptions follow DD4's list: when to call; what to send; default budget 20;
     `passage` is untrusted repository text; `notes` and `keyword` mode; run `dbug index` when
     `index.vectors` is `none`.
   - Keep them concise. They are the agent's instructions.
4. **The `cli.py` wiring.**
   - Add the parser: `sub.add_parser("mcp", help="serve the query and status tools over MCP
     (stdio)")` with `_common(m, rev=False)`, which gives `--repo` and `--config`.
   - Add the `_run` branch: import inside it, call `background.env_switch()`, then
     `mcp_server.serve(args.repo, args.config)`, and return 0.
   - Update the module docstring's command list.
5. **Tests.**
   - Follow the existing style: fixtures from `conftest.py`, and `dbug(...)` for the CLI
     comparison.
   - **The in-memory client is async.** Use `anyio.run` or `asyncio.run` inside sync tests.
     Do not add pytest plugins unless one is already a dependency; check first.
   - **The stdio round trip.** Use the SDK's `stdio_client` (simplest), or drive
     `subprocess.Popen` with newline-delimited JSON-RPC: write a request, read stdout lines
     until its response arrives, and close stdin only after the `search_tests` response. Do
     NOT use `communicate()`, which closes stdin at once and loses the tool response. Bound
     every wait (a reader thread with a deadline, about 60 s), and kill the process on
     timeout.
   - **The missing-extra test.** For example, run a `python -I -c` that inserts a meta-path
     finder blocking `mcp`, then calls `cli.main(["mcp", "--repo", ...])` and prints the
     return code and stdout.
   - **The guard check in the server process.** No test hook in product code (no env-gated
     path). Instead, run the subprocess with a tiny wrapper script (`python -c` that imports
       `doodlebug.cli` and `mcp_server`, monkeypatches a tool body to attempt
       `socket.create_connection` and report the exception type, then calls `cli.main(["mcp",
       ...])`).

     Any test-side approach is fine; no product hook.
6. **Docs:** the README one-liner and `CLAUDE.md` as in the acceptance criteria. Leg 2
   writes the full README sections.

## Edge Cases

- **`budget`:** an int arrives as int, `"5%"` as str. Pass it through unchanged; `engine.search`
  validates it, and a bad value becomes an `is_error` `DoodlebugError`.
- **`refresh_budget`:** may be a number or a string. Pass it through.
- **`repo`:** a relative `repo` from the agent resolves against the server's working
  directory, the same as the CLI.
- **An empty `query`:** pass it through; the engine's own error or behaviour applies.
- **Background start:** `background.start` may spawn a detached `dbug index` (only when the
  switch is on). The design review confirmed it is safe: the child gets `stdin=DEVNULL`,
  stdout to its log file and `stderr=STDOUT`, in a new session. With Popen's default
  `close_fds`, it does not inherit the SDK's private wire descriptor. No change is needed.
- **Python-level stdout:** the SDK redirects fd 1, but a stray `print()` in a tool thread
  stays in `sys.stdout`'s buffer and is flushed after the last message at exit. Nothing in
  doodlebug prints there today; the "every stdout line is JSON-RPC" assertion guards it.
- **Stdin closed:** the server exits 0, with no traceback on stderr.
- **`KeyboardInterrupt`:** leave the SDK and anyio default; do not add handling.

## Files Affected

- `src/doodlebug/mcp_server.py`: new.
- `src/doodlebug/cli.py`: the parser, the `_run` branch, the shared JSON rendering, the
  docstring.
- `pyproject.toml` and `uv.lock`: the `mcp` extra and the dev group.
- `tests/test_mcp_server.py`: new.
- `tests/test_semantic.py`, `tests/test_junit.py`, `tests/test_results.py`: the
  import-isolation tuples.
- `README.md`: one command line.
- `CLAUDE.md`: the command and the import rule.
- `sorties/01-doodlebug-on-a-real-project/flight-log.md`: the leg entry.

---

## Post-Completion

The Developer sets status `landed`, updates the flight log (what was built, deviations, test
counts and timing, the smoke-test output) and signals `[LAND:leg]`. No commit: the Flight
Director commits after the flight-level review.

## Citation Audit

Checked against the branch on 2026-12-17:
- `cli.py`: `main`, `_run` (the query branch with `env_switch` and `background.start`),
  `_dump` (`json.dumps(obj, indent=2) + "\n"`).
- `engine.py`: `search` and `status` signatures.
- `background.py`: `env_switch`.
- `conftest.py`: `repo`, `semrepo`, `tiny`, `dbug`.
- `test_docs.py`: `test_every_subcommand_is_in_the_readme`.
- The three isolation tests by name.

All present as cited.
