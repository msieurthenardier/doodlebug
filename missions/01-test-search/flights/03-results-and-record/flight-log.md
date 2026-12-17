# Flight Log: Results and record

**Flight**: [Results and record](flight.md)

## Summary

Planned 2026-12-15 on `flight/03-results-and-record`, branched from `main` after Flight 2's PR #1
merged. Two design reviews; approved by the owner and marked `ready` on 2026-12-15. Not
yet started.

---

## Reconnaissance Report

Source: the Flight 2 debrief (`../02-index-and-query/flight-debrief.md`: Technical, Key
Learnings, Recommendations, Action Items), walked against `main` at `b454aa6` on 2026-12-15.
Presented to the owner before design; the owner put the `engine.py` split in this flight as
Leg 1.

| Item | Classification | Evidence | Recommendation |
|------|----------------|----------|----------------|
| Split `engine.py`; structured notes (Recommendation 2) | confirmed-live | `src/doodlebug/engine.py` 948 lines; notes built by hand in 29 places (first counted as 19; recounted after the design review) (`notes.append` and list concatenation in `search`, `index`, `status`, `_semantic_pass`) | Leg 1 (DD2) |
| Single-source `DOODLEBUG_CONFIG` resolution | already-satisfied | squawk 0001; `src/doodlebug/config.py:explicit_path` — "the one place that choice is made"; no `DOODLEBUG_CONFIG` read in `engine.py` | retired |
| Repeated `except (NotAvailableOffline, GitError)` fallback | partially-satisfied | 2 sites remain (`engine.py:316`, `:383`), the debrief counted 4 | Leg 1 rider (DD2) |
| Broad exception tuple around model load has no comment | confirmed-live | `engine.py:367` — `except (OSError, ValueError, RuntimeError) as exc:` | Leg 1 rider (DD2) |
| `CLAUDE.md` wording on starting processes | already-satisfied | squawk 0003; `CLAUDE.md` — "Apart from git (`git.py`), the package starts a process only in `background.py`…" | retired |
| Record schema id, compatibility rule, id mapping (Recommendation 5) | confirmed-live | no `record` code; `docs/interface.md` open questions list the results schema | Legs 2–3 (DD3–DD5) |
| Results name the group's owner path; JUnit case → file; is `case` filled | confirmed-live | `src/doodlebug/discover.py:FoundTest` — id is the owner's path, members follow | Leg 2 (DD5) |
| Labels never in the cache; carry base commit and tree | confirmed-live (design) | — | DD3, DD7 |
| "Every budgeted loop states its bound" as a design-review check (Recommendation 3) | confirmed-live (process) | — | DD10; each leg's design review |
| Cache eviction; `NONCODE_SEG` `spec`; binary-file rule; refresh budget sweep; query shape | confirmed-live, out of scope | `keyword.py` `NONCODE_SEG`; no eviction in `cache.py` | Flight 4 (debrief Action Items) |
| Cache provisioning for Flights 4 and 5 (Recommendation 4) | confirmed-live, out of scope | — | Flights 4 and 5 planning |
| Tighten the 10 s criterion | needs-human-recheck | mission debrief's call | mission debrief |

Finding during recon: the research's real-CI failures (`eval/cases/real-ci/*.cases.json`) were
mined from parsed GitHub Actions logs, not JUnit XML. For Flight 4 to express them as records,
`record` needs a way in besides JUnit: DD7's library call.

---

## Leg Progress

### Leg 1: engine-split
**Status**: landed (awaiting the flight-wide review and commit)
**Started**: 2026-12-15
**Completed**: 2026-12-15

**Changes Made**
- `src/doodlebug/pipeline/` (new, internal; `doodlebug/__init__.py` does not export it):
  `text.py` (leaf: `_json_text`, `_term_label`, `_r`, names unchanged), `notes.py` (the `Note`
  value, the `TEMPLATES` table of code -> (slot, template), `render`, and the shared builders),
  `state.py` (`Prepared`, `Sem`, `Refreshed`, `VectorState`, `BackgroundHook`), `prepare.py`
  (`_resolve_config`, `_config_name`, `_prepare`, `SCOPES`, `SHAPES`, the two argument checks,
  `prepared_notes`), `refresh.py` (`_refresh`, `_refresh_vectors` and its two helpers, `_units`,
  `_has_vectors`, `_load_model`, `_read_disk`, `_blob_id`, `read_blobs_or_empty`, the constants),
  `vectors.py` (`_vector_state`, `_count`, `_bg_request`, `_background`, `_status_background`,
  `_semantic_pass` and its `_none_branch`, `_partial_notes`, `_score`), `rank.py`
  (`keyword_stage` -> `KeywordStage`, `fuse` -> `Fused`), `render.py` (`_id`, `_reason`,
  `_passages`, `_cache_info`, `PASSAGE_CAP`, `PASSAGE_CHARS`, `search_notes`, `_rows`,
  `_query_info`, `search_data`).
- `engine.py`: 948 -> 246 lines; keeps `SearchResult`, `search`, `index` (with a private
  `_index_vectors`), `status`, `model_pin`, `COLD_KEYWORD_SECONDS`. Every stage is called through
  its module.
- Notes are data: 24 codes in one table; no note string is built in a command or stage function.
  `_load_model` returns `(model, Note | None)`.
- Riders: `read_blobs_or_empty` replaces the two `except (NotAvailableOffline, GitError)`
  fallbacks (the refresh loop and `_passages`); the broad `except (OSError, ValueError,
  RuntimeError)` in `_load_model` has a comment on what each family covers.
- Bound kept: `_refresh_vectors` is split into `_read_chunks` (read a unit's bytes and chunk them)
  and `_encode_store` (encode, store, return the chunk count). Every budget, `stop`, `blob_limit`,
  `reread_done` and `too_big` check, and the `rate`/`work` updates, stay in the loop, in the same
  order; the `clock()` call count is unchanged.
- Tests: retargeted (list below) and one test added. `CLAUDE.md`: one paragraph on the pipeline.

**Baselines (before any code moved, at `4b9740e`)**
- Fast suite: 140 passed (72 + 68 dots); three runs 30.20 s, 26.53 s, 26.27 s; median 26.53 s.
- Slow suite: 2 passed, not skipped (the real model is cached).
- Ruff: `check` clean, `format --check` clean (65 files).
- Before-side gate captures: `git archive 4b9740e src` into the scratchpad; 14 case files, run
  twice, byte-identical to each other (the driver is deterministic).

**Order matrix** (confirmed against the code; the design review's slot list stands)
- `search`: `sem.notes` (availability, load failure, no tokens, none-state, then the early
  background notes) -> cache -> `sem.after_notes` (partial, late background, shape-b) -> skip
  (tests/siblings, vanished, odd paths) -> nothing-matched or unmatched terms -> unmatched globs
  -> no expensive entry -> cold -> passage cap.
- `index`: availability | "nowhere to save" (background mode, degraded, before the load) | load
  failure | "nowhere to save" (model loaded, degraded; exclusive with the first) -> cache -> skip
  -> unmatched globs -> no expensive entry.
- `status`: availability -> skip -> unmatched globs -> no expensive entry.
- One merged slot list reproduces all three. Slots: 1 availability, load failure, no tokens,
  none-state; 2 background early; 3 nowhere to save; 4 cache; 5 partial; 6 background late; 7
  shape-b; 8 the three skip notes; 9 nothing matched or unmatched terms; 10 unmatched globs; 11 no
  expensive entry; 12 cold; 13 passage cap.

**Slot decision**: the design review's list, with one numbering change: its slot 10 ("unmatched
globs, then no expensive entry") is two slots here (10, 11) rather than one slot relying on
emission order, because `_prepare` emits the no-expensive note before the globs note exists and a
stable sort would otherwise reverse them. The order is unchanged. The background notes are four
codes (`background_note_early/late`, `background_cooling_early/late`); early and late render with
the same template. The none-state notes are two codes (`no_vectors`, `rebuild_other`) with a
`building` parameter. `Sem.after_notes` is gone: one `notes` list, ordered by slot.

**Gate**
- Driver: `/tmp/claude-1000/s/311121325945/scratchpad/gate_driver.py` (a pytest module run with
  `-p tests.conftest`; nothing committed), 14 cases, one JSON file each, timing fields
  (`refresh_seconds`, `keyword_seconds`, `vector_seconds`, `seconds`) normalized to 0. Run per
  side in its own process, `TZ=UTC`, fixed absolute paths for repository, config and cache, the
  repository restored from one seeded copy per case (fixed commit dates), the tiny model's hub
  built once per process. The before side runs with `PYTHONPATH=<repo>:<scratch>/before/src`
  and asserts `doodlebug.__file__` is under it.
- Query set: keyword-only (free text, more than 10 unmatched terms with a literal over 40
  characters, nothing matched, diff `--shape a`, compact, no query, budget, `--all`); the states
  `none`, `partial` (new test, refresh budget 0, a budget too small so the "too large" suffix
  shows, default budget embedding), `complete`, built-by-another-model (the `vec_done` key
  rewrite); each background state (started, running, cooling_down with and without `until`,
  none, unsupported) in the `none` branch and the `partial` branch, plus the config switch and
  the switch off; load failure (`ImportError`, `OSError`, `ValueError`, `RuntimeError`), model
  unavailable (patched and a real empty hub), no tokens (free text, `--shape b`, diff); read-only
  cache and `DOODLEBUG_CACHE` under a regular file, for query, CLI, `index`, `index` in
  background mode and `status`; no expensive entry, unmatched globs, odd paths, vanished files,
  skipped missing blobs (`--rev HEAD`), cold keyword, passage cap (55 tests, budget 50, 51, 100%,
  compact); three co-occurrence cases (cache read-only, partial, late background, skip,
  unmatched terms, unmatched globs, cold, cap; the nothing-matched variant; the shape-b variant);
  `index` keyword-only, full, repeated, background mode; `status` with and without the model, a
  cache, skipped blobs and an unmatched glob. Library `to_dict()` and the CLI in process
  (`cli.main`, stdout and stderr captured, return code) for search, index and status.
- Result: after side vs before side, `diff -r` on the 14 case files: **byte-identical**
  (checked three times, once more after the sabotage runs).
- Deliberate failure: `keyword index was cold` -> `COLD` in `notes.py`: `diff -r` reported
  differences in `co_occur.json`, `cold_keyword.json` and `skipped_blobs.json`; reverted
  (`grep COLD` finds nothing) and the gate was byte-identical again.
- Template coverage: the after-side driver wraps `notes.render` and records codes: **24 of 24**
  codes in the table appear in at least one captured output; none missing, none unknown.

**Patch targets** (one-off sabotage in the new module, the named test, reverted)
- `refresh._refresh_vectors` raising `RuntimeError`: `test_refresh_budget_starts_a_blob_only_if_its_estimate_fits`
  fails; the direct-call test `test_refresh_stops_and_skips_units_done_elsewhere` fails too (the
  runs used `-x`, so only the first failure of each run was seen; the other wrappers were not
  individually confirmed).
- `refresh._units`, `refresh._refresh`, `refresh._load_model` each raising: the direct-call test
  `test_refresh_stops_and_skips_units_done_elsewhere` fails.
- `git.read_blobs` raising `RuntimeError` (not caught by the fallback) and `semantic.chunk`
  raising: `test_a_spent_refresh_budget_stops_all_reads_and_chunking` fails (the counting
  wrappers call the real function).
- `refresh.READ_BATCH = 0`: the same test fails, but in its setup (`engine.index` runs before the
  patch), so it shows nothing about reach. A better control: the loop reads a literal `16` instead
  of the global: the test fails on its assertion (`assert 2 == 3`), so the patch reaches the global
  where it is read.
- `vectors._bg_request`: its patch replaces it, so raising does not show reach. Control: make
  `_background` call a saved original instead of the module global. The existing "off means
  untouched" test still PASSES (the known vacuous case); the new fired-check test fails ("the
  hook ran"), so it bites.
- `vectors._status_background` raising: fails the new fired-check test (it calls `engine.status`);
  `tests/test_cli.py` alone does not call `status` and passed.
- `engine.COLD_KEYWORD_SECONDS` stays in `engine.py` (not moved); the gate's cold cases cover it.

**Tests diff** (`git diff 4b9740e -- tests/`: 2 files, 33 insertions, 17 deletions; no assertion
removed or loosened)
- `tests/test_background.py`: `+from doodlebug.pipeline import refresh, vectors`;
  `engine._bg_request` -> `vectors._bg_request` (patch target, line 255); `engine._units` ->
  `refresh._units`; `engine._refresh(` -> `refresh._refresh(`; `engine._load_model` ->
  `refresh._load_model`; two `engine._refresh_vectors(` -> `refresh._refresh_vectors(` (the direct
  calls); one test added, `test_the_bg_request_patch_target_is_where_background_looks_it_up`
  (patch `vectors._bg_request` with a recorder, switch on: reached once by `search` and once by
  `status`).
- `tests/test_semantic.py`: `from doodlebug import engine, git, keyword, semantic` (adds `git`);
  `+from doodlebug.pipeline import refresh`; three `real = engine._refresh_vectors` ->
  `refresh._refresh_vectors`; three `monkeypatch.setattr(engine, "_refresh_vectors", ...)` ->
  `refresh`; `engine.git.read_blobs, engine.semantic.chunk` -> `git.read_blobs, semantic.chunk`;
  `setattr(engine.git, "read_blobs"` -> `setattr(git, "read_blobs"`; `setattr(engine.semantic,
  "chunk"` -> `setattr(semantic, "chunk"`; `setattr(engine, "READ_BATCH", 2)` ->
  `setattr(refresh, "READ_BATCH", 2)`.
- `tests/test_query.py`: unchanged (`COLD_KEYWORD_SECONDS` keeps its target).

**Sizes** (`end_lineno - lineno + 1`, docstring included): `engine.py` 246 lines, longest
function `search` 50; `notes.py` 179 (longest 10); `prepare.py` 112 (`_prepare` 46); `rank.py` 78
(25); `refresh.py` 198 (`_refresh_vectors` 72); `render.py` 221 (`search_data` 48); `state.py` 68;
`text.py` 24; `vectors.py` 170 (`_semantic_pass` 55); `__init__.py` 13. All modules under 350
lines, no function over 80. No `pipeline` module imports `torch`, `transformers` or `numpy`; the
subprocess `sys.modules` test passes.

**Timing and checks after**: fast suite 141 passed (the added test), three runs 28.16 s, 27.20 s,
28.79 s, median 28.16 s: **+6.1%** over the 26.53 s baseline (within the 10% limit; run-to-run
spread is about 10%). `--durations=10`: the top test is
`test_cli_index_status_query_offline_with_empty_stderr` at 5.58 s, then
`test_real_detached_build_completes` 3.16 s and `test_speed.py::test_summary_cells_and_n` 2.22 s,
the same tests as expected; no new slow test. Slow suite: 2 passed, not skipped. Ruff: check and
format clean.

**Notes**
- Deviations from the leg text, none touching output: (1) `_read_chunks` returns `(t0, chunks)`
  rather than only the chunks, because `t0` (the one `clock()` call between the read and the
  chunking) feeds the `too_big` test in the loop and cannot move without changing the call
  count; (2) the slot-10 split above; (3) `render.py` also holds `search_notes` (the collector),
  since `notes.py` may not import the dataclasses that import it; the shared `prepared_notes`
  lives in `prepare.py`; (4) the helpers `_json_text`, `_term_label` and `_r` kept their
  underscore names.
- No output change was needed: no [BLOCKED:output-change].
- Sabotage runs used `-x`, so each report names the first failing test; the temporary edits were
  restored from backups and the tree verified with `git status`.
- Nothing from the gate is in the repository: driver, captures, archive and sabotage scripts are
  in the scratchpad.

---

### Leg 2: record-format
**Status**: landed (awaiting the flight-wide review and commit)
**Started**: 2026-12-15
**Completed**: 2026-12-15

**Changes Made**
- `src/doodlebug/results.py` (new): the types `Execution` (with `suite`), `Counts`, `Run`,
  `Attempt`, `Outcome`, `Entry`, `Record`, `AttemptResult`, each with an `extra` mapping (not
  `Execution`); `read`, `loads`, `dumps`, `write`, `validate` (the one validator `read` and
  `dumps` share), `to_json`/`from_json`, `parse_key`, `file_name`, `new_record`, `add_attempt`,
  `verified`, `select`, `results_dir`, `record_run`.
- `git.py`: `resolve_commit`, `merge_base`, `is_shallow`, `tree_of` (an alias of `resolve_tree`)
  and `git_dir`. `config.py`: `[results] dir` (syntax checks in `parse`) and
  `Config.results_dir`, last. `versions.py`: `RECORD_SCHEMA`. `errors.py`: `RecordError`.
- Tests: `tests/test_results.py` (new, 84 tests, about 1.5 s) and two `[results]` rows in
  `tests/test_config.py`.

**Verification**
- `uv run pytest -m "not slow"`: all pass; ruff check and format are clean.
- `results.py` imports none of `engine`, `pipeline`, `semantic` or `cache` (an `ast` test), and a
  `python -I` subprocess shows `torch`, `numpy` and `transformers` are not loaded.
- Grafana read-back (scratch script in the scratchpad, the case file opened read-only, nothing
  written into the repository): the first case (`pr` 134268, `sha`, `mb`, `base`, run id
  `37486364486`, `run_url`, `created` from `mb_date` in UTC) has one test path. The library-built
  record has one entry, and was written, read back equal and re-serialized byte-identically. It is
  1,238 bytes.
- Performance: 20,000 executions into a record of 500 entries (both the truncation and the retry
  path) finish far inside the 20x-of-2,000 and 2 s bounds (the whole test takes about 0.1 s).

**Deviations and choices** (none changes an acceptance criterion)
- Reader and writer structure: `Counts`, `Run` and `Outcome` are small frozen dataclasses, and
  `Entry`'s class field is `class_` (JSON key `class`). `Entry` has no `verified` field: it is
  derived on every `dumps`, and a stored value is only checked to be a boolean or null.
- `AttemptResult` carries `status` (`added`, `noop`, `capped`), `failing`, `cases` and `notes`;
  the green-first-run and empty-input notes belong to `record_run`, which knows whether a file
  exists.
- `record_run` takes `config` (a `Config`) or `config_path`. With neither and no `out`, it loads
  through `config.load(config.locate(repo, config_path))`; with `out` and no config it uses the
  default `Config()`. It also takes `created` (for mined runs), and `notes`.
- `target` is validated and cleaned in `record_run` and `new_record`; with no target, `base` is
  null and no note is added.
- A `run.url` over 2,000 characters is cut with `…` like other strings, as the criteria say; it
  is still a valid URL, if a useless one.
- The read-side size cap is 32 MiB and duplicate JSON keys are refused (both beyond the criteria,
  for DD10).
- `base` is resolved via `refs/remotes/origin/<target>` then `refs/heads/<target>`; if the
  merge base is None (no shared history) the note says so.
- Counts passed to `add_attempt` as an override are used verbatim (`results_dropped` and
  `truncated` computed from this attempt are not merged into them); the notes still report both.
- An execution with neither a name nor a file is a `ValueError` (it has no identity).

---

### Leg 3: junit-import
**Status**: landed (awaiting the flight-wide review and commit)
**Started**: 2026-12-15
**Completed**: 2026-12-15

**Changes Made**
- `src/doodlebug/junit.py` (new): `read(paths, stdin=None) -> Report(executions, files, digest,
  notes)`. A `pyexpat` streaming reader with no tree and no text; attributes cut to 1,000
  characters in the handler; `StartDoctypeDeclHandler`, `EntityDeclHandler` and
  `ExternalEntityRefHandler` refuse; 1 MiB chunks and `SetReparseDeferralEnabled(True)`; caps (500
  files, 256 MiB each, 1 GiB in all counted as bytes read, depth 64, 250,000 executions) and every
  error is a `UsageError` naming the file; paths deduplicated by real path; `-` once; the digest as
  defined in the leg; DD3 child order; the suite-counter retry gate; the notes.
- `src/doodlebug/mapping.py` (new): `build_index(discovery)`, `map_execution(index, execution)`,
  `classify` (the same plus the ambiguity flag) and `lazy_mapper(repo, config, commit)`, which
  discovers at the `--commit` tree on its first call and counts ambiguous identities.
- `src/doodlebug/cli.py`: `dbug record` (summary plus top-level `mapped`, `unmapped`,
  `ambiguous`; the low-rate note is appended last, only when `written` is true).
- `tests/fixtures/junit/` (16 hand-written files, plus pytest's own captured rerunfailures file
  with hostname and timestamp scrubbed), `tests/test_junit.py` (54 tests, about 1 s without the
  subprocess test), and mapper tests appended to `tests/test_results.py`.
- `CLAUDE.md`: a short paragraph on `record`, `junit.py` and `mapping.py`.

**Verification**
- `uv run pytest -m "not slow"`: all pass; `ruff check` and `ruff format --check` are clean.
- No `ElementTree`, `fromstring`, `XMLParser`, `iterparse` or `minidom` in `junit.py` (a test
  reads the source for them).
- Hostile inputs generated in the tests: DOCTYPE after a comment, after a processing instruction,
  in UTF-16, with an external id; a UTF-16 BOM across a chunk boundary; one 32 MiB CDATA section
  (0.3 to 0.6 s) and 200,000 empty siblings (about 0.12 s), each at 2x the input in at most 3x
  the time; 50,000 test cases read and mapped against 5,000 discovered tests (well under 5 s, within
  20x of the 5,000-case time).
- The subprocess test (`python -I`, `cli.main(["record", ...])`) shows exit 0, the record
  written, no `torch`, `numpy` or `transformers` loaded, and the cache directory never created.
- Sample run in the scratchpad (`/tmp/claude-1000/s/311121325945/scratchpad/rec-repo`, a temporary
  repository whose `doodlebug.toml` names `tests/e2e/*.py`, `tests/*.spec.js`, `tests/*.spec.ts`,
  `crates/*/tests/*.rs` with `basic.rs` in two crates, `src/test/java/**/*.java`, `**/*_test.go`;
  `dbug record FILE --key pr:1 --run-id r-NAME --out ...rec-out`, one call per sample, in a
  temporary repository). Counts are mapped / unmapped / ambiguous (ambiguous is null when no
  attempt was written):

  | sample | mapped | unmapped | ambiguous | written |
  |---|---|---|---|---|
  | pytest-xunit2 | 7 | 0 | 0 | yes |
  | pytest-xunit1 | 7 | 0 | 0 | yes |
  | pytest-rerunfailures | 2 | 0 | 0 | yes |
  | playwright-junit (`tests/login.spec.js`) | 5 | 0 | 0 | yes |
  | nextest-fixture-project | 3 | 0 | 0 | yes (`crates/fixture-project/tests/basic.rs`, through the crate variant, with `basic.rs` in two crates) |
  | nextest-setup-script (`@setup-script:...`) | 0 | 1 | null | no (green) |
  | surefire-basic | 1 | 0 | 0 | yes |
  | surefire-flaky | 2 | 0 | 0 | yes |
  | surefire-rerunFailure-docs-snippet (`classname=".."`) | 0 | 1 | 0 | yes |
  | gotestsum-report | 0 | 60 | 0 | yes (low-rate note) |
  | gotestsum-tc-attributes | 0 | 1 | null | no (green) |
  | jest-junit-readme-default | 0 | 1 | null | no (green) |
  | jest-junit-readme-classname-title-templates | 0 | 1 | null | no (green) |

  Outcomes recorded for the retry samples: pytest-rerunfailures `test_flaky` = failed, passed
  and `test_always` = failed, failed, failed; nextest `test_failure_assert` = failed, failed,
  failed and `test_flaky_mod_4` = failed, failed, failed, passed; surefire-flaky `testFlaky` =
  failed, failed, failed, error, passed.
- Playwright maps under the rules (the divert condition does not fire): default retries leave one
  testcase per test; `includeRetries` (hand-written from the source) gives
  `flaky` = failed, passed and `always` = failed, failed.

**Deviations and choices**
- "Green input never runs discovery" (clarification) is not met for a first run with all-green
  input: Leg 2's `add_attempt` calls the mapper for every new identity (passes too) to produce
  `counts.unmapped`, so discovery runs once, lazily. No-ops, no-config, config without
  `[[tests]]` and empty input never run it. Changing `add_attempt` would reopen Leg 2.
- `mapped`, `unmapped` and `ambiguous` are top-level keys of the summary (`unmapped` repeats
  `counts.unmapped`). `mapped` is null for a capped (library-style) attempt.
- `mapping.classify` is added next to `map_execution` (same result plus an ambiguity flag) so the
  closure can count ambiguous identities with the specified two-value `map_execution`.
- The `crate/tests/name` variant needs at least 2 segments (its 1-segment form equals the whole
  name's, which is allowed for exactly 2 parts).
- The retry gate counts every testcase directly inside the suite, nameless ones too.
- The reader accepts any root element (a lone `testcase` as in the Surefire docs snippet is read
  as an orphan); an HTML file therefore gives zero cases, not an error.
- A bare repository with no `--config` is treated as "no doodlebug.toml".
- Error text for a size cap says "is over the limit of N MiB per file" / "N GiB in all".
- Playwright's `tests/login.spec.js` sample was mapped against a temporary repository that
  contains that path; the spec's `tests/example.spec.ts` is in the config too.

---

### Leg 4: triage-and-recipe
**Status**: landed (awaiting the flight-wide review and commit)
**Started**: 2026-12-15
**Completed**: 2026-12-15

**Changes Made**
- `errors.py`: `DoodlebugError(message="", *, detail=None)` stores a flat `detail` dict; `cli.main`
  prints `{**exc.detail, "error": str(exc)}`. `git.is_ignored(repo, path)` (`git check-ignore`
  with `ok=(0, 1)`, no `--no-index`; true when it prints the path).
- `results.py`: `tag(rec, test, *, as_, reason, broken_by, class_, case, file, notes)` returning
  `(record, entries)`; the public `entry_to_json` (was `_entry_to_json`, no second serializer);
  public `ANY` (the sentinel, `_ANY` kept as an alias).
- `cli.py`: `dbug tag` (no `_common`; `--case=`/`--class`/`--file` default to the sentinel and `""`
  becomes None; one flaky note counting unverified tags); the module docstring lists `record` and
  `tag`; `init` now calls `scaffold.init`.
- `scaffold.py`: `results_path`, the results README template, `init(repo)`: all `ConfigError`
  checks first (both files present, non-directory at `.doodlebug` or `.doodlebug/results`, a
  symlink resolving outside the root), then the config, then the README (`open("x")`; a lost race
  is `created: false`); notes for a different `[results] dir`, an unreadable config, and an ignored
  README path.
- Docs: `docs/ci-recipe.md` (new), `docs/interface.md` (results section rebuilt with `record`,
  `tag`, format with a json example, compatibility, where files live; two Open-questions bullets
  removed; "Settled in Flight 3"), `README.md`, `CLAUDE.md`.
- Tests: `tests/test_tag.py` (14), `tests/test_docs.py` (4), three `tag`/`is_ignored` tests in
  `tests/test_results.py`, and in `tests/test_query.py` the updated init test plus a 6-row matrix,
  a refuse-before-write test, a `[results] dir` note test and an ignored-path test (two patterns).

**Verification**
- Targeted run (`test_results`, `test_query`, `test_tag`, `test_docs`): all pass. `ruff check` and
  `ruff format --check`: clean. Full `uv run pytest -q` (slow tests included): all pass, 33.7 s.
- Fast suite, three runs: 32.85 s, 33.47 s, 35.04 s; median 33.47 s, +18.9% over the 28.16 s of
  Leg 1's landing. Investigated: the slowest tests are not new (`test_semantic` 5.5 s,
  `test_background` 2.9 s, `test_speed` 2.3 s, the Leg 3 scaling test 2.2 s). Leg 4's own tests
  (tag, docs, init, about 35 tests, 9 of them with a subprocess) run in a few seconds in all;
  the rest of the rise is Legs 2 and 3 (about 140 tests) and machine noise. Reported, not hidden.
- YAML check (`/tmp/claude-1000/s/311121325945/scratchpad/yamlcheck.py`, PyYAML, extracts each
  `yaml` fence, parses it, fails on a `${{` in any `run:`): `checked 2 yaml blocks, 0 problems`.
- Consumer-name grep over added lines of `docs/interface.md`, `README.md` and `src/`, and over
  all of `docs/ci-recipe.md` (the-one, a private consumer, grafana, discourse, nextjs, next.js): no
  match (`rc=1`).
- End-to-end in `.../scratchpad/e4b` (a temporary git repository): `dbug init` (written, results
  created, two notes); `[[tests]]` added for `tests/e2e/*.py`; `dbug record` on the captured
  pytest-rerunfailures sample: `written True, mapped 2, unmapped 0`. Then:
  - `tag ... --case test_flaky --as flaky --reason "retry passed"`: `verified True`, no notes;
  - `tag ... --case test_always --as flaky`: `verified False`, note "1 flaky tags are claimed, not
    verified: no pass after a failure in any attempt";
  - `tag ... --case test_always --as real --broken-by dddd...(40)`: tag `real`, reason cleared
    (tag changed), `broken_by` set, `verified` null;
  - `--as nope`: exit 2, JSON error on stdout, one stderr line.

**Deviations and choices**
- The ignore check passes no `-q` (the call needs stdout to tell 0 from 1 through `run`); it
  treats a non-empty output as "ignored". A `GitError` from it (git refuses a path beyond a
  symlinked directory) is swallowed in `init`: no note.
- A README path that exists but is not a file is a `ConfigError`.
- `init`'s "edit [[tests]]" note appears only when the config was written.
- The recipe's `tag`/`init` facts are checked by tests; the workflow YAML only by the parse check
  and by reading it against the leg's corrected GitHub Actions list (the header says so).
- `verified` (Leg 2) is true when an entry's results hold a pass and a failure anywhere across
  attempts, not necessarily in that order; the flaky note's wording (given by the leg) says "no
  pass after a failure". The doc text says "both a pass and a failure". The flight-wide review may
  want to align one of them.
- The init matrix has a sixth row (README without config) beyond the four the leg lists.

---

## Decisions

### Owner's planning answers (2026-12-15)
**Context**: Phase 3 and 4 of flight planning.
**Decision**: The `engine.py` split is Leg 1 of this flight. Results live in a directory on
`main`, `.doodlebug/`, placed there by onboarding. Records are committed in the PR's own branch
and land with the squash merge. Tags change through a validating `dbug` command. `dbug init`
creates the results directory. No hands-on leg.
**Impact**: DD1, DD2, DD6, DD8, DD9.

---

## Deviations

*(none yet)*

---

## Anomalies

*(none yet)*

---

## Flight Director Notes

- 2026-12-15: planning. Context read: mission, `docs/interface.md`, `docs/working-notes.md`, the
  Flight 2 debrief, `src/doodlebug/{engine,cli,config,discover,scaffold}.py`, the research's
  real-CI case files (read only). Recon above.
- 2026-12-15: design review, cycle 1 (Architect, Sonnet, crew file `flight-design.md`):
  **approve with changes**. Issues and how the spec answers them:
  - [high] `commit` unspecified; GitHub's `pull_request` checkout is a synthetic merge commit at
    depth 1 → DD3: `--commit` (the PR head), `tested_commit`, hard error when not local,
    `fetch-depth: 0` in the recipe, input base names only.
  - [high] a `GITHUB_TOKEN` push leaves the PR head without checks under branch protection →
    DD9: two variants with the trade-off stated; the default goes to the owner (recommended:
    the agent commits).
  - [high] the mapping rules miss Playwright, jest-junit, nextest and Surefire → DD5: one
    unique-suffix rule over an index built once; what stays unmapped by design is listed; the
    rule is checked against real samples in Leg 2 before it is frozen.
  - [high] re-run attempts undefined, so `verified: true` was nearly unreachable → DD3:
    attempts merge (outcomes appended, passes included), `--attempt N` with a digest for
    idempotency; "green writes nothing" applies only to a first run.
  - [medium] `engine._prepare` opens the cache and fails with no tests → DD5/DD7: `record` uses
    `discover.discover` at `commit`'s tree, never imports `engine`; no `[[tests]]` degrades to
    unmapped.
  - [medium] `config.py` rejects `[results]` → DD6: allowed-key list, field added last; `dir`
    validated after symlinks, no `.git`, bare repositories; `--out` may point anywhere.
  - [medium] lossy file-name sanitising, two writers → DD6: hash suffix when changed; one writer
    per run id; atomic same-directory temp file; git conflicts across machines accepted.
  - [medium] derived `verified`, enum growth, unknown keys at depth, the writer-version field,
    `broken_by` states → DD4 (no new enum values within a major; unknown keys kept at every
    level, ordered), DD3 (`created_by`, never rewritten), DD8 (state rules; readers recompute).
  - [medium] unbounded output and weak untrusted-input checks → DD3: 500-entry cap with
    `truncated`; DD5: `StartDoctypeDeclHandler`, `iterparse`, caps on files, size and depth;
    URL validated.
  - [medium] Leg 1 guards → DD2: types module; per-command note-order matrix; patch targets
    retargeted, fired-checks, each moved target made to raise once; gate normalized, run from a
    `git archive` of the pre-split commit, shown able to fail, template coverage checked;
    background states through the library with a stub hook.
  - [low] tag selection for unmapped entries, the init test, replay reachability
    (`refs/pull/N/head`), linking records to squash commits, label leakage through the squash
    diff, library-built records' nullable fields, low mapping-rate warning, test cost (static
    fixtures, in-process CLI) → DD3, DD5–DD8, Technical Approach.
  - [low] cryptography: none in this flight.
  Substantive changes, so a second review cycle follows.
- 2026-12-15: owner's answer on DD9: the agent commits the record by default (variant (a)); CI
  committing (b) is documented with its trade-off.
- 2026-12-15: design review, cycle 2 (Architect, Sonnet): **approve with changes**; cycle 1's
  issues judged adequately answered. Checked in code: `discover.discover` at a rev reads trees
  only (`_Rev` uses `git.resolve_tree`, `git.diff_tree`) and does not raise on zero `[[tests]]`;
  `record`/`tag` open no cache. New issues and answers:
  - [medium] absolute runner paths in JUnit `file` → DD5: candidate suffixes tried longest first;
    only a `..` segment counts as leaving the repository; an absolute-path fixture.
  - [medium] merge key and duplicate executions → DD3: identity is the raw (classname, name,
    file), kept in every entry; each `<testcase>` is one execution; parametrised duplicates are a
    documented limit; Playwright's per-retry output is checked against the fixture (DD5).
  - [medium] mapping changed between attempts → DD3: an entry keeps its first `id`.
  - [medium] `commit`/`target` resolution → DD3: `rev-parse --verify <rev>^{commit}`, full id
    stored; `target` stored as given; `base` from `target` or `origin/<target>`; `git.merge_base`.
  - [medium] Leg 2 too large → split at the contract boundary: `record-format` (contract,
    merge, library) and `junit-import` (untrusted input, mapping, `dbug record`); the
    interface is a list of executions; `triage-and-recipe` depends on `record-format` only.
    DD1 now has four legs.
  - [low] passes lost before a case's first failure; a file whose first attempt is `n: 2` → DD3
    "Known limits", documented.
  - [low] `init`'s JSON when only the directory is created → DD6: `results: {path, created}`.
  - Suggestions taken: `record` refuses a higher major; `tag` takes a plain path; `record --out`
    still needs the config; `_resolve_config`/`_config_name` move to the preparing module;
    "never imports engine" narrowed to `results.py`.
  The two-cycle limit is reached. The cycle-2 changes are targeted answers, with no new design
  direction, so no third review; each leg's own design review covers them again.
- 2026-12-15: execution started (`/mission-control:agentic-workflow flight 03 mission 01`); crew
  file `leg-execution.md` loaded (Developer and Reviewer on Sonnet); flight marked `in-flight`.
  Four legs; starting at Leg 1.
- 2026-12-15: Leg 1 `engine-split` designed (`legs/01-engine-split.md`). Risk tier: **high**:
  it touches every query path, moves names that tests patch, and must keep the refresh bound;
  design review follows.
- 2026-12-15: Leg 1 design review, cycle 1 (Developer, Sonnet): **approve with changes**.
  Citations confirmed. Answers folded into the leg:
  - [high] size targets had no plan → `rank.py` for the keyword stage; named split points for
    `search`, `_semantic_pass` and `_refresh_vectors` (checks stay in the loop); length measured
    with `ast`;
  - [high] patch lookup too narrow → every caller of a patched name looks it up through its
    module at call time (`refresh._refresh_vectors`, `vectors._bg_request`, `READ_BATCH` read in
    `refresh.py`); `_bg_request` and `_background` in one module;
  - [medium] incomplete patch-site list, no heavy imports in `pipeline`; sabotage defined
    (`RuntimeError`, `READ_BATCH = 0`);
  - [medium] the before-side recipe (plain `.pth`, so an earlier `sys.path` entry wins; separate
    processes; fixed paths);
  - [medium] recipes for each hard gate case (load failure, no tokens, shape-b with empty
    pieces, background early and late with the switch on, `TZ` for cooling-down);
  - [medium] timing → this leg's own median-of-three baseline;
  - [low] `state.py`, not `types.py`; one slot list confirmed (the background notes as two
    codes); `_load_model` returns `(model, Note | None)`; `nowhere to save` is one code with two
    exclusive sites.
  Substantive changes, so a second, narrower review follows.
- 2026-12-15: Leg 1 design review, cycle 2 (Developer, Sonnet): **approve with changes**; cycle
  1's answers confirmed against the code (size estimates: `search` about 65–75 lines after the
  extractions, `engine.py` near 300). Fixes applied:
  - [high] `_json_text` and `_term_label` needed by `refresh` and `notes` → a leaf `text.py`;
  - [medium] the `too_big` check sits inside the per-unit work → two helpers, the check and the
    rate update stay in the loop, and the `clock()` call count is unchanged;
  - [medium] driver gaps → the exact command (`PYTHONPATH`, `-p tests.conftest`, explicit file,
    `TZ=UTC` set before start), overriding the autouse cache paths, a tiny hub per process;
  - [low] the cold flag and `PASSAGE_CAP` passed to the notes helper; other `engine.` uses
    unchanged; `status` included in the lookup-through-module rule.
  The two-cycle limit is reached; the changes are targeted. Leg 1 marked `ready`
  ([HANDOFF:review-needed]); a Developer implements it.
- 2026-12-15: Leg 1 implementation spawned (Developer, Sonnet). While it runs, Leg 2
  `record-format` designed (`legs/02-record-format.md`), touching no file Leg 1 touches. Risk tier:
  **high**: a new external contract, hard to change under DD4. Its design review runs read-only
  in parallel; Leg 2 is implemented only after Leg 1 lands (one working tree).
- 2026-12-15: Leg 2 design review, cycle 1 (Developer, Sonnet): **approve with changes**. Two
  format-level points settled now because DD4 would lock them:
  - a library entry from a file path is (`class` null, `case` null, `file` path); empty strings
    become null;
  - `outcomes` grouped by attempt, so attempt boundaries survive.

  Also settled:
  - an omitted `n` with a repeated digest is a no-op; `n` below the maximum is refused;
  - a `flaky` count;
  - `tested_commit` per attempt;
  - input strings cleaned with `backslashreplace` at input;
  - bools rejected in int fields; NaN refused;
  - `verified` recomputed on every write;
  - a shallow clone gives `base` null with its own note; `origin/<target>` tried first;
  - `[results] dir` checks: resolved root, the git directory, `.`, NUL, rechecked after `mkdir`;
  - file names lowercased, a leading dot made safe, the hash appended after the cap;
  - the commit-resolution hint also on `NotAvailableOffline`;
  - the stored key and run id checked against the request;
  - growth caps: 100 attempts, 50 results per identity per attempt;
  - an import check that fits `doodlebug/__init__.py` importing `engine`;
  - a scaling-based bound test.

  Flight DD3 annotated with the revisions; the decision text is kept. Substantive changes, but
  they adopt the reviewer's own recommendations with no new direction; the flight-wide review
  will check the code. Leg 2 marked `ready`; it is implemented after Leg 1 lands.
- 2026-12-15: correction to the note above. The workflow asks for a second review after
  substantive changes, and since Leg 1 is still being implemented a read-only second cycle costs
  no time. Leg 2 design review, cycle 2 spawned; Leg 2 goes back to `ready` only after it.
- 2026-12-15: Leg 2 design review, cycle 2 (Developer, Sonnet): **approve with changes**; no
  contradiction found; git and config parts confirmed buildable. Clarifications added to the leg:
  - library counts are null, and `add_attempt` takes `tested_commit` and a counts override;
  - the mapper runs on every new identity;
  - every input string is cleaned and capped;
  - `dumps` validates;
  - the attempt-number precedence;
  - read-side invariants;
  - `target` validated, with refs resolved as `refs/remotes/origin/` then `refs/heads/`;
  - the split between syntactic and resolved `[results] dir` checks;
  - the `select` sentinel;
  - the cap on a green attempt gives a note, not an error.

  Two-cycle limit reached. Leg 2 `ready`; it waits for Leg 1 to land.
- 2026-12-15: JUnit samples collected (general-purpose agent, Sonnet) into the scratchpad
  (`junit-samples/`, `SOURCES.md`), not the repository:
  - pytest 8.4.2 and Playwright 1.66.0, captured locally;
  - nextest, Surefire and gotestsum, from repository fixtures at pinned commits;
  - jest-junit, from its docs only; the sandbox blocked a run.

  Findings:
  - pytest-rerunfailures writes each retry as a separate bare `<testcase>`, which the Flight
    Director confirmed by parsing the file;
  - Playwright hides retries unless `includeRetries` is on;
  - only some runners write `file`.

  Leg 3 `junit-import` designed (`legs/03-junit-import.md`); flight DD5 annotated. Risk tier:
  **high** (untrusted input; a divert condition on Playwright mapping). Its design review runs
  read-only while Leg 1 is still being implemented.
- 2026-12-15: Leg 3 design review, cycle 1 (Developer, Sonnet): **approve with changes**. Three
  issues were high.
  - **The retry rule** would invent failures for jest duplicate titles, Go `-count` and the
    single-suite layout of pytest xunit2. It now applies only when the suite's `tests` counter is
    below its testcase count, which is the signal the captured pytest-rerunfailures file shows.
  - **Short candidates could map to the wrong file.** Keys now have kinds: full keys for
    `file`, suite and classname; stem keys only for dotted names. A one-segment suffix may match
    only when nothing was dropped. Dotted names are skipped when they contain `/`, and lose at
    most two parts. nextest tries `crate/tests/name` first.
  - **Mapper and notes plumbing.** Leg 2 is amended before it is implemented: `Execution.suite`,
    `record_run(notes=...)`, the counts on a no-op, and the digest's exact bytes.

  Medium:
  - child order is document order, and `error` wins over `failure`;
  - expat errors also come as `LookupError` and `ValueError`;
  - feeding is 1 MiB chunks with reparse deferral, plus a linear-time CDATA test;
  - memory caps: 250,000 executions, attributes cut to 1,000 characters, bytes counted as read,
    inputs deduplicated;
  - a merge note for the same test in several suites (Playwright projects);
  - counts defined over distinct identities.

  Low:
  - the subprocess test follows `tests/test_semantic.py`;
  - the performance test takes the minimum of 3 runs, on a hand-made `Discovery`;
  - a missing config degrades to all-unmapped.

  The design questions were the Flight Director's to settle, and each took the reviewer's own
  recommendation. Substantive, so a cycle 2 review was spawned; Leg 1 is still being
  implemented.
- 2026-12-15: Leg 1 `[LAND:leg]` received.
  - The gate is byte-identical, and its deliberate failure was caught.
  - All 24 note codes appear in captured output.
  - The fast suite takes a median of 28.16 s against a 26.53 s baseline (+6.1%, within the
    10% allowance).
  - Size limits are met.
  - The deviations are recorded in the Leg 1 entry and leave the output unchanged:
    - slot 10 split into two;
    - `_read_chunks` returns `t0`;
    - where `search_notes` and `prepared_notes` live.
  - The sabotage ran with `-x`, so for some patch targets only the first failure was seen. The
    flight-wide review re-checks this.
  - The working tree holds no gate artifacts; the Flight Director checked `git status`.

  legs_completed = 1 of 4 (3 autonomous before Leg 4). Leg 2 implementation spawned (Developer,
  Sonnet). Leg 3 cycle-2 review still running read-only; Leg 3 is implemented only after Leg 2
  lands.
- 2026-12-15: Leg 3 design review, cycle 2 (Developer, Sonnet): **approve with changes**.
  - **Hand traces:** every sample maps as expected, and the negatives hold.
  - **Retry gate:** safe on every sample. It also fires on gotestsum `badmain` and on
    surefire-flaky, but has no effect there because those suites hold no duplicates.
  - **Clarifications added:**
    - the mapper lives in `mapping.py`;
    - the index is lazy, built on the mapper's first call at `commit`, so green input and no-ops
      never run discovery;
    - each dotted variant is its own candidate;
    - a character guard on dotted names keeps jest titles out;
    - one-segment matches are allowed only for 2-part names;
    - the merge note no longer claims a flake, since Leg 2's definition decides;
    - the low-rate note comes last, from the CLI;
    - known limits: flat pytest, some nextest binaries.

  Two-cycle limit reached; Leg 3 marked `ready`. It waits for Leg 2 to land.
- 2026-12-15: Leg 4 `triage-and-recipe` designed (`legs/04-triage-and-recipe.md`). Risk tier:
  **high**, not the flight's tentative medium: it changes `init`'s tested behaviour (an existing
  interface with a pinned test), and the recipe carries security guidance (no
  `pull_request_target`, no `${{ }}` in `run:`). When in doubt, tier high. Its design review is
  spawned read-only while Leg 2 is being implemented.
- 2026-12-15: Leg 4 design review, cycle 1 (Developer, Sonnet): **approve with changes**. Three
  issues were high, and all are fixed in the leg's "Revisions" section.
  - **The error path could not carry candidates.** `DoodlebugError` gains an additive `detail`,
    and `main` merges it into the JSON.
  - **argparse `choices`** would bypass the JSON error. `--as` is now checked in code.
  - **GitHub Actions artifact facts.**
    - The hidden `.doodlebug/` needs `include-hidden-files`.
    - Artifact names are unique per shard and attempt.
    - JUnit base names must be unique across shards.
    - The record job uses `!cancelled()` rather than `always()`.
    - Retention is short.

  Medium:
  - option (b): record in the merge checkout, push from a head checkout, concurrency group,
    per-job permissions, `head_ref` only through `env:`;
  - no `${{ }}` in `run:`, even in the example flags;
  - `init` warns when the results directory is gitignored (`git.is_ignored`);
  - a tag change without `--reason` clears the reason, and `--reason ""` is refused;
  - `init` writes the config first, then the README, and notes an existing config's different
    `[results] dir`.

  Low: the docs criteria are now mechanically checkable, with doc tests and a YAML check, and the
  consumer-name grep covers added lines only.

  Flight DD8 annotated (`--file`, reason clearing). The changes are substantive, so a cycle 2
  review was spawned; Leg 2 is still being implemented.
- 2026-12-15: Leg 2 `[LAND:leg]` received.
  - Tests: 84 in `tests/test_results.py` (about 1.5 s); the fast suite is green; ruff is clean.
  - The Leg 3 amendments are present: `Execution.suite`, and `record_run` with `notes` and
    `created`. The Flight Director checked this in `results.py`.
  - Grafana read-back: one case (PR 134268, one test path), 1,238 bytes, byte-identical on
    rewrite. N = 1, so it says nothing about large records.
  - Additions beyond the criteria, all within DD10:
    - a 32 MiB read cap;
    - duplicate JSON keys rejected;
    - `git.git_dir`.
  - Leg 4 will need a public entry-to-JSON function, `results._entry_to_json` exposed; this is
    noted for the Leg 4 spawn.

  legs_completed = 2 of 4. Leg 3 implementation spawned (Developer, Sonnet).
- 2026-12-15: Leg 4 design review, cycle 2 (Developer, Sonnet): **approve with changes**, no
  blockers. The option (b) facts were confirmed:
  - `fetch-depth: 0` makes the head sha resolvable;
  - `head_ref` is safe in `with:`;
  - the same-repo `if` works.

  Clarifications added:
  - the ignore check runs on the README path, since a directory-only pattern does not match a
    directory that does not exist yet (the reviewer verified this in a scratch repository);
  - `init` checks all its error conditions before writing anything;
  - `detail` is flat, with `error` last;
  - an omitted `--case` uses `select`'s sentinel, so it differs from `--case=`;
  - the exact text of the flaky note;
  - the false `actions: read` claim is dropped, and the recipe gains `persist-credentials: false`
    and separate record and commit jobs.

  Two-cycle limit reached; Leg 4 `ready`. It waits for Leg 3 to land.
- 2026-12-15: Leg 3 `[LAND:leg]` received.
  - **Tests:** 54 in `tests/test_junit.py` (about 1 s); the fast suite is green; ruff is clean.
  - **Playwright** maps under the rules, so the divert condition did not fire.
  - **Mapping** per sample is in the Leg 3 entry.
  - **Retry outcomes** match the leg for pytest-rerunfailures, nextest and surefire-flaky.

  Deviations, all accepted by the Flight Director:
  1. A green first run still runs discovery once, lazily, because Leg 2's `add_attempt` maps
     passing identities to compute `unmapped`. It writes nothing, and discovery reads trees only
     and takes well under a second on these sizes. Reopening Leg 2 for this is not worth it; the
     flight-wide review may comment.
  2. `mapped`, `unmapped` and `ambiguous` are top-level keys of the summary.
  3. `classify` was added next to `map_execution`.
  4. The `crate/tests/name` variant needs at least 2 segments.
  5. The retry gate counts nameless testcases too.
  6. A non-JUnit root (an HTML file) gives zero cases and the empty-input note rather than an
     error. The flight-wide Reviewer is asked to judge this one.
     Reversed by the flight review: a root other than `testsuites` or `testsuite` is now a
     `UsageError` ("<file>: not JUnit XML (root <name>)").
  7. A bare repository is treated as having no config.
  8. The size-cap error wording.

  legs_completed = 3 of 4. Leg 4 implementation spawned (Developer, Sonnet).
- 2026-12-15: Leg 4 `[LAND:leg]` received. All four legs have landed, uncommitted.
  - **Tests:** the full suite, slow tests included, passes (33.7 s); ruff is clean.
  - **The YAML check** covered 2 blocks with 0 problems; the consumer-name grep is clean.
  - **The scratchpad end-to-end run** behaves as specified.
  - **Fast-suite median** is 33.47 s against 28.16 s at Leg 1 (+18.9%). That is over the 10%
    informational line. Legs 2 to 4 added about 160 tests; the share each leg adds is not
    isolated. The flight-wide Reviewer is asked to find redundant or needlessly slow tests.
  - **Open:** Leg 2's `verified` (a pass and a failure in any order, as flight DD8 says) does not
    match the note text Leg 4 used ("no pass after a failure"). DD8 is the authority, so the note
    must follow it; this goes to the review and fix loop.

  legs_completed = 4 of 4. Phase 2d: flight-wide Reviewer spawned (Sonnet).
- 2026-12-15: Flight-wide review, cycle 1 (Reviewer, Sonnet): **changes requested**.
  - Blocking: `docs/interface.md`'s results subsections are duplicated (lines 274–414 and
    425–565).
  - Non-blocking:
    - the flaky note and some doc wording disagree with DD8;
    - a non-JUnit root should be a `UsageError` (recommended);
    - test cost: the 50k mapping-linearity test (about 2 s, wall-clock bounds), the CDATA size,
      and two of three subprocess tests that could run in process.
  - Checked and satisfactory: no public-key cryptography; `junit.py` safety and caps;
    `results.py` atomic writes and containment; `git.py` input handling; the core-import rule;
    Leg 1's patch targets (the spot-check closes the `-x` gap); the recipe's safety; no consumer
    names.

  Flight Director decisions:
  - all four items are to be fixed;
  - the non-JUnit root is to be refused, so an error page saved by CI can never look like a
    green run;
  - the flaky note follows DD8.

  Fix Developer spawned.

- 2026-12-15: Flight review fixes (Developer, Sonnet).
  - `docs/interface.md`: the duplicated block is deleted (one copy of each subsection);
    `tests/test_docs.py` asserts each of the five headings occurs exactly once.
  - The flaky note now reads "N flaky tags are claimed, not verified: no attempt recorded both a
    failure and a pass" (`cli.py`, `tests/test_tag.py`, Leg 4 spec); `docs/interface.md` and
    `docs/ci-recipe.md` follow DD8 (both a failure and a pass, in any order).
  - `junit.py` refuses a root other than `testsuites` or `testsuite` ("<file>: not JUnit XML
    (root <name>)", name cut at 40 chars). Valid JUnit with no cases still gives none. Tests added
    (html, svg, long name, empty suites); a line added to the recipe's runner settings. Leg 3
    deviation 6 is reversed. Existing tests that used `<a>` as a root were changed to
    `<testsuite>`.
  - Test cost: the mapping scaling test uses 2,000 and 20,000 cases (best of 3 and of 2, ratio
    < 20x, ceiling 5 s); the CDATA test uses 4 MiB and 8 MiB (same 2x size, <= 3x time shape);
    `test_bad_as_through_a_subprocess` now runs in process with capsys. Two subprocess tests
    remain (the end-to-end exit-code and stderr check, and the no-heavy-import and no-cache
    guarantee). No fixture case was dropped: the playwright and surefire variants each cover a
    distinct branch (file attribute, classname prefix, project name, absolute path; rerun
    children versus the gate), and they cost milliseconds.
  - Timings (fast suite, wall): 32.56 s, 34.01 s, 30.81 s; median 32.56 s (33.47 s after Leg 4,
    28.16 s after Leg 1). Full suite 31.94 s. The host's timing is noisy; ruff is clean.
- 2026-12-15: Flight-wide review, cycle 2 (Reviewer, Sonnet): **`[HANDOFF:confirmed]`**, with no
  issues. All four fixes were verified:
  - the duplicate block is gone, and a test checks that each heading appears once;
  - the flaky wording follows DD8 in the code, the docs and Leg 4;
  - a non-JUnit root is refused;
  - the tests changed for the root check still test the depth cap and malformed input.

  The full suite passes; ruff is clean.

  The fast-suite median is 32.56 s, against 28.16 s after Leg 1 and 33.47 s after Leg 4.
  Another set of runs came in at about 30.1 s, and the first review found the slowest tests
  predate this flight. Accepted for this flight, and recorded for the debrief to track.

  All legs marked `completed`; flight `landed`; Flight 3 checked off in the mission. One commit
  and a draft PR follow.

