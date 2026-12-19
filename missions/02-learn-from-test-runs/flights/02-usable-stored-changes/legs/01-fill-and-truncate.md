# Leg: fill-and-truncate

**Status**: completed
**Flight**: [Usable stored changes](../flight.md)

## Objective
Add a new pure module, `src/doodlebug/change.py`, that holds DD2's fill and DD4's manifest
model.
- **Input:** a change's eligible files, each with its diff sections, status, kind and recency.
- **Output:** the stored diff's text, and one manifest entry per file.

Files are filled by tier with a test reserve and equal shares. Each file is kept whole,
truncated to a prefix that is still a valid patch, or cut. The manifest has a deterministic
serialisation, a cap and a strict parser. Nothing calls the module yet: the `state-v2` leg wires
it into `runstate`.

## Context
- **Flight design decisions implemented here:**
  - DD1: the fill depends only on the change, never on test outcomes;
  - DD2: the whole fill and truncation section, the reserve and determinism;
  - DD4: the manifest's entries, its cap and its binding to the diff's hash.

  Read DD1, DD2 and DD4 in `../flight.md` before starting. This leg restates only what it needs
  to make the rules concrete. Where this leg is more specific than the flight, this leg wins.
- **Not here:**
  - DD3's withholding;
  - recency from git;
  - `RunState`, `runstate/2`, `check_state`, `store_change` and status;
  - any record field;
  - any doc beyond `CLAUDE.md`'s seam line.

  Those belong to `state-v2` and `records-and-status`. Today `runstate._finish`
  (`runstate.py:515`, "Order (code before tests, each by path), apply the cap at file
  boundaries") stays in place and in use.
- **The flight was split at its start.** This is the first of three legs that replace one
  planned leg, `fill-and-manifest` (see the flight log, Flight Director Notes, 2026-12-19).
- **Where sections come from.** `runstate._build_diff` runs `diff-tree -p -r --no-renames
  --no-color --no-ext-diff --no-textconv --src-prefix=a/ --dst-prefix=b/`, decodes the patch
  with `errors="replace"`, and splits it with `runstate._sections` (`runstate.py:494`) into
  `(path, section text)` pairs. A type change (`T`) gives two sections for one path: a deletion
  section and a new-file section. This module receives those sections; it never runs git.
- **The cap.** `runstate.MAX_DIFF` is 64 KB. This module takes the cap as a parameter, with a
  default of 64 KB defined here as `CAP`. It does not import `runstate`.

## Inputs
- `src/doodlebug/runstate.py` as on `main` at `a423751`: `_sections`, `_u8`, `_finish`,
  `MAX_DIFF`, `has_secret`, `denied`, `_rel_path`. Read them for the shapes; do not change them
  in this leg.
- `tests/conftest.py`: the `git` and `commit` helpers for the `git apply --check` tests.
- `tests/test_runstate.py`, for the conventions. Secret-shaped strings are built by
  concatenation.

## Outputs
- **New:** `src/doodlebug/change.py`, imports from the standard library only.
- **New:** `tests/test_change.py`.
- **`CLAUDE.md`:** one seam line for `change.py`. It is pure: it imports nothing from
  doodlebug, runs no process, and only `runstate` and `results` may import it.
- **The flight log:** this leg's entry.

### The module's surface
Names may vary within reason; the behaviour may not.

- **Constants:**
  - `CAP = 64 * 1024`;
  - `PER_FILE = 8 * 1024`;
  - `TEST_RESERVE = 0.20`;
  - `MANIFEST_SCHEMA = "doodlebug.manifest/1"`;
  - `FILL = "tiers-shares/1"`, the marker DD4 calls `fill`;
  - `MAX_MANIFEST = 128 * 1024` (bytes);
  - `MAX_MANIFEST_ENTRIES = 5000`;
  - `SOURCE_EXTS`, a frozenset of lowercase extensions with the dot.
- **`kind_of(path, test_paths) -> "test" | "source" | "other"`:**
  - `test` when `path in test_paths`;
  - otherwise `source` when the lowercased extension of the last path segment is in
    `SOURCE_EXTS`;
  - otherwise `other`.

  The extension is `PurePosixPath(path).suffix.lower()`, so `.bashrc`, `Makefile` and `x.`
  have none. The list is generic code, markup, style, template, SQL and shell. It must hold at
  least `.py .pyi .js .mjs .cjs .jsx .ts .tsx .html .htm .css .scss .sass .less .vue .svelte
  .go .rs .java .kt .kts .scala .c .h .cc .cpp .cxx .hpp .hh .cs .rb .php .swift .m .mm .sql
  .sh .bash .zsh .ps1 .lua .pl .r .jl .ex .exs .erl .hs .ml .clj .dart .groovy .tf .proto
  .graphql .j2 .jinja .jinja2 .tmpl .tpl .hbs .mustache .ejs .erb`. It names no consumer.
  `.md .json .yaml .yml .toml .txt .csv .xml .lock .ini .cfg` stay `other`.
- **`Unit`** (frozen dataclass): one file of the change.
  - `path`;
  - `status`: `A`, `M`, `D` or `T`;
  - `kind`;
  - `recency`: `uncommitted` or `committed`;
  - `sections`: a tuple of section texts, in the order `_sections` gave them. One section;
    two for `T`.
- **`Entry`** (frozen dataclass): one manifest entry.
  - `path`, `status`, `kind`, `recency`;
  - `added` and `removed`: ints, or both None for a binary file;
  - `kept`: `whole`, `truncated` or `cut`;
  - `kept_lines`: an int at least 1 when `kept == "truncated"`, else None.
- **`Filled`** (frozen dataclass): what a fill returns.
  - `text`, `hash` and `bytes`: the kept diff, its sha256 and its UTF-8 length; None, None
    and 0 when nothing is kept;
  - `files`: units with any content kept;
  - `truncated`: units truncated;
  - `cut`: units with no content kept;
  - `entries`: one per unit, in path order.
- **`fill(units, *, cap=CAP, per_file=PER_FILE, test_reserve=TEST_RESERVE) -> Filled`.**
- **`truncate(unit, budget) -> (text, kept_lines) | None`:** the largest legal prefix of the
  unit within `budget` bytes, or None when even the minimum does not fit.
- **`minimum(unit) -> int`:** the bytes of its smallest legal content.
- **`manifest_bytes(entries, diff_hash, *, max_bytes=MAX_MANIFEST,
  max_entries=MAX_MANIFEST_ENTRIES) -> bytes`:** the serialisation, with the cap applied.
  - `diff_hash` must be a sha256 hex string. A manifest always names a diff, so when every unit
    is cut there is no manifest (DD4: a change stores both or neither).
  - It raises `ValueError` for a `None` hash, for a `max_bytes` above `MAX_MANIFEST` or too
    small for a manifest with no entries, and for a `max_entries` above
    `MAX_MANIFEST_ENTRIES`.
- **`parse_manifest(data, diff_hash, path_ok, *, max_entries=MAX_MANIFEST_ENTRIES) ->
  Manifest`:** raises `ManifestError`, a `ValueError`. `Manifest` holds `diff`, `fill`,
  `entries` and `unlisted`.
- **Tier order** is derived from `(kind, recency)` alone. `Unit` carries no tier. A helper,
  `tier_of(kind, recency) -> int`, is the single definition, because DD10's trace reuses the
  order.
- **`check_against_diff(manifest, sections) -> str | None`:** None when consistent, else the
  reason.

## Acceptance Criteria

### Kinds and line counts
- [ ] **AC1.** `kind_of` follows the rules above. A test covers:
  - a test path whose extension is `.py`, which is a test;
  - a `.py` source file;
  - an uppercase `.HTML`;
  - `.md`, `.json` and `Makefile`;
  - a dotfile.
- [ ] **AC2.** An entry's `added` and `removed` count the `+` and `-` lines inside hunk bodies
  across all of the unit's sections, so a `T` unit sums both. They never count the `---` and
  `+++` header lines, nor the `\ No newline at end of file` markers.
  - **Hunk bodies are delimited by the hunk header's counts,** never by a line's prefix. A
    removed line whose text starts with `-- ` renders as `--- …`, and an added line can render
    as `+++ …`. A test includes both.
  - The empty string after the final `"\n"` of `split("\n")` is not a line.
  - A section with a `Binary files … differ` line or a `GIT binary patch` gets `None` for both.
  - A mode-only change and an empty new file get 0 for both.

### The fill
- [ ] **AC3, tier order.** Units fill in this order:
  1. uncommitted source;
  2. committed source;
  3. uncommitted test;
  4. committed test;
  5. uncommitted other;
  6. committed other.

  The kept diff's text lists units in that order, then by path within a tier. A test shows a
  committed source file filled before an uncommitted test, and every `other` after every test.
- [ ] **AC4, the test reserve.**
  - **Arguments.** `fill` raises `ValueError` unless `cap >= 0`, `per_file >= 0` and
    `0 <= test_reserve <= 1`.
  - **The reserve.** Let `R = cap * round(test_reserve * 1000) // 1000`, in integer arithmetic,
    when any test unit exists, else 0.
  - **The fill runs in four steps:**
  1. `t_need`: the bytes the test tiers would use if filled alone with budget `R`.
  2. The source tiers fill with `cap - t_need`.
  3. The test tiers fill with `cap - used_source`, which is `t_need` plus what the source
     tiers left.
  4. The other tiers fill with what is left, unless a source unit was **cut for lack of
     budget**. Then they get nothing.

  A unit is cut for lack of budget when its minimum fits `per_file` but not its share. Tests
  cover:
  - tests receiving the reserve when source is far over the cap;
  - an unused reserve going back to source, so with tiny tests source gets about `cap` minus
    the tests' size;
  - no test units, so no reserve;
  - `other` getting nothing while a source unit is cut for lack of budget;
  - `other` filling when the only source cut is indivisible.
- [ ] **AC5, equal shares.** Within a tier with budget `B`, each unit's ceiling is `c_i =
  min(size_i, per_file)`, where size is the UTF-8 bytes of its sections joined.
  - **When everything fits.** If `sum(c_i) <= B`, each unit gets `c_i`.
  - **Otherwise,** the integer level `L` is the largest with `sum(min(c_i, L)) <= B`, and each
    unit's share is `min(c_i, L)`.
  - **Each unit is then kept whole** when `size_i <= share_i`, **truncated** to its largest
    legal prefix within `share_i`, or **cut** when its minimum exceeds `share_i`.
  - **After a cut,** the cut unit with the largest minimum is removed (ties: the later path),
    and the shares of the rest are recomputed. This repeats until no unit is cut. Each pass
    removes one unit, so it terminates.
  - **Removed units are not reconsidered.** A removed unit might have fitted after later
    removals raised the level. That is accepted: it only wastes budget, which flows on, and it
    stays deterministic. Do not add reconsideration.
  - **The "cut for lack of budget" flag** is set when a unit is removed and its minimum is at
    most `per_file`. A unit whose minimum is above `per_file` is indivisible. Such units have
    the largest minimums, so they are removed first.
  - **Leftovers.** What the tier did not use goes to the next tier. That includes rounding and
    the slack between a truncated prefix and its share.

  Tests cover:
  - all fitting;
  - equal shares over a tier of unequal files;
  - a small file kept whole while large ones share the rest;
  - a cut freeing budget for the others;
  - `per_file` limiting a lone huge file even with budget left.
- [ ] **AC6, the cap holds.** `Filled.bytes <= cap` always. Each unit's kept bytes are at most
  `per_file`. `files + cut` equals the number of units, and `truncated <= files`.
- [ ] **AC7, determinism.** The same units, in any input order, give byte-identical `text`,
  `hash` and `manifest_bytes`. A test shuffles the input.

### Truncation (DD2's state machine)
- [ ] **AC8, the rules.** Lines are split on `"\n"` only (never `splitlines()`), and a
  `"\r"` stays part of its line.
  - **Modification hunks.** A cut inside a hunk falls only right after a context line that
    follows at least one change line of that hunk. A cut may also fall at a hunk boundary. The
    kept part of a cut hunk keeps all its leading context, at least one change, and the context
    line it ends on.
  - **The cut hunk's header** is rewritten. The old count is its context plus `-` lines, the
    new count its context plus `+` lines. The start positions and any text after the closing
    `@@` stay as they were.
  - **New files** (`@@ -0,0 +1,N @@`) may be cut after any line, and the header becomes
    `+1,k`.
  - **Deletions and sections with no hunks** (an empty new file, a mode-only change, a binary
    line) are kept whole or cut.
  - **Type changes.** A `T` unit is one unit. If any of its new-file section is kept, its
    deletion section is kept whole and comes first. Otherwise the whole unit is cut.
  - **No-newline markers.** A `\ No newline at end of file` line belongs to the line before it.
    It is kept or dropped with that line, and never counted in a header.
  - **`kept_lines`** counts the hunk body lines kept (` `, `+` and `-`). Markers and headers
    are not counted.
  - **Kept text** always ends with `"\n"`.
  - **An empty old file.** A modification whose first hunk starts at `-0,0` is truncated like a
    new file.
- [ ] **AC9, the minimum.** `minimum(unit)` is the size of:
  - for a modification: the section's header lines plus its first hunk up to the first
    context line after its first change, or the whole first hunk when no context line follows
    a change. A hunk shaped `ctx×3, +×500, ctx×3` has the whole hunk as its minimum;
  - for a new file: the header plus its first line (with its marker, if any);
  - for a deletion or a section with no hunks: the whole section;
  - for `T`: the deletion section plus the new-file section's minimum.
- [ ] **AC10, valid patches.** Truncated output stays a valid patch. A test builds one scratch
  repository covering each case below:
  - it commits the base, then commits the changes;
  - it takes `git diff --no-color base HEAD`, with `-c core.autocrlf=false`, and splits it with
    the same `diff --git` boundary rule as `_sections`. `change.py` must not import
    `runstate`; the test may;
  - it runs `git checkout -q base`;
  - for each of 3 budgets (small, middle, large), it truncates every case at that budget and
    runs one `git apply --check` over the concatenation of all the truncated sections.

  The test also states its limit: `git apply` silently accepts hunk header counts that are too
  low, so only AC11 catches an undercount. The cases:
  1. a modification cut after a context line inside its second hunk;
  2. a modification whose first hunk cannot be divided;
  3. a modification cut at a hunk boundary;
  4. a new file cut after a few lines;
  5. a deletion kept whole;
  6. a deletion cut;
  7. type changes:
     - a symlink replaced by a multi-line regular file, kept with its new section truncated;
     - a regular file replaced by a symlink, kept whole at a large budget and cut at a small
       one. Its new section is one line, so it cannot be truncated;
  8. a context line ending in a no-newline marker;
  9. a CRLF file;
  10. a function-context header (`@@ -a,b +c,d @@ def f():`).

  When a batched check fails, the test re-runs it per case so that the failure names the case.
  The passing path makes at most one `git apply` per budget, plus the repository setup.
- [ ] **AC11, the property test.** Over at least 500 generated hunks, from a fixed-seed
  `random.Random` (no new dependency):
  - every truncated prefix ends at a hunk end, or right after a context line that follows a
    change;
  - its rewritten header counts equal the lines it keeps, counted by the same body parser that
    production uses;
  - its byte size is at most the budget.

### The manifest
- [ ] **AC12, the serialisation.** `manifest_bytes` writes
  `json.dumps(obj, sort_keys=True, ensure_ascii=True, separators=(",", ":")) + "\n"`, with
  `obj` = `{"schema", "diff", "fill", "entries", "unlisted"}`.
  - **Entry keys:** `path`, `status`, `kind`, `recency`, `added`, `removed` and `kept`, plus
    `kept_lines` only for a truncated entry.
  - **Order:** entries are written in path order.
  - **Past the cap.** When the entries would pass `max_entries` or `max_bytes`, entries are
    chosen in fill order. Selection **stops at the first entry that does not fit**; it never
    skips one to try a smaller one. The fit is checked against the full serialisation of the
    candidate selection, including its own `"unlisted":N`. The order:
    1. whole units in tier order;
    2. truncated units in tier order;
    3. cut units in tier order.

    The chosen entries are written in path order, and `unlisted` counts the rest.
  - **The result** is at most `max_bytes` by construction. A test hits the boundary exactly:
    one byte more admits one more entry.
  - **The name.** The manifest's name is the sha256 of these bytes. That naming is used
    later; here a test only pins that the bytes are deterministic.
- [ ] **AC13, the parser.** `parse_manifest` accepts exactly what `manifest_bytes` writes, and
  rejects with a `ManifestError` naming the reason:
  - more than `MAX_MANIFEST` bytes, invalid UTF-8 or JSON, a JSON constant (`NaN`), or a
    duplicate key;
  - a wrong `schema`, missing or unknown keys at either level, or a `fill` other than `FILL`;
  - `diff` not equal to the given `diff_hash`;
  - more than `max_entries` entries, or paths not strictly sorted;
  - a path that is not clean and relative, or for which `path_ok(path)` is false. Not clean
    means: empty, absolute, an empty segment (`a//b`, a trailing `/`), a `.` or `..` segment,
    a NUL, a `"\n"` or `"\r"`, or over 4096 characters;
  - bytes that are not canonical: re-serialising the parsed manifest must give the input
    exactly, so that one manifest has one name;
  - a bad `status`, `kind`, `recency` or `kept`;
  - `added` and `removed` not both null or both non-negative ints;
  - `kept_lines` present and not an int of at least 1 on a truncated entry, or present on any
    other entry;
  - `unlisted` not a non-negative int.

  A test covers each reason. A round-trip test checks that the bytes parse to the same
  entries.
- [ ] **AC14, consistency with the diff.** `check_against_diff(manifest, sections)` returns
  None exactly when the set of `whole` and `truncated` paths equals the set of paths in the
  diff's sections. Otherwise it returns a reason. A test covers a missing path and an extra
  path.

### Boundaries
- [ ] **AC15.** `src/doodlebug/change.py` imports only standard-library modules. A test parses
  its imports with `ast` and pins this, as `test_runstate.py` does for `runstate`. Nothing in
  `src/doodlebug/` imports `change` yet.
- [ ] **AC16.** `tests/test_change.py` takes at most 3 s, as the median of three runs of
  `DOODLEBUG_RECORD=0 uv run pytest tests/test_change.py -q`, and the leg reports the figure.
  - This budget is the new file's own. DD8's soft budget for `test_runstate.py` is separate.
  - The timing runs turn recording off so that they add no records. Every other run records as
    the project's rules say.
  `uv run pytest -m "not slow"` passes in full. `uv run ruff check . && uv run ruff format
  --check .` is clean.
- [ ] **AC17.** `CLAUDE.md` gains one sentence for `change.py`'s seam, kept within
  `CLAUDE.md`'s current style.

## Verification Steps
- AC1–AC9 and AC11–AC14: `uv run pytest tests/test_change.py -q`. Each criterion maps to named
  tests. The leg's flight-log entry lists the test names per criterion.
- AC10: the same run. The leg also runs the `git apply --check` test once with a deliberately
  broken truncation (a cut right after a change line, mid-file), to confirm the test catches
  it, then reverts that. It reports this in the flight log and leaves no trace in the code.
- AC15: the import test. Also `grep -rn "import change\|from doodlebug.change\|from . import
  change" src/` gives no match outside `change.py` itself.
- AC16: run the median-of-three timing and paste the three figures in the flight log. Then the
  full fast suite and `ruff`.
- AC17: `git diff CLAUDE.md` shows the one added sentence.

## Implementation Guidance

1. **Parse a section into a small structure.** Header lines run up to the first `@@` line, or
   are the whole section when there are none. Then come the hunks, each with its header, its
   body lines and its markers. Read the header with
   `^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(.*)$`: an omitted count means 1. Keep each
   line's exact text, including `"\r"`, so that rejoining with `"\n"` reproduces the section
   byte for byte. Test that round trip first.
2. **Classify each section:** modification, new file (`new file mode` in the header, or a
   first hunk at `-0,0`), deletion (`deleted file mode`), or no hunks. For `T`, the unit has a
   deletion section and a new-file section. Sort them so that the deletion comes first, without
   relying on git's order.
3. **Enumerate the legal cut points** of a section, as the byte lengths of the legal prefixes
   with their `kept_lines`. `truncate` then picks the longest within the budget. `minimum` is
   the shortest. Rewrite the last kept hunk's header when the cut falls inside a hunk. Keep this
   one function the single source of truth for AC8, AC9 and AC11.
4. **The fill.** Write the tier and step logic of AC4 and the water level of AC5 over integer
   byte sizes. Compute the level by sorting the ceilings, not by a search over bytes. Keep the
   "cut for lack of budget" flag per unit, for AC4's step 4.
5. **The manifest.** Write the serialisation and the parser together, then the round-trip test.
   For the parser, mirror `runstate.read_state`'s strictness: `json.loads` with
   `parse_constant` refusing constants and an `object_pairs_hook` refusing duplicate keys.
6. **Tests.**
   - Pure tests build sections as literal strings.
   - The `git apply --check` test (AC10) builds one scratch repository with
     `tests.conftest.commit`. The symlink case may skip on a filesystem without symlinks.
   - Use `git -c core.autocrlf=false` and `--no-color` for the diff in the test.

## Edge Cases
- **A unit whose text has replacement characters** (non-UTF-8 content decoded with
  `replace`): it is filled like any other. AC10's guarantee covers UTF-8 content only, as DD2
  says.
- **A hunk with only `-` lines and no trailing context** (at the end of a file): it cannot be
  cut inside. Its minimum is the whole hunk.
- **A modification section with no hunks** (mode only): kept whole or cut.
- **Every unit cut:** `text` and `hash` are None and `bytes` is 0. The entries still list every
  unit as `cut`. No manifest is made: `manifest_bytes` needs a diff hash, and DD4 says a change
  stores both or neither.
- **A path in `test_paths` with a source extension** is a `test`.
- **`cap` smaller than `R`**, or `per_file` larger than `cap`: still correct. Tests pass small
  values to exercise the logic quickly.
- **Two sections of one non-`T` path** never happen under `--no-renames`. `fill` raises
  `ValueError` on a unit with more than one section unless its status is `T`.

## Citation Audit
Checked against `main` at `a423751` on 2026-12-19:
- `runstate._finish` is at `runstate.py:515`, docstring "Order (code before tests, each by path), apply the
  cap at file boundaries";
- `_sections` is at `:494`;
- `_build_diff`'s `diff-tree -p` flags are at `:621-635`;
- `MAX_DIFF` is at `:49`.

All match.

## Files Affected
- `src/doodlebug/change.py`: new.
- `tests/test_change.py`: new.
- `CLAUDE.md`: one sentence.
- `missions/02-learn-from-test-runs/flights/02-usable-stored-changes/flight-log.md`: this
  leg's entry.

---

## Post-Completion
Completion steps (status transitions, the flight-log update, checking the leg off in the parent
flight, and the commit) are Flight Control protocol, driven by the execution workflow. They are
not repeated here.
