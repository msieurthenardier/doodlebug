# Leg: queries

**Status**: completed
**Flight**: [Measure](../flight.md)

## Objective
For each case from leg 1, build the queries the scorer will send and say what each could see.
- **The diff query** is the stored diff text.
- **The paths query** is the changed paths minus the test paths, one per line, so a label's own
  file never leaks in.

A query that cannot be built is a `no_query` with a reason. Each case also gets its coverage
(flight DD8, except `pieces`, which comes from a search in leg `rank-and-report`). Nothing is
ranked in this leg.

## Context
- **The design:** flight DD3 (queries) and DD8 (coverage). The cases, `Case` and `CaseSet`, are
  leg 1's (`legs/01-cases.md`), in `src/doodlebug/measure.py`.
- **How the engine reads a diff query** (`keyword.analyze(text, test_ids)`, called by
  `engine.search` as `keyword.analyze(text, p.all_ids)`):
  - diff-shaped text keeps only code files (`is_code`) that are not test ids;
  - a diff with no such file is `no_query`, with reason "the diff changes no code files (only
    tests, docs or support files)";
  - a diff with no parseable file is "diff-shaped text with no file that could be parsed";
  - plain text is a `text` query: all of its words are kept, and docs paths stay in it.
- **Test ids are paths** (an id is the owner file's path). `discover.discover(repo, config,
  rev)` lists the tests at a tree, and the config is read from the working tree, never from a
  rev (CLAUDE.md).
- **Where paths come from** (DD3):
  - the manifest's entries (`change.Entry`: `path`, `kind` of `test`, `source` or `other`, and
    `kept` of `whole`, `truncated` or `cut`);
  - else the record's `Trace.paths`;
  - else, for a 0.2.0 diff with no manifest, the paths in the diff's headers.
- **Header paths are untrusted.** `keyword.parse_diff_signed` only reads `diff --git` lines
  whose two halves are equal, plus `---`/`+++` pairs. A quoted path (`"a/..."`) is not unquoted.
  `change._clean_path` rejects NUL, newline, CR, absolute paths and `..` or empty segments;
  `runstate.path_ok` rejects deny-listed and secret-shaped names.
- **Imports:** `measure.py` may also import `keyword` and `discover`. `keyword` imports
  `cache` at module level but opens nothing, and loads no model. Only `runstate` and `results` may import `change` (CLAUDE.md), so a path check
  reaches measure through a `results` wrapper.

## Inputs
- `src/doodlebug/measure.py` and `results.py` as leg 1 left them (`Case`, `CaseSet`, `cases`,
  `results.read_change`, `results.read_manifest`, `results.path_ok`).
- `src/doodlebug/keyword.py` (`analyze`, `is_code`, `parse_diff_signed`, `is_diff_shaped`),
  `src/doodlebug/discover.py` (`discover`), `src/doodlebug/change.py` (`Entry`, `Manifest`,
  `_clean_path`).
- `tests/test_measure.py` from leg 1.

## The `Queries` type
A frozen dataclass with these fields:
- `diff` and `diff_no_query`;
- `paths` (the query text) and `paths_no_query`;
- `paths_from`;
- `source`;
- `paths_rescue`;
- `labels_in_change`;
- `dropped` (by rule);
- `unparsed` and `unlisted`;
- `coverage` (a `Coverage`).

## Outputs
- `results.clean_path(path) -> bool`: True when `change._clean_path(path)` is None, the path
  does not start with `"`, and `runstate.path_ok(path)` is True.
- In `measure.py`:
  - `test_ids_at(repo, config, tree) -> frozenset[str]`;
  - `Queries`;
  - `queries_for(case, directory, test_ids) -> Queries`;
  - new `Case` fields: `change_files`, `change_cut` and `change_bytes`.
- Tests in `tests/test_measure.py`.

## Acceptance Criteria
- [ ] **AC1, the tests at a tree.**
  - `measure.test_ids_at(repo, config, tree)` returns the frozenset of ids
    `discover.discover(repo, config, rev=tree)` finds. That is every discovered id, as the
    engine's `p.all_ids`, whatever the scope.
  - The caller caches the result per tree. `queries_for` never calls discovery itself.
- [ ] **AC2, the change's size on the case.**
  - `cases()` fills `change_files`, `change_cut` and `change_bytes` from the paired `Change`
    (`files`, `cut`, `bytes`). They are None when the case has no paired change. "Paired"
    means a `Change` exists for the case's state, even when its diff is unreadable.
  - These fields have defaults and go after the existing ones.
  - Leg 1's tests still pass. Extend them only to check the new fields.
- [ ] **AC3, the paths.** `queries_for` builds the case's changed paths, from the first source
  that applies:
  1. the manifest, when `manifest_hash` reads (`results.read_manifest(directory,
     manifest_hash, change_hash)`): its entries' paths, plus `unlisted`;
  2. else the `trace`: its `paths`, with `unlisted` from it;
  3. else, when `stored == "diff"`: the header paths of the diff text
     (`keyword.parse_diff_signed(text)[0]`'s keys).

  **Checking paths.**
  - Every path from a trace (source 2) or from the headers (source 3) goes through an
    `isinstance(path, str)` guard and `results.clean_path`.
  - A trace is not re-checked on read (`_trace_from_json` checks only that `paths` is a list),
    so a hostile record could hold anything there.
  - A path that fails is dropped and counted in `unparsed`. That means "not usable", not
    "hostile": git quotes non-ASCII paths, and deny-listed names such as lock files fail too.
  - Only manifest paths are used as read, because `parse_manifest` checks them on read.
  - Paths are deduplicated before the drop: a rename's two sides can both appear. `Queries.paths_from` says which source was used: `manifest`, `trace`,
  `headers` or None.
- [ ] **AC4, the test paths dropped** (no leak). A changed path is a test path when any of
  these holds:
  - it is in `test_ids`;
  - its manifest entry has `kind == "test"`;
  - it is one of the case's label ids. A label id is a test path by definition. This catches a
    red-first test absent from the tree, which a trace or header source cannot mark;
  - **it is test-shaped:** a measure constant `TEST_SHAPE`, a regex over the path, matches
    either of these:
    - a directory segment `test`, `tests`, `spec`, `specs`, `__tests__` or `e2e`;
    - a test file name: `test_*.py`, `*_test.*`, `*.test.*`, `*.spec.*`, `*_spec.*` or
      `conftest.py`.

    This catches a new or renamed-from test file that is neither in the commit tree (for
    `against: head`) nor a label. Docs and other non-test paths stay, because DD3 wants them.

  `Queries.dropped` counts the drops by rule (`test_id`, `manifest_kind`, `label` and
  `test_shape`, taking the first rule that matches). `test_ids_at` reads the config from the
  working tree even for an old tree, as the engine does, so an old tree's test globs may differ.
  That is a known limit.

  The paths query is the remaining paths, sorted, joined by `\n`. If none remain, there is no
  paths query: `paths_no_query = "test-only change"`. With no paths at all, it is `"no stored
  change"`.
- [ ] **AC5, the diff query.** When `stored == "diff"` and `results.read_change` returns the
  text:
  - `Queries.diff` is that text;
  - `diff_no_query` is `keyword.analyze(text, test_ids).no_query`, or None.

  This is the same function and the same id set the engine uses, so leg `rank-and-report` can
  check that the engine agrees. When the diff cannot be read, `diff` is None, with
  `diff_no_query = "change unreadable"`. For an `over_budget` case it is `"change over the
  key's budget"`, and with no stored diff otherwise it is `"no stored diff"`.
- [ ] **AC6, which query scores the case.**
  - `Queries.source` is `"diff"` when `diff` is not None and `diff_no_query` is None.
  - Else it is `"paths"` when `paths` is not None.
  - Else it is None: the case is `no_query`, and the reason is the diff's, then the paths'.

  A case whose diff is `no_query` but whose paths query exists has
  `paths_rescue = True` (DD3: "no_query by diff yet scoreable by paths").
- [ ] **AC7, labels in the change.** `Queries.labels_in_change` is the sorted tuple of the
  case's label ids found among its changed paths, before the drop. This is the "free label"
  count DD3 reports per group.
- [ ] **AC8, coverage** (DD8, the parts known without a search). `Queries.coverage` is a frozen
  `Coverage` dataclass with these fields:
  - `content_share`: `change_files / (change_files + change_cut)`, or None with no change or a
    zero denominator. An `over_budget` change records `files = 0` and `cut > 0`, so it is 0.0.
    The real-data log reports the mean both over all cases and over `stored == "diff"`
    cases;
  - `source_present`, True when either holds:
    - a manifest entry has `kind == "source"` and `kept` is not `cut`;
    - with no manifest, a header path of a stored diff that is code (`keyword.is_code`) and
      not a test path.

    It is None when nothing is known, including for a trace, whose paths carry no kind;
  - `stored_bytes`: `change_bytes`, or None;
  - `over_budget`: `stored == "over_budget"`;
  - `unlisted` and `unparsed`.
- [ ] **AC9, bounds and safety.**
  - Each `queries_for` call reads at most one diff and one manifest, through the `results`
    wrappers. Leg 1's `cases()` has already read each once to check it, so this is the second
    read. That is accepted at these sizes.
  - It writes nothing and starts no process.
  - It returns the diff text only in the `Queries` it builds, for one case at a time. A `CaseSet`
    never holds diff text.
  - The layering test from leg 1 still passes. `measure.py` imports no `runstate`, `change`,
    `engine`, `report` or `pipeline`.
- [ ] **AC10, the checks.** `uv run pytest -m "not slow"` and ruff check and format pass.

## Edge Cases
- **A diff that changes only tests.** `diff_no_query` is the engine's "no code files" reason. The
  paths query is also empty after the drop, so the case is `no_query`.
- **A diff that changes only docs.** The diff query is `no_query`, but the paths query holds the
  docs paths, so `paths_rescue` is True.
- **A hostile header** in a hand-built 0.2.0 diff: NUL, `../x`, `/etc/x`, a quoted path, and a
  secret-shaped name built by concatenation. Each is dropped and counted in `unparsed`, and none
  appears in `paths`.
- **A manifest that names a different diff** (`corrupt`). It falls back to the trace, then to the
  headers, and the manifest counts as unreadable (leg 1 already sets `manifest_hash` to None
  for it).
- **A trace with `unlisted > 0`.** The paths query uses what is listed; `unlisted` is reported.
- **A red-first label absent from the tree.** It is dropped from the paths by AC4's label rule
  and is in `labels_in_change`. A test pins this.
- **A hostile trace,** in a hand-written record: a non-string, a newline, `..` and an absolute
  path. Each is counted in `unparsed`, and none reaches `paths`.
- **The blind spots of header parsing** are not leaks:
  - a pure rename (no `---`/`+++` lines) is invisible;
  - a binary file is seen only through an equal-halves `diff --git` line.
- **A new non-label test file in an `against: head` diff:** dropped by `TEST_SHAPE`, counted
  under `test_shape`.

## Verification Steps
- `uv run pytest tests/test_measure.py -x`, with a timeout, covering AC1–AC9, on hand-built
  record directories and one small git repository for `test_ids_at`. No model is loaded.
- The whole quick suite and lint (AC10).
- **On real data, read-only,** both projects:
  - doodlebug's `test-records/`;
  - the-one's clone, with its own `doodlebug.toml` and `discover` at each case's tree.

  Log per project:
  - cases by `source` (diff, paths or none);
  - `no_query` reasons;
  - `paths_rescue`;
  - `paths_from`;
  - `labels_in_change` by label group;
  - `dropped` by rule;
  - `unparsed`;
  - the mean `content_share` and the `source_present` count.

## Implementation Guidance
1. `results.clean_path` (a test, with the hostile cases).
2. The new `Case` fields (AC2).
3. `test_ids_at`, then `Queries` and `queries_for` (AC3–AC8).
4. The tests, the quick suite, lint, and the real-data run logged in the flight log.
5. No user docs yet (leg `html-docs-release`).

## Design Review
Cycle 1 (Developer, Sonnet): **approve with changes**. All findings are folded in:
- trace paths are re-checked, because the reader does not check them;
- the `TEST_SHAPE` drop for test files that are neither in the tree nor a label;
- the over-budget `no_query` reason and its `content_share` of 0.0;
- "paired" defined;
- the second read accepted;
- the `Queries` fields listed;
- the header blind spots and the meaning of `unparsed` stated.

## Citation Audit
Citations are by symbol (`keyword.analyze`, `keyword.parse_diff_signed`, `keyword.is_code`,
`discover.discover`, `change.Entry`, `change._clean_path`, `runstate.path_ok`, and
`engine.search`'s `keyword.analyze(text, p.all_ids)`). They were checked against `main` at
`dd4cbca` on 2026-12-20. Leg 1's symbols are from its spec, since the leg is in progress.

---

## Post-Completion
Completion steps are Flight Control protocol, driven by the execution workflow.
