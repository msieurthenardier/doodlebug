# Sortie: doodlebug on a real project

**Status**: completed

## Charter

Agreed with the owner on 2026-12-16 ("works").

### Outcome

You install doodlebug from GitHub with one command, and in the-one a Claude Code agent asks it
(through an MCP tool) which browser tests its change touches and gets a ranked list back in
seconds.

### Why Now

Mission 01 built and tested the search, but it has never been used on a real project. This is
"make it work"; "make it right" and benchmarking come later, on their own asynchronous track
(Mission 01 debrief, action items).

### Success Criteria

- [x] One command installs a tagged version from the private GitHub repository on this machine,
  with semantic ranking; `dbug model fetch` gets the model.
- [x] doodlebug runs as an MCP server: a Claude Code session with it configured sees its tools,
  and a query returns the same answer as `dbug query`, offline.
- [x] In a the-one session, you watch the agent ask doodlebug about a change and choose browser
  tests from the answer.
- [x] The README says how to install it, set up the MCP server and add doodlebug to a project.

### Constraints

- The query path stays offline; downloading the model stays a separate command.
- Nothing specific to the-one goes into doodlebug's code. the-one's `doodlebug.toml` and any
  the-one change land through a the-one branch and PR, only with the owner's approval, under
  the-one's own `CLAUDE.md`; any test run there goes through `scripts/run-tests.sh`, at most 3
  lanes, with its rules.
- No benchmarking and no CI recording in this sortie.

---

## Pre-Flight

### Objective

Make doodlebug usable on a real project. Add an MCP server, `dbug mcp`, that wraps the existing
library calls (`engine.search`, `engine.status`) behind two tools, under the same offline guard as
the command line, with answers equal to the CLI's. Make doodlebug installable as a tool from a git
tag of the private repository, with semantic ranking on CPU, and say all of it in the README.
Then, with the owner, set it up on the-one:
- a committed `doodlebug.toml` there;
- the server registered in Claude Code;
- the vectors built;
- an agent session that asks doodlebug about a change and picks browser tests from the answer.

That session runs beside the-one's own `make gate`, and we look at the two sets of picks side by
side.

### Open Questions

- [x] Which project first? → the-one (owner, 2026-12-16).
- [x] How does the agent reach doodlebug? → an MCP server (owner, 2026-12-16); DD2–DD5.
- [x] How is it installed? → from the GitHub repository at a tag, no container (owner,
  2026-12-16); DD6.
- [x] Where must it work? → agent sessions on this machine; CI recording is out (owner,
  2026-12-16).
- [x] the-one already has a selector (`make gate QUERY='...'`: a coverage map plus 30 slots from
  its own embedding search, `scripts/test_history/cap.py`). Replace it or sit beside it? →
  beside it; the gate is untouched (owner, 2026-12-17); DD8.
- [x] Where does the-one's config live? → committed to the-one through a the-one PR (owner,
  2026-12-17); DD8.
- [x] Expose `compact` and `refresh_budget`? → yes (FD, design review cycle 1); DD4.
- [x] Unexpected exceptions in a tool? → an `is_error` result with a JSON error, never the
  SDK's generic text (FD, cycle 1); DD3.
- [x] Concurrent tool calls? → serialised by one lock (FD, cycle 1); DD5.
- [x] Split Leg 1? → yes: the server, then packaging and docs (FD, cycle 1); DD1.
- [x] Where is the-one's PR made, given its working tree has uncommitted changes? → a plain
  clone of the-one, never its working tree or `.git` (FD, cycle 1); DD8.
- [x] Does Claude Code start a stdio server in the session's project directory? → yes,
  verified in Leg 3 (`repo.root` was the session's project); DD4 does not depend on it (an explicit `repo` argument).

### Design Decisions

The owner's answers settle DD1's project, DD2's MCP choice, DD6's install source and DD8's place
beside the gate. The rest are the Flight Director's, revised after the Architect's review (flight
log, cycle 1).

**DD1. Three legs: two autonomous, one hands-on.**
- **Leg 1** builds the server. It is offline work in doodlebug's repository.
- **Leg 2** covers the packaging, the version, the install check and the docs. It needs the
  network and SSH.
- **Leg 3** is a HAT session with the owner on the-one. The the-one changes are made in a plain
  clone of the-one, on its own branch and PR, by a spawned Developer under the-one's `CLAUDE.md`.
  The Flight Director edits no source in either repository.

*Rationale*: the server is the risky new interface and earns its own review. Packaging needs
the network, which the server does not. the-one needs the owner's eyes and approval.

**DD2. The official MCP Python SDK, as an optional extra `mcp`.**
- `mcp>=2.3,<2.4`. 2.3.0 resolves to 28 packages, among them pydantic, anyio, starlette,
  uvicorn, httpx2 and cryptography (checked 2026-12-17). The pin is tight because 2.x is new and
  its high-level class was renamed (`mcp.server.mcpserver.MCPServer`, replacing 1.x `FastMCP`);
  a bump is a deliberate change.
- The core keeps no required dependencies. `mcp` is imported only in
  `src/doodlebug/mcp_server.py`, which is itself imported only inside `cli._run`'s `mcp` branch
  (never at `cli.py`'s top), the way `torch` lives only in `semantic.py`'s functions.
- `dbug mcp` without the extra exits 2 with a JSON `error` (`_dump`-ed, before serving) naming
  the install command.
- The dev group becomes `doodlebug[semantic,mcp]`.
- The existing import-isolation tests also assert that `mcp`, `anyio` and `pydantic` are absent
  after `import doodlebug`, `dbug query --keyword-only` and `dbug status`:
  - `tests/test_semantic.py`, the sys.modules check;
  - `tests/test_junit.py`, the same;
  - `tests/test_results.py`, the same.

*Rationale*: the protocol keeps moving, and the SDK tracks it. the-one runs the same SDK's 2.x
line. The extra keeps the weight off command-line-only users.

**DD3. `dbug mcp`: a stdio server inside the command line's guard, answers equal to the CLI's.**
- It is a new `dbug` subcommand, with `--repo` (default `.`) and `--config`, which become the
  tools' defaults. `cli.main` already wraps it in `offline_guard()` and `_quiet_libraries()` for
  the life of the process.
- **Before serving**, in the main thread, `_run`:
  - imports the server module, checking the extra;
  - calls `background.env_switch()`, so a bad `DOODLEBUG_AUTO_INDEX` fails once, with a JSON
    error on a clean stdout.

  It then runs the SDK's stdio server.
- **Under the guard.** The Architect's scratch check (mcp 2.3.0, under `offline_guard()`) found
  that the SDK imports and a full in-memory initialize, `tools/list` and `tools/call` raise no
  `NetworkBlocked`. The SDK's stdio transport uses file descriptors, not sockets. Leg 1 still
  proves a real stdio round trip in a subprocess.
- **Stdout.** While serving, the SDK's `stdio_server` sends fd 1 to stderr and writes the
  protocol to a private duplicate, so stray output cannot corrupt the stream. Leg 1's
  subprocess test still asserts that every stdout line is JSON-RPC.
- **Every tool returns a `CallToolResult` explicitly.**
  - **Success:** `structured_content=obj`, plus `content=[TextContent(text)]`, where `text` is
    byte-equal to what `cli._dump(obj)` prints.
  - **A `DoodlebugError`:** `{**exc.detail, "error": str(exc)}` with `is_error=True`, mirroring
    `cli.main`'s handler.
  - **Any other exception** (`NetworkBlocked`, `sqlite3.Error`, ...): `is_error=True` with
    `{"error": "<type>: <message>"}`.

  A tool never raises, because the SDK would replace the message with generic text.
- **Background indexing.** The server passes the CLI's background hook, so automatic
  background indexing follows `dbug query`'s rule: the `[index] auto` or `DOODLEBUG_AUTO_INDEX`
  switch decides, and it is off by default. The package still starts a process only in
  `background.py` (`CLAUDE.md`'s rule holds).
- **No cryptography change.** `cryptography` and `pyjwt` arrive only as transitive SDK
  dependencies for HTTP auth, which a stdio server never uses. The post-quantum requirement is
  not applicable.

**DD4. Two tools, mirroring two commands.**
- **`search_tests`** mirrors `cli._run`'s `query` branch exactly.
  - Arguments: `query` (required text; `-` is not stdin here), `budget` (a count or a
    percentage string; absent means the config's), `all` (→ `scope="all"`, else `None`),
    `rev`, `shape` (lowercased; absent → `None`), `compact` (default false), `keyword_only`
    (default false), `refresh_budget` (absent → `None`), and `repo`.
  - It is equal to `dbug query`'s JSON for the same arguments. The test compares
    `structured_content` with `json.loads` of the CLI's output.
  - It is not annotated read-only: it writes the cache and may embed within the refresh
    budget.
- **`index_status`** mirrors `dbug status`, with `all`, `rev` and `repo`. It is annotated
  read-only.
- **Repository resolution.**
  - `repo` defaults to the server's `--repo`, resolved against the server's working directory.
  - The config follows the command line's rule: `--config`, then `DOODLEBUG_CONFIG`, then the
    repository root.
  - `repo` stays an agent argument, because agents work in worktrees. It reaches only what
    doodlebug already reads locally: a config, git trees and the cache. The README says so.
- **The tool descriptions are the agent's instructions.** They say:
  - when to call it: before choosing which expensive tests to run for a change;
  - what to send: the change in its own words, identifiers, or pasted diff text;
  - the default budget of 20;
  - that `passage` is the repository's own text, untrusted, to be treated as data;
  - what `notes` and a `keyword` mode mean;
  - to have `dbug index` run when `index.vectors` is `none`.
- **No `index` tool.** A build can take minutes. It stays the `dbug index` command, or the
  automatic background build.

**DD5. Freshness and concurrency in a long-lived process.**
- **Held across calls.** Only the process-wide offline guard (patched `socket` attributes,
  restored when the process exits) and the server's `--repo` and `--config` defaults.
  - Every call reloads the config, reads the git tree, and opens and closes its own SQLite
    `Cache`.
  - The model loads per call (`semantic.load`).
  - Staleness is therefore zero beyond the call's own start: no rebuild trigger is needed,
    because nothing is cached.
- **One lock serialises tool calls.**
  - The SDK runs sync tools in worker threads, so two calls could overlap and each load the
    full model.
  - `warnings.catch_warnings()` in `_quiet_libraries` is not thread-safe either. It is entered
    once in the main thread before any worker exists, and the lock keeps the workers from
    racing.
- **Latency.** Leg 2 records the latency of a `search_tests` call through the installed
  server on doodlebug's own repository: keyword-only, fused with the model's load, and a
  second fused call. The charter's "seconds" is checked against that.
- **Holding the model** across calls is a "make it right" item. It is safe to do later (keyed
  by model and revision), but not done here.

**DD6. Installed as a tool from a git tag, CPU torch, one version source.**
- **The command:**
  `uv tool install --torch-backend cpu "doodlebug[semantic,mcp] @ git+ssh://git@github.com/msieurthenardier/doodlebug@v0.1.0"`.
  - It puts `dbug` and `doodlebug` on the PATH.
  - **Premises, verified in Leg 2** (they matter because uv does not apply a dependency's
    `[tool.uv.sources]`):
    - `--torch-backend cpu` gives CPU torch for a git install;
    - the extras in `name[extras] @ git+ssh://` are honoured;
    - hatchling builds the wheel from the git ref.
  - Leg 2 installs into scratch `UV_TOOL_DIR` and `UV_TOOL_BIN_DIR`, from the branch. If the
    command fails, the README documents the form that works, with `--index` and an index
    strategy.
- **The version:** `0.1.0`.
  - `[project] dynamic = ["version"]`, with `[tool.hatch.version] path =
    "src/doodlebug/__init__.py"`. `__version__` is the one source; it is read in `cli.py` and
    `results.py`, and no test pins `0.0.1`.
  - `uv lock` is rerun and `uv.lock` committed, so that `uv sync --locked` still works.
  - A test asserts `importlib.metadata.version("doodlebug") == doodlebug.__version__`.
- **The tag:** `v0.1.0` is created after the sortie's PR merges, with the owner's approval in
  Leg 3.
- **pip:** the README keeps the existing pip form.

**DD7. Claude Code registration at user scope.**
- **The command:** `claude mcp add --scope user doodlebug -- dbug mcp`.
  - The README gives this as a command for the user to run. No leg runs it in Leg 1 or 2.
  - Every project's sessions can reach the server, and nothing is written into a project.
  - Where no config exists, the tool answers with the existing "no config" error.
- **The README also gives:**
  - the project-scope alternative, a committed `.mcp.json`, for teams whose members all have
    doodlebug installed;
  - the fixed-project form, `dbug mcp --repo PATH --config PATH`;
  - passing `repo` when the server's working directory is not the project.
- **Premise, verified in Leg 3:** the server's working directory is the session's project.

**DD8. the-one: beside the gate, with a committed config, from a plain clone.**
- **Where the work happens.**
  - the-one's own working tree has uncommitted changes, so it is not touched.
  - Leg 3 works in a plain `git clone` of the-one, outside every project tree. That is never a
    worktree and never its `.git`, consistent with doodlebug's rule.
  - In that clone, a branch and a PR add a `doodlebug.toml`:
    - `tests/browser/test_*.py` is `expensive = true` (258 files; the `_*.py` helpers,
      `.js`/`.rc` files and `__snapshots__` stay out);
    - `tests/test_*.py` is not expensive.
  - If the owner wants it, the PR also adds one line in the-one's `CLAUDE.md` saying the tool
    exists, as an extra opinion beside `make gate`. the-one's crew rules apply, including
    edits made only with Edit or Write.
- **The index and the session** run from that clean clone, so dirty files never reach the
  side-by-side look.
- **Untouched:** `make gate`, `scripts/test_map` and `scripts/test_history`.
- **The side-by-side look.** For two or three recent the-one changes, the session compares
  doodlebug's top picks with the gate's query picks
  (`python -m scripts.test_map select --cap 100 --query=... --json` in the clone, with
  `THE_ONE_TEST_HISTORY=0`). It is an informal look, reported as such, with N.
- **Before the session**, `dbug status` must show:
  - `complete` vectors;
  - a usable model;
  - a mode that is not `keyword`.

  Which state forecloses `complete`: `[query] mode = "keyword"`, a missing model, or a cache
  that cannot be saved. `partial` is not a failure of the server.

### Prerequisites

- [x] Mission 01 merged; `main` at `8333b1b` (PR #3).
- [x] `uv` 0.10.0 with `--torch-backend` on `uv tool install` (checked 2026-12-17).
- [x] `mcp` 2.3.0 resolves, and imports and serves in memory under the offline guard (Architect
  scratch check, 2026-12-17).
- [x] The pinned model is in the local Hugging Face cache (the `slow` tests use it).
- [x] Leg 2: network (PyPI, the PyTorch CPU index) and SSH to GitHub.
- [x] Leg 3: the `claude` CLI to register the server; SSH to clone and push the-one.

### Pre-Flight Checklist

- [x] Charter agreed (2026-12-16)
- [x] Open questions resolved, except the one verified in Leg 3
- [x] Architect design review incorporated (cycle 1)
- [x] Owner approves the flight (2026-12-17)

---

## In-Flight

### Technical Approach

- **Leg 1 (`mcp-server`):**
  - **Server module.** `src/doodlebug/mcp_server.py`:
    - an `MCPServer` with the two tools of DD4;
    - the lock (DD5);
    - explicit `CallToolResult`s and error mapping (DD3);
    - text produced by the same dump as the CLI's: factor `cli._dump`'s formatting into a
      shared function if needed, without changing its output.
  - **CLI.** The `mcp` subcommand in `cli.py` (parser, and an `_run` branch with an in-branch
    import, the env switch and the missing-extra error).
  - **`pyproject.toml`:** the `mcp` extra and the dev group; `uv lock`.
  - **Tests (`tests/test_mcp_server.py`, fast tier):**
    - **In memory, via `mcp.client.Client(srv)`:**
      - `tools/list` and its annotations;
      - `search_tests` equal to `engine.search(...).to_dict()` and to `dbug query`'s JSON on
        a small fixture repository, keyword-only and with the tiny model;
      - `index_status` equal to `dbug status`;
      - a `DoodlebugError` (no config) and an unexpected exception both come back as
        `is_error` JSON;
      - `budget`, `all`, `shape` and `compact` mapping.
    - **Exactly one subprocess stdio round trip:**
      - initialize, `tools/list`, one call;
      - every stdout line is JSON-RPC;
      - the guard is active in the server.
    - **The missing-extra error**, in a subprocess with `mcp` blocked.
    - **The import-isolation additions** of DD2.
  - **`CLAUDE.md`:** the command, and the import rule naming `mcp` and `mcp_server.py`.
- **Leg 2 (`packaging-and-docs`):**
  - **Version:** dynamic, `0.1.0`, with the metadata test; `uv lock`.
  - **The install check (DD6)** into scratch tool directories, from the pushed branch. It
    records:
    - the torch build that was installed;
    - `dbug --version`;
    - `dbug mcp` answering `tools/list`;
    - the latencies of DD5.
  - **The README:**
    - the Install section (the tool command, CPU torch, the extras);
    - "Use from a coding agent (MCP)" (DD7);
    - "Add doodlebug to a project" (`dbug init`, globs, `dbug model fetch`, `dbug index`,
      `dbug status`);
    - the stale "Mission 01 is in progress" status.
  - **`docs/interface.md`:** re-point the references to Flights 4 and 5 (around lines 31, 80,
    441, 453, 460; Mission 01 debrief action item), and add a short MCP section.
- **Leg 3 (`hat-the-one`, interactive):**
  - Tag `v0.1.0` once the PR is merged (owner approves the tag push).
  - Install with DD6's command, then `dbug model fetch`.
  - Register the server (DD7).
  - In a plain clone of the-one:
    - branch;
    - write `doodlebug.toml`;
    - `dbug index`;
    - check that `dbug status` meets DD8.
  - Open a Claude Code session in the clone and ask the agent to choose browser tests for a
    change. It calls `search_tests`.
  - The side-by-side look (DD8).
  - Fixes ride the HAT protocol; features go to the fix-vs-feature gate.
  - The the-one PR is opened; merging is the owner's.

### Checkpoints

- [x] Leg 1:
  - `dbug mcp` answers initialize, `tools/list`, `search_tests` and `index_status` over stdio,
    with answers equal to the CLI's.
  - Errors are `is_error` JSON.
  - Stdout is clean.
  - Without the extra, the error is clear.
  - The import isolation holds.
  - The fast suite, `ruff check` and `ruff format --check` are clean.
- [x] Leg 2:
  - The scratch tool install runs `dbug --version` (0.1.0), loads CPU torch and lists the
    tools.
  - The latencies are recorded.
  - The docs describe what was built.
  - `uv sync --locked` works.
- [x] Leg 3:
  - The installed tag answers in a the-one Claude Code session.
  - The agent picks browser tests from it.
  - The side-by-side look is recorded with N.
  - The the-one PR is opened.

### Adaptation Criteria

**Divert if**:
- The stdio server cannot run under the offline guard (any connect or DNS at startup): stop and
  ask the owner before loosening the guard for this command.
- The git-tag install cannot get CPU torch by any documented flag: the owner chooses between a
  CUDA torch build, an install from a local checkout, or keyword-only.

**Acceptable variations**:
- Tool and argument names.
- The module name.
- The JSON text's indentation, if `cli._dump`'s formatting is shared rather than copied.
- The exact the-one globs.
- The latency recorded rather than bounded.

### Legs

> **Note:** These are tentative suggestions, not commitments. Legs are planned and created one at
> a time as the flight progresses.

- [x] `mcp-server`: `dbug mcp` and its two tools, explicit results and error mapping, the lock,
  the `mcp` extra, the tests and `CLAUDE.md` (DD2–DD5). Risk tier: high (a new external
  interface and a long-lived process under the offline guard).
- [x] `packaging-and-docs`: the single-source version `0.1.0`, `uv.lock`, the scratch install
  check from the branch with latencies, the README, and `docs/interface.md` (DD6, DD7). Risk
  tier: medium (packaging; needs the network).
- [x] `hat-the-one` (interactive, HAT): tag, install, register, and configure and index a plain
  clone of the-one on its own branch. An agent session picks tests through doodlebug, and the
  side-by-side look with `make gate` (DD1, DD8).

---

## Post-Flight

### Completion Checklist
- [x] All legs completed
- [x] Code merged (PR #4, squash-merged as `4074b43`, tagged `v0.1.0`; HAT fix pending as v0.1.1)
- [x] the-one PR opened (msieurthenardier/the-one#441; merge is the owner's)
- [x] Charter criteria checked

### Verification

- **Leg 1:** the fast suite, ruff, and the in-memory and stdio tests.
- **Leg 2:** the recorded scratch install and latencies, and `uv sync --locked`.
- **Leg 3:** the owner watches an agent in the-one call `search_tests` and choose tests. The
  side-by-side look is recorded in the flight log, with N.
