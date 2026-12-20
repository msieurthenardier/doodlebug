# Leg: html-docs-release

**Status**: completed
**Flight**: [Measure](../flight.md)

## Objective
Make the measure report readable and documented, then release it.
- `dbug measure --html FILE` also writes one self-contained page from the report. A path inside
  the measured repository's tracked tree is refused.
- The docs describe the command, the report and its limits.
- The version becomes 0.5.0.

## Context
- **The design:** flight DD9 (the page, the path refusal), DD11 (the report the page renders) and
  the cache note in DD6. Read them.
- **The report** is leg 4's `measure.measure(...)` dict (`doodlebug.measure/1`). The page is a
  pure function of it, rendered by a pure function `render_html(report) -> str`, so it can be
  tested without ranking.
- **The owner asked for readable views of judged output.** This page is what the HAT
  (`hat-measure-report`) will read. Flight 2's HAT used scratch HTML renders, which worked; aim
  for that plainness. The page must not need a reader to know the JSON.
- **The path refusal** (DD9) is a new `results.check_page_path(repo, path) -> Path`, called
  by `measure`. It needs `results._contained`-style logic that `runstate.check_out_path` lacks,
  so it is not a wrapper. The check runs against the **measured** repository (`--repo`), never
  doodlebug's own:
  1. **Resolve:**
     - `target = Path(path)`, made absolute against the current directory (not `--repo`);
     - `parent = realpath(target.parent)`, so a symlinked parent is followed;
     - `final = parent / target.name`.
  2. **Refuse a bad final component:** a symlink, a directory, or an existing file that is not
     regular (`exists() and not is_file()`, for FIFOs and devices).
  3. **Refuse anything inside git's directory:** `final` is `git.git_dir(repo).resolve()` or
     below it. This is checked on its own, because in a linked worktree the git dir lies
     outside the root.
  4. **Allow a path outside the repository:** `final` is not under `realpath(repo.root)`
     (`relative_to`, as `results._contained` does).
  5. **Inside the root:**
     - refuse a first part of `.git` (any case);
     - otherwise ask `git.is_ignored(repo, rel)` with the realpath-relative `rel`, never the
       user's spelling;
     - refuse when it is not ignored;
     - a `GitError` from it (a path in a submodule, or beyond a symlink) is re-raised as a
       `UsageError`: "--html: inside a submodule or nested repository".

  A parent that does not exist yet is fine: `is_ignored` answers for it. Every refusal is a
  `UsageError` whose message starts "--html:", which tests match.
- **A bare repository** cannot be measured, since there is no working tree config, and it is
  refused before the page check.
- **The docs** state today's facts only. That is the owner's standing rule for consumer-facing
  docs: no "since 0.4.0" history, except the one compatibility line each config key carries.
- **The version** lives only in `src/doodlebug/__init__.py`. The README carries the version line
  and the install pins (`@v0.4.0` in two places).

## Inputs
- `src/doodlebug/measure.py` and `cli.py` (leg 4), `git.py` (`is_ignored`, `git_dir`),
  `runstate.check_out_path` and `results.py`.
- `docs/interface.md`: "Results and training: two flows", and "`dbug status` reports the
  records" as a pattern.
- `README.md`: Status, "Install and use", and the command list. `CLAUDE.md`: Commands, and the
  `report.py` layering paragraph.
- `tests/test_docs.py`.

## Outputs
- `measure.render_html(report) -> str`, and `--html FILE` on `dbug measure`.
- Docs in `docs/interface.md`, `README.md` and `CLAUDE.md`.
- `__version__ = "0.5.0"`, with the README's version line and pins.
- Tests.

## The report's real shape (leg 4)
`render_html` reads only these. Check them against `measure.py`:
- top-level `fused_share` (absent under `--keyword-only`);
- `rankers`: `{ranker: {primary, diff, paths}}`. Each source holds `{group: {summary,
  bootstrap, per_key}}`, and `summary.budgets[name]` holds `recall`, `hit`, `random_recall` and
  `random_hit`. The random expectation comes from there, not from a separate ranker;
- `metric` (the budgets) and `trees` (each tree's `tests_in_scope`);
- `cases[]`:
  - `runs`, keyed `stock/diff`, `keyword/paths` and so on (only `keyword/*` under
    `--keyword-only`). "mode" and "pieces" come from the `stock/<primary source>` run;
  - `excluded_from_stock`, `pieces`, `at_cap` and `coverage.content_share`;
  - `tree` and `tree_from`.

## Acceptance Criteria
- [ ] **AC0, `render_html(report, *, project, generated)`.**
  - `project` is the measured root's directory name, and `generated` an ISO UTC time. The
    caller passes both, so `render_html` stays a pure function of its arguments.
  - The report's JSON gains no field for them (the contract is unchanged).
  1. **The verdict:** `supported` or `small`, and when small, each missing minimum in words. It
     also gives N as "C cases from K changes" and the scope.
  2. **The stock search's numbers,** one table per label group (all, new, existing, unknown;
     an empty group says "none"):
     - rows: the rankers, stock and keyword, for the primary query, plus the random
       expectation;
     - columns: the six budgets, showing recall and hit.

     **Merging coinciding budgets:** two budgets share one column, titled with both names,
     only when `measure.budgets(n)` gives them the same *k* for **every** scored tree's
     `tests_in_scope`. Otherwise all six columns are shown, and the `budget_notes` text
     appears under the table. A test pins both outcomes. Under each table come the
     interval, or "not computed (K keys)" with the per-key rows.
  3. **The paired differences:** stock minus keyword, and diff minus paths, each with its N.
  4. **The split:** each side's keys with date ranges, cases and labels.
  5. **What the queries could see:** coverage, `labels_in_change` per group, and every count
     (`no_query` by reason, unrankable by reason, excluded from stock by reason, skipped,
     unparsed, mismatch). It also gives `fused_share` and `model_loads`.
  6. **One row per case:**
     - key, date, tree (short sha) and where it came from, and `against`;
     - query source, or the `no_query` reason;
     - labels with group, and ranks per ranker (or the unrankable reason);
     - stock exclusion;
     - pieces and at-cap;
     - `content_share`.
  7. **Notes,** and the run's seconds.
- [ ] **AC2, the page's form.**
  - One HTML file, with inline CSS only. No scripts, no external fetches, no fonts and no
    images.
  - Every value from the report (ids, paths, keys, notes) is escaped with `html.escape`.
  - It is readable at a normal window width, with tables that scroll sideways rather than
    overflow.
  - Numbers are rounded for reading: shares as percentages with no decimals, and recall to two
    decimals.
  - The page states at the top what it is, `project`, and `generated`.
  - It contains ids and paths but no diff text or query text, which the report does not hold
    either.
- [ ] **AC3, `--html FILE`.**
  - **The check comes first.** `results.check_page_path` runs right after `open_repo`, before
    the config is loaded and before `measure.measure`. A refusal is a `UsageError` (exit 2).
    A test patches `measure.measure` to raise, and shows it is never called for a refused
    path.
  - **The write,** after the report is built, follows `runstate.write_state`'s pattern:
    1. create the parent directories if missing;
    2. `mkstemp(dir=parent)`, then write and `os.replace` it onto the target, with mode
       `0o644`;
    3. on any failure (`except BaseException`), unlink the temporary file and re-raise.

    A test forces `os.replace` to fail, and checks that no temporary file is left and the
    target is untouched.
  - **The JSON goes to stdout unchanged,** and always. If the page write fails, the JSON is
    still printed, the error goes to stderr, and the exit is 2, so a long ranking is never
    lost.
  - **`run.html`** is the resolved path, set after the page is written. The page does not show
    its own path.
- [ ] **AC4, the tests:**
  - `render_html` on a hand-built report:
    - each section is present;
    - escaping holds for an id `<script>x</script>`;
    - no `<script` and no `http` URL appear;
    - coinciding budgets are merged;
    - "not computed (2 keys)" appears;
  - the path refusal, in a tiny repository:
    - a tracked path is refused;
    - an untracked but not ignored path inside the repository is refused;
    - a path inside `.git` is refused;
    - a symlink is refused;
    - a symlinked parent that resolves into the repository is refused, and one that resolves
      out of it is allowed;
    - a path in a nested repository or submodule is refused with its message;
    - a FIFO is refused;
    - a not-yet-existing directory inside an ignored directory is allowed;
    - a relative path is resolved against the current directory;
    - an ignored path is allowed;
    - a path outside the repository is allowed;
  - `dbug measure --keyword-only --html <tmp outside the repository>` through `cli.main`: exit
    0, and the file exists and starts with `<!DOCTYPE html>`.

  No golden files: assert structure and content, never a stored page.
- [ ] **AC5, the docs.**
  - **`docs/interface.md`:** a `### \`dbug measure\`` section placed between "`dbug status`
    reports the records" and "## Agent access". Elsewhere it could break
    `test_the_interface_doc_has_the_results_sections`. No JSON example may come before the
    record example, because the test reads the first json block. Add a heading assertion to
    `test_docs.py`. The section covers these points:
    - what a case is;
    - the queries;
    - the tree and scope;
    - the metric, with every constant;
    - the split and the verdict;
    - stock versus keyword and exclusion;
    - coverage;
    - the JSON's fields;
    - `--html` and where the page may go;
    - the cost (indexing per distinct tree, the per-user cache it fills, model loads) and what
      it never does (write the project, fetch, run tests).
  - **`README.md`:**
    - the command in "Install and use", with one example each for `--keyword-only` and
      `--html`;
    - the Status line updated to today's facts.
  - **`CLAUDE.md`:**
    - the command in Commands;
    - the layering paragraph saying `measure.py` is the second module that joins the cache and
      the records;
    - its import rules, as the code has them (`discover`, `engine`, `git`, `keyword`,
      `results`, `versions`, `config` and `errors`; never `report`, `runstate`, `change` or
      `pipeline`; imported only by `cli.py`);
    - a rewording of the sentence calling `report.py` "the one place that joins the cache and
      the records";
    - that it writes only the per-user cache.
  - `tests/test_docs.py` passes.
- [ ] **AC6, the version.**
  - `__version__ = "0.5.0"`;
  - the only pins are `__init__.py` and README lines 16, 44 and 47. `docs/interface.md`'s "A
    config with `exclude` needs 0.4.0" is a compatibility fact and stays;
  - the README version line and both install pins are `v0.5.0`;
  - the README's description of what is new states today's facts.
- [ ] **AC7, the checks.** The full suite (`uv run pytest`, the slow tests included where the
  model is cached), `uv run ruff check .` and `uv run ruff format --check .` all pass.
- [ ] **AC8, the pages for the HAT.** Write the real pages to the scratchpad, never into a
  repository. Log their paths in the flight log:
  - doodlebug: `uv run dbug measure --html <scratch>/measure-doodlebug.html`, stock;
  - the-one: `uv run dbug measure --repo workspaces/rec/the-one --html
    <scratch>/measure-the-one.html`, stock, default scope, and a second page with `--all`.

  These reuse leg 4's warm cache.

## Edge Cases
- **A report under `--keyword-only`:** the page says the stock row was not run, and its tables
  have only the keyword row and random.
- **A report with zero scored cases:** the page still renders the verdict, the counts and why.
- **`--html` naming an existing regular file outside the repository:** it is overwritten.
- **A relative `--html` path:** resolved against the current directory, not the repository.

## Verification Steps
- `uv run pytest tests/test_measure.py tests/test_cli.py tests/test_docs.py -x`, then the full
  suite and lint.
- Open each AC8 page's text (for example `python3 -c` over the file) and check that the
  verdict and the stock table are present and that no diff text appears.

## Implementation Guidance
1. `render_html` and its tests (AC1, AC2, AC4 part 1).
2. The path check and `--html` (AC3, AC4 parts 2 and 3).
3. The docs (AC5), then the version (AC6).
4. The full suite and lint (AC7), then the AC8 pages.

## Design Review
Cycle 1 (Developer, Sonnet): **approve with changes**. Folded in:
- **the highs:**
  - a precise resolve-then-check algorithm (symlinked parents, a standalone `.git`/gitdir
    check);
  - `is_ignored`'s `GitError` for submodules becomes a clear `UsageError`;
- **the mediums:**
  - the check is a new `results.check_page_path`;
  - a bare repository is refused;
  - the full atomic write, with a failure test, where the JSON is still printed;
  - the check comes before the config and the ranking, with a test;
  - AC1 is matched to the report's real shape, and the budget-merge rule is defined;
  - `project` and `generated` are parameters, not report fields;
- **the lows:** the interface.md placement, the version surfaces and the actual imports.

## Citation Audit
Citations are by symbol (`git.is_ignored`, `git.git_dir`, `runstate.check_out_path`, and
`test_docs.py`'s subcommand test). They were checked against `main` at `dd4cbca` on 2026-12-20,
together with the README's lines 16, 44 and 47 (the version and pins).

---

## Post-Completion
Completion steps are Flight Control protocol, driven by the execution workflow.
