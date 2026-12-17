# Flight: Results and record

**Status**: completed
**Mission**: [Test search for coding agents](../../mission.md)

## Contributing to Criteria

- [x] **Measure it** (enables): Flight 4 expresses the real-CI cases as record files; this flight
  defines that format and the library call that writes one from data that is not JUnit (DD3,
  DD7).
- [x] **Stateless apart from caches** (a mission constraint, not a criterion): `dbug record`
  writes a results file where the operator says, from outcomes the operator's runner produced;
  doodlebug commits nothing (DD6, DD9).
- [x] **Describe the tool as built** (partly): the interface doc's results section, the README,
  `CLAUDE.md` and a CI recipe describe `record` and `tag` as built (DD10).

---

## Pre-Flight

### Objective

Define doodlebug's results file, `doodlebug.record/1`, and build the commands that write and
triage it: `dbug record` turns a CI run's JUnit XML into one record file in the project's
`.doodlebug/results/` directory, and `dbug tag` lets an agent tag each failure (`real`, `flaky`,
`broken_base`, `infra`) with a reason after triage. Records travel in the PR's own branch and
land on `main` with the squash merge; a documented recipe with a GitHub Actions example shows
how. The format carries what a later replay and trainer need (the commit tested, its tree, the
merge base, test ids that match the ranker's), has its own schema id and an explicit
compatibility rule, and can be written from the library for data that is not JUnit (Flight 4's
real-CI cases). Before that, Leg 1 splits `engine.py` and gives notes a structured form without
changing any output, as the Flight 2 debrief recommended.

### Open Questions

- [x] Does the `engine.py` split ride in this flight? → yes, as Leg 1 (owner, 2026-12-15); DD2
- [x] Where do results live, and how do they reach `main`? → `.doodlebug/results/`, committed in
  the PR's own branch, landing with the squash merge (owner, 2026-12-15); DD6, DD9
- [x] How does an agent change tags? → a validating command, `dbug tag` (owner, 2026-12-15); DD8
- [x] Does onboarding create the results directory? → yes, `dbug init` (owner, 2026-12-15); DD6
- [x] Hands-on session? → no (owner, 2026-12-15); DD1
- [x] File format, fields, retries, re-run attempts? → DD3
- [x] Which commit a record names, and what if it is not local? → DD3
- [x] Compatibility rule, including enum values? → DD4
- [x] How a JUnit case maps to a test id; is `case` filled? → DD5
- [x] Input other than JUnit (Flight 4's cases come from parsed CI logs)? → DD7 (library)
- [x] How does a fix for a failure on `main` name the breaking commit? → DD8
- [x] Parsing untrusted XML safely, and with what dependency? → DD5 (stdlib, guarded)
- [x] Recipe default when the project requires status checks on the PR head → the agent commits
  the record (owner, 2026-12-15); DD9

### Design Decisions

The owner's answers of 2026-12-15 settle DD1's leg plan (no hands-on leg), DD6's location and
travel path, DD8's command and the `dbug init` change. The rest are the Flight Director's
resolutions within `docs/interface.md` ("Results and training: two flows") and the Flight 2
debrief, revised after two Architect design reviews (flight log, Flight Director Notes, cycles 1
and 2).

**DD1. Four legs, no hands-on session.**
- Leg 1 restructures `engine.py`, with no behaviour change.
- Leg 2 builds the record format and the library: types, read, write, the merging of attempts,
  and `[results] dir`.
- Leg 3 builds the JUnit import, the id mapping and `dbug record`.
- Leg 4 builds `dbug tag`, the `dbug init` change and the CI recipe, and brings the docs up to
  date.

The owner declined a hands-on leg, so the recipe's GitHub Actions example is checked by review
and by CLI tests of the commands it runs, not on a real GitHub repository (see Verification).
- Rationale:
  - Leg 1 is a refactor with a byte-identical-output gate, reviewed apart from new behaviour.
  - Legs 2 and 3 split at a real risk boundary (design review, cycle 2). Leg 2 is the
    hard-to-reverse contract. Leg 3 is untrusted input and fixture-driven mapping, and carries
    its own divert condition.
  - The interface between Legs 2 and 3 is a plain list of executions, one per JUnit testcase:
    (classname, name, file, outcome, duration).
  - Leg 4 is the triage workflow on top of a settled format.
- Order:
  - Legs 2 and 3 depend on nothing from Leg 1: they use `discover.discover` and `config`, not
    `engine`. If Leg 1 stalls, they may go first.
  - Leg 4 depends on Leg 2 only (`tag` edits records). Its `dbug init` change and its docs come
    after Leg 3.
- Trade-off: the recipe is not exercised in real CI in this flight; the first real use may find
  friction.

**DD2. `engine.py` is split by stage, and notes become structured (Leg 1, no output change).**
- `engine.py` (948 lines; `search` 181, `_semantic_pass` 93, `_refresh_vectors` 84) becomes a
  thin module keeping the public entry points (`search`, `index`, `status`, `model_pin`,
  `SearchResult`). The shared dataclasses (`_Prepared`, `_Sem`, `_Refreshed`, `VectorState`) go
  in one types module, so stage modules do not import each other in circles. Stages: preparing
  the run (config, discovery, scope), refreshing (keyword entries and vectors within the
  budget), the semantic pass with the background hook (`_bg_request`, `_background`, used by
  `search` and `status`), and rendering (the JSON and the notes). Leg 1 names the modules and
  states a size target for each.
- Shared helpers that are not query stages (`_resolve_config`, `_config_name`) go in the
  preparing module, not `engine.py`; `results.py` (Legs 2–3) uses `config.load(config.locate(...))`
  directly and depends on no `engine` helper.
- New modules call their dependencies by attribute (`git.read_blobs`, `semantic.chunk`), never
  `from ... import name`, so tests that patch module objects keep working.
- A note becomes data: a code, its parameters, and its slot; prose comes from one table of
  templates. Notes are built in 29 places today, and `search`, `index` and `status` each assemble
  them in their own order. Leg 1's design first writes the per-command order matrix, then uses one
  ordered slot list if the three orders merge without conflict, and one list per command if not.
  Every existing note keeps its exact text and position.
- No JSON change: the codes are not exposed in this flight (exposing them later would be an
  additive key under DD4).
- Riders on the same surface: the two repeated `except (NotAvailableOffline, GitError)`
  fallbacks (`engine.py:316`, `:383`) become one helper; the broad
  `except (OSError, ValueError, RuntimeError)` around model load (`engine.py:367`) gets a comment
  saying why it is broad.
- Test patch targets. Tests patch `engine` attributes that the split moves. Some are only safe by
  luck: `tests/test_background.py` — `monkeypatch.setattr(engine, "_bg_request", boom)` asserts
  that nothing was touched, so if the moved code looks the name up elsewhere the test passes
  without testing anything. Others: `engine.READ_BATCH`, `engine._refresh_vectors`,
  `engine.COLD_KEYWORD_SECONDS` (`tests/test_semantic.py`, `tests/test_query.py`), and direct
  calls to `engine._units`, `engine._refresh`, `engine._load_model`. Leg 1 retargets every patch
  to the module that now defines the name. Where a patch's effect is not already asserted by a
  count or a note, Leg 1 adds a check that it fired. For each moved patch target, Leg 1 makes the
  target raise in its new module once, to confirm the test fails. Re-exports from `engine.py` are
  not relied on for patch targets.
- The gate: the existing tests pass with no assertion weakened (imports and patch targets may
  move), and the output is byte-identical before and after for a fixed set of queries that
  covers every note template. The set covers:
  - vector states `none`, `partial`, `complete` and `stale` (the tiny test model is seeded and
    deterministic);
  - an unwritable cache, no expensive entry, unmatched globs, keyword-only, and both shapes;
  - each background state, produced through the library with a stub hook, as
    `tests/test_background.py` does, and compared on `to_dict()`.

  How the comparison runs:
  - The "before" side runs from the pre-split commit exported with `git archive` into the
    scratchpad, with a fixed `DOODLEBUG_CACHE` copied per run.
  - Timings and temporary paths are normalized.
  - Leg 1 proves the gate can fail by changing one template and seeing a diff. A check confirms
    that every template appears in some captured output.
  - Nothing from the comparison is committed (no golden files).
- Bound check (DD10): the refresh stays O(budget), independent of the backlog; its existing
  test stays.
- Rationale: Flight 2's debrief: every feature added a position-sensitive note and a test
  update; this flight and the next add more.
- Trade-off: a refactor with no user-visible gain, and churn in the hottest file; the
  byte-identical gate is what makes it safe.

**DD3. A record is one JSON file per CI run, schema `doodlebug.record/1`.**
One file holds one run's results for one commit, across its attempts. Top level:
- `schema`: `"doodlebug.record/1"`; `created_by`: the doodlebug version that created it (never
  rewritten).
- `key`: exactly one of `{"pr": <int>}` or `{"branch": "<name>"}` (the interface doc: keyed by
  PR or branch, never by commit alone).
- `run`: `{"id": "<CI run id>", "url": <http(s) URL without userinfo, or null>}`, given by the
  operator.
- `commit`: the commit whose code was tested and that a branch contains (on a GitHub pull
  request, the PR head, `pull_request.head.sha`, not the synthetic merge commit).
  - `--commit` gives it (default `HEAD`). It is resolved with `rev-parse --verify <rev>^{commit}`
    and stored as the full 40 or 64 hex id; a tag is peeled to its commit, and a tree is refused.
  - `commit` must be present locally: `record` fails (exit 2) otherwise, with a hint to fetch it
    (the recipe uses `fetch-depth: 0`).
- `tested_commit`: what actually ran when it differs (GitHub's merge commit), or null; resolved
  the same way.
- `tree`: `commit`'s tree.
- `target`: the branch name as given, or null.
- `base`: the merge base of `commit` and the first of `target` or `origin/<target>` that
  resolves (a CI checkout has only the remote branch). It is null, with a note, when neither
  resolves. `git.py` gains a `merge_base` function.
- Library-built records may leave `tree` and `base` null (DD7).
- `created`: UTC time of the first write.
- `attempts`: one entry per attempt, in order. Each has `n` (the CI attempt number:
  `--attempt N`, default the next number), `source` (`"junit"` or `"library"`), the input file
  names (base names only, never runner paths), a digest of the inputs, and counts (cases,
  passed, failed, errors, skipped, unmapped, truncated). A library-built attempt may leave counts
  null.
- `tests`: one entry per testcase identity that failed or errored on any execution in any
  attempt, sorted. The identity is the raw JUnit (`classname`, `name`, `file`), kept in each
  entry; `id` is derived from it and never part of the match. Fields:
  - `id`: the test id (DD5), or null;
  - `case`: the JUnit test name, capped in length;
  - `class`: the JUnit classname or null, capped in length;
  - `expensive`: from the config, or null when unmapped;
  - `outcomes`: every execution in order, attempt by attempt. Within an attempt, earlier runs
    come first: for Surefire and nextest, `flaky*` children (failed runs) come before the
    final pass, and the testcase's own `failure`/`error` comes before its `rerun*` children.
    Values are `"failed"`, `"error"`, `"passed"` and `"skipped"`;
  - `duration`: seconds, summed and rounded to ms, or null;
  - `tag`: `"unknown"` until triage;
  - `reason`: null or one line;
  - `verified`: see DD8;
  - `broken_by`: null or a commit;
  - `file`: the raw JUnit `file` (testcase or suite attribute), or null. `class` and `case`
    are the raw classname and name.
- **Executions.** Each `<testcase>` element is one execution, in document order, and so are its
  `flaky*` and `rerun*` children. A runner that writes one testcase per retry therefore records
  its retries. Two parametrised cases with the same identity are indistinguishable from a retry;
  this is documented as a limitation.
- **Attempts merge.**
  - `dbug record` with the key and run id of an existing file must have the same `commit`
    (otherwise it fails). It refuses a file of a higher major schema (DD4).
  - Every execution in the new input is matched to existing entries by identity, passing ones
    included, and its outcome is appended. A failing identity new to the file adds an entry.
  - An entry keeps the `id` it was first given, even if a config edit would map it differently
    now.
  - So a CI re-run that passes a test that failed before gives that entry `["failed",
    "passed"]`.
  - An attempt whose `n` is already present is a no-op if its digest matches, and an error if
    not.
- **Known limits, documented.**
  - Passes are kept only for identities already in the file. A case that passed in attempt 1 and
    failed in attempt 2 reads `["failed"]`.
  - A green attempt 1 followed by a failing attempt 2 gives a file whose first attempt is `n: 2`.
  - `outcomes` begin at the first attempt in which the case failed.
- **A green first run writes nothing.** When no file exists and every case passed on its first
  execution, no file is written (`"written": false`, with a note). Green runs teach nothing and
  would add a commit per run. This rule never stops an attempt from being added to an existing
  file.
- **Not recorded:** passing tests (they are only counted, except as appended outcomes above),
  failure messages and output. Failure text can carry paths, tokens or secrets, and records are
  committed to the project; the agent's one-line `reason` is the only free text.
- **Entry cap.** At most 500 entries per record. This is a format rule, not a setting: a broken
  build can fail thousands of cases, and the file is committed. Cases beyond the cap are counted
  in the attempt's `truncated` and noted; they keep the order the parser met them in.
- **Serialization is deterministic:**
  - fixed key order, with unknown keys after the known ones, sorted;
  - two-space indent, UTF-8, a final newline;
  - tests sorted.

  So a tag change is a one-line diff.
- **Data placement.** Labels never go into the cache; `record` and `tag` never open it. The query
  path does not read `.doodlebug/results/`: no test glob matches it unless an operator's globs
  name `*.json` there.
- Rationale: the interface doc's design, made concrete; the Flight 2 debrief's requirements
  (owner path ids, base commit and tree, own schema id); the review's findings on commits and
  re-runs.
- Trade-off: without the passing tests, a record cannot show a test passing on another commit;
  flaky verification stays within one run's attempts (DD8).

- *Revised in Leg 2's design (2026-12-15), the decision text above kept as planned:*
  - an entry's `outcomes` are grouped by attempt (`[{"attempt": n, "results": [...]}]`), so a
    flake within one run can be told from one across runs;
  - `tested_commit` sits on each attempt, not at the top level;
  - `base` tries `origin/<target>` before `<target>`, and is null with a note on a shallow
    clone;
  - attempts must be recorded in order;
  - a repeated input (same digest) is a no-op;
  - counts gain `flaky`;
  - a file-level identity (`class` and `case` null, `file` set) is allowed, for library-built
    records.

  See `legs/02-record-format.md`.

**DD4. Compatibility rule, for `doodlebug.record/1` and `doodlebug.query/1`.**
Within a schema's major version:
- keys may be added, optional, at any level; readers ignore keys they do not know;
- an existing key never changes its meaning, type or rendering, and is never removed;
- an enumerated field never gains a value (`tag`, `outcomes`, `index.vectors`, `background`
  states).

Anything else bumps the number. doodlebug reads every record version it has written. `dbug tag`
refuses a record of a higher major version. Within the same major it keeps keys it does not know,
at every level (top, `attempts`, `tests` entries), placed after the known keys in sorted order.
The rule is written into `docs/interface.md` for both schemas. `query/1`'s H2 rendering change
(Flight 2) is recorded there as the last change made before the rule. An older doodlebug rejects
a `doodlebug.toml` with a `[results]` table, which is the config's own existing strictness; the
interface doc says so.
- Rationale: records are written by CI and read by later versions, months apart (Flight 2
  debrief). Fixed enums keep an older reader's `verified` computation right.
- Trade-off: mistakes in `record/1` are kept or cost a version bump; hence Leg 2's design review.

**DD5. JUnit in, test ids out.**
- **Parsing.** The standard library's `xml.etree.ElementTree`, read incrementally (`iterparse`,
  clearing elements, since real files carry large `system-out`); no new dependency (the core has
  none). JUnit is untrusted CI output:
  - a document type declaration is refused, detected by expat's `StartDoctypeDeclHandler`, not
    by a byte search, which a comment or UTF-16 would defeat;
  - the number of input files, the size of each file and the nesting depth are capped (Leg 3
    sets the caps);
  - nothing in the input is executed, or used as a path outside the repository.

  (ElementTree never loads external entities; expat 2.6.3 here also limits entity expansion.)
- **Formats covered by tests:** pytest (`xunit2`, the default, with no `file` attribute, and
  `xunit1` with it), Playwright's JUnit reporter, jest-junit (with and without
  `addFileAttribute`), cargo-nextest, and Surefire. Small static XML fixtures under `tests/`,
  each noting its source: a runner's public documentation or test suite, or pytest run once by
  hand. They are inputs, not expected outputs, so the no-golden-files rule does not apply, and
  no test runs a runner.
- **One mapping rule, by unique suffix.**
  - Once per call, an index is built of the discovered tests and their members (a sibling
    maps to its owner: `foo.rs`, never `foo.stderr`). It is keyed by repository-relative path
    and by path without extension, and by every suffix of those at a `/` boundary.
  - Candidate strings, in order:
    - the case's `file`;
    - the suite's `file` or `filepath`;
    - the suite's `name`;
    - the `classname` with a Playwright-style `[project] › ` prefix and ` › ` title parts
      removed;
    - dotted names (pytest `tests.e2e.test_login.TestX`, Java `com.acme.LoginIT`) tried as
      slash paths, dropping trailing parts one at a time.
  - Each candidate is normalized to POSIX form. Its own suffixes at a `/` boundary are then
    tried, longest first, against the index. The first that matches exactly one test maps the
    case. An absolute runner path (`/home/runner/work/r/r/tests/a.spec.ts`) therefore maps
    through its repository-relative tail.
  - A candidate whose only matches are ambiguous stays null and is counted.
  - A candidate with a `..` segment is never matched: it is the only form that "leaves the
    repository".
  - This handles Playwright's `testDir`-relative paths, a pytest root below the repository root,
    Java's source roots and absolute runner paths, without a setting.
  - The index is a set of dictionaries, built once: O(cases + tests × path depth), with no scan
    per case.
- **What may not map, by design.** jest-junit without `addFileAttribute: "true"`, since its
  default output names no file; the recipe says to set it. cargo-nextest unit tests in
  `src/*.rs`, whose binary ids name no file; integration tests under `tests/` map when their
  name is unique.
- **In-run retries.** Whether Playwright's JUnit reporter writes one testcase per retry, as the
  second review believes, or only the final result, as the first believed, is checked against
  the fixture in Leg 3. Either way DD3's execution rule records what is there. Jest shows no
  in-run retries; its flakes show only across CI attempts (DD3). An absolute-path fixture and a
  retry fixture are among Leg 3's inputs.
- **Discovery happens at `commit`'s tree,** through `discover.discover(repo, config, rev=commit)`,
  never the working tree. A CI job's checkout holds downloaded artifacts and installed
  dependencies as untracked files. `discover` reads trees only, never blobs, so a partial clone
  works (verified in review: `discover.py:_Rev` uses `git.resolve_tree` and `git.diff_tree`).
  - `results.py` does not import `engine`, and `record` does not touch the cache.
  - The config is loaded with `config.load(config.locate(...))`. It is read from the working tree
    as for every command, never from the `--rev` tree: a commit is mapped with today's globs,
    and the docs say so.
  - `record` with `--out` still needs the config for mapping.
- **A config with no `[[tests]]`** (as `dbug init` leaves it) does not fail: every case is
  unmapped, with a note.
- **Low mapping rate.** The output reports mapped and unmapped counts. When under half the cases
  map, a note warns: often a wrong checkout, or jest-junit without file attributes.
- **`case` is filled** from JUnit's `name` (Flight 2 debrief: decide whether `case` is ever
  filled). It costs nothing, and per-case ranking, later, needs it. Ranking stays per file.
- Rationale: test ids must match the ranker's so that a record is a label for a ranking; the
  review showed the first rules missed most runners.
- Trade-off: no operator-configurable mapping in this flight; a project whose runner names
  nothing file-like gets null ids until a rule or setting is added.

- *Revised in Leg 3's design (2026-12-15), from real samples, the decision text above kept as
  planned:*
  - **pytest-rerunfailures** writes each retry as a separate bare `<testcase>`. A repeated
    testcase within one testsuite is therefore read as a retry, and its earlier occurrences
    count as failures.
  - **Playwright's default JUnit output hides retries.** The recipe sets `includeRetries: true`
    (and `addFileAttribute`).
  - **The reader** uses `pyexpat` handlers rather than `iterparse`.
  - **Go's JUnit output** stays unmapped by design: it is per package.

  See `legs/03-junit-import.md`.

**DD6. Results live in `.doodlebug/results/`, travel in the PR's branch, and `dbug init`
creates the directory.**
- **Default directory:** `.doodlebug/results/` at the working tree's root.
  - `[results] dir` in `doodlebug.toml` moves it. It is relative to the root and must stay inside
    it after symlinks resolve; it may not be or contain `.git`, and a bare repository has no
    default.
  - `config.py` accepts the new `[results]` table (its allowed-key list) and adds the field last,
    with a default.
  - `--out DIR` overrides both for one call and may point anywhere, a CI artifact directory for
    example.
- **File name:** `{key}-{run id}.json`, the key as `pr-123` or `branch-<name>`.
  - Key and run id are made safe for file names (`[A-Za-z0-9._-]`, length-capped). When that
    changes anything, a short hash of the raw value is appended, so `feature/a` and `feature-a`
    never share a file. The raw key is inside the file.
  - Unique per run, so records from parallel branches never touch the same file and merges are
    unions.
- **One writer per file.** `dbug record` is called once per run id at a time; the recipe does
  that. Writes are atomic: a uniquely named temp file in the same directory, `os.replace`, and
  the temp file removed on error. Two machines adding attempts to the same file produce an
  ordinary git conflict; accepted.
- **Travel.** Records are committed in the PR's own branch and reach `main` with the squash
  merge (owner, 2026-12-15). Nothing needs write access to `main`. An abandoned PR's records
  never reach `main`; accepted. After a squash merge and branch deletion, a PR head stays
  reachable on GitHub as `refs/pull/N/head`; the docs say so for replays.
- **Linking a record to its merge commit.** The record file is added in the squash commit itself,
  so `git log --diff-filter=A -- <file>` finds the merge commit for any key. The PR number in the
  subject ("(#123)") is a second link. The docs give both.
- **Label leakage.** `.doodlebug/results/` rides in the squash commit's diff, so anything that
  uses that diff as input must exclude the directory. The docs say so, and Flight 4's benchmark
  must do it.
- **`dbug init`** writes `doodlebug.toml` if it is missing, and creates `.doodlebug/results/`
  with a short `README.md` if that is missing. The README says what the files are, that tags are
  edited with `dbug tag`, and that the files are safe to commit. `init` fails only when both
  already exist.
  - Its JSON keeps `path` and `written` for the config, and adds `results: {"path": ...,
    "created": true|false}`.
  - `dbug record` creates the directory if needed.
- doodlebug's own repository ignores `.doodlebug/` (its data rule in `CLAUDE.md`); that is
  doodlebug's own repository, not a project it serves, and does not change.
- Rationale: the owner's choice; a directory on `main` with no extra machinery, and the triage
  happens where the agent works.
- Trade-off: `dbug init` gains a second job. `tests/test_query.py::test_init_prints_an_example_and_writes_it_commented_out`
  expects an error on the second `init`; Leg 4 changes it, recording why, and adds the matrix
  (neither exists, config only, directory only, both).

**DD7. One module and one library call for records; JUnit is one way in.**
A `doodlebug.results` module holds:
- the record types;
- `read` (it validates, and accepts every version written);
- `write` (atomic, deterministic);
- building or extending a record from JUnit files;
- tagging.

A caller with other data builds a record from the types and writes it; its attempts say
`"source": "library"`. Flight 4's cases come from parsed CI logs: PR, target, head, merge base,
failing test paths, no per-attempt counts, maybe no durations. The minimum entry is
`outcomes: ["failed"]` with null `duration`. Flight 4 sets the `run.id` convention for
log-mined records.

`record` and `tag` never load the model, never import the `semantic` extra, and never open the
cache. `results.py` never imports `engine`; the CLI process does, since `cli.py` imports it at
module level, and that is harmless because `semantic` imports torch lazily. Leg 2 writes the
serializer and a read-then-write round trip first, with unknown keys at every level, since
Leg 4's `tag` depends on it.
- Rationale: Flight 4 needs records without JUnit; a library call serves it without a second
  file format to support. The research cases' fields (checked in
  `eval/cases/real-ci/*.cases.json`: `pr`, `base`, `sha`, `mb`, failing test paths) all have a
  place in DD3.
- Trade-off: none known.

**DD8. `dbug tag` for triage; flaky verification; naming the breaking commit.**
- `dbug tag RECORD TEST --as real|flaky|broken_base|infra|unknown [--reason TEXT]
  [--case NAME] [--class NAME] [--broken-by COMMIT]`.
  - `TEST` matches entries' `id`. Without `--case`, every entry of that id is tagged.
  - For an unmapped entry, `TEST` is `-` and `--case` (with `--class` when needed) picks it.
  - A selection that matches nothing, or more than one unmapped entry, fails and lists the
    candidates.
  - `reason` is one line, capped in length.
  - It prints the updated entries as JSON, rewrites the file atomically, and keeps unknown keys
    (DD4).
  - `RECORD` is a plain file path; `tag` needs no config or repository.
  - Since `id` is derived, `--case` and `--class` select among entries by their raw identity.
- **States.**
  - `--broken-by` is accepted only with `--as real`.
  - Re-tagging away from `real` clears `broken_by`.
  - `--as unknown` clears `reason` and `broken_by`.
  - `broken_by` is checked for form (40 or 64 hex) only; the commit need not be local.
- **`verified`** is derived: true when the tag is `flaky` and the entry's `outcomes` hold both a
  failure and a pass, which are on the same commit by construction (DD3). It is false for a
  `flaky` claim without that, and null for other tags.
  - `record` and `tag` recompute it on every write.
  - The docs tell readers to recompute it from `tag` and `outcomes` rather than trust it.
  - The rule uses only keys and values that `/1` defines, so an older doodlebug computes it the
    same way.
  - It is reachable through in-run retries (pytest-rerunfailures, nextest, Surefire) and through
    CI re-runs merged as attempts (any runner).
- **A failure first seen on `main`** is fixed through a branch (the interface doc). The fix
  branch's agent records the failing run, with `--key` set to the fix PR and the JUnit from
  `main`'s run. It then tags the failure `real --broken-by <commit>`.
- Rationale: the owner's choice of a validating command; the interface doc's tag set and
  verification rule.
- Trade-off: a rerun in a different CI run, rather than an attempt of the same run, cannot
  verify a flake, because records do not list passing tests (DD3).

- *Revised in Leg 4's design (2026-12-15), the decision text above kept as planned:*
  - `dbug tag` also takes `--file`, since identity is (`class`, `case`, `file`);
  - a tag change without `--reason` clears the reason;
  - `--as unknown` rejects `--reason` and `--broken-by` rather than clearing them;
  - errors carry the candidate list in a structured `detail`.

  See `legs/04-triage-and-recipe.md`.

**DD9. The CI recipe: GitHub Actions, records committed to the PR branch.**
`docs/ci-recipe.md` keeps to the interface doc's rule: doodlebug writes files only, and the
operator's CI stores and commits them.

The parts every variant shares:
- The expensive-test job uploads its JUnit files as an artifact on success or failure
  (`if: always()`).
- A final job (`needs:` that job, `if: always()`) downloads them (`actions/download-artifact`
  with `merge-multiple`) and runs `dbug record` once, with all the files:
  `--key pr:<number> --run-id <run id> --attempt <run attempt> --commit <PR head sha>
  --target <base branch>`, with `fetch-depth: 0`.
- Sharded jobs pass all their files to the one call.
- Never `pull_request_target`.
- `git add` only `*.json` under the results directory.

Who commits the record:
- **(a) The agent commits it.** The final job uploads the record, or the JUnit, as an artifact.
  The agent downloads it, runs `dbug record` and `dbug tag` locally, and commits the record with
  its next push (usually the fix). That push runs the checks normally. Nothing in CI needs write
  access.
- **(b) CI commits it.** The final job commits to the PR branch with the workflow token
  (`permissions: contents: write`). Pushes made with that token start no workflow run, so there
  is no loop, but the record commit becomes the PR head with no checks on it. With branch
  protection requiring checks, the PR is blocked until the next push. The push must tolerate a
  moved head: fetch, rebase, retry a few times. Fork PRs cannot be pushed to.

The recipe also covers:
- failures on `main` (DD8);
- jest-junit's `addFileAttribute` (DD5);
- excluding `.doodlebug/results/` from diffs used as training or benchmark input (DD6).

(a) is the default and comes first in the recipe (owner, 2026-12-15): it needs no write token,
works for forks, and leaves no unchecked head; the agent triages anyway. (b) is documented with
its trade-off.
- Trade-off: one CI system documented; others follow the same steps.

**DD10. Docs and the bound check.**
`docs/interface.md`'s "Results and training" section and its open questions are rewritten as
built, with DD4's rule; the README and `CLAUDE.md` gain `record`, `tag`, `[results]` and the
init change. Per the Flight 2 debrief, each leg's design review checks that every budgeted or
input-sized loop states its bound:
- Leg 1 keeps the refresh O(budget), independent of the backlog (its existing test stays).
- Leg 2's merge is O(entries + executions), by dictionary on identity.
- Leg 2's output is capped at 500 entries.
- Leg 3's parsing is O(input) under the file and size caps.
- Leg 3's mapping is O(cases × path depth + tests × path depth).

### Prerequisites

- [x] Flight 2 merged to `main` (PR #1, 2026-12-15); `flight/03-results-and-record` branched
  from it.
- [x] Python 3.13.12 with expat 2.6.3 in the project environment (checked 2026-12-15).
- [x] Sample JUnit for pytest (xunit1 and xunit2), Playwright, jest-junit (with and without file
  attributes), cargo-nextest and Surefire (flaky and rerun elements), from public documentation
  or test suites ahead of time (network allowed before the run), each with its source. Leg 3's
  design sources them and checks DD5's mapping rule against them before the rule is frozen.
- [x] The research's real-CI cases exist locally (`eval/cases/real-ci/{grafana,discourse,nextjs}.cases.json`,
  gitignored) for DD7's premise check; read, not modified.
- [x] Fast suite baseline: 139 tests, about 29–31 s (Flight 2 debrief and squawk turnaround).

### Pre-Flight Checklist

- [x] All open questions resolved
- [x] Design decisions documented
- [x] Prerequisites verified (JUnit samples are sourced in Leg 3's design)
- [x] Validation approach defined
- [x] Legs defined

---

## In-Flight

### Technical Approach

- **Leg 1:**
  - Write the per-command note-order matrix.
  - Move code out of `engine.py` into a types module and stage modules; shared config helpers go
    to the preparing module.
  - Introduce the note type, the template table and the slot order, and route every existing
    note through them.
  - Retarget test patches and add the fired-checks.
  - Fold in the two riders.
  - Capture the output for DD2's query set from the pre-split commit (scratchpad), and diff
    after.
- **Leg 2:**
  - `src/doodlebug/results.py`: types; `read` (validates, refuses a higher major); atomic,
    deterministic `write`; a round trip with unknown keys at every level.
  - Merging a list of executions into a record, by identity, with attempts, digests and the
    500-entry cap.
  - `verified` computed on write.
  - `git.merge_base`, and commit resolution to a full id.
  - `[results] dir` in `config.py`.
  - The grafana library read-back.
  - Tests in `tests/test_results.py`.
- **Leg 3:**
  - The JUnit reader in `results.py` (or a `junit.py` beside it): `iterparse`, the doctype
    refusal and the caps, producing executions.
  - The suffix index and mapping over `discover.discover` at `commit`.
  - Static fixtures under `tests/`.
  - `dbug record JUNIT... --key pr:N|branch:NAME --run-id ID [--attempt N] [--url URL]
    [--commit REV] [--tested-commit REV] [--target BRANCH] [--out DIR] [--repo] [--config]`
    in `cli.py`, under the CLI's offline guard.
- **Leg 4:**
  - Tagging in `results.py`, and `dbug tag` in `cli.py`.
  - `dbug init` creates the results directory (`scaffold.py`, the init branch in `cli.py`); the
    annotated example gains a commented `[results]` table.
  - `docs/ci-recipe.md`, `docs/interface.md`, the README and `CLAUDE.md`.
- **Tests stay fast:**
  - JUnit parsing is in-process.
  - `record` and `tag` are tested through `cli.main([...])` in-process, with at most one
    subprocess test per new command.
  - One test shows `record` and `tag` work with the `semantic` extra blocked in `sys.modules`.

### Checkpoints

- [x] Leg 1: output byte-identical for DD2's query set, the gate shown able to fail, every
  template covered; every existing test passes with no assertion weakened; each moved patch
  target shown to bite; `engine.py` keeps only entry points.
- [x] Leg 2:
  - A record round-trips byte-identically, unknown keys included.
  - A second attempt appends outcomes (a re-run pass makes `["failed", "passed"]`).
  - A repeated attempt is a no-op; a conflicting one fails.
  - A green first run writes nothing.
  - The entry cap holds.
  - A record built from the library for one research case (grafana) reads back equal.
- [x] Leg 3:
  - DD5's rule is checked against every fixture before it is frozen, absolute paths and retries
    included.
  - `dbug record` writes a valid `record/1` file from each fixture, with ids mapped as DD5 says
    and unmapped cases kept.
  - The DOCTYPE refusal and the caps hold.
  - A config with no `[[tests]]` gives every case unmapped, with a note.
- [x] Leg 4: `dbug tag` tags, enforces the `broken_by` and `unknown` states, recomputes
  `verified`, keeps unknown keys at every level, refuses a newer major; `dbug init` creates the
  results directory (four-state matrix); the recipe and docs describe what was built.

### Adaptation Criteria

**Divert if**:
- Leg 1's byte-identical gate cannot be met without changing a note's text or order: stop and
  ask the owner before accepting any output change.
- DD5's suffix rule leaves Playwright's sample (the main expensive-test runner) unmapped: the
  owner decides between a configurable mapping in this flight or `id: null` for that runner.
- Leg 2's design review finds the `record/1` fields insufficient for Flight 4's replay or for the
  trainer's labels: revise DD3 before code, with the owner if the interface doc's design changes.

**Acceptable variations**:
- Module names and the exact split in Leg 1; a slot list per command instead of one.
- Field names in DD3 before Leg 2 lands (after that, DD4 applies).
- The caps (input files, file size, depth, entries, string lengths, reason, file name).
- `dbug tag`'s argument spelling.
- The JUnit reader in its own module.

### Legs

> **Note:** These are tentative suggestions, not commitments. Legs are planned and created one at
> a time as the flight progresses. This list will evolve based on discoveries during
> implementation.

- [x] `engine-split` - Split `engine.py` by stage and make notes structured, with byte-identical
  output, no test assertion weakened and every moved patch target shown to bite; the two riders
  (DD2). Risk tier: high (touches every query path; the refresh bound must survive).
- [x] `record-format` - `doodlebug.record/1` and `doodlebug.results`: types, read, atomic and
  deterministic write, round trip, merging executions into attempts, `verified`, the entry cap,
  commit resolution and `git.merge_base`, `[results] dir`, the grafana library read-back
  (DD3, DD4, DD6, DD7). Risk tier: high (a new external contract).
- [x] `junit-import` - The JUnit reader (untrusted input: doctype refusal, `iterparse`, caps),
  the suffix-index mapping at `commit`, the static fixtures, and `dbug record` (DD5). Risk tier:
  high (untrusted input; a divert condition on Playwright mapping).
- [x] `triage-and-recipe` - `dbug tag`, the `broken_by` and `unknown` states, `dbug init`
  creating the results directory, `docs/ci-recipe.md` (the agent commits by default), and the
  docs (DD6, DD8–DD10). Risk tier: medium (it changes `init`'s tested behaviour; additive
  otherwise).

---

## Post-Flight

### Completion Checklist
- [x] All legs completed
- [x] Code merged (PR #2, squash-merged as `b03646c`, 2026-12-16)
- [x] Tests passing
- [x] Documentation updated (`docs/interface.md` results section and compatibility rule,
  `docs/ci-recipe.md`, README, `CLAUDE.md`)

### Verification

- `uv run pytest` and `uv run ruff check . && uv run ruff format --check .` pass; the fast suite
  stays near its 29–31 s baseline.
- Leg 1: the before/after diff for DD2's query set is empty, and the deliberate one-template
  change showed a diff (both recorded in the flight log with the query list).
- In a temporary repository with a config (Legs 3–4):
  - `dbug init` creates `doodlebug.toml` and `.doodlebug/results/`.
  - `dbug record` on each fixture writes a file that `doodlebug.results.read` accepts, with
    mapped ids equal to the discovered test ids.
  - A second attempt with a passing re-run gives `["failed", "passed"]`, and `dbug tag ... --as
    flaky` then shows `verified: true`.
  - `dbug tag` changes only the tagged lines.
  - `git status` shows only the new results file.
- The recipe's `dbug` command lines use the same flags as the CLI tests; the workflow YAML
  parses. Not run on GitHub (DD1).
- A record built with the library from one research grafana case reads back equal and names the
  case's PR, head, merge base and failing tests.
