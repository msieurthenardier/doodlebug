# Flight Log: doodlebug on a real project (Sortie 01)

## Flight Director Notes

### 2026-12-16/17: Planning

- **Qualified as a sortie.** It is one outcome: doodlebug installed and used by an agent on
  the-one.
  - **One cluster of decisions:** install, agent access and first project, which depend on
    each other.
  - **One flight:** one autonomous leg and a HAT.
  - **No new subsystem.** At first I said an MCP server would make this a mission. I
    withdrew that after reading the code: `doodlebug.search()` already returns `dbug query`'s
    JSON, and the command line already holds the offline guard. The server is a thin layer
    over existing calls.
- **Owner's answers.**
  - 2026-12-16: the-one first, an MCP server, install from the GitHub repository ("is this a
    container?": no, a plain Python tool started by Claude Code), agent sessions on this
    machine only. The charter was agreed with "works".
  - 2026-12-17: beside `make gate`, not replacing it; `doodlebug.toml` committed to the-one.
- **Found during reconnaissance:** the-one already selects browser tests. `make gate
  QUERY='...'` (`scripts/standard_gate.sh`, `scripts/test_history/cap.py`) uses a coverage map
  and 30 slots from its own embedding search. This shaped DD8.
- **Premises checked:**
  - `uv tool install --torch-backend` exists in uv 0.10.0;
  - `mcp` 2.3.0 resolves to 28 packages;
  - `semantic.load` builds a fresh model per call (DD5);
  - the offline guard blocks connect, DNS and `sendto` only (DD3).

### 2026-12-17: Design review, cycle 1 (Architect, Sonnet)

- **Verdict:** approve with changes; no blocker.
- **Scratch SDK check** (mcp 2.3.0), outside the repository:
  - imports and an in-memory initialize, `tools/list` and `tools/call` ran under
    `offline_guard()` with no `NetworkBlocked`;
  - `stdio_server` diverts fd 1 to stderr and serves from a private duplicate;
  - sync tools run in anyio worker threads;
  - a raised exception reaches the agent only as generic text.
- **Incorporated:**
  - explicit `CallToolResult`s on success and on every error (DD3);
  - every CLI argument mapped, with stated defaults; `compact` and `refresh_budget` exposed;
    `background.env_switch()` before serving (DD4);
  - a freshness and concurrency contract, and one lock serialising tools (DD5);
  - `mcp` pinned `<2.4`;
  - the import-isolation tests extended (DD2);
  - dynamic version with `uv lock` and a metadata test (DD6);
  - Leg 1 split into `mcp-server` (offline) and `packaging-and-docs` (network) (DD1);
  - the-one work moved to a plain clone, because its working tree has uncommitted changes;
    browser globs narrowed to `tests/browser/test_*.py`; status checks before the session
    (DD8);
  - `search_tests` not annotated read-only;
  - cryptography: not applicable.
- **No second review cycle.** The changes add precision and one leg boundary. They do not
  change the approach, so the Flight Director judged a second cycle unnecessary.
- **Re-checked against the sortie gate:** still one cluster of decisions; two autonomous legs
  plus a HAT is within the soft limit.

### 2026-12-17: Execution start (`/mission-control:agentic-workflow sortie 01`)

- **Setup.**
  - Loaded the crew file `.flightops/agent-crews/leg-execution.md` (Developer and Reviewer on
    Sonnet).
  - Sortie status `ready` → `in-flight`, on branch `sortie/01-doodlebug-on-a-real-project`
    (plan commit `0b953c6`).
  - Total legs: 3 (2 autonomous, 1 HAT).
- **Leg 1 `mcp-server`** designed (`legs/01-mcp-server.md`). Risk tier **high**:
  - it is a new external interface, the MCP tools, which an agent consumes;
  - a long-lived process runs under the offline guard, with concurrency (worker threads);
  - it changes a shared function, `cli._dump`'s rendering, which every command uses.

  A Developer design review follows.
- **Found while designing:** `tests/test_docs.py::test_every_subcommand_is_in_the_readme`
  forces a README line for `dbug mcp` in Leg 1. The full README sections stay in Leg 2.
- **Leg 1 design review, cycle 1 (Developer, Sonnet).**
  - **Verdict:** approve with changes. The SDK facts were verified on mcp 2.3.0 in a scratch
    venv. The guard was shown active under real stdio serving, and `background.start`'s child
    shown safe.
  - **Incorporated:**
    - the stdio test reads the tool response before closing stdin (EOF dropped an in-flight
      call's response);
    - `ModuleNotFoundError` only, by module name, for the missing-extra error;
    - `env_switch` before the import;
    - `UsageError`;
    - `render_json` in `cli.py`, text without a trailing newline, `_dump`'s signature kept;
    - the SDK's own validation errors accepted as plain-text `is_error`;
    - `mcp_types` import paths;
    - plain `def` tools;
    - `instructions=`;
    - the buffered `print()` caveat.
  - **No second cycle:** the changes add precision and fix test mechanics without changing
    the design. Leg 1 → `ready`.

### 2026-12-17: Leg 1 `mcp-server`: implementation

- **Built.**
  - `src/doodlebug/mcp_server.py`: `build(repo, config) -> MCPServer` and `serve(repo, config)`,
    with the tools `search_tests` and `index_status` (the latter read-only). Each tool returns a
    `CallToolResult` with `structured_content` and one `TextContent` of `render_json(obj)`; one
    `threading.Lock` serialises the bodies; a `DoodlebugError` or any other exception becomes
    an `is_error` result.
  - `cli.py`: `render_json(obj)` (no trailing newline; `_dump` writes it plus `"\n"`, output
    unchanged); the `mcp` subcommand (`_common(rev=False)`); the `_run` branch calls
    `background.env_switch()`, imports the server inside a `try`, converts a
    `ModuleNotFoundError` for `mcp`, `mcp_types`, `anyio` or `pydantic` to a `UsageError`
    ("the mcp extra is not installed: install doodlebug[mcp]"), and serves.
  - `pyproject.toml` and `uv.lock`: the `mcp` extra (`mcp>=2.3,<2.4`); the dev group is
    `doodlebug[semantic,mcp]`. `uv sync --locked` passes (61 packages audited).
  - Docs: one README command line, `CLAUDE.md`'s command list and import rule.
  - Tests: `tests/test_mcp_server.py` (9 tests); the three import-isolation tuples now include
    `mcp`, `anyio` and `pydantic`.
- **Deviations and SDK notes.**
  - The tool argument `repo` is named `repo`, as the leg says; the server default is captured as
    `default_repo` in `build` to avoid shadowing.
  - Tests compare results with `index.refresh_seconds` removed: it is a wall-clock field, so two
    runs never agree on it. Comparisons run warm (the first call reports the cache build). For
    `search_tests` the text is checked as `json.dumps(structured, indent=2)` and the CLI's
    stdout as that plus a newline; `index_status` is compared byte for byte with `dbug status`.
  - The `isolation` tuples in `test_junit.py` and `test_results.py` were split over two string
    literals to stay within 100 columns.
  - The guard check uses a test-side wrapper script (patches `engine.search` to attempt
    `socket.create_connection` after the real search and report the exception type); no product
    hook. It is part of the single stdio round trip, which reads the `search_tests` response
    before closing stdin and bounds every read at 60 s with `proc.kill()` in `finally`.
  - SDK: names matched the leg (`mcp.server.mcpserver.MCPServer`, `mcp_types`, `mcp.Client`,
    `tool(name=, description=, annotations=)`). A wrong-typed argument (`budget=[1]`) gives
    `is_error` with `structured_content` of `None`.
- **Verification.**
  - Host load: `uptime` 07:25, load average 3.02, 2.98, 2.64.
  - `uv run pytest -m "not slow"`: 345 passed, 2 deselected, 33.7 s (baseline 336 tests in
    32.7 s; +9 tests, +1 s). `uv run pytest`: 347 passed, 33.8 s (the slow tests ran).
  - `ruff check` and `ruff format --check` clean. `grep` shows `cli.py` has no `mcp` import.
  - `tests/test_mcp_server.py` passed in 4.2-4.4 s, three runs in a row.
- **Smoke test** (the leg's printf command, piped to `uv run dbug mcp`): two JSON-RPC
  responses on stdout, id 1 (`initialize`, with `serverInfo`, the `instructions` text and the
  tools capability) and id 2 (`tools/list`, `search_tests` and `index_status`); exit 0.
- **Background child.** Exercised over real stdio with `DOODLEBUG_AUTO_INDEX=1`, a scratch
  cache and an empty Hugging Face cache: the query returned the "model is not in the local
  cache" note and `index.background` was `null`, so no child started (no model, so no build).
  The spawn path itself was therefore not exercised end to end here; it rests on the design
  review's reading of `spawn_child` (new session, `stdin=DEVNULL`, default `close_fds`).

### 2026-12-17: Leg 2 design (Flight Director)

- **Leg 1 accepted as landed** (Developer report: 345 fast tests in 33.7 s; ruff clean;
  `uv sync --locked` passes). The background child's spawn path was not exercised end to end:
  no model was in the scratch Hugging Face cache, so no build started. This rests on the
  design review's reading of `spawn_child`, and it is carried to the flight review.
- **Leg 2 `packaging-and-docs`** designed (`legs/02-packaging-and-docs.md`). Risk tier **low**:
  - packaging config and docs only, within established patterns;
  - the install check is verification, not product code;
  - the flight-level Reviewer covers the result.

  No per-leg design review.
- **Deviation from the flight plan, decided here.** The install is proven from a `git+file://`
  scratch repository holding a copy of the working tree, not from a pushed branch.
  - Why: the code is committed only after the flight review, and pushing unreviewed code to
    test an install is avoidable.
  - The build path is the same as `git+ssh://` (uv clones, then hatchling builds without the
    project's uv sources).
  - SSH read access to the private repository was checked separately with `git ls-remote`.
  - The real `git+ssh://...@v0.1.0` install happens in Leg 3.

### 2026-12-17: Leg 2 `packaging-and-docs`: implementation

- **Built.**
  - Version 0.1.0 from one source: `pyproject.toml` has `dynamic = ["version"]` and
    `[tool.hatch.version] path = "src/doodlebug/__init__.py"`; `__version__ = "0.1.0"`;
    `uv lock` rerun (doodlebug now `dynamic`), `uv sync --locked` passes, `uv run dbug --version`
    prints `doodlebug 0.1.0`.
  - Test `test_installed_metadata_version_matches_module` in `tests/test_cli.py`.
  - `README.md` (Status, Install and use leads with the tool install, new "Use from a coding agent
    (MCP)" and "Add doodlebug to a project" sections), `docs/interface.md` (Flight 4/5 references
    re-pointed; new "Agent access: `dbug mcp`" section; `grep "Flight [45]"` returns nothing),
    `CLAUDE.md` (a comment on the `--version` line: the version lives only in `__init__.py`).
- **Install check.** Scratch repo `.../scratchpad/leg2/src` (tracked plus untracked-not-ignored
  files, one commit `12461815758d5803d90c2c3e5dd11937b14132da`). Command that worked, first try
  (no fallback needed):
  `UV_TOOL_DIR=.../leg2/tools UV_TOOL_BIN_DIR=.../leg2/bin uv tool install --torch-backend cpu
  "doodlebug[semantic,mcp] @ git+file://.../leg2/src@12461815758d5803d90c2c3e5dd11937b14132da"`
  (1.9 s; uv's cache was warm). Installed tool: `dbug --version` = `doodlebug 0.1.0`;
  `torch.__version__` = `2.11.0+cpu`; no `nvidia-*` packages in `uv pip list`; `mcp` 2.3.0
  installed. `tools/list` over stdio: `search_tests`, `index_status`.
  The copy was taken before the README, interface and CLAUDE.md edits (packaging was final).
- **Latencies (DD5).** Installed tool's `dbug mcp` over stdio (raw JSON-RPC, timed per request),
  on this repository (`tests/test_*.py`, 14 files, `--all`, vectors `complete`, model usable from
  the real Hugging Face cache, scratch `DOODLEBUG_CACHE`; indexing took 27.8 s). Query "results
  record junit tag". Host: 20 CPUs, `uptime` load average 3.58 / 3.05 / 2.4 across the runs.

  | call | N | times |
  |---|---|---|
  | MCP `search_tests` keyword_only | 4 sessions | 0.038 to 0.044 s |
  | MCP fused call 1 (model load) | 4 | 2.07 to 2.24 s |
  | MCP fused call 2 | 4 | 0.20 to 0.28 s |
  | CLI `query --keyword-only` | 3 | 0.10, 0.10, 0.11 s |
  | CLI `query` fused | 3 | 4.57, 2.88, 2.88 s |

  One project, one host; no claim beyond these numbers.
- **Verification.** `uv run pytest -m "not slow"`: 346 passed, 2 deselected, 31.9 s (Leg 1:
  345). `ruff check` and `ruff format --check` clean. `uv sync --locked` passes. `uv tool list`
  (no scratch env) identical before and after (git-filter-repo, workers-py).
- **Deviations.** Latency timing used a raw JSON-RPC script (scratchpad `leg2/lat.py`) rather than
  the SDK's `stdio_client`, to time the installed tool with no SDK dependency. The leg's
  `--all` index flag was used as specified. Nothing else.

## Flight review (Reviewer, Sonnet)

- **Verdict:** [HANDOFF:confirmed]. No blocking issues.
- **Non-blocking findings and disposition:**
  1. The background child spawn path under the MCP server is not exercised end to end. Accepted:
     it is the same path `dbug query` uses (`background.py` spawn with stdin=DEVNULL, log output,
     new session, close_fds); Leg 3 observes it with the real model.
  2. README Install section showed the `git+file://` form, a developer verification detail.
     Fixed: removed from Install (git+ssh tag form and `--index` fallback kept).
  3. README latency table states N and "one project, one host". Accepted as is.
  4. CLAUDE.md `mcp` import-rule sentence ran into "Automatic background indexing" and some lines
     exceeded 100 columns. Fixed: new line, wrapped.

### 2026-12-17: Legs 1–2 committed; Leg 3 designed (Flight Director)

- **Committed** as `d8c888d`; Flight Director re-check: 346 fast tests passed in 30.6 s.
- **Pushed;** draft PR #4 opened.
- **Leg 3 `hat-the-one`** designed (`legs/03-hat-the-one.md`).
  - Interactive: the owner verifies each step.
  - It needs PR #4 merged first, so the `v0.1.0` tag lands on `main` (DD6).
  - Its notes and the debrief go on a follow-up branch.

### 2026-12-17: Leg 3 `hat-the-one` (HAT with the owner)

1. **Merge and tag.** The owner merged PR #4 (`4074b43`). `v0.1.0` was tagged on `main` and
   pushed.
2. **Install.** The owner ran `uv tool install --torch-backend cpu
   "doodlebug[semantic,mcp] @ git+ssh://...@v0.1.0"`, which installed 57 packages, including
   `torch==2.11.0+cpu` and `mcp==2.3.0`. uv warns that `--torch-backend` is experimental.
   `dbug --version` printed `doodlebug 0.1.0`. `dbug model fetch` returned
   `"fetched": false`: the model was already cached.
3. **Register.** `claude mcp add --scope user doodlebug -- dbug mcp`; `claude mcp list` showed
   `doodlebug: dbug mcp - ✔ Connected`.
4. **the-one clone.**
   - A plain clone at `~/projects/the-one-doodlebug` (origin/main `a5a4108e`), branch
     `doodlebug-config`.
   - A Developer wrote `doodlebug.toml`: `tests/browser/test_*.py` expensive (259 files),
     `tests/test_*.py` the rest (549). No other browser tests exist.
   - The owner ran `dbug index`: 259 tests, 3487 chunks, **491 s** (490.9 s of it vectors, on
     CPU; 20 threads; load not recorded). `dbug status` then showed `complete`, the model
     usable, and no notes.
5. **Agent session** (Opus 5.5, in the clone; prompt: "Which browser tests should I run for the
   change in commit a5a4108e ...?", with the tool not named).
   - The agent called `index_status`, then `search_tests` with a paragraph describing the
     change, without being prompted. `repo.root` was the clone, which verifies DD7's premise.
   - doodlebug's top 6 for that query: `test_flow_chat_cut_off.py` (the feature's own test, #1),
     `transcript_library`, `turn_work_states`, `widgets`, `turn_work`, `proposals`. The agent
     checked them against the diff and recommended 8 files, 6 of them in doodlebug's top 6.
     The owner: "I would have instructed it to use those."
   - **Finding:** a second call sent `query: "a5a4108e", rev: "a5a4108e"`. The agent treated
     `rev` as "the change to search for", and the call returned noise ("nothing in the query
     matched any test; ranked on meaning alone").
     - **Fix (FD call: a wording fix, not a feature):** the tool description, the server
       instructions and the README now say that `query` must carry the change itself, and
       that `rev` only chooses the version of the test files. A test checks the key phrases.
       The version is 0.1.1, on branch `sortie/01-hat-the-one`. The FD re-ran the fast suite:
       347 passed in 31.6 s.
     - **Not done (a feature):** `search_tests` taking a commit and diffing it itself.
6. **Side by side with the-one's gate selector** (informal, **N = 3**).
   - **Method:** the-one's test map was copied read-only into the clone's `.git`. The
     selector ran with `python -m scripts.test_map select --range C^..C --cap 100
     --query=<one sentence> --json` (the-one's `.venv` Python, `THE_ONE_TEST_HISTORY=0`), and
     doodlebug ran `dbug query` with the same sentence and `--budget 20`. Load average 6.5.
   - **Results, at the file level:**

     | Change | doodlebug top 10 also picked by the gate | Gate query-slot files in doodlebug's top 20 |
     |---|---|---|
     | a5a4108e (gate: FULL, because `tests/conftest.py` changed) | 8/10 | 9/12 |
     | 802e6970 | 8/10 | 7/8 |
     | cf27f581 | 7/10 | 7/10 |

     doodlebug's #1 was each change's own test. Most gate picks that doodlebug lacks are the
     gate's 36-item floor.
   - **Caveats:**
     - the Flight Director wrote the queries after reading each commit;
     - doodlebug's index is at HEAD, so it includes the tests these commits added;
     - the gate warned that 1348 of 2129 per-test records are stale.

     This is no benchmark claim.
   - the-one also has `python -m scripts.test_history search "<change>"`, an offline
     meaning-based test search of its own (its `CLAUDE.md` "Test history (M40)"), so
     doodlebug overlaps it too. This goes to the debrief.
7. **the-one PR.** One commit, `7af65b6b`, holding `doodlebug.toml` and one `CLAUDE.md`
   bullet after "Gates", made by a Developer under the-one's rules.
   msieurthenardier/the-one#441 was opened with exactly that commit. The owner will try it
   with real work.
   - The throwaway clone, including its 1.2 GB test-map copy, was deleted at the owner's
     request.
   - The owner's `~/projects/the-one` was never touched.

- **Not observed:** the background index build started from the server. Automatic indexing
  stayed off, and the owner ran `dbug index` by hand.
- **Leg 3 → `completed`. Sortie → `landed`.**
- **Next:**
  - merge this branch's PR, then tag `v0.1.1` and reinstall;
  - `/mission-control:flight-debrief sortie 01`.
