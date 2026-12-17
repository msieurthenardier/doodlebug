# Leg: engine-split

**Status**: completed
**Flight**: [Results and record](../flight.md)

## Objective

Split `src/doodlebug/engine.py` into stage modules and make every note structured data (a code,
its parameters and a slot, rendered from one template table), with no change to any command's
output and no test assertion weakened.

## Context

- Flight DD2 (the design) and DD10 (the bound check). Flight 2 debrief, Recommendation 2: every
  feature added a position-sensitive note and a test update; Flight 3 and Flight 4 add more.
- This is a refactor. The gate is byte-identical output, proven able to fail.
- Legs 2–3 use `discover.discover` and `config` directly and depend on nothing here, except that
  `_resolve_config` and `_config_name` must not stay private to `engine.py` (DD2).
- No leg has run yet in this flight. The fast suite was 139 tests in about 29–31 s at the
  Flight 2 debrief; this leg measures its own baseline first (step 1). The slow suite is 2 tests
  and needs the real model in the local Hugging Face cache, which is present.
- Design review (Developer, cycle 1): approve with changes. Its answers are folded in below
  (flight log, Flight Director Notes).

## Inputs

- `src/doodlebug/engine.py` (948 lines) at `4b9740e` (the flight's planning commit; `src/` and
  `tests/` are unchanged since).
- All tests passing.
- The package is an editable install through a plain path in
  `.venv/lib/python*/site-packages/_editable_impl_doodlebug.pth` (no import hook), so a path
  earlier on `sys.path` wins.

## Outputs

- A new subpackage, `src/doodlebug/pipeline/`. The name is this leg's choice: the Developer may
  rename it for a reason recorded in the flight log. The package is internal;
  `doodlebug/__init__.py` does not export it. Its modules:
  - `text.py`: a leaf module with no `pipeline` imports, holding `_json_text`, `_term_label` and
    `_r`. `render`, `refresh` and `notes` all import from it.
  - `state.py`: the shared dataclasses `Prepared`, `Sem`, `Refreshed` and `VectorState`, plus the
    `BackgroundHook` alias. They may drop the leading underscore, since modules now share them.
    The module is not named `types.py`, which would shadow the standard library.
  - `prepare.py`: `_resolve_config`, `_config_name`, `_prepare` and `SCOPES`, plus the argument
    checks `_check_shape` and `_check_refresh_budget`.
  - `refresh.py`: the keyword refresh (`_refresh`), the vector refresh (`_refresh_vectors`, split
    as below), `_units`, `_has_vectors`, `_load_model`, `_read_disk`, `_blob_id`, the one
    git-fallback helper (`read_blobs_or_empty`), and the constants `STORE_BATCH`, `READ_BATCH` and
    `SEED_SECONDS_PER_CHUNK`.
  - `rank.py`: the keyword stage, today `search`'s body at `engine.py:658–678`, returning a small
    dataclass with `sp`, `final`, `contrib`, `matched`, `test_doc`, `s1`, `term_count`,
    `unmatched`, `nothing`, `ranked` and `keyword_seconds`. Also the semantic fusion step if it
    fits.
  - `vectors.py`: `_vector_state`, `_count`, `_semantic_pass` (split as below), `_bg_request`,
    `_background` and `_status_background`. `_bg_request` and `_background` sit in this one
    module.
  - `notes.py`: the note type, the template table, the slot order and the renderer.
  - `render.py`: the JSON helpers `_id`, `_reason`, `_passages`, `_cache_info`, `PASSAGE_CAP`
    and `PASSAGE_CHARS`, plus the per-test row builder
    and the assembly of the query JSON (`qinfo` and `data`).
- `src/doodlebug/engine.py` keeps `SearchResult`, `search`, `index`, `status`, `model_pin` and
  `COLD_KEYWORD_SECONDS`, as thin orchestration.
- Tests retargeted where they patch or call moved names (list under Acceptance Criteria), with
  the added fired-checks.
- Module docstrings describing each module. `CLAUDE.md` gets a sentence on where the query
  pipeline lives, since it names other modules' responsibilities.
- The flight log's Leg 1 entry: the baselines, the note-order matrix, the slot decision, the
  gate's query set and result, the deliberate-failure check, template coverage, and each moved
  patch target's check (the target made to raise in its new module, and the test failing).

## Acceptance Criteria

- [ ] **Baselines first.** Before moving code, the flight log records the fast suite's pass count
  and the median wall time of three runs, the slow suite's result, ruff's result and the
  before-side gate captures.
- [ ] **Order matrix, one slot list.** The flight log records, for `search`, `index` and
  `status`, the order in which each note can appear. It also confirms that one merged slot list
  reproduces all three. The design review derived that list:
  1. availability, load failure, no tokens, `none`-state notes;
  2. background notes (early);
  3. "nowhere to save" (index only);
  4. cache;
  5. partial;
  6. background notes (late);
  7. shape-b;
  8. the three skip notes;
  9. nothing matched, or unmatched terms;
  10. unmatched globs, then no expensive entry;
  11. cold keyword;
  12. passage cap.

  A slot belongs to a code. The background notes therefore get two codes, early and late, that
  render with the same template; the two never co-occur. Notes that share a slot keep their
  emission order (the sort is stable).
- [ ] **Notes are data.** Every note that `search`, `index` and `status` can emit is built as a
  note value (code and parameters) and rendered from one table of templates. No note string is
  assembled in a command or stage function. Three outside strings go in as parameters of their
  own codes, unchanged: `semantic.available()`'s two strings, `background.Info.note`
  (`UNSUPPORTED_NOTE`), and exception texts. `_load_model` returns `(model, Note | None)`; the
  tuple's shape is kept, and `tests/test_background.py`'s `model, _ = ..._load_model(cfg)` still
  works.
- [ ] **Byte-identical output.** For the gate's query set (Verification), the JSON is identical
  before and after once timing fields are normalized, the whole ordered `notes` list included.
  The comparison covers:
  - `search`, through the library's `to_dict()` and through the CLI in process (`cli.main([...])`
    with stdout captured);
  - `index`;
  - `status`.
- [ ] **The gate can fail.** Changing one template's text (temporarily, then reverted) makes the
  comparison report a difference; recorded in the flight log.
- [ ] **Template coverage.** Every code in the template table appears in at least one captured
  output of the gate. If a code cannot be reached from the driver, the flight log names it and
  the existing test that asserts its exact text. If no test asserts its text, this leg adds one.
- [ ] **No assertion weakened.** Every existing test passes. A test may change only its imports,
  the target of a patch, or the module a private helper is called from. No assertion is removed
  or loosened. `git diff 4b9740e -- tests/` is listed line by line in the flight log.
- [ ] **Patch targets reach the code.** Every caller of a patched name looks it up through the
  defining module at call time (`refresh._refresh_vectors(...)`, `refresh._load_model(...)`,
  `vectors._bg_request(...)`, `vectors._status_background(...)` from `status`), never through
  `from ... import name`. The same holds for `git`,
  `semantic`, `keyword`, `cache` and `background` functions. `READ_BATCH` is read as a global of
  `refresh.py`, where it is used. Patches are retargeted to the module that holds the lookup.
  Tests that reached `git` or `semantic` through `engine.git` or `engine.semantic` import
  `doodlebug.git` and `doodlebug.semantic` directly. The sites:
  - `tests/test_background.py:254` (`_bg_request`);
  - `tests/test_background.py:355–368` (direct calls to `_units`, `_refresh`, `_load_model` and
    `_refresh_vectors`);
  - `tests/test_semantic.py:275–277`, `:320`, `:331`, `:340–343` and `:378–379`.

  Every other `engine.` use in the tests (for example `tests/test_background.py:391` and `:407`)
  names an entry point that stays, and needs no change.

  `COLD_KEYWORD_SECONDS` stays a global of `engine.py`, read by `search`, which passes the cold
  flag on to the notes. The patches at `tests/test_query.py:168` and `tests/test_semantic.py:417`
  and `:435` keep their target.
- [ ] **Patch targets bite.** For each moved patch target, the flight log records a one-off check:
  the target sabotaged in its new module, and the test that patches it failing. The sabotage:
  - functions raise `RuntimeError`, which the git fallback does not catch, so it is not
    swallowed;
  - `READ_BATCH` is set to `0`.

  Any patch whose effect no existing assertion shows gains a check that it fired. The known case
  is `tests/test_background.py`'s `boom` patch on `_bg_request`, which asserts that nothing was
  touched: it gains a check that the patch sits where `_background` looks the name up.
- [ ] **Riders.** The two `except (NotAvailableOffline, GitError)` fallbacks become one helper.
  The broad `except (OSError, ValueError, RuntimeError)` in `_load_model` gets a comment saying
  what each family covers and why the query answers keyword-only instead of failing.
- [ ] **Bound kept.** `_refresh_vectors` is split into two helpers:
  - one reads a unit's bytes and chunks them, returning the chunks or None;
  - one encodes and stores, returning the chunk count.

  What stays in the loop, in the same order: every budget, `stop`, `blob_limit` and
  `reread_done` check, the `too_big` test (`(t0 - start) + len(chunks) * rate > budget`), and the
  `rate` and `work` updates.

  The number and order of `clock()` calls do not change. `tests/test_background.py` drives the
  reread timing with a clock that advances 31 s per call, so an extra call would change the
  result without any assertion changing. The backlog-bound test in
  `tests/test_semantic.py` passes, changed only in its patch targets.
- [ ] **Sizes.** Function length is measured as `end_lineno - lineno + 1` from `ast`, docstring
  included:
  - `engine.py` under 350 lines, with no function over 80;
  - each `pipeline` module under 350 lines, with no function over 80.

  `search` reaches that through `rank.py`, the notes helper and `render.py`. `_semantic_pass`
  splits off its `none` branch and its scoring tail.
- [ ] **No heavy imports.** No `pipeline` module imports `torch`, `transformers` or `numpy` at
  module level. `tests/test_semantic.py`'s subprocess test that checks `sys.modules` after
  `import engine` passes unchanged.
- [ ] **Nothing else changes.**
  - The public API: `doodlebug.search`, `doodlebug.SearchResult`, `engine.search`,
    `engine.index`, `engine.status` and `engine.model_pin` keep their names and signatures.
  - The JSON schemas, the CLI and its stderr (empty on success).
  - Speed: the fast suite's median of three runs is within 10% of this leg's own baseline, and
    `--durations=10` shows no new slow test.
- [ ] `uv run pytest -m "not slow"` and `uv run pytest -m slow -rs` pass, with the slow tests run
  and not skipped; `uv run ruff check . && uv run ruff format --check .` is clean.

## Verification Steps

- **Where the driver lives.** In the scratchpad (`/tmp/claude-1000/s/311121325945/scratchpad/`),
  never in the repository. It may be a scratch pytest module that reuses `tests/conftest.py`'s
  fixtures (`tiny_hub`, the autouse `HF_HUB_CACHE`), loaded for example as a plugin with
  `-p tests.conftest` from the repository root, or a standalone script. Either way:
  - **The command.** Run as `PYTHONPATH=<repo>:<scratch>/before/src TZ=UTC .venv/bin/python -m
    pytest -p tests.conftest <driver file>`. For the after side, use `<repo>/src`. Give the
    driver file explicitly, so `testpaths` does not collect `tests/`. Set `TZ=UTC` in the
    environment before the process starts; do not use `time.tzset()` later.
  - **Paths.** The conftest's autouse `isolated` fixture points `DOODLEBUG_CACHE` and
    `HF_HUB_CACHE` under `tmp_path`. The driver overrides both itself, after that fixture runs.
    It does not use the `tmp_path`-based `repo` or `semrepo` fixtures.
  - **The tiny model.** Each process builds its own tiny hub from `tiny_hub`. The weights are
    seeded (`torch.manual_seed(7)`) and the hub's path appears in no output, so this is harmless.
    The driver may also build the hub into a fixed directory.
  - **Two processes.** Each side runs in its own process and writes one JSON file per case, so
    no module state carries over.
  - **The before side** runs from `git archive 4b9740e src | tar -x -C <scratch>/before`, with
    `<scratch>/before/src` first on `sys.path` (an explicit insert, or `PYTHONPATH` with
    `.venv/bin/python`, not `uv run`), and asserts that `doodlebug.__file__` is under it.
  - **Fixed paths.** Both sides use the same fixed absolute paths for the fixture repository,
    the config and the cache, restored from one seeded copy before each case. Repository roots,
    config paths and cache paths are then equal without normalizing. The tiny model's Hugging
    Face cache is built once and shared.
  - **Timing fields** (`refresh_seconds`, `keyword_seconds`, `vector_seconds`, `seconds`) are
    normalized, then the files are diffed.
- **The query set.** Recipes, from the design review:
  - **Vector states:**
    - `none`: no index.
    - `partial`: `index`, then add a test file, then query; or a small `refresh_budget`. Never
      by patching `_refresh_vectors`, which moves.
    - `complete`: `index`, then query.
    - "built with another model or settings": after `index`, change `[model] revision` (the
      tiny model's pin is `TINY_REPO`/`TINY_REV` in `tests/conftest.py`).
  - **Background**, with `[index] auto = true` or `DOODLEBUG_AUTO_INDEX=1`: without the switch,
    `_background` never calls the hook. Stub hooks as in `tests/test_background.py`
    (`hook_for(info)`) return `started`, `running`, `cooling_down`, `None`, and
    `Info(None, note=UNSUPPORTED_NOTE)`. Each runs in the `none` branch (early) and the `partial`
    branch (late). For `cooling_down`, the time comes from `time.localtime`, so fix the `until`
    value and the time zone (`TZ=UTC`) on both sides.
  - **Model and cache failures:**
    - Model unavailable: patch `semantic.available`, or use an empty `HF_HUB_CACHE`.
    - Model load failure: patch `semantic.load` to raise `ImportError`, then `OSError`, with
      vectors present so the `none` branch is skipped.
    - Read-only cache: `chmod` the cache directory to `0o500` and its files to `0o400`, restored
      in a `finally`.
    - Unwritable cache: `DOODLEBUG_CACHE` under a regular file, as `tests/test_query.py` does.
  - **Config:** no expensive entry; an unmatched glob.
  - **Queries:**
    - keyword-only;
    - free text with unmatched terms, more than 10 of them, so the `…` shows, and one literal
      over 40 characters;
    - nothing matched, both fused and keyword-only;
    - a diff with `--shape a`;
    - free text with `--shape b`;
    - free text with `--shape b` whose pieces are empty, so the shape-b note follows "no
      tokens". Patch `semantic.query_pieces` to return `[]` if no real query does it.
  - **Repository states:**
    - skipped missing blobs: unlink a loose object, `--rev HEAD`, config marked
      `--assume-unchanged`, as `tests/test_query.py` does;
    - cold keyword: patch `engine.COLD_KEYWORD_SECONDS = -1`;
    - passage cap: a budget over 50 on a fixture with more than 50 tests;
    - one case where as many slots as possible co-occur (cache, partial, late background, skip,
      unmatched, config, cold, cap), to prove the order.
  - **`index`:** keyword-only and full; in background mode with a degraded cache (the early
    "nowhere to save"); with a model and a degraded cache (the late one).
  - **`status`:** with and without the model; with skipped blobs and an unmatched glob.
- **Deliberate failure:** edit one template, rerun the after side, see the diff, revert.
- **Coverage:** the driver collects the code of every rendered note (the after side can expose
  codes through a debug hook or by rendering separately) and compares them with the template
  table.
- **Patch targets:** for each moved target, sabotage it as in the criterion, run the test that
  patches it, record whether it fails, and revert.
- `uv run pytest -m "not slow" --durations=10` (three timed runs), `uv run pytest -m slow -rs`, and
  `uv run ruff check . && uv run ruff format --check .`.
- Sizes: `wc -l src/doodlebug/engine.py src/doodlebug/pipeline/*.py`, plus a short `ast` script
  in the scratchpad for function lengths.
- `git diff 4b9740e -- tests/`, reviewed line by line.

## Implementation Guidance

1. **Baselines:** the fast suite three times, the slow suite and ruff. Build the driver and
   capture the before side.
2. **Confirm the order matrix** against the code and record it; adjust the slot list if the code
   disagrees with the design review's.
3. **Create `pipeline/state.py`** and move the dataclasses. Move the stages one at a time:
   prepare, refresh, vectors, rank, render. After each move, run the fast suite and retarget the
   tests it breaks.
4. **Introduce `notes.py`.**
   - A small frozen dataclass: `code` and `params`. The slot comes from the code.
   - `render(notes) -> list[str]` sorts stably by slot and formats each note.
   - The templates reproduce today's strings exactly. The unmatched-terms note keeps its 10-term
     limit, its `, …` and `_term_label`'s 40-character cap. The partial note's "(N files were
     too large…)" suffix is a parameter. The none-state notes are four codes, or two codes with
     a building parameter.
   - Convert one family at a time, re-running the gate.
   - `search` decides `cold` from `COLD_KEYWORD_SECONDS` and passes the flag, and
     `PASSAGE_CAP`, to the notes helper; `notes` never imports `render` or `engine`.
5. **Split the long functions:**
   - `search`, through `rank.py`, the notes helper and `render.py`;
   - `_semantic_pass`, into its `none` branch and its scoring tail;
   - `_refresh_vectors`, with the per-unit helper, its checks left in the loop.
6. **Retarget the remaining tests,** add the `_bg_request` fired-check, then sabotage each target
   once.
7. **Fold in the riders.**
8. **Final gate run,** deliberate failure, coverage, size and timing checks. Then update the
   flight log and mark the leg `landed`.

## Edge Cases

- **Late state.**
  - The partial note's "the rest are being built in the background" depends on the background
    info after the refresh.
  - "Nothing matched" depends on whether semantic scores exist.
  - The passage cap depends on `compact`.

  Decide each note's parameters where the information exists today; do not move the decision.
- **"Nowhere to save" in `index`** has two mutually exclusive emission sites, before the model
  load (background mode, cache degraded) and after it (model loaded, cache degraded). It is one
  code that never appears twice.
- **Shape-b with empty pieces.** The shape-b note is appended before the pieces check, so it
  survives the early return and appears after the cache note, following "no tokens". The slot
  order reproduces this.
- **Status's availability note** comes first in its list; `semantic.py`'s strings are not
  changed.
- **Circular imports.**
  - `pipeline` modules import `state`, never `engine`.
  - `text.py` imports nothing from `pipeline`.
  - `refresh` and `notes` never import `render`; `render` may import `refresh` for `_read_disk`.
  - `engine` imports `pipeline`.
  - `background.py` imports neither `pipeline` nor `engine`; it imports neither today.
- **Surrogate-escaped paths.** The unmatched-globs note is not passed through `_json_text`
  today; keep it that way. Every other `_json_text` use stays where it is.
- **`engine.git` and `engine.semantic`.** These may vanish from `engine`'s namespace when ruff
  drops unused imports. That is why the tests import `git` and `semantic` directly.

## Files Affected

- `src/doodlebug/engine.py`: reduced to entry points.
- `src/doodlebug/pipeline/__init__.py`, `text.py`, `state.py`, `prepare.py`, `refresh.py`, `rank.py`,
  `vectors.py`, `notes.py` and `render.py`: new.
- `tests/test_background.py`, `tests/test_semantic.py`, `tests/test_query.py`: imports and patch
  targets only, plus the fired-check (and a note-text test only if coverage finds an
  unasserted, unreachable code).
- `CLAUDE.md`: one sentence on the pipeline modules.
- `missions/01-test-search/flights/03-results-and-record/flight-log.md`: the Leg 1 entry.

## Citation Audit

Checked against `engine.py` at `4b9740e`, 2026-12-15, and confirmed by the design review:
- `search` runs from `:626` to `:804`, with its notes at `:698–719` and its keyword stage at
  `:658–678`.
- `_semantic_pass` is at `:513–603` (91 lines); `_refresh_vectors` at `:274–355` (82 lines).
- `_partial_note` is at `:606`.
- `index`'s notes are at `:829–853`; `status`'s notes at `:915`.
- The git fallbacks are at `:316` and `:383`, and the broad `except` at `:367`.
- `notes_scope` is set at `:130`; `_background` returns early at `:494`.

Test sites: listed under "Patch targets reach the code". `UNSUPPORTED_NOTE` is at
`background.py:323`.
