# doodlebug

A local search tool over a project's expensive tests, for AI coding agents.

Agents produce pull requests faster than a full browser or end-to-end suite can run, so the
gate can only afford a slice of the expensive tests. The question is **which slice**. The agent
knows what it changed, so it asks doodlebug in its own words (identifiers, paths, behaviour, or
pasted diff text). doodlebug answers with the project's tests ranked by relevance, as JSON cut to
a budget, with the evidence for each. It never runs tests.

A *doodlebug* is American slang for a dowsing rod. The agent walks the ground, search is the
rod, and the result says where to dig first.

## Status

Version 0.7.0. Search, index and results records (`dbug begin`, `dbug record`, `doodlebug.record/2`,
verified flakes in `dbug status`), the MCP server (`dbug mcp`) and the one-command tool install
are in place, and `dbug measure` scores the search on a project's own recorded failures. `dbug train`
fine-tunes the model on those records, scores the comparison on the held-out eval side only, and
switches searches to the trained model when that comparison supports it (see "The trained model"
below). A report
says when its sample is too small to support a claim; this README claims nothing about accuracy
beyond what such a report shows. The
current design is in [docs/interface.md](docs/interface.md), and
the thinking behind it is in [docs/working-notes.md](docs/working-notes.md).
[docs/framing.md](docs/framing.md) is the original framing, kept for history.

## Principles

- **A search tool.** A query goes in and ranked tests come out. By default the ranking combines
  keyword and semantic matching. The agent decides what to ask and what to run.
- **The project owns its data.** The project's configuration says where its tests live and which
  are expensive. Test results are files the operator's CI writes (with `dbug record`) and an agent
  triages (`dbug tag`); the operator commits them or not.
- **The model lives apart,** in its own repository, pinned to an exact revision in the project's
  configuration.
- **Stateless apart from a cache.** doodlebug keeps only a rebuildable, content-addressed cache,
  shared by all of a user's worktrees.
- **Local and offline at query time.** No network calls on the query path; a query takes
  seconds.

## Install and use

The one-command install is a uv tool, with semantic ranking on CPU torch and the MCP server:

```bash
uv tool install --torch-backend cpu \
  "doodlebug[semantic,mcp] @ git+https://github.com/msieurthenardier/doodlebug@v0.7.0"
```

Over SSH, use `git+ssh://git@github.com/msieurthenardier/doodlebug.git@v0.7.0` in place of the https URL.

Each extra adds one thing. `semantic` adds semantic ranking (torch, transformers, numpy and
friends); without it every query answers on keywords. `mcp` adds the MCP server for coding agents
(`dbug mcp`). Then fetch the model once, with the network on:

```bash
dbug model fetch
```

If `--torch-backend cpu` is not available, use `--index https://download.pytorch.org/whl/cpu
--index-strategy unsafe-best-match` instead. The keyword-only and pip forms:

```bash
uv sync                      # from a checkout: the dev group includes semantic ranking (CPU torch)
uv sync --no-dev             # from a checkout, keyword ranking only
pip install .                # keyword ranking only
pip install ".[semantic]"    # plus semantic ranking (see the CPU-only note below)
dbug model fetch             # once, with the network on: the pinned embedding model
```

Semantic ranking is the **optional `semantic` extra** (torch, transformers, huggingface_hub,
safetensors, numpy). Without it, or without the model in the local Hugging Face cache, every query
answers on keywords only and says why in `notes`. On Linux, PyPI's default torch is a CUDA build
(large; it runs on CPU). For a CPU-only install, put torch first:
`pip install torch --index-url https://download.pytorch.org/whl/cpu`, then
`pip install ".[semantic]"`. (`uv sync` takes torch from the PyTorch CPU index on Linux.)

`dbug model fetch` downloads the configured (or built-in default) model at its exact revision into
the Hugging Face cache (`HF_HUB_CACHE`, else `HF_HOME/hub`, else `~/.cache/huggingface/hub`),
only safetensors weights, `config.json` and tokenizer files; it refuses a revision with no
safetensors. It is the only command that uses the network. Every other command loads the model
from the local cache only.

doodlebug reads `doodlebug.toml` at the repository root (or `--config PATH`, or the
`DOODLEBUG_CONFIG` environment variable, which `--config` overrides). You write the globs that
name your tests: doodlebug does not guess them. `dbug init --print` prints an annotated example
that explains every setting and its default (`dbug init` writes it to `doodlebug.toml` with the
example `[[tests]]` entries commented out). A config with no `[[tests]]` entry is an error that
names the config file (`no tests configured: edit [[tests]] in doodlebug.toml`; the path is
relative to the repository root when the file is inside it). A config using every key (all but `version` and `[[tests]]` are optional):

```toml
version = 1

[[tests]]                       # one entry per kind of test
paths = ["tests/browser/**/*.py", "e2e/**/*.spec.ts"]   # git pathspec globs from the repo root
exclude = ["**/fixtures/**"]
expensive = true                # the default query ranks only expensive tests
siblings = [".stderr"]          # optional: foo.py + foo.stderr form one test (id: foo.py)

[[tests]]
paths = ["tests/unit/**/test_*.py"]

[model]                         # optional; the embedding model, pinned to an exact commit
repo = "ibm-granite/granite-embedding-small-english-r2"
revision = "2ab6fa8ea2d674564defd37171ae19079b864b33"
# use = "auto"                  # or "trained" or "stock": which model searches use (see below)

[query]                         # optional
budget = 20                     # a count, or a string such as "5%" (default 20)
refresh_budget = 3.0            # seconds a query may spend embedding new tests (default 3)
mode = "fused"                  # or "keyword": the same as --keyword-only

[index]                         # optional
auto = false                    # true: a query may start a background `dbug index` (see below)

[train]                         # optional
auto = false                    # true: a run or a query may start a background training (see below)

[results]                       # optional
dir = "ci/records"              # where `dbug record` writes (default .doodlebug/results)
# diff = false                  # store no diff of the tested change (default true)
# exclude = ["fixtures/**"]     # globs kept out of stored changes (counted, never named)
```

Globs follow git's `glob` pathspec rules (`*` stays inside a directory, `**` crosses them,
case-sensitive). The config comes only from the working tree, `--config` or the environment, never
from a `--rev` tree, and it cannot set the cache location.

```bash
dbug init [--print]                         # write an annotated example doodlebug.toml and create .doodlebug/results/ with a README (never overwrites); --print shows the example only
dbug begin --out-state FILE                 # capture the tested state before a test run (see below)
dbug record JUNIT... --key pr:N --run-id ID # record a CI run's failures as a results record (see below)
dbug record JUNIT... --state FILE           # ... mapped at the state `dbug begin` captured
dbug measure [--all] [--keyword-only] [--max-cases N]  # score the search on the records' failures (JSON; read-only)
dbug measure --keyword-only                 # no model: only the keyword row (cheapest)
dbug measure --html ../measure.html         # also write one page; a path inside the repository must be gitignored
dbug train [--all] [--until TIME] [--device auto|cuda|cpu] [--html FILE]  # train the comparison and shipped models on the records and score the comparison (foreground; writes the per-user cache only)
dbug tag RECORD TEST --as flaky --reason "retry passed"   # triage an entry in a record (see below)
dbug model fetch                            # download the pinned model (needs the network)
dbug index [--all] [--rev TREE-ISH]         # prewarm keyword entries and vectors (no time limit)
dbug index --keyword-only                   # keywords only
dbug status [--all] [--rev TREE-ISH]        # keyword and vector coverage; read-only
dbug mcp [--repo PATH] [--config PATH]     # serve search_tests and index_status over MCP (stdio; the mcp extra)
dbug query "checkout flow total" [--budget 20|5%] [--all] [--compact] [--rev TREE-ISH]
git diff | dbug query -                     # pasted diff text works too
dbug query ... --keyword-only               # no model: keywords only, no note about it
dbug query ... --shape a|b                  # diff text: one query (a) or one per file (b, default)
dbug query ... --refresh-budget SECONDS     # time a query may spend embedding new tests (default 3; [query] refresh_budget)
```

**Results records.** `dbug record` reads the JUnit XML of a CI run (several files at once), maps
each test case to a test id from your `[[tests]]` globs, and writes one JSON file per run, keyed
by pull request, branch or commit (a local run needs no `--key` or `--run-id`), that lists which
tests ran and the ones that failed, with their retries. A green run is recorded too. It never
opens the cache or the model:

```bash
dbug record junit/*.xml --key pr:42 --run-id 9001 --attempt 1 --commit "$HEAD_SHA" --target main
dbug tag .doodlebug/results/pr-42-9001.json tests/e2e/test_cart.py --as flaky --reason "passed on retry"
```

A record also keeps the **state** the run tested (a fingerprint of the working tree, uncommitted
and untracked files included, and whether it was dirty) and the **change** (a diff of that state
against the merge base with the target (`--target`, else `[results] target`, else the branch
`origin/HEAD` points to), or against HEAD, at most 64 KB, stored as
`<results dir>/changes/<sha256>.diff`, with its manifest `<sha256>.json` beside it listing every file of the change, only for a run with a failure; what one key stores is bounded, about 160 KB, and past that a change is recorded but not stored). `dbug begin --out-state FILE` captures both before the
run, and `dbug record --state FILE` uses them, so a red-first test that is not committed yet maps
and is marked `new`; without `--state` the state is captured when `record` runs, and a note says
so. Capturing never writes into your `.git`. Nothing private goes into a stored diff: files with
deny-listed names, over 1 MB, or matching a secret pattern are withheld whole, counted and never
named; `[results] diff = false` stores none. See docs/interface.md.

A record says which run is which: `run.label` (`dbug record --label TEXT`, else
`DOODLEBUG_RUN_LABEL`, else `ci` when `CI` is set; for example `agent:developer`, `runner`),
`run.selection` (`--selection=ARG`, repeatable) and the `counts` of each attempt.

`dbug tag` sets `real`, `flaky`, `broken_base`, `infra` or `unknown` on every entry with that test
id (narrow with `--case`, `--class`, `--file`; `-` names an unmapped test; `--broken-by COMMIT`
goes with `real`) and prints the changed entries; a `flaky` tag is marked verified when the
entry has both a pass and a failure. `dbug init` creates `.doodlebug/results/` with a README
(always that path; `[results] dir` names another one for `record`, and `init` notes when the two
differ). The files are meant to be committed in the pull request's branch: do not ignore the
results directory. The GitHub Actions recipe, the runner settings and the format are in
[docs/ci-recipe.md](docs/ci-recipe.md) and [docs/interface.md](docs/interface.md).

**Automatic background indexing (off by default).** A first query on a project answers on
keywords only (`index.vectors` is `none`) until `dbug index` has built the vectors. To have the
query start that build for you, set `[index] auto = true` in `doodlebug.toml`, or
`DOODLEBUG_AUTO_INDEX=1` in the environment (the variable wins over the config; `0` turns it
off; any other value is an error). A query that finds no or only some vectors then starts one
detached `dbug index` for the same tree and answers at once; `index.background` is `"started"`,
and later queries say `"running"` until it is done, then rank on meaning too. Details:

- POSIX only (Linux, macOS); on Windows the switch does nothing and a note says so.
- `--keyword-only` and `[query] mode = "keyword"` never start a build, and neither does
  `dbug index` or the library; it needs the `semantic` extra and the pinned model already in the
  local cache (it never downloads), and a writable doodlebug cache.
- It costs CPU and memory. The child runs at lowered priority with half the cores, but a first
  build on a large repository is long (a rust-sized tree takes about an hour on all cores) and the
  model needs some RAM; leave it off on a small machine unless you want that.
- One build per tree at a time; after a failure, a kill or a clean run that added no vectors, the next attempt waits 10 minutes
  (`index.background` is `"cooling_down"`). Its log, lock and state file are under the cache's
  `auto/` directory (`$DOODLEBUG_CACHE/auto/`, else `~/.cache/doodlebug/auto/`); `dbug status`
  shows `background` and the log path.
- Some agent sandboxes kill child processes when a call returns. The build then stops, the state
  records a failed run, and the next query (after the cooldown) tries again. Where that happens,
  run `dbug index` yourself: it remains the reliable path.

**The trained model.** `dbug train` ends by deciding which model searches should use. When that
is the new shipped model, it is indexed first (the default scope, and `--all` too when the model
in use covers it) and searches then move to it in one step; if the index fails they keep the
model they had. A run with `--until` never changes the model searches use. Its models are still
saved: for a held-out score give its comparison model's revision to `dbug measure --model REV` (the
shipped one trained on every case). `[model] use` sets the rule; it works with or without `repo` and
`revision`:

- `"auto"` (default): the trained model, only when the comparison's gate passed: a valid
  comparison, no held-out case left out of the trained or stock ranking, at least 8 held-out keys,
  and a mean recall difference against stock of 0 or more at both 5% and 10% of the suite. The
  gate is **not** a significance test (it can pass on a small gain), and it scores the comparison
  model, not the shipped one, which trained on every record.
- `"trained"`: the trained model, whatever the comparison said.
- `"stock"`: the configured model. **This is the way back**, and it applies to the next search.

A search falls back to the stock model, with a note, when the trained one is missing or cannot
load, or has vectors for fewer than 90% as many tests as stock has (`dbug index` builds the
trained model's vectors, and so repairs it). `dbug status` says which model searches use and why,
and shows the latest comparison (`training`). It loads no model, so it cannot see weights that
would fail to load. A trained model exists on one machine only, so a config cannot name one.
Older doodlebug versions reject `[model] use`, and their `query`, `begin` and `record` then fail:
**upgrade every install before committing it.**

**Background training (off by default, Linux only).** With `[train] auto = true` in
`doodlebug.toml`, or `DOODLEBUG_AUTO_TRAIN=1` in the environment (the variable wins; `0` turns it
off; never under `CI`), `dbug record`, `dbug query` and the MCP search start one low-priority
process per project after they answer. It runs `dbug train --all` when that is due and the machine
is idle, then indexes and switches as above.

- **Due:** at least 5 failures the last attempt did not see, and 24 hours since it finished.
  Otherwise the process exits, and none starts for 10 minutes.
- **Waits** for 10 minutes in a row with under 20% of the CPU used by other, normal-priority work,
  no marked test run and 8 GB of memory available. It gives up after 12 hours.
- **Gives way** while it works: a marked test run, or 40% of the CPU used by others, drops a fit
  (restarted later from the base) and pauses encoding, until 2 minutes under 20% with no mark.
  A training not finished 12 hours after it began stops.
- **Test runs are marked** by `dbug begin` until `dbug record --state`, for at most 2 hours.
- **Cost:** nice 19 and `SCHED_IDLE`, half the cores, about 6 GB of memory at its peak, and hours
  of CPU, most of it indexing under the new models. The one measured run (830 tests, 27 examples,
  a shared 20-core host, N = 1) took 3 h 9 min from the start of training to the switch, 1 h 32 min
  of that paused, and 5.9 CPU-hours; searches meanwhile took up to 1.9 times their idle median
  ([docs/interface.md](docs/interface.md)). CUDA is used only with 3 GB of it free.
- **Not seen:** a test run that never calls `dbug begin`, a marked run over 2 hours, load on the
  Windows side of WSL2, and the background index build (it runs at nice 10, so both can run at
  once). With scheduler autogroups on, nice 19 does not yield to other sessions.
- **To stop it:** `dbug status` shows `training.background` (the state, the log and the `pid`);
  `kill PID`. Turning `[train] auto` off makes a waiting child that the config started exit within
  a minute; one started by the environment variable, or already training, needs the `kill`. A
  killed training counts as an attempt. While one runs, a foreground `dbug train` is refused.
- Older doodlebug versions reject a `[train]` table, and their `query`, `begin` and `record` then
  fail: **upgrade every install before committing it.**

`query` prints one JSON object (`doodlebug.query/1`): the ranked tests with `rank`, `score`,
`matched_terms`, a `passage` and a one-line `reason`, plus `notes`. Errors are a JSON `error`
with exit code 2. `query.term_count`, `query.unmatched_count` and `query.unmatched_terms` list the
query's identifiers (5 or more characters) and literals that no test in scope contains
(literals shown quoted, e.g. `"Locked"`; case-sensitive; an identifier is rescued only by a path word that scored), and `notes` says so
for text queries. By default a query ranks by keywords and meaning (`query.mode` is `fused`); each
test carries `ranks.keyword` and `ranks.semantic`, and its `passage` is the best-matching chunk.
When a fallback applies (extra or model missing, no vectors yet) it ranks on keywords only
(`query.mode` is `keyword`) and `notes` says why. **Vector state** (`index.vectors`: `none`,
`partial` or `complete`, with counts) says how many of the tests in scope have vectors. In `none`
the model is not loaded and the answer is keyword-only until `dbug index` has run. Otherwise each
query embeds tests that lack vectors, best keyword matches first, within the refresh budget (it
never blocks on a cold build), and ranks tests without vectors on keywords as if neutral. Vectors
are CPU float32 chunks stored as float16 and do not depend on the batch they were computed in.
`[query] mode = "keyword"` in the config is the same as `--keyword-only`. The same call is
available as a library: `doodlebug.search(text, repo=..., config=..., rev=..., budget=...)`, whose
`to_dict()` equals the CLI's JSON.

**Cache.** Keyword entries and vectors live in one SQLite file per user, never in the project:
`$DOODLEBUG_CACHE`, else `$XDG_CACHE_HOME/doodlebug`, else `~/.cache/doodlebug`. It is content
addressed (by git blob id) and safe to delete at any time. If it cannot be written, queries still
answer and say so.

**The `passage` text is the repository's own content and is untrusted.** It is returned to an
agent as data; doodlebug never executes it, and the agent should not treat it as instructions.

## Use from a coding agent (MCP)

`dbug mcp` is an MCP server on stdio with two tools. Register it once for your user:

```bash
claude mcp add --scope user doodlebug -- dbug mcp
```

For a team whose members all have doodlebug installed, commit a project-scope `.mcp.json`
(`claude mcp add --scope project doodlebug -- dbug mcp` writes it). To pin one project from
anywhere, pass the paths: `dbug mcp --repo PATH --config PATH`. To pass the config through the
environment, set `DOODLEBUG_CONFIG` in the server's environment (`claude mcp add -e
DOODLEBUG_CONFIG=PATH ...`).

The server's working directory decides the default repository. The agent may pass `repo` to a
call, a local path doodlebug already reads. The tools:

- `search_tests` takes the arguments of `dbug query` and returns the same JSON. Send the change
  itself as `query` (words, identifiers, paths or pasted `git diff` text; a bare commit id
  matches nothing); `rev` only picks which version of the test files to search, it is not the
  change.
- `index_status` returns the same JSON as `dbug status` (its `results` section reports the recorded test runs: runs, failures by tag, usable failures, verified flakes, stored-diff health) and is read-only.

An error comes back as a tool result with `is_error` set and a JSON body. The server is offline,
like every query. See [docs/interface.md](docs/interface.md) ("Agent access").

Operational notes:

- The first index of a project takes minutes on CPU (an example measurement: about 8 minutes for
  about 260 test files, 3,487 chunks).
- `repo` can name any local repository. It reaches only what doodlebug already reads locally: a
  config, git trees and the cache.
- The server runs one tool call at a time (one lock), so a slow first fused call (about 2 s, it
  loads the model) delays an `index_status` call made meanwhile.
- To upgrade, rerun the install command above with `--force` and the new tag (`uv tool install
  --force --torch-backend cpu "doodlebug[semantic,mcp] @
  git+https://github.com/msieurthenardier/doodlebug@vX.Y.Z"`). Restart Claude Code sessions to
  pick up the new server.

Measured on doodlebug's own repository (14 test files, all ranked, vectors complete, 20 CPUs, load
average about 3, the installed tool over stdio, N=4 server sessions, then the CLI N=3 per mode):

| call | time |
|---|---|
| `search_tests` with `keyword_only` | 0.04 s (0.038 to 0.044) |
| first fused call (loads the model) | 2.1 to 2.2 s |
| second fused call | 0.20 to 0.28 s |
| `dbug query --keyword-only` (CLI, one process each) | 0.10 to 0.11 s |
| `dbug query` fused (CLI, one process each) | 2.9 to 4.6 s |

These are one project's numbers on one host; a larger project will differ.

## Add doodlebug to a project

1. Install the tool (see "Install and use").
2. Run `dbug init` (or `dbug init --print` to look first). Edit `doodlebug.toml`: write the
   `[[tests]]` globs that name your tests, and mark slow ones `expensive = true`.
3. Run `dbug model fetch` (once per machine, network on).
4. Run `dbug index` to build the cache.
5. Run `dbug status`: `vectors` should be `complete`, `model.usable` true, and the mode not
   keyword-only.
6. Register the MCP server (see "Use from a coding agent (MCP)").
7. Optionally, add a line to the project's `CLAUDE.md` telling agents when to call
   `search_tests`, for example before choosing which tests to run for a change.

The config keys are described under "Install and use" above, and the results records in
[docs/ci-recipe.md](docs/ci-recipe.md).

## Development

```bash
uv sync
uv run pytest                # includes the `slow` tests: real model (if cached), heavy tiny-model runs
uv run pytest -m "not slow"  # quick run: a tiny random model stands in for the real one
uv run ruff check . && uv run ruff format --check .
uv run doodlebug --version
uv run dbug --version        # the same command, short name
```

Every pytest session in this repository records itself into the committed `test-records/` (see
`tests/recording.py`); set `DOODLEBUG_RECORD=0` to run without recording.

## License

MIT, see LICENSE.
