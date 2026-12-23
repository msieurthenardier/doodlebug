# CLAUDE.md

Guidance for Claude Code in this repository.

## What this is

doodlebug (command `doodlebug`, short `dbug`) is a local search tool over a project's tests: a
coding agent sends queries and gets back ranked tests, as JSON within a budget. It never runs
tests. The current design is in `docs/interface.md`, and the thinking behind it is in
`docs/working-notes.md`; read both before planning any work. `docs/framing.md` is the original
framing, kept for history and superseded where `interface.md` differs. It is a standalone project:
no consumer's code, stores or design is a basis for it.

## Commands

```bash
uv sync                                   # install (dev group included: the semantic extra, CPU torch)
uv run pytest                             # tests (`slow`: the real model if cached, plus heavy tiny-model training runs)
uv run pytest -m "not slow"               # quick: a tiny random model in a temp Hugging Face cache
uv run ruff check . && uv run ruff format --check .
uv run dbug --version
                                          # (the version lives only in src/doodlebug/__init__.py)
uv run dbug init --print                  # annotated example config (init writes it, entries commented out); also: index, status, query
uv run dbug begin --out-state "$(mktemp)"     # capture the tested state before a run (a state file outside the repo)
uv run dbug record junit.xml --key pr:1 --run-id 1   # a CI run's failures into a results record (JUnit XML); --state FILE uses begin's
uv run dbug tag .doodlebug/results/F.json TEST --as flaky --reason "..."   # triage one (see docs/ci-recipe.md)
uv run dbug measure [--keyword-only] [--model REV] [--html FILE]   # score the search on the records' failures (the stock row loads the model)
uv run dbug train [--all] [--until T] [--device auto|cuda|cpu] [--html FILE]   # train the comparison and shipped models on the records, score the comparison (foreground; slow on a CPU)
uv run dbug model fetch                   # the pinned model into the Hugging Face cache (network)
uv run dbug mcp                           # stdio MCP server: search_tests and index_status (the mcp extra)
```

`doodlebug.toml` (the project config, read with `--config`, `DOODLEBUG_CONFIG` or the working tree's
root, never from a `--rev` tree) names the tests. The offline guard lives in the CLI only; the
library (`doodlebug.search`) never patches `socket`, except that `model fetch` runs without it.
`torch`, `transformers` and `numpy` are imported only inside `doodlebug/semantic.py`'s and `doodlebug/train.py`'s functions
(the `semantic` extra is optional): the core must import and answer keyword-only without them, and
a query whose vector state is `none` must not load the model. `dbug query --keyword-only` skips
vectors. `mcp` (and `anyio`, `pydantic`) are imported only in `doodlebug/mcp_server.py` (the `mcp`
extra), which `cli.py` imports only inside the `mcp` command.
Automatic background indexing (`[index] auto`, `DOODLEBUG_AUTO_INDEX=1|0`, off by default;
`src/doodlebug/background.py`) is started only by the CLI's hook, never by the library, and
`index` never starts one; its lock, state and log live under the cache's `auto/` directory.
Apart from git (`git.py`), the package starts a process only in `background.py`: the index build
when the CLI passes its hook, and the training child when `cli.py` or `mcp_server.py` asks
(`start_training`, after `record`, `query` and `search_tests`); `doodlebug.search` never does, and
neither do `train`, `index`, `begin` or `status`.
Background training (`[train] auto`, `DOODLEBUG_AUTO_TRAIN=1|0`, off by default, never under `CI`,
Linux only): `background.py` holds the starter, the locks, state, log and run markers under
`auto/`, taking the project id and config from its callers (it never imports `models`).
`src/doodlebug/waiter.py` holds what the child decides (due, idle, busy, the wait, the brakes) over
injected clock, sampler, memory and markers; it imports only `errors` and starts no process.
`cli.py` composes the child (`train --background STATE`) and takes the one training lock for every
`dbug train`; `train.py` imports neither module and gets the brakes as callables (`check`, `wait`;
`semantic.set_pacer` for encoding), signalled by `errors.FitDropped` and `TrainingStopped`
(`BaseException`s: never catch them on the way). Every training holds `cache.busy_floor`.
No test starts a real training child (`tests/conftest.py` makes the spawn fail).
The query pipeline lives in `src/doodlebug/pipeline/`, one module per stage (prepare, refresh,
vectors, rank, render), with every note built as data (a code and its parameters) and rendered
from one template table in `pipeline/notes.py`; `engine.py` keeps only the entry points. Stage
functions are called through their module (`refresh._refresh_vectors(...)`), never imported by
name, so tests can patch them where they are defined.
Results records (`doodlebug.record/2`, `src/doodlebug/results.py`) are written by `record_run`
into `.doodlebug/results/` or `[results] dir`; the module never opens the cache, imports no
engine or pipeline code and loads no model. It only reads git (`git.py`).
`src/doodlebug/report.py` joins the cache and the records for `status` (`measure.py`, below, is the
other such module): its `status` is
`engine.status` plus the `results` section (`results.summarize`, read-only, bounded, recomputed on
every call), and `cli.py` and `mcp_server.py` both call it so `dbug status` and `index_status` are
identical. It may import `engine` and `results`; neither imports it, and it loads no model.
`results.collect` (the bounded reader) and `results.usable` (the usable check) are shared by
`summarize` and `doodlebug.measure`, so status and measure count usable entries identically.
`src/doodlebug/measure.py` (`dbug measure`, `doodlebug.measure/1`) is the second module that joins
the cache and the records: it ranks each recorded failure's labels with the stock and keyword
searches at the case's own tree, and builds the report that `measure_html.py` renders as one page.
It imports only `discover`, `engine`, `git`, `keyword`, `results`,
`versions`, `config` and `errors`, never `report`, `runstate`, `change` or `pipeline`, and only
`cli.py` and `train.py` import it (and `measure_html.py`, for names). It finds a key's merge commit `M` through `git.first_add` and `git.added_paths` (only `git.py` and
`measure.py` reference them) and ranks a case against its tree plus the tests `M` added (`merged`
basis, `extra_tests`); `cli.py` resolves the target and passes it in, so measure never imports
`runstate`. `engine.search` and `engine.index` take the keyword-only `extra_tests` for measure
and train only: `cli.py`'s `query`, `index` and `status`, `mcp_server.py` and
`report.py` never pass it, and a `background` hook is ignored when it is given.
`results.collect(until=)` (used only by measure) keeps records created at or before a time.
It writes only the per-user cache (through the engine's indexing); the
`--html` page goes through `results.check_page_path` (never inside the measured repository
unless a `.gitignore` rule covers it) and `results.write_page`.
`dbug measure --model REV` adds a third ranker, `trained` (a (repo, revision) pair that `cli.py`
resolves; measure never imports `models`).
`measure.measure(score_side="all"|"eval")` counts only the eval side's cases in every summary,
paired difference and coverage when `"eval"` (report: `run.score_side`, `counts.scored_eval`,
`eval_case_ids`, a case row's `side`); counts, `case_ids`, `cases_digest` and the verdict stay
run-wide. `train` and `cli.py`'s `measure --model` (for a model with a `compare` side) pass `"eval"`.
`src/doodlebug/models.py` stores trained models (`local/<project>@<sha256 of the weights>`) under
`cache.models_dir()` (`<cache root>/models/<project>/<revision>/`, never in a repository): `save`
copies an explicit file allowlist into a `.tmp-*` directory and renames it, `resolve` takes a
revision or an 8+ character prefix, `prune` keeps the newest 2 of each side (never its `protect`
revision, the one searches point at) and drops their vector rows (`Cache.drop_vectors`). `<project>` is the first sorted root commit (a shallow clone is
refused). `semantic.model_path` is the one resolver; a local model never falls through to the hub,
its size is checked on load and its weights hashed once per process (`semantic._VERIFIED`);
`available()` never hashes. It imports only `cache`, `git`, `errors` and `semantic`, loads no
torch, and only `active.py`, `cli.py` and `train.py` import it.
`src/doodlebug/active.py` chooses the model searches use (`[model] use` = `auto` | `trained` |
`stock`, and the project's pointer `<models>/<project>/active.json`; `[model] repo = "local/..."`
is refused). It owns that file and `last-train.json`, reads both on every call, and never fails a
search. It imports only `models`, `semantic`, `git`, `cache`, `config` and `errors`, loads no
torch, and only `engine`, `train`, `report`, `cli.py` and `mcp_server.py` may import it.
`engine.search`, `index` and `status` apply it; `measure` and `train` pass `exact_model=True` on
every engine call. The per-search fallback to stock (under 90% of stock's vector coverage, or a
failed load) is `pipeline/fallback.py`, which is given the stock `Config`; `index` always builds
the selected model. `train` gates, indexes (twice per scope, complete and saved), moves the
pointer and only then prunes; a failed index leaves the pointer, and a run with `until` neither
indexes for the switch nor moves it.
`src/doodlebug/train.py` (`dbug train`, `doodlebug.train/1`) builds the training examples from the
records (the anchor shaped as the search shapes it, `semantic.query_pieces`; the positive and the
hard negative from `semantic.document_chunks`), runs the plain torch loop (`fit`), and calls
`measure.measure` for the split and for the comparison. It imports only `active`, `measure`, `models`,
`semantic`, `engine`, `keyword`, `discover`, `config`, `cache`, `git`, `versions` and `errors`
(never `runstate`, `report`, `pipeline`, `results`, `measure_html` or `change`), imports torch,
transformers and numpy only inside its functions, starts no process of its own (`dbug train` runs it
in the foreground, the background child at low priority), and
saves models only through `models.save`. Only `cli.py` imports it (and renders the page, so
`train` never imports `measure_html`). `Cache.drop_vectors` is called only through `models.prune`.
`src/doodlebug/measure_html.py` holds the page (`render_html` and its helpers), a pure function of the
report; it imports only the standard library and names from `doodlebug.measure`, never `engine`,
`runstate`, `change`, `report` or `pipeline`, and only `cli.py` imports it.
Each version 2 attempt stores the `fingerprint` of its tested state and `changed`; verified flakes
(`results.derive_flakes`) group evidence by (id, attempt fingerprint), never across versions.
`dbug record` and `dbug tag` never open the cache database or load the model (`begin` and `record`
write and remove run markers under the cache's `auto/runs/`, and `record` may start the training
child); `tag` needs no repository
or config, only the record file. `doodlebug.results` is the record library (types, `read`,
`write`, `select`, `tag`). `dbug init` creates `.doodlebug/results/` with a README. `.doodlebug/`
in doodlebug's own repository stays gitignored (a consumer must not ignore its results directory);
its own records go to the committed `test-records/` (`[results] dir` in the root `doodlebug.toml`).
Development runs record automatically: every pytest session here (full or partial) writes one
record through `tests/conftest.py` and `tests/recording.py` (the library calls `begin` and `record`
use; errors are one stderr line, never a changed exit status), and the records are committed with
the work, labelled by `DOODLEBUG_RUN_LABEL` (`agent:developer`, `runner`; `ci` when `CI` is set)
with the selecting pytest arguments (an allowlist, `tests/recording.py`) as `run.selection`.
`DOODLEBUG_RECORD=0` turns recording off; collect-only runs never record.
`dbug record` reads JUnit XML (untrusted: `junit.py` streams it through expat and refuses any
DOCTYPE; keep it that way, no ElementTree) and maps cases to test ids in `mapping.py`, over the
tested state's test set (the `--state` file's, else discovery at the working tree now, or at the
`--commit` tree when that is not HEAD); neither touches the cache or the model.
`src/doodlebug/runstate.py` (the tested state and the stored change):

- It imports only `git`, `change`, `config`, `discover` and `errors`, never `results`, `mapping`,
  the engine, the pipeline, the cache or the model.
- It **never writes to the project's index, refs, object store or working tree**: it works on a
  copy of the index and a private object store in a temporary directory.
- Every git call carries all three of `GIT_INDEX_FILE`, `GIT_OBJECT_DIRECTORY` and
  `GIT_ALTERNATE_OBJECT_DIRECTORIES`, with raw hashing and no attributes read for the fingerprint
  (only the `diff-tree` patch call reads the working tree's attributes, for `-diff` and `binary`),
  so no clean filter, textconv or external diff runs.
- `git.run` strips every `GIT_*` variable and takes an `env` only for those three (a `ValueError`
  for any other key), plus a `timeout` that kills git's whole process group.
- Keep it that way: a test compares the content and file list of `.git` before and after a whole
  `begin` and `record --state`.

The stored change:

- A diff is stored only for a run with a failure; a green run has no `change` and writes nothing
  to `changes/`.
- Beside each diff is its manifest, `changes/<sha256>.json`, bound to the diff by hash (the
  manifest names its diff, and `read_manifest` checks it); a change stores both or neither.
- `[results] exclude` globs (`:(top,glob,exclude)`) leave paths out of the diff, manifest and trace
  before every withholding rule and the fill; they are counted only in `excluded`, and change
  neither the fingerprint nor discovery.
- After the fill, source files, then test files (never `other`), that were kept whole are widened
  with more context while the diff stays within `WIDEN_TO` (DD14, `change.widen`, one git call per
  level, the fill id unchanged).
- What a key stores is bounded (`KEY_CHANGE_BUDGET`, soft, DD9); over the budget, or on a green
  run, the record keeps a `trace` of its changed paths instead (`MAX_TRACE`, DD10;
  `results.build_trace` re-checks every path).
- A stored diff withholds, whole, any file with a deny-listed or secret-shaped name, a blob over
  `MAX_SCAN` (1 MB) or missing from the temporary store, or a secret pattern anywhere in its whole
  diff (`runstate.SECRET_PATTERNS`), counted by reason and kind.
- A large diff is truncated by `change.fill`, not withheld, and the patch text read is bounded by
  `SCAN_BUDGET` (past it a file is cut: named, never stored).
- A withheld path is never recorded; tests build secret-shaped strings by concatenation.
- A state file is untrusted input (`read_state`, `check_state`).
- The files in `tests/fixtures/junit/` are inputs (hand-written to the runners' shapes), not
  golden outputs.

Vectors are keyed by model, revision, chunking, device and dtype and encoded one chunk at a time
(batch independence); the tests keep the real model out of the way (autouse `HF_HUB_CACHE`
fixture) and the `slow` tests that need the real model opt in.
The target a change is measured from is decided in one place, `runstate.resolve_target` (`--target`,
else `[results] target`, else the branch `origin/HEAD` points to, else none); `begin`, `record`'s
fresh capture (`results.capture_state`) and `tests/recording.py` all call it, and a state file's
target stands over a later config. `dbug query` reads the config but is unchanged by it.
`src/doodlebug/change.py` (the stored change's fill, truncation and manifest) is pure: it imports
only the standard library and nothing from doodlebug, runs no process and reads no repository, and
only `runstate` and `results` may import it.

## Rules for doodlebug itself

- **Offline at selection time.** Nothing on the query path (search, the
  ranking) makes a network call, for models or anything else; selection takes seconds. Building
  an index or downloading a model ahead of time is allowed; a gate is not.
- **The core is consumer-free.** Nothing under `src/doodlebug/` outside an adapter's own package
  names a consumer's paths, commands or conventions.
- **Snapshot and golden files are never committed** (gitignored from day one). Regression nets are
  assertions and unit tests, never committed baselines.
- **Data stays local.** The database, recorded coverage, clones, evaluation cases and runs live in
  gitignored directories (`.doodlebug/`, `/data/`, `/workspaces/`, `eval/cases/`, `eval/runs/`,
  `eval/sealed/`). The keyword cache is per user, outside every project: `$DOODLEBUG_CACHE`, else
  `$XDG_CACHE_HOME/doodlebug`, else `~/.cache/doodlebug`; never written into a repository. The one exception is `test-records/`: doodlebug's own run
  records are committed on purpose.

## Evaluation integrity

- **The held-out set is sealed.** Only its hash is committed. No agent working on doodlebug's
  selector, ranking, prompts or weights reads `eval/sealed/` or a held-out case's targets. Tuning
  uses the development set only; the held-out set is scored once per frozen version.
- **Blind selecting agents** work in a clone at the faulty commit with no access to doodlebug's
  case data, the consumer's failure history or later logs.
- **Report what was measured.** Curves and counts are reported as they come out, with N; a small
  set is labelled as such. No result is described as better than it measured.

## Consumers: read-only, and their safety rules apply

doodlebug never writes into a consumer's working tree or its `.git` (no `git worktree add`, no
store writes). It works on its own clones under `/workspaces/` (a plain `git clone`) and its own
data directory. Before running anything in a consumer, read that consumer's `CLAUDE.md` and use
only its own test entry points. The rules below are copied from the consumers for safety; the
consumer's own `CLAUDE.md` wins where they differ.

Rules for consumers that are not public live in CLAUDE.local.md (gitignored).

### the-one (`~/projects/the-one`)

- **Never target its production instance**: never ports 8484 or 8485, never its default data
  directory. Test instances use port 8490 or higher and a scratch data directory under `$HOME`.
- **Browser tests run only through `scripts/run-tests.sh`** (for example `--parallel 3 --select
  <file>`), never bare pytest, with `PYTHON=.venv/bin/python`, **at most 3 lanes at once**, the
  unit tier never concurrent with browser lanes, and **`THE_ONE_TEST_NETNS=1`** on this WSL host.
- Its runner records failures into its own history store: run clones with
  `THE_ONE_TEST_HISTORY=0` so doodlebug's runs never write there.
- Never print or log its API credential or any token.

## Flight Operations

This project uses [Flight Control](https://github.com/msieurthenardier/mission-control) via the `mission-control` Claude Code plugin. Skills are invoked as `/mission-control:<skill>` from this project's root.

**Before any mission/sortie/flight/leg/squawk work, read these files in order:**
1. `.flightops/README.md` — What the flightops directory contains
2. `.flightops/FLIGHT_OPERATIONS.md` — **The workflow you MUST follow**
3. `.flightops/ARTIFACTS.md` — Where all artifacts are stored
4. `.flightops/agent-crews/` — Project crew definitions for each phase (read the relevant crew file)

**Flight Director role.** This session — the one the human talks to — is the Flight Director: it runs the Flight Control skills, plans directly, and orchestrates spawned crew, and never edits source itself. Spawned agents are crew, never the Flight Director. When a human says a leg is ready to implement, invoke `/mission-control:agentic-workflow`. Do not read the leg spec, plan execution steps, or execute commands directly — the skill orchestrates separate Developer and Reviewer agents and emits `[HANDOFF:...]` and `[COMPLETE:...]` signals. Planning skills (`/mission-control:mission`, `/mission-control:sortie`, `/mission-control:flight`, debriefs, `/mission-control:routine-maintenance`) produce artifacts only and never modify source files.

**Spawned agents** (Developer, Reviewer, Architect, Executor, Validator) do not have the Skill tool. Everything they need is in `.flightops/`; they must not try to load plugin skills.

**Methodology drift.** A SessionStart notice from the plugin means this project is behind the installed plugin version. Recommend `/mission-control:preflight-check` or `/mission-control:init-project` to bring it current; never apply migrations by hand.
