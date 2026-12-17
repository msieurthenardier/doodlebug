# Leg: junit-import

**Status**: completed
**Flight**: [Results and record](../flight.md)

## Objective

Read JUnit XML safely into Leg 2's executions, map each test case to a doodlebug test id with
DD5's unique-suffix rule at the recorded commit, and expose it all as `dbug record`.

## Context

- Flight DD5 (parsing, formats, mapping), DD3 (executions and their order), DD10 (bounds), DD1
  (Leg 3 depends on Leg 2's `record_run`, `Execution` and the mapper parameter).
- **Real samples** were collected before this design, in the scratchpad
  (`/tmp/claude-1000/s/311121325945/scratchpad/junit-samples/`, `SOURCES.md` with URLs and
  commits). They are not in the repository. What they show:
  - **pytest** (8.4.2, captured locally).
    - xunit2, the default, has no `file`, and a dotted `classname` (`tests.e2e.test_login`, plus
      `.TestLogin` for a class). xunit1 adds `file` (rootdir-relative) and `line`.
    - **pytest-rerunfailures** writes each attempt as its own `<testcase>` with the same
      classname and name, and **earlier failed attempts carry no `<failure>`**. Only the last
      testcase shows the final verdict. The suite counters disagree with the testcase count.
  - **Playwright** (1.66.0, captured with `retries: 1`).
    - The testsuite `name` and the testcase `classname` are the spec file path relative to
      `testDir`. `name` is the describe titles joined with ` › `.
    - The project name sits in `hostname`. There is no `file` attribute by default
      (`addFileAttribute` adds one).
    - **By default retries are invisible:** one testcase per test, and a flaky pass is a plain
      pass. With `includeRetries: true` (from the source, not run), a flaky pass gets
      `<flakyFailure>` children, and a failure gets `<failure>` plus `<rerunFailure>`.
  - **jest-junit** (from the docs, not run): by default `classname` and `name` are the describe
    chain plus the title, and there is no file. `addFileAttribute: "true"` adds `file`,
    relative to the app directory.
  - **cargo-nextest** (repository fixtures).
    - One testsuite per binary, named with the binary id (`fixture-project::basic`); the
      `classname` is the same, `name` is the test path, and there is no `file`.
    - A test that always fails has `<failure>`, then a `<rerunFailure>` per further attempt. A
      flaky pass has `<flakyFailure>` children.
  - **Surefire** (repository fixtures and docs).
    - The root is a bare `<testsuite>`; `classname` is the fully qualified class, and there is
      no `file`.
    - A flaky pass has `<flakyFailure>` and `<flakyError>` children. One that always fails has
      `<failure>` or `<error>`, then `<rerunFailure>` or `<rerunError>`.
  - **Go (gotestsum)**: one testsuite per package; the `classname` is the import path and
    `name` is `TestX`; there is no file; package-level failures have an empty classname.
  - None of the samples has a DOCTYPE.
- **What follows for mapping.**
  - pytest xunit1, Playwright (its classname is the path), and Playwright or jest with
    `addFileAttribute` map directly.
  - pytest xunit2 and Surefire map through the dotted rule.
  - nextest maps integration tests (`tests/<name>.rs`) through the binary name when it is
    unique.
  - jest without `addFileAttribute` and Go (package granularity) stay unmapped by design.

## Inputs

- Leg 2 landed: `doodlebug.results` with `Execution`, `record_run` (with a `mapper` and a
  `digest` parameter) and `RecordError`; `git.resolve_commit`; `config.Config.results_dir`.
- `src/doodlebug/discover.py:discover(repo, config, rev)` (it reads trees only, never blobs);
  `FoundTest(id, expensive, members)`.
- `src/doodlebug/cli.py:build_parser` and `_run`; `src/doodlebug/guard.py` (the CLI wraps every
  command but `model fetch` in the offline guard).

## Outputs

- `src/doodlebug/junit.py` (new; DD5 allows the JUnit reader its own module): the safe reader,
  turning input files into (executions, file base names, digest).
- `src/doodlebug/results.py` gains the suffix-index mapper (or `src/doodlebug/mapping.py`):
  `build_index(discovery) -> Index` and `map_execution(index, execution) -> (id | None,
  expensive | None)`.
- `src/doodlebug/cli.py`: the `record` subcommand.
- `tests/fixtures/junit/` (new):
  - small XML files, one per shape, written by hand to the structure the samples show, each
    with a leading XML comment naming the runner, version and source URL of the shape;
  - pytest's own captured files, which may be used verbatim once `hostname` and `timestamp` are
    scrubbed.

  Hostile inputs (a DOCTYPE, entities, deep nesting, an oversized file) are generated in the
  tests, not committed. Third-party fixture files are not copied verbatim; they come from other
  projects, and their structure is all we need.
- `tests/test_junit.py` (new) and additions to `tests/test_results.py` for the mapper.
- `dbug record --help` text; the README, `docs/interface.md` and the CI recipe are Leg 4's.
- The flight log's Leg 3 entry, with the mapping result per fixture (mapped or unmapped, and
  why).

## Acceptance Criteria

### Reading (untrusted input)

- [ ] **A streaming reader with no tree.**
  - `pyexpat` start and end handlers keep only testsuite and testcase attributes and the tags of
    a testcase's result children, in document order. They never store text (`system-out`, stack
    traces). This replaces DD5's `iterparse` wording; it is an allowed variation, since it
    streams the same way, keeps less, and makes the doctype handler direct.
  - Each attribute value is cut to 1,000 characters in the handler, before anything else keeps
    it.
  - Files are fed in 1 MiB chunks. `parser.SetReparseDeferralEnabled(True)` is called when the
    method exists. Expat before 2.6.0 re-parses a large unfinished token on every chunk; the
    project's Python has expat 2.6.3, the system Python 2.6.1.
- [ ] **No document type.** `StartDoctypeDeclHandler` refuses; that alone suffices, because entity
  declarations need a DOCTYPE. `EntityDeclHandler` and `ExternalEntityRefHandler` refuse too, as
  defence in depth.
  - The handlers raise a private exception carrying the reason. Exceptions from handlers propagate
    out of `Parse`; the reviewer verified this. The caller turns it into a `UsageError` naming the
    file.
  - Tests cover a DOCTYPE after a comment, after a processing instruction, and in a UTF-16 file.
- [ ] **Caps,** each a `UsageError` naming the limit:
  - at most 500 input files per call;
  - each at most 256 MiB, and at most 1 GiB in all, counted as bytes actually read (not
    `st_size`), stdin included;
  - element depth at most 64 (counted in the start handler, decremented in the end handler);
  - at most 250,000 executions per call, child executions included. This bounds memory.

  Errors, each a `UsageError` naming the file:
  - a missing or unreadable file;
  - malformed XML (`ExpatError`, with line and column);
  - an unknown declared encoding (`LookupError`);
  - a `ValueError` from the parser.
- [ ] **Inputs.** Paths are deduplicated by real path, with the note "N input files were given more
  than once; each was read once". `-` (stdin) may appear at most once; twice is a `UsageError`.
- [ ] **Encodings.** Expat's declared-encoding handling covers UTF-8 and UTF-16 with a BOM, and
  chunked feeding works with a UTF-16 BOM (verified).
- [ ] **Shapes:** the root may be `<testsuites>` or a bare `<testsuite>`, and testsuites may nest.
  Testcases outside any testsuite are read with empty suite attributes.
- [ ] **The digest,** defined here and used by Leg 2:
  - `sha256(json.dumps(sorted([[base_name, sha256_hex_of_bytes], ...]), ensure_ascii=True,
    separators=(",", ":")).encode("ascii")).hexdigest()`;
  - it is computed while reading, in one pass over the bytes;
  - stdin's base name is `stdin`;
  - `files` holds the base names in the order given.
- [ ] **Linear time on hostile shapes.** One test generates a file with a single 32 MiB CDATA
  section, and one with 200,000 empty sibling elements. Each is read in time that scales linearly
  (2× input, at most 3× time) and under 3 s.

### Executions (DD3 order)

- [ ] **Each `<testcase>` yields its executions in this order:**
  1. its `<flakyFailure>` and `<flakyError>` children, **in document order**, as `failed` and
     `error`. These are earlier attempts that failed.
  2. its own verdict:
     - `error` if it has an `<error>` child (`error` wins over `failure`);
     - else `failed` for `<failure>`;
     - else `skipped` for `<skipped>`;
     - else `passed`.

     A `<failure>` together with a `<skipped>` counts as `failed`.
  3. its `<rerunFailure>` and `<rerunError>` children, **in document order**, as `failed` and
     `error`. These are later attempts.

  This matches Surefire's and nextest's documented meaning.
- [ ] **Repeated testcases are retries only when the suite says so.**
  - The rule applies to a `<testsuite>` element only when its `tests` attribute is a valid int
    smaller than the number of testcases directly inside it. pytest-rerunfailures shows this
    signal: `tests="2"` for 5 testcases.
  - It then applies to testcases in that suite with the same (classname, name, file), in
    document order. Every occurrence but the last that has no failure or error child is taken as
    `failed`.
  - When duplicates are seen but the counters do not signal retries, the rule is not applied, and
    a reader note says so ("N repeated test cases kept as separate results (suite counters do
    not indicate retries)").
  - Tests:
    - the captured pytest-rerunfailures file gives `test_flaky` = `["failed", "passed"]` and
      `test_always` = `["failed", "failed", "failed"]`;
    - a jest-style suite with two equal titles and matching counters gives `["passed",
      "passed"]`.
- [ ] **Execution fields.**
  - `classname`, `name` and `file` come from the testcase; an empty `classname` becomes None.
    `file` is the testcase's `file` attribute, else the nearest testsuite's `file` or
    `filepath`. That is the merged form, not raw.
  - `suite` is the nearest testsuite's `name` (a Leg 2 amendment, below).
  - `duration` is the testcase's `time` for its own verdict, and the child's own `time`, if any,
    for child executions. It is parsed with `float()` and kept only if finite and ≥ 0, otherwise
    None (this rules out `nan`, `inf` and `"1,234.5"`).
- [ ] **A testcase without a `name`, or with `name=""`,** is skipped and counted in a reader note
  ("N testcases without a name were ignored").
- [ ] **The same identity in more than one testsuite** of one call (Playwright projects, shards,
  jest's default classname across files): the results merge into one entry for the attempt.
  A reader note says "N tests appeared in more than one suite; their results were merged (a
  result per suite, in document order)". This is accepted for this flight; a per-project
  identity would be a later additive key.

### Leg 2 amendments (Leg 2 is not implemented yet; its spec is updated to match)

- [ ] **`Execution` gains `suite: str | None = None`.** It is not part of identity and is not
  stored. It is cleaned and capped like `class`. The mapper sees the first execution per new
  identity, so `suite` is first-wins.
- [ ] **`record_run` gains `notes: Sequence[str] = ()`.** These are input notes (reader, config,
  mapping) and come first, in order, in the summary's `notes`.
- [ ] **On a no-op** (already recorded), the summary's `counts` are the stored attempt's.

### Mapping (DD5)

- [ ] **The index** is built once per call from `discover.discover(repo, config, rev=<resolved
  commit>)`, over every discovered test.
  - **Full keys:** each owner's and member's path, plus every suffix of it at a `/` boundary
    (`tests/e2e/test_login.py`, `e2e/test_login.py`, `test_login.py`).
  - **Stem keys:** the same, without the final extension (`tests/e2e/test_login`, …,
    `test_login`).
  - Each key maps to the owner's id. A key reached from two different owners is ambiguous. A
    sibling whose key equals its owner's is the same owner, not ambiguous.
  - Cost: O(tests × path depth).
- [ ] **Candidates, in order. Each has a kind that decides which keys it may match:**
  1. `file`. Full keys; also stem keys if it has no extension.
  2. The suite name (`Execution.suite`). Full keys only.
  3. `classname`, with a leading `[project] › ` or `[project] ` removed. Full keys only.
  4. **Dotted names,** from `classname`, then from the suite name. Stem keys only.
     - Skipped for a string that contains `/` or `\`, and for one with a single part.
     - `$` and what follows it in each part is removed (Java inner classes). `.` and `::` become
       `/`.
     - For a `::` name with two parts (nextest `crate::name`), `crate/tests/name` is tried
       first.
     - Then the whole name, then with 1 and then 2 trailing parts dropped, keeping at least 2
       parts. That covers a module plus a class plus a nested class.

  Normalization:
  - `\` becomes `/`, and a leading `./` is dropped;
  - a candidate with a `..` segment is skipped;
  - an absolute path is reduced to its suffixes.
- [ ] **Matching.**
  - A candidate's suffixes at a `/` boundary are tried longest first, against the keys its kind
    allows.
  - **A one-segment suffix may match only when nothing was dropped from the candidate.** So
    nextest's `fixture-project/basic` can reach `basic`, but `app.tests.TestFoo` cut to
    `app/tests` cannot reach a lone `tests`.
  - The first unambiguous hit maps the execution. An ambiguous hit stops that candidate (its
    shorter suffixes would be just as ambiguous) and moves on to the next one.
  - If no candidate maps and some hit was ambiguous, the execution counts as ambiguous.
- [ ] **Per fixture, the flight log records the mapping, and tests assert it:**
  - pytest xunit1 and xunit2 map, the class form included;
  - Playwright maps through its suite name or classname, including with a `testDir` prefix in
    the repository and with a `[chromium] ` name prefix. The prefixed form and `includeRetries`
    are hand-written from Playwright's source and say so in their comment;
  - jest with `addFileAttribute` maps, and jest without it is null;
  - nextest integration tests map when unique, and through `crate/tests/name` when `basic` exists
    in two crates;
  - Surefire maps to `src/test/java/.../X.java`, inner class (`X$Inner`) included;
  - Go is null;
  - an absolute runner path (`/home/runner/work/r/r/tests/a.spec.ts`) maps.

  Negatives:
  - `app.tests.TestFoo` does not map to a lone `tests.py`;
  - a suite named `pytest` does not map to `pytest.py`;
  - `basic` in two crates with no crate match is null and counted ambiguous.
- [ ] **A config with no `[[tests]]`, or no config file at all,** leaves every case unmapped, with
  the note "the config names no tests; every case is unmapped" (or "no doodlebug.toml; every case
  is unmapped"). Discovery is not run without a config. The results directory then defaults as
  Leg 2 specifies.
- [ ] **Counts.**
  - `unmapped` is Leg 2's `counts.unmapped`.
  - `mapped` is `cases − unmapped`.
  - `ambiguous` is counted by the mapper closure over new identities.
  - The low-rate note ("only M of N tests mapped …") is added only when an attempt was merged,
    and fewer than half of its distinct identities mapped.
  - On a no-op or `written: false`, `mapped` and `unmapped` come from the stored or computed
    counts, and `ambiguous` is null.

### `dbug record`

- [ ] **`dbug record JUNIT... --key pr:N|branch:NAME --run-id ID`** with `[--attempt N] [--url
  URL] [--commit REV] [--tested-commit REV] [--target BRANCH] [--out DIR] [--repo PATH]
  [--config PATH]`.
  - It reads the files with `junit.py`, builds the index at the resolved commit, calls Leg 2's
    `record_run` with `source="junit"`, the digest and the mapper, and prints its summary as
    JSON.
  - `JUNIT` may be `-` for stdin, once, with the base name `stdin`.
  - There is no `--rev` flag: `--commit` is the revision. `--repo` and `--config` come from
    `cli.py:_common(p, rev=False)`.
  - It runs under the CLI's offline guard; stderr is empty on success; errors are JSON with
    exit code 2.
- [ ] **Summary,** Leg 2's (`schema`, `path`, `written`, `attempt`, `counts`, `entries`,
  `notes`) plus `mapped`, `unmapped` and `ambiguous` counts for the attempt.
- [ ] **No cache, no model.** `record` never opens the cache or imports `torch`, `numpy` or
  `transformers`.
  - One subprocess test follows the pattern at `tests/test_semantic.py` (around line 245). It
    runs `[sys.executable, "-I", "-c", code]`, where the code calls `doodlebug.cli.main(["record",
    ...])` in a temporary repository, then writes the exit code and the heavy modules found in
    `sys.modules` to a file given in argv. The test asserts exit 0, the record written, and none
    of those modules loaded.
  - The end-to-end exit code, stdout and empty stderr are checked once through the
    `tests/conftest.py:dbug` fixture (`python -m doodlebug`).
  - All other tests use `cli.main([...])` in process.

### Throughout

- [ ] **Bounds (DD10).**
  - Reading is O(input bytes); memory is bounded by the execution cap and the attribute cap.
    Mapping is O(cases × candidates × candidate depth + tests × path depth).
  - A test generates a 50,000-testcase file into `tmp_path`, then reads and maps it against an
    index built from a hand-made `Discovery` of 5,000 tests (no git). It takes the minimum of
    3 runs at 5,000 and at 50,000, and asserts that the large case takes less than 20 times as
    long as the small one, and under 5 s.
- [ ] **No change elsewhere:** existing tests pass; ruff is clean; `tests/test_junit.py` runs in
  under 3 s without its subprocess test.

### Clarifications (design review, cycle 2): these take precedence over the bullets above

- [ ] **Where the mapper lives.** The mapper goes in `src/doodlebug/mapping.py`, not `results.py`,
  because the mapper needs `discover`, and `results.py` stays free of engine, pipeline, semantic
  and cache. The signature is `map_execution(index, execution)`.
- [ ] **The index is lazy.** The CLI passes `record_run` a closure. On its first call the closure
  resolves the same `--commit` revision with `git.resolve_commit` (`record_run` has already
  resolved it, so this cannot fail differently), runs `discover` at that commit (`commit`, not
  `tested_commit`), and builds the index. So green input, no-ops, `written: false` runs and
  no-config runs never run discovery. `--commit` defaults as in Leg 2.
- [ ] **What the mapper sees.** It gets Leg 2's cleaned `Execution` (strings capped at 300
  characters). A path longer than that may fail to map; this is accepted.
- [ ] **Candidates are variants.**
  - Each dotted-name variant (`crate/tests/name`, the whole name, drop 1, drop 2) is its own
    candidate of the dotted kind, tried in that order. Identical variants are tried once.
  - An ambiguous hit stops only that variant's suffix loop.
  - A name with an empty part (`a..b`, or a part left empty after `$` removal) is skipped.
- [ ] **A character guard on dotted names.** The dotted rule applies only to names made of
  `[A-Za-z0-9_$-]`, joined by `.` or `::`, with no whitespace. A jest title `utils.format` with
  spaces elsewhere is never a dotted candidate. A bare `utils.format` suite name would be one,
  and that is accepted.
- [ ] **One-segment suffixes.**
  - For the whole dotted name, a one-segment suffix may match only when the name has exactly 2
    parts (`fixture-project::basic` reaches `basic`).
  - A name of 3 or more parts must match with at least 2 segments, so `pkg.mod.Foo` never
    reaches a lone `Foo.*`.
  - Reducing an absolute path to its suffixes is not a drop. Segments are split on `/`, empty
    ones are ignored, and a leading drive (`C:`) is dropped.
- [ ] **Known limits, documented in the leg and later by Leg 4's docs:**
  - pytest with a flat layout (`test_login.py` at the root, classname `test_login` or
    `test_login.TestLogin`) is unmapped, because a module must be at least 2 deep;
  - nextest `tests/<name>/main.rs` and `src/bin` binaries are unmapped;
  - identical contents at two different paths are read twice.
- [ ] **The retry gate in detail.**
  - It compares the reader's values, capped at 1,000 characters, before Leg 2's cleaning.
  - "Has no failure or error child" means no `failure`, `error` or `skipped` child. An earlier
    duplicate with `<skipped>` keeps `skipped`.
  - A test covers the gate firing with no duplicates (surefire-flaky: `tests="1"`, 2
    testcases) and shows that nothing changes.
  - The note for duplicates the gate left alone and the "more than one suite" note are counted
    separately.
- [ ] **The merged-suite rule.** Results from several suites are kept in document order, and
  Leg 2's definition of flaky applies unchanged: a failure, then a final pass. Tests cover both
  orders: [failed, passed] is flaky and [passed, failed] is not.
- [ ] **Note order.**
  1. Reader and config notes go to `record_run(notes=...)`, and appear on a no-op too.
  2. The CLI appends the low-rate note last, only when an attempt was merged: `written` is true
     and the call was not a no-op.
  - `ambiguous` counts new identities only, and is null when no attempt was merged.
- [ ] **Fixtures.**
  - The hand-written Playwright fixture puts `[chromium] ` in the testcase `name`, as Playwright
    does; that changes nothing, since a name is never a candidate. A second hand-written shape
    puts it in `classname`, to exercise the stripping.
  - The Go fixture's config names `*_test.go` files as owners.

## Verification Steps

- `timeout 600 uv run pytest tests/test_junit.py tests/test_results.py -q --durations=5`
- `timeout 600 uv run pytest -m "not slow" -q`; `uv run ruff check . && uv run ruff format --check .`
- In the scratchpad: run `dbug record` (through `uv run dbug`) on every file in
  `/tmp/claude-1000/s/311121325945/scratchpad/junit-samples/`. Use a temporary repository whose
  `doodlebug.toml` names test paths matching the samples (`tests/e2e/test_login.py`,
  `tests/example.spec.ts`, `src/test/java/...`). Record in the flight log the mapped, unmapped
  and ambiguous counts per sample, and the resulting `outcomes` for the retry samples. The
  samples are not copied into the repository.
- Read `junit.py` for any use of `ElementTree.parse`, `fromstring` or `XMLParser` without the
  doctype handlers; there should be none.

## Implementation Guidance

1. `junit.py`: the expat reader with its handlers, caps and digest; then executions with the
   child order and the retry rule. Write the fixtures first and test against them.
2. The mapper: `build_index` and `map_execution`; tests on a temporary repository whose config
   names paths for each shape.
3. `dbug record` in `cli.py`, through `results.record_run`.
4. The sample run in the scratchpad, the flight log entry, then `landed`.

## Edge Cases

- **The same identity in two input files or suites** (shards, Playwright projects): see the
  merge note above. These are not retries.
- **nextest unit-test binaries** (`crate` alone, with `module::tests::name` as the name) have a
  one-part classname, so they are not dotted candidates. They stay unmapped unless a file
  attribute is present.
- **`time` values like `"1,234.5"`** (locale) are invalid and become None.
- **Very long attribute values** are capped by Leg 2's cleaning.
- **An empty file:** a `UsageError` (malformed). A valid root with no testcases gives zero
  executions, and Leg 2's rule for empty input applies.
- **`--commit` not local:** Leg 2's `RecordError` with the fetch hint. Discovery is never
  attempted on an unresolved commit.

## Files Affected

- `src/doodlebug/junit.py`: new.
- `src/doodlebug/results.py` (or `mapping.py`): the index and the mapper; `results.py`: the
  `suite` field on `Execution` and the `notes` parameter on `record_run` (Leg 2 amendments, if
  Leg 2 has landed without them).
- `src/doodlebug/cli.py`: `record`.
- `tests/fixtures/junit/*.xml`, `tests/test_junit.py`: new; `tests/test_results.py`: mapper
  tests.
- `missions/01-test-search/flights/03-results-and-record/flight-log.md`: the Leg 3 entry.

## Citation Audit

Checked 2026-12-15 (and by the design review):
- `cli.py:_common(p, rev=False)`;
- `tests/test_semantic.py`, the subprocess pattern around line 245;
- `tests/conftest.py:dbug`;
- the project Python has expat 2.6.3, and `SetReparseDeferralEnabled` exists;
- `discover.py:discover` and `_Rev` (trees only: `git.resolve_tree` and `git.diff_tree`);
- `cli.py:build_parser` and `_run`;
- `cli.py:main`, which wraps everything but `model` in `offline_guard()`;
- the samples' structure from `junit-samples/SOURCES.md`, and `pytest-rerunfailures.xml`
  parsed by the Flight Director: `test_flaky` ×2 bare, `test_always` ×2 bare plus 1 with
  `<failure>`.

Leg 2's names (`record_run`, `Execution`, `RecordError`) are as Leg 2 specifies. Check them
against the landed code before implementing.

Design review, cycle 1 (Developer, Sonnet): approve with changes; folded in above (retry gate,
mapping key kinds and the one-segment rule, Leg 2 amendments, expat errors and chunking, memory
caps, counts, the subprocess pattern).
Design review, cycle 2 (Developer, Sonnet): approve with changes; clarifications above.
