# Leg: packaging-and-docs

**Status**: completed
**Flight**: [doodlebug on a real project](../flight.md)

## Objective

Make doodlebug 0.1.0 installable as a tool with one command (semantic ranking on CPU torch, the
MCP server included), prove the install works from a git source, record the query latencies,
and document install, MCP setup and adding doodlebug to a project.

## Context

- **Design decisions:** sortie DD5 (latency), DD6 (install and version) and DD7 (Claude Code
  registration), in `../flight.md`.
- **Leg 1 landed** (flight log, "Leg 1 `mcp-server`: implementation"). It added `dbug mcp`
  with `search_tests` and `index_status`, the `mcp` extra (`mcp>=2.3,<2.4`), a one-line README
  mention and the `CLAUDE.md` import rule. It is uncommitted on the branch, and the
  flight-level review comes after this leg.
- **No push in this leg.** The code is committed only after the flight review, so the install
  is proven from a git source without pushing:
  - copy the working tree into a scratch git repository;
  - commit there;
  - install from `git+file://` at that commit.

  That exercises the same build path as `git+ssh://` (uv clones, then builds the wheel with
  hatchling, without the project's `[tool.uv.sources]`). SSH read access to the private
  repository was checked on 2026-12-17 (`git ls-remote git@github.com:msieurthenardier/doodlebug.git`
  listed `main`). The real `git+ssh://...@v0.1.0` install is Leg 3's.
- **What stays untouched:**
  - `~/.cache/doodlebug`: use a scratch `DOODLEBUG_CACHE`.
  - `~/.cache/huggingface`: read the pinned model from it, never write; no `dbug model fetch`
    into it.
  - Other projects.
  - The user's real `uv` tool directory: use scratch `UV_TOOL_DIR` and `UV_TOOL_BIN_DIR`. The
    shared uv download cache, `UV_CACHE_DIR`, may be used.

## Inputs

- Leg 1's uncommitted changes on `sortie/01-doodlebug-on-a-real-project`.
- `pyproject.toml`:
  - `version = "0.0.1"` (static);
  - `[tool.hatch.build.targets.wheel] packages = ["src/doodlebug"]`;
  - `[tool.uv.sources]` (torch from the PyTorch CPU index on Linux);
  - extras `semantic` and `mcp`.
- `src/doodlebug/__init__.py`: `__version__ = "0.0.1"`. It is read in `cli.py` (`--version`)
  and `results.py` (record producer).
- `docs/interface.md`: the Flight 4/5 references at about lines 31, 80, 441, 453 and 460-461
  ("Flight 5's agent runs should use...", "provisional until Flight 4's benchmark...",
  "Flight 4's benchmark should express...", the open questions on query shape and on "The
  benchmark that measures all of this (Flight 4) and the agent runs ... (Flight 5)").
- `README.md` sections: `## Status` ("Mission 01 is in progress"), `## Principles`,
  `## Install and use`, `## Development`.
- `tests/test_docs.py` pins the README command list and some interface sections.

## Outputs

- `pyproject.toml`, `uv.lock`, `src/doodlebug/__init__.py`: version 0.1.0 from one source.
- A metadata test.
- `README.md`, `docs/interface.md`, `CLAUDE.md` updated.
- The install check and latencies recorded in the flight log; leg status `landed`.

## Acceptance Criteria

- [ ] **One version source.**
  - `pyproject.toml` has `dynamic = ["version"]` and `[tool.hatch.version] path =
    "src/doodlebug/__init__.py"`, with no static `version`.
  - `__version__ = "0.1.0"`.
  - `uv lock` is rerun, and `uv sync --locked` succeeds.
  - `uv run dbug --version` prints `doodlebug 0.1.0`.
- [ ] **The metadata test.** A test asserts
  `importlib.metadata.version("doodlebug") == doodlebug.__version__`. Put it in the most
  fitting existing test file (for example `tests/test_cli.py` beside the `--version` test).
- [ ] **The install check, recorded in the flight log.** In a scratch directory under
  `/tmp/claude-1000/s/311121325945/scratchpad/` (never in the repository):
  - a scratch git repository holds a copy of the working tree, tracked files plus Leg 1's
    new files, without `.venv`, `eval/cases`, `data`, `workspaces` or other gitignored
    data, with one commit;
  - `UV_TOOL_DIR=<scratch>/tools UV_TOOL_BIN_DIR=<scratch>/bin uv tool install --torch-backend
    cpu "doodlebug[semantic,mcp] @ git+file://<scratch-repo>@<sha>"` succeeds.
  - **If it fails**, try the documented fallback (`--index https://download.pytorch.org/whl/cpu`
    with `--index-strategy unsafe-best-match`). Record exactly which form works. If neither
    gives CPU torch, stop and signal `[BLOCKED:cpu-torch]` (a divert condition: the owner
    chooses).
  - Recorded from the installed tool:
    - `<scratch>/bin/dbug --version` prints `doodlebug 0.1.0`;
    - the tool environment's `torch.__version__` ends in `+cpu`, with no `nvidia-*`
      packages installed;
    - `mcp` is installed;
    - `<scratch>/bin/dbug mcp` answers initialize and `tools/list` (the two tools).
- [ ] **Latencies (DD5), recorded in the flight log** with N, host load (`uptime`) and CPU
  count.
  - **Setup:** the installed tool's server, run over stdio on doodlebug's own repository,
    with a scratch config naming `tests/test_*.py` (not expensive, so use `all`), a scratch
    `DOODLEBUG_CACHE`, and the pinned model read from the real Hugging Face cache. Run
    `<scratch>/bin/dbug index --config <scratch config>` first, so the vectors are
    `complete`.
  - **Calls:** three `search_tests` calls in one server session, each timed from request to
    response:
    1. `keyword_only=true`;
    2. a fused call (includes the model load);
    3. a second fused call.
  - Report each, plus `dbug query` CLI timings for the same two modes for comparison. No
    claim beyond the numbers.
- [ ] **`README.md`.**
  - **`## Status`:** Mission 01 is complete (search, index, records), Sortie 01 adds the MCP
    server and the tool install, and measurement runs on a separate asynchronous track. No
    claims of accuracy beyond what the Mission 01 debrief states.
  - **`## Install and use`:** leads with the one-command tool install, giving the `git+ssh`
    form at a tag (`@v0.1.0`) and the form proven above. Also:
    - what each extra adds (`semantic`, `mcp`);
    - `dbug model fetch` once;
    - the keyword-only and pip forms, kept.
  - **A new `## Use from a coding agent (MCP)` section:**
    - `claude mcp add --scope user doodlebug -- dbug mcp`;
    - the project-scope alternative (a committed `.mcp.json`, for teams whose members all
      have doodlebug installed);
    - the fixed-project form `dbug mcp --repo PATH --config PATH`;
    - passing `DOODLEBUG_CONFIG` through the server's environment;
    - that the server's working directory decides the default repository, and the agent can
      pass `repo` (only local paths doodlebug already reads);
    - the two tools and what they return (the same JSON as `dbug query`/`dbug status`);
    - errors returned as `is_error` JSON;
    - that the server is offline;
    - the latencies measured above, with N.
  - **A new `## Add doodlebug to a project` section:** the steps in order:
    1. install;
    2. `dbug init` (or `--print`) and write the `[[tests]]` globs, with expensive tests
       marked;
    3. `dbug model fetch`;
    4. `dbug index`;
    5. `dbug status` (vectors `complete`, model usable, mode not `keyword`);
    6. register the MCP server;
    7. optionally, a line in the project's `CLAUDE.md` telling agents when to call
       `search_tests`.

    Link to the existing config and records details rather than repeating them.
  - `tests/test_docs.py` still passes.
- [ ] **`docs/interface.md`.**
  - Every reference to Flight 4 or Flight 5 as future work is re-pointed. Mission 01 closed
    without them (Mission 01 debrief): the benchmark now belongs to the asynchronous
    measurement track, and "agent runs" to future work. Historical statements ("settled in
    Flight 2") stay.
  - A short section on agent access: `dbug mcp`, its two tools, results equal to the CLI's,
    and errors.
  - `grep -n "Flight 4\|Flight 5" docs/interface.md` returns only historical mentions, or
    none.
- [ ] **`CLAUDE.md`.**
  - It says the version lives only in `src/doodlebug/__init__.py`.
  - The command list shows the tool install line if useful.
  - No other changes.
- [ ] **Clean run.** `timeout 900 uv run pytest -m "not slow"` passes; `uv run ruff check .` and
  `uv run ruff format --check .` are clean; `uv sync --locked` succeeds.
- [ ] **Scratch cleanup.** The scratch tool directories may remain under the scratchpad.
  Nothing is left in the repository, in `~/.local/bin`, or in the user's uv tool directory:
  `uv tool list` (without the scratch env vars) is unchanged.

## Verification Steps

- `uv sync --locked && uv run dbug --version`.
- `timeout 900 uv run pytest -m "not slow"`, then the ruff checks.
- `uv tool list` before and after: identical.
- `grep -n "Flight 4\|Flight 5" docs/interface.md`.
- The flight log entry contains:
  - the exact install command that worked;
  - the `torch.__version__`;
  - the `dbug --version` output;
  - the `tools/list` tool names;
  - the latency table with N and host load.

## Implementation Guidance

1. **Version first.**
   - Edit `pyproject.toml` and `__init__.py`, run `uv lock && uv sync`, and add the metadata
     test.
   - Check that `results.py`'s use of `__version__` raises no test failure.
2. **The scratch repository.**
   - Use `git ls-files -co --exclude-standard -z | rsync -a --files-from=- --from0 ./
     <scratch>/src/`, or equivalent, to copy tracked and untracked-but-not-ignored files.
   - Then `git init`, `git add -A` and `git commit` inside the scratch repository, with a
     throwaway identity set per command (`-c user.name=x -c user.email=x@example.invalid`).
     Never touch the user's git config.
3. **Install.**
   - Set `UV_TOOL_DIR` and `UV_TOOL_BIN_DIR` to scratch paths for every `uv tool` call.
   - Find the tool's Python under `$UV_TOOL_DIR/doodlebug/bin/python` and use it to print
     `torch.__version__` and list packages (`$UV_TOOL_DIR/doodlebug/bin/python -m pip list`
     may not exist; use `uv pip list --python <that python>`).
4. **Latencies.**
   - Write a small timing script in the scratchpad (not in the repository).
   - It can use the SDK's `stdio_client` from the repo's own venv (`uv run python script.py`)
     to launch `<scratch>/bin/dbug mcp --repo <repo> --config <scratch config>` with
     `DOODLEBUG_CACHE` and `HF_HUB_CACHE` unset (the real Hugging Face cache is read-only
     use) in its environment.
   - Build the vectors first with `<scratch>/bin/dbug index --config ... --all`, using a
     scratch `DOODLEBUG_CACHE`.
5. **Docs.**
   - Write in the existing README voice: plain, short sentences, commands in fenced blocks.
   - Keep `README.md`'s existing config and records sections. Link to them from the new
     sections.

## Edge Cases

- **A missing `[tool.hatch.version]` path:** a misconfigured dynamic version makes the build
  fail or yields `0.0.0`. The metadata test and `--version` catch it.
- **Torch download size.** The CPU wheel is about 200 MB. If the network is slow, allow time
  (use `timeout` generously, about 1800 s for the install), but do not leave a hung process.
- **`--torch-backend` with `git+file://`:** if uv rejects the combination, try the documented
  `--index` fallback before blocking.
- **The pinned model missing** from the real Hugging Face cache: the `slow` tests say whether
  it is present. If it is missing, report latencies for keyword-only only, and say so. Do
  not fetch it.

## Files Affected

- `pyproject.toml`, `uv.lock`: dynamic version.
- `src/doodlebug/__init__.py`: 0.1.0.
- `tests/test_cli.py` (or the most fitting existing file): the metadata test.
- `README.md`: Status, Install, MCP, Add-to-a-project.
- `docs/interface.md`: re-pointed references, the agent-access section.
- `CLAUDE.md`: the version source.
- `sorties/01-doodlebug-on-a-real-project/flight-log.md`: the leg entry.

---

## Post-Completion

The Developer sets status `landed`, updates the flight log and signals `[LAND:leg]`. No commit,
no push.

## Citation Audit

Checked on 2026-12-17:
- `pyproject.toml` lines 1-7 (static `version = "0.0.1"`) and the `mcp` extra (Leg 1).
- `docs/interface.md` Flight 4/5 mentions at lines 31, 80, 441, 453 and 460-461.
- `README.md` headings `## Status` (14), `## Install and use` (34), `## Development` (181).
- SSH read access via `git ls-remote`.

All present.
