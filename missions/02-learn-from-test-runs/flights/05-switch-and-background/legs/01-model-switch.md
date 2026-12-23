# Leg: model-switch

**Status**: completed
**Flight**: [Switch and background](../flight.md)

## Objective
`dbug train` ends by deciding, indexing and recording which model searches use, and every search,
index and status call follows that decision, `[model] use`, and a per-search fallback to stock
(DD1–DD4, DD10, and DD11's model and comparison parts).

## Context
Read DD1–DD4, DD10 and DD11 in the flight in full; they are the specification. This leg adds no
background process, lock, run marker, pacing or `[train]` table: those are Leg 2. These points
settle what the DDs leave open:

- **`last-train.json` starts here,** written by every completed `train.train`, because status needs
  it. Leg 2 adds the attempt bookkeeping (DD7), so readers must tolerate missing fields.
- **`semantic.available` is checked in `active.py`,** not in the pipeline: a pointer whose model is
  missing or incomplete selects stock, with a reason. So `search`, `index` and `status` agree, and
  `dbug index` can still repair the stock index. The pipeline stage handles only what needs the
  cache or a load: the 90% rule and a failed load.
- **`active.py` owns both files,** the pointer and `last-train.json`. `engine.status` builds the
  `training` section, because only it knows the fallback's result; `report.status` passes it on.
- **"Index always builds the selected model"** therefore means the model `active.py` selects, even
  when the pipeline would serve stock for coverage.

## Acceptance Criteria

**Config**
- [x] `[model] use` accepts `"auto"` (default), `"trained"` and `"stock"`; anything else is a
  `ConfigError`. It works without `repo` and `revision`, which must still come together (then
  `model_source` stays `"default"`). `repo = "local/..."` is still refused and the message names
  `use`.

**Selection (`src/doodlebug/active.py`)**
- [x] It selects as DD1 says for all of: `stock`; `trained`; `auto` with a passed gate; `auto` with a
  failed gate; no pointer; an unreadable, malformed or non-hex pointer; a base that differs from the
  config's; a missing model; a shallow clone or git error; and a config with `model_source="local"`
  (returned unchanged). Every stock result except a plain `use = "stock"` or no pointer carries a
  reason in words. None raises.
- [x] A missing or incomplete trained model also adds a query note, since DD3 counts it as a fallback.
  A failed gate, a changed base, a shallow clone and a git error show in status only.
- [x] With no models directory, or `use = "stock"`, it makes no git call. The pointer is read on
  every call (a test moves it between two searches in one process and the second uses the new model).
- [x] `engine.search`, `index` and `status` apply it; `exact_model=True` turns it off. The four calls
  in `measure.py` and `train.py` pass it. With a pointer set and `use = "trained"`, measure's stock
  row still ranks with the configured model (asserted on the config each engine call ranks with, or
  on the ranks).

**The gate**
- [x] A pure function over the train report's comparison returns `passed`, reasons, keys and the
  minimum, pairs, the recall differences at 5% and 10%, and the interval when computed. Tests cover
  each condition failing alone and all passing: `comparison_valid` false; no comparison; 7 keys;
  a negative difference at 5% only and at 10% only; and an eval-side case whose primary query was
  excluded from the stock or the trained ranking. A train-side exclusion does not fail it. A
  difference of exactly 0 passes.

**`dbug train`**
- [x] The order is: fits and comparison, gate, index, pointer, prune. The new shipped model is
  indexed only when `use` would select it (and `[query] mode` is not `"keyword"`): the default scope
  of the working tree, and `all` too when the model in use before the switch has vectors for at
  least 90% of `all`.
- [x] The pointer moves only when each such scope was built completely and saved (DD2), or when no
  index was needed. A failed, incomplete or unsaved index leaves the pointer untouched; searches
  keep the model they had; the report says why. No shipped model: the pointer stays.
- [x] While the index is being built, a search still uses the old model (a test searches from inside
  a patched index step). A kill between saving the model and moving the pointer leaves the old
  pointer working.
- [x] `models.prune(..., protect=)` never removes the pointer's model, even as the third newest.
- [x] `doodlebug.train/1` gains `gate` and `switch`; `last-train.json` holds what DD11 lists plus
  when the training started and finished, its scope and `until`, and the base.

**The fallback (DD3)**
- [x] A search that ranks no vectors (`keyword_only`, `[query] mode = "keyword"`, no query, no tests)
  calls no hook and adds no fallback note. Its `config.model` and counts follow the same coverage
  rule as status.
- [x] The 90% rule applies only when stock itself is available (`semantic.available`): a usable trained
  model is never dropped for a keyword-only answer.
- [x] With the selected model at under 90% of stock's covered in-scope tests, a search ranks fused
  with stock and a note says so; at exactly 90% it uses the trained model. When neither has vectors
  the trained model stays selected.
- [x] With the 90% rule triggered and `[index] auto` on, the hook is called exactly once, with the
  trained model and its counts, even though stock's vectors are complete. It is never called for
  stock while a trained model is selected, because the child would build the trained one. Without
  `[index] auto` nothing starts. The hook's `Info` still feeds `index.background` and the
  background notes, and stock's `partial` note does not promise that `dbug index` fills stock.
- [x] A trained model that fails to load (its weights do not match the revision) gives a fused stock
  answer with a note, not a keyword-only one. The pointer is untouched.
- [x] The answer's `config.model`, `model_source` and vector counts describe the model that ranked.

**Status**
- [x] `dbug status` and `index_status` gain the same `training` section: `use`, the model searches
  use at this scope and revision with the reason in words (the 90% fallback included), the pointer,
  and the latest comparison and gate from `last-train.json` (or null), such as
  "3 of 8 eval keys", with the scope and the statement that the gate scored the comparison model,
  not the shipped one. Status stays read-only and loads no model.
- [x] Existing status keys keep their meaning; `model` and the vector counts describe the model
  searches use. During a coverage fallback `background` is probed with the selected trained model
  (the lock name includes the model), so its running build shows as `running` (tested).
- [x] Status loads no model, so it cannot see weights that would fail to load. The docs say so.

**Nothing else moves**
- [x] With no pointer, the query, MCP, measure and train suites pass with no assertion weakened
  (the pinned `local/` message changes) and query JSON is unchanged.
- [x] Layering tests and CLAUDE.md change together: `active.py` imports only `models`, `semantic`,
  `git`, `cache`, `config` and `errors`, no torch; only `engine`, `train`, `report`, `cli.py` and
  `mcp_server.py` may import it. The tests that pin the importers of `models` (`test_train.py`,
  `test_models.py`) gain `active.py`, and the `models.py` docstring drops its Flight 5 sentence.
- [x] README, `docs/interface.md` and the `dbug init` example describe `use`, the gate and its
  limits, the fallback, the way back, and that older versions reject `[model] use`, so every install
  is upgraded before it is committed. The Flight 5 placeholders about the switch are gone.
- [x] `uv run ruff check . && uv run ruff format --check .` pass, as do the tests of the touched
  modules.

## Implementation Guidance
- **Eval-side exclusions:** `counts.excluded_from_*` is run-wide. Use the comparison's `cases` rows:
  `side == "eval"` and `runs["<ranker>/<query_source>"]["excluded"]`.
- **Complete, with edits during the build:** `engine.index` counts over the tests it discovered at its
  start, and a file edited before it is read never gets vectors. So run the index twice per scope,
  and accept the scope when either pass was complete and saved. A scope with no tests counts as
  complete. `engine.index(background=True)` has the long busy timeout and stops when the cache
  degrades: use it here.
- **A load failure is found late,** inside `vectors._semantic_pass`, after the vector state was
  taken from the trained config. `rank.fuse` and `render` read the outer `p` and `vs`, so the stock
  retry has to replace those too, not only the semantic pass's locals.
- **"The model in use before the switch"** is what `engine.status(scope="all")`, without
  `exact_model`, reports before the pointer moves.
- **Prepare first, then select:** `Prepared` already has the repository and config, and discovery
  does not depend on the model.
- **Pointer and `last-train.json`** sit beside the model directories, written by temp file and
  `os.replace`. `models.list_models` ignores plain files already.
- **Tests are a cost.** Reuse the session or module fixtures that Squawk 0015 introduced; most
  selection, gate and fallback tests need no fit, only a saved copy of the tiny model.

---

## Post-Completion
Completion steps are Flight Control protocol, driven by the execution workflow.
