# Flight: Usable stored changes

**Status**: ready
**Mission**: [Learn from test runs](../../mission.md)

## Contributing to Criteria
- [ ] **Every test run is recorded**, the remaining part: "a record keeps enough to rebuild, at
  training time, the change the run tested, even after the branch is squash-merged and deleted".
  Flight 1 stored diffs, but none of the-one's 4 holds a source or test file (Flight 1 debrief,
  Recommendation 1).
- [ ] **The docs describe it**: what a stored change holds, in what order, what is cut, and the
  target setting.

Retired at reconnaissance (see the [flight log](flight-log.md)):
- [x] R10, the leftover scratch path in doodlebug's stored diff from squawk 0006. Won't fix: the
  file is named by its hash, and it and its record are already in public history. The owner
  agreed on 2026-12-18. The cause, planning prose stored first, is fixed by DD2.

---

## Pre-Flight

### Objective

A failing run's stored change holds what a training query needs: the source the change touched,
first, then its tests, then everything else. Every file of the change is accounted for. Files
are kept whole, truncated or cut, and the cut files are named in a manifest. Withheld files are
counted by reason and kind, never named. Local runs diff against the merge base with the
project's target branch, so work already committed on the branch is included. What is stored
depends only on the tested state, never on which tests failed. Done means a real red-first run in
the-one stores source files, as checked on the stored diff itself.

### Open Questions
- [x] Order the content by closeness to the failing tests? → No (DD1).
- [x] Fill order and how large files are handled → DD2.
- [x] Withhold a file whose whole file is large but whose change is small? → No (DD3).
- [x] Where the manifest of cut files lives → a sidecar file (DD4).
- [x] Where the target branch comes from → DD5.
- [x] Which state a change came from, when a later attempt fails → pinned in the change (DD6).
- [x] Source or other: how a path is classified → a built-in list (DD2).
- [x] Does the-one change? → yes, a PR setting its target (DD7). The owner allows the-one changes.
- [x] Raise the 64 KB cap? → no. A diff query uses at most about 30 KB (16 pieces of 480
  tokens), so the cap is already larger than one query. Revisit only if a measurement calls for
  it.
- [x] A pytest marker for the slow git-building tests (Flight 1 debrief, Recommendation 5)? →
  not this flight. A time budget instead (DD8).

### Design Decisions

**DD1: The stored change depends only on the tested state.** The Flight 1 debrief proposed
filling "source near the failing tests" first. That is dropped:
- **It leaks the label.** Choosing the query's content by which tests failed builds the answer
  into the query. A real search runs before anyone knows which tests fail, so training and
  scoring on those queries would overstate the model. The evaluation rules in `CLAUDE.md`
  forbid that.
- **It favours the easy links.** "Near" means sharing path words with the failing test, and
  keyword search already finds those. The research's worst misses, such as a stylesheet that
  broke a homepage test, share nothing with the test, and training is meant to learn those.
- **It would move selection to record time.** That needs a larger pool of candidates in the
  state file, and a different stored diff per set of failures.

The diff is still built at `begin`, from the state alone. Everything the change touched is named
in the manifest (DD4), so Measure can build other views from paths.
- **The labels are unaffected.** The failing tests are still recorded in full, as the record's
  test entries, and they are the training label. DD1 only forbids using them to choose what
  part of the change is kept as the query. The owner agreed on 2026-12-18, after a discussion
  of exactly that distinction.
- Rationale: an honest query, no change in when the diff is built, and dedup stays per state.
- Trade-off: when the change is large, a source file that matters to the failure may be
  truncated or cut. It is still named in the manifest.

**DD2: Fill by kind, then by recency, with equal shares.** Each changed, non-withheld file gets
a **kind**:
- `test`: a member path of the discovered test set at the tested state (as now);
- `source`: any other path whose extension is on a built-in, generic list of code, markup,
  style, template, SQL and shell extensions. The leg fixes the list (for example `.py`, `.js`,
  `.ts`, `.html`, `.css`, `.go`, `.rs`, `.java`, `.sql`, `.sh`), and it names no consumer;
- `other`: everything else: prose, data, config and lock files (for example `.md`, `.json`,
  `.yaml`, `.toml`, `.txt`, `.csv`).

The kind comes from the extension alone. There is no shebang or directory rule, and a file with
no extension is `other`. A config override can come later, if real data asks for one.

Each file also gets a **recency**:
- `uncommitted`: it differs between HEAD's tree and the tested state;
- `committed`: it differs only between the base's tree and HEAD's tree;
- `both`, which counts as uncommitted.

A run diffed against HEAD has only uncommitted files. A CI `--commit` run's files are always
`committed`, and it needs no extra git call. Measure may rely on both facts.

In `capture`, recency comes from two `diff-tree -r --raw -z --no-renames` calls, base to HEAD
and HEAD to the state. Both carry the same results-directory exclusion, inside the existing
scratch environment.

The run-artifact filter applies to the **main** base-to-state list whenever a base exists, in
`capture` as well as in commit mode. That covers added files that are run artifacts:
- JUnit files;
- coverage files;
- `*.log`.

Today it applies only in commit mode (`runstate.py:569-572`), so a committed JUnit file passes
in `capture`. The two recency lists are derived from the filtered main list, never filtered
separately. A tracked artifact that was modified, rather than added, is still part of the
change, as now.

The 64 KB is filled **tier by tier**, in this order:
1. uncommitted source;
2. committed source;
3. uncommitted tests;
4. committed tests;
5. other, uncommitted then committed.

Planning prose and data are always last, whatever their recency.

**A reserve for tests.** About 20% of the cap (`TEST_RESERVE`, about 13 KB) is set aside for
tiers 3 and 4, and source fills only the rest. Whatever tests leave unused goes back to source,
then to other. The owner chose this on 2026-12-18. A real agent's change includes its test
edits, and those carry identifiers that link to other tests. The reserve depends only on file
kinds, never on which tests failed (DD1). Leg 1's replay reports how the reserve was used.

Within a tier:
- **Equal shares.** Every file is offered the same share of what is left: the level at which
  `sum(min(section size, level, PER_FILE))` equals the remaining budget. A file smaller than its
  share is kept whole. The rest is offered to the next tier.
- **The per-file limit** (`PER_FILE`) starts at about 8 KB. Leg 1 settles it by the replay
  measurement.
- **Truncation.** A file over its share keeps a **prefix of its section**. The cut is decided
  by a small state machine over the hunk's lines, because a prefix cut at an arbitrary line does
  not apply. The design review tested this with git:
  - **Where a cut may fall.** In a modification hunk, a cut falls only after a context line, or
    at a hunk boundary. A hunk that ends on a change line, with no trailing context, is anchored
    to the end of the file and fails to apply.
  - **The kept hunk.** It keeps its leading context, at least one change, and at least one
    trailing context line. Its header's counts are rewritten to the lines kept.
  - **New files.** A new file (`@@ -0,0 +1,N @@`) may be cut after any line.
  - **Whole or cut, never truncated:**
    - a deleted file, since git applies only whole deletions;
    - a section with no hunks: an empty new file, a mode-only change, or a "Binary files
      differ" line.
  - **Type changes.** A type change (`T`, two sections for one path) is **one unit**:
    - **Some of it kept.** When any of the new section is kept, the deletion section is kept
      whole (it is a few lines), and the new section may be truncated.
    - **None of it kept.** Otherwise both sections are cut.

    Applying a new-file section over a path that still holds the old type would fail.
    Manifest entries and `files` are therefore per path (DD4).
  - **No-newline markers.** A "\ No newline at end of file" marker belongs to the line before
    it. It is kept with that line and is not counted in the hunk header.
  - **Line splitting.** Lines are split on `"\n"` only, never with `splitlines()`, so CRLF
    files survive and `\x0b`, `\x0c` and `\u2028` do not split lines.
  - **The guarantee.** The stored diff stays a valid patch: `git apply --check` of it against
    the reference tree succeeds. This holds for UTF-8 content. A section decoded with
    replacement characters is stored, but cannot be guaranteed to apply.
  - **Tests.** A `git apply --check` test covers each case above.
- **The minimum.** A file's minimum is its header plus the **smallest legal prefix** of its
  first hunk:
  - for a modification, up to the first context line after the first change, or the whole hunk
    when no context line follows. A hunk shaped `ctx×3, +×500, ctx×3` cannot be cut inside its
    change run, so its minimum is the whole hunk;
  - for a new file, its first line.

  A file whose minimum does not fit its share, or is over `PER_FILE`, is **cut**: it gets no
  content and appears in the manifest. When a file is cut for this reason, its unused share
  flows back into the tier, and the cut does **not** stop later tiers from filling. Only a
  source file cut for lack of budget does that. Leg 1's replay reports how many files are cut
  because their first hunk cannot be divided.
- **What a truncated file records.** Its manifest entry says how many lines of its section were
  kept, so Measure can tell how much survived.
- **Determinism.** Files are ordered by path where order matters, so the same state always
  gives the same bytes, and therefore the same hash and the same file.
- **Measured on the-one's branch `0e4dfa06`:** 81 source files, 251 KB of diff text.
  - Smallest first would keep 63 files and cut the core of the change:
    `subagents/manager.py`, `subagents/tools.py`, `_subagent_runs.py`, `agent/factory.py`.
  - Equal shares give each of the 81 files roughly 0.8 KB: its header and opening lines.
- Rationale: every source file is represented, the work since the last commit comes first,
  and prose cannot crowd out code.
- Trade-off: on a very large change, each file's share is thin. The manifest carries the rest.
  Measure judges whether the shares are useful.

**DD3: Withholding looks at the file's diff, not at the whole file.**
- **Today**, a file whose old or new blob is over 64 KB is withheld whole and never named, even
  when its change is three lines. On `0e4dfa06` that withholds four core source files:
  - `db/repositories.py` and `db/schema.py`, whose blobs are 175–218 KB but whose diffs are
    only 1.3–1.5 KB;
  - `web/api.py` and `web/app.py`, with diffs of 13.7 KB and 9.6 KB.
- **New rule:**
  - A file whose diff is over the per-file limit is **truncated** (DD2), not withheld.
  - A file is still withheld for size (reason `size`) when:
    - **either blob is over `MAX_SCAN`, about 1 MB.** Leg 1 fixes the value. This bounds the
      text that is decoded, held in memory and scanned. Without it, a 7 MB data file would
      produce a 7 MB section that every secret pattern runs over.
    - **its blob is missing from the temporary store.** Blobs over `BIG_FILE` (8 MB) are never
      written there.

    The code tests both conditions explicitly. Today one condition covers both ("missing" or
    over `MAX_DIFF`). A committed 9 MB blob in the alternate store reports a real size, not
    "missing", so only the explicit size test catches it.
  - The per-section `MAX_DIFF` clause is dropped from all three places that enforce it:
    `_build_diff`, `recheck_diff` and the state-file reader. The **total** stays at most 64 KB
    everywhere.
  - **A cumulative scan budget** (`SCAN_BUDGET`, about 16–32 MB; Leg 1 fixes it) bounds the
    total patch text that is read and scanned. Eligible files are scanned in fill order, tier
    by tier, then by path.
    - **Past the budget,** a file is **cut**: it is named in the manifest only after its path
      passes the deny list and the path scan, and its content is never stored.
    - **Never stored unscanned.** Content that was not scanned is never stored. A test pins
      this.
- **The other rules are unchanged:**
  - the deny list by name;
  - the secret scan over **every** line of the file's whole diff, before any truncation. A hit
    withholds the whole file;
  - a path that is not valid UTF-8.

  New: a path that itself matches a secret pattern is withheld, since paths now appear in the
  manifest.
- **Counts.** The change records withheld counts **per reason** (`name`, `size`, `secret`, with
  non-UTF-8 paths counted under `name`) and **per kind** (`source`, `test`, `other`). A withheld
  path is still never recorded anywhere.
- **The owner accepted the loosening** (2026-12-18). It was a Flight 1 privacy rule, based on
  the guess that large blobs are data dumps. The measurement shows that guess is wrong for code.
- Rationale: a small edit to a large core file is exactly what a training query needs.
- Trade-off: content from large files now reaches committed diffs. Up to 8 KB of each such
  file's diff is kept, and it is scanned like everything else.

**DD4: A manifest beside each stored diff.**
- **What it is:** `changes/<sha256>.json`, schema `doodlebug.manifest/1`, named by the hash of
  its own bytes. It is written atomically and only once, like the diff.
- **Entries.** It lists **every non-withheld file** of the change, sorted by path. Each entry
  holds:
  - `path`;
  - `status` (`A`, `M`, `D` or `T`);
  - `kind`;
  - `recency`;
  - `added` and `removed` line counts, null for binary files;
  - `kept`: `whole`, `truncated` or `cut`.
  Truncated entries also hold the number of lines kept (DD2).
- **Bound to its diff.** The manifest holds its diff's hash, and reading it checks that hash, so
  a record cannot pair a manifest with a different diff.
- **Cap.** Leg 1 sets a cap on entries and bytes. The budget is at most 128 KB for the-one's
  branch, measured.
  - Past the cap, a count of the files not listed (`unlisted`) is kept, with no names.
  - The counts always satisfy `files + cut` = non-withheld files, and `manifest entries +
    unlisted` = non-withheld files. `cut` counts every non-withheld file with no content kept,
    listed or not.
  - Reading and storing enforce the manifest's own cap. `read_change`'s `MAX_DIFF` check
    applies only to diffs.
- **Diff and manifest together.** A change that stores a diff always stores a manifest. A change
  whose files are all withheld stores neither.
- **The record's `change` block** gains optional fields in `record/2`. A 0.2.0 reader keeps
  unknown keys as extras, so this needs no version bump:
  - `manifest`, its hash;
  - `truncated`, a count;
  - `withheld_by` and `withheld_kinds`, the DD3 counts;
  - `fingerprint`, from DD6;
  - `fill`, a marker naming these fill rules.

  `cut` comes to mean "files with no content kept", and `files` "paths with any content". A
  change with no `fill` marker was written by 0.2.0's path-order fill, and Measure tells them
  apart by it. In 0.3.0 these are **typed, optional fields** of the `Change` dataclass, not
  extras. A 0.2.0 reader keeps them as extras, and its `_validate_change` ignores them, so
  0.2.0 tolerates 0.3.0 records.
- **Strict validation of the new fields.** Today `_validate_change` (`results.py:815`) never
  looks at `extra`, so a garbled field would pass as an unknown extra. In 0.3.0 each new field
  is typed and validated when present:
  - a hash is 64 lowercase hex characters;
  - a count is a non-negative integer;
  - `withheld_by` and `withheld_kinds` take only their known keys;
  - `fill` is a known marker.

  - `target_source` (DD5) is one of its three values, and is present only when `target` is
    not null.

  `from_json` and `validate` reject bad values. A record without these fields, from 0.2.0,
  stays valid.
- **A recheck only removes content.** `recheck_diff` rechecks the kept text only. When it
  withholds a file, it drops that file's manifest entry and fixes `files`, `truncated`,
  `withheld_by` and `withheld_kinds`.
- **The state file** becomes `doodlebug.runstate/2`, carrying the manifest's text beside the
  diff. The reader's key sets (`_TOP`, `_CHANGE`, `runstate.py:977-981`) gain the new keys, and
  the reader checks the manifest:
  - its schema and its cap;
  - clean paths that pass the deny list and the secret scan;
  - its diff hash;
  - `files` equal to the number of `whole` and `truncated` entries, which also equals the
    number of distinct paths in the diff.
- **At `record`.** `check_state` rechecks the diff as today. When it newly withholds a file, it
  drops that file's manifest entry too and updates `withheld_by` and `withheld_kinds`, so the
  state, the manifest and the record always agree.
- **Upgrades.** The version transitions:

  | `begin` by | `record` by | Result |
  |---|---|---|
  | 0.3.0 (`runstate/2`) | 0.3.0 | the state is used |
  | 0.2.0 (`runstate/1`) | 0.3.0 | refused with a note; the state is captured at record time |
  | 0.3.0 (`runstate/2`) | 0.2.0 | refused by 0.2.0's reader; captured at record time |
- **`dbug status`** adds three things to its `changes` counts:
  - manifests that are missing or corrupt;
  - manifests no record refers to;
  - totals of `withheld_by` across records, so "how much is withheld, and why" can be seen
    without opening files.

  Status already counts only `*.diff` files as diffs (`_dir_files(..., ".diff")`), so a `.json`
  sidecar is never counted as a diff. The results directory's total file count and size do
  include the sidecars, so the totals report what recording really adds. The summary is still
  recomputed on every call from the files, with nothing cached (Flight 1's DD7 contract).
- Rationale: one manifest per change, deduplicated like the diff. It also keeps a selected
  run's record within its 8 KB budget: the-one's branch alone would need 15–20 KB of manifest.
- Trade-off: a second file per stored change.

**DD5: The target branch.** It is resolved in one library function that the CLI's `begin` and
`record`, and doodlebug's own hook, all call. The first that applies wins:
1. `--target`;
2. `[results] target` in `doodlebug.toml`, a new key, validated as a branch name by the same
   rules as the record's `target`;
3. the branch `origin/HEAD` points to, read with a read-only `git symbolic-ref`;
4. none: the diff is against HEAD, as now.

A note says which applied. The record also stores where its target came from, in an optional
top-level `target_source` field (`flag`, `config` or `inferred`), so Measure can tell them
apart.
- **One function, four callers.** The target reaches the code from four places today:
  - `cli.py` `begin` (`:296`);
  - `_state_for` (`:339`, `:347`);
  - `record_run`, which falls back to `state.target` (`results.py:1629`);
  - `tests/recording.py:126`.

  All four call `resolve_target`.
- **Inference.** It uses `git symbolic-ref --quiet --short refs/remotes/origin/HEAD` through
  `git.run`, as `git.current_branch` already does. It strips the `origin/` prefix, and the
  result must pass the record's `target` rules. doodlebug's own repository has **no**
  `origin/HEAD`, which is one reason to set the target explicitly.
- **The nearer merge base.** `base_of` computes the merge base of HEAD with each of
  `origin/<target>` and local `<target>`, where they exist, and compares the two **merge
  bases**, not the branch tips. That way a stale remote does not pull already-merged work into
  the diff.
  - **One descends from the other:** use the descendant. A new `git.is_ancestor` helper
    (`merge-base --is-ancestor`) decides this.
  - **Neither descends from the other** (diverged): prefer the remote's.
  - **Only one exists:** use it.
  - **Neither exists:** no base, with the existing notes. That includes "shares no history",
    which today is returned for the first ref found even when its merge base is None
    (`runstate.py:719-723`). The new code keeps that note.
- **On the target branch itself**, the base is HEAD (or the remote's tip), and the diff is the
  uncommitted work. That is correct, and a test pins it.
- **With a state, the state decides.** `record --state` takes `target` and `target_source`
  from the state file (`runstate/2` gains `target_source`), and does not call
  `resolve_target`.
  - Otherwise a `begin` that resolved no target, and so made an `against: head` diff, could be
    followed by a `record` that infers `main`. The record would then say `target=main,
    base=null`, contradicting its own state.
  - `record_run`'s fallback "take the state's target only when none was given"
    (`results.py:1629`) becomes "always the state's", except for an explicit `--target`.
- **A state file must still match.** The "`--target` differs from the state's" refusal
  (`cli.py:339`) compares only an **explicit** `--target`. A target from the config or from
  inference never refuses a state.
- **doodlebug's own `doodlebug.toml`** sets `target = "main"`, but only at the release, after
  `uv tool install` puts 0.3.0 on this machine. Until then, the installed 0.2.0 tool would
  refuse the key, the same break as DD7. That includes the doodlebug MCP server this
  repository's sessions use. Until the release, doodlebug's development runs keep diffing
  against HEAD.
- Rationale: projects say what they mean, inference covers projects that say nothing, and
  doodlebug's development runs get whole-branch diffs too.
- Trade-off: whole-branch diffs are larger, so more is truncated or cut. DD2's recency order
  keeps the newest work first.

**DD6: The change says which state it came from.**
- When a record's first attempt passes and a later attempt fails, the record's `state` describes
  the first attempt, and its `change` comes from the failing one (`results.py`, the "later
  failing attempt" branch).
- `change.fingerprint` now names the state the diff was taken from. Tests cover two cases:
  - pass then fail: the fingerprint is the later attempt's;
  - fail then fail: the change and its fingerprint stay those of attempt 1.
- Measure decides which one a training query uses. After this flight it can tell them apart.

**DD7: the-one names its target, after the release.**
- **The change.** A PR in the-one, made in the plain clone, adds `[results] target = "main"` to
  its `doodlebug.toml`. Its owner reviews and merges it.
- **Order is required.** doodlebug 0.2.0 refuses unknown `[results]` keys (`config.py`,
  `_check_keys`). the-one's config is read by search as well as by recording, so merging the PR
  before 0.3.0 is installed would break the-one's searches. The order is:
  1. doodlebug 0.3.0 is released;
  2. `uv tool install` upgrades it on this machine;
  3. the-one's PR is merged.

  The PR description says so.
- **No hook change.** Records keep working with 0.3.0: the new fields are optional, and the hook
  accepts any `dbug` from 0.2.0 on.

**DD8: Tests stay cheap.**
- **Pure tests.** The fill, the truncation, the shares and the manifest are pure functions over
  parsed sections, tested without building git repositories.
- **Git-building tests only where git is the point:**
  - the target inference and the nearer base;
  - `git apply --check` of a truncated diff;
  - one end-to-end `begin` and `record` of a branch with committed and uncommitted work.
- **Budget.** `tests/test_runstate.py` (13.6 s at the Flight 1 debrief) grows by at most about
  3 s, measured as the median of three runs and reported by the leg. This is a soft budget.
  It holds only if git-building tests stay at about five, since one end-to-end `begin` plus
  `record` costs 1–2 s.
- **Inverted tests.** Tests that pin the old behaviour are inverted in the same leg, not deleted
  silently:
  - `test_code_files_come_before_tests_and_the_cap_cuts_tests_first`;
  - `test_tests_follow_code_when_all_fit`;
  - the size-withholding test;
  - the `runstate/1` pins.

### Prerequisites
- [ ] Commit `08912b1` (Mission 02's Flight 2 insertion and renumbering) reaches `main`. PR #4
  was squash-merged before that commit, so it exists only on `flight/01-debrief`. The flight
  branch is cut from a `main` that has it.
- [x] Our plain clone of the-one (`workspaces/rec/the-one`, at `8cec1e34`) holds `e060aa96`,
  `0e4dfa06` and `origin/flight/01-the-engine`, and `origin/HEAD -> origin/main`. Verified
  2026-12-18.
- [x] doodlebug 0.2.0 is installed as a tool (`dbug --version`).
- [x] the-one's `doodlebug.toml` has no `[results]` table today, so DD7 adds one.
- [ ] The-one's owner is available to review and merge the DD7 PR after the release.

### Pre-Flight Checklist
- [x] All open questions resolved
- [x] Design decisions documented
- [ ] Prerequisites verified (`08912b1` on `main`; the owner's availability for the PR)
- [x] Validation approach defined
- [x] Legs defined

---

## In-Flight

### Technical Approach
- **`runstate.py`:**
  - `_build_diff` collects every eligible section, now including those whose blobs are large,
    and records each one's kind, recency and line counts.
  - The withholding rules run first, over whole sections (DD3).
  - A new pure fill function replaces `_finish`. It applies DD2 and returns the kept text and
    the manifest.
  - Recency comes from two `diff-tree --raw` path lists: base to HEAD, and HEAD to state. Both
    run inside the existing scratch environment.
  - `RunState`, the state file (`runstate/2`) and `check_state` carry the manifest.
  - `store_change` writes both files.
  - `base_of` takes the nearer base.
  - A `resolve_target` function implements DD5.
  - The fill, the truncation and the manifest go in a **new module** (for example `change.py`),
    because `runstate.py` is already 1,292 lines.
    - It has the same import rules (`git`, `config`, `discover`, `errors` only), and nothing
      outside `runstate` and `results` imports it.
    - `CLAUDE.md` gains its seam line.
    - The per-file limit and the caps are function parameters with module defaults, so Leg 1's
      measurement needs no code change.
- **`results.py`:**
  - `Change` and its JSON gain DD4's optional fields and DD6's fingerprint, validated strictly
    but optional on read.
  - The summary counts manifests and sums `withheld_by`.
- **`config.py`:** `[results] target`.
- **`cli.py` and `tests/recording.py`:** call `resolve_target` and report its note.
- **Docs:**
  - `docs/interface.md`: the change section is rewritten for the fill, the kinds, truncation,
    the manifest, the new withholding rule and the target.
  - `CLAUDE.md`: its "A stored diff withholds, whole, any file … over 64 KB" sentence.
  - The scaffold README's `changes/` text.
  - `docs/ci-recipe.md`: where a target comes from in CI.
  - The README, where it mentions stored changes.

### Checkpoints
- [ ] The fill, truncation and manifest are covered by pure tests. A truncated diff passes `git
  apply --check` against its reference tree.
- [ ] Withheld counts are split by reason and kind, and a large blob with a small diff is kept.
- [ ] **Fitness on real output, before release.** In a fresh plain clone of the-one, run the
  development build's `dbug begin` at `0e4dfa06` with `--target main`, with `--out-state` and
  `--out` outside the clone. Then list the stored diff's files and read the manifest. Expected:
  - at least one `source` file kept whole or truncated;
  - `db/repositories.py`, `db/schema.py`, `web/api.py` and `web/app.py` in the diff or the
    manifest, not withheld;
  - at least one test file kept (the test reserve) when the change has tests;
  - no `other` file kept while a `source` file is cut for lack of budget. A source file cut
    because its first hunk cannot be divided does not count against this;
  - the measured `PER_FILE` setting, the begin time and the manifest size recorded in the
    flight log.
- [ ] The target resolves in the order `--target`, then the config, then `origin/HEAD`. The
  nearer base is used. An explicit `--target` alone can refuse a state.
- [ ] Flight review done, PR merged, 0.3.0 tagged and installed. doodlebug's own
  `target = "main"` is then committed, and the next development run's record says `against:
  base`.
- [ ] the-one's DD7 PR is merged by its owner, after 0.3.0 is installed.
- [ ] **Fitness on a real red-first run.** In the clone, on a scratch branch: committed source,
  plus an uncommitted new failing test, run through `scripts/run-tests.sh` under the-one's
  safety rules. Expected: the stored diff holds source files, the manifest names the rest, and
  the run's record says `against: base`.
- [ ] HAT: the owner opens real stored diffs and judges them fit for a training query.

### Adaptation Criteria

**Divert if**:
- `dbug begin` on `0e4dfa06` takes more than 10 s (Flight 1's limit). Scanning every
  section, including large-blob files, is the new cost.
- The replay's stored diff holds no source file, or equal shares leave most source files cut.
  That would mean the share rule needs rethinking before the release.
- The manifest for `0e4dfa06` exceeds 128 KB.
- A truncated diff cannot be made to pass `git apply --check` without line-level surgery beyond
  rewriting hunk headers.

**Acceptable variations**:
- The extension list, the `PER_FILE` value (6–16 KB), `TEST_RESERVE` (15–25%), `MAX_SCAN`,
  `SCAN_BUDGET`, the manifest caps, and field names.
- Moving the fill and manifest code into a new module.
- The `fill` marker's spelling.

### Legs

> **Note:** These are tentative suggestions, not commitments. Legs are planned and created one at
> a time as the flight progresses. This list will evolve based on discoveries during
> implementation.

Each leg updates the docs for what it changes.

- [ ] `fill-and-manifest` (high risk). Delivers DD1–DD4, DD6 and DD8:
  - kinds and recency;
  - the withholding rule based on each file's diff, with counts by reason and by kind;
  - the equal-share fill with truncation;
  - the manifest sidecar;
  - `runstate/2`;
  - the record's new `change` fields and `change.fingerprint`;
  - the status counts;
  - the inverted tests.

  It ends with the real-output replay at `0e4dfa06` (first fitness checkpoint).
- [ ] `default-target` (medium risk). Delivers DD5:
  - `[results] target`;
  - `origin/HEAD` inference;
  - the nearer merge base;
  - `resolve_target` used by all four callers, with `target_source` recorded;
  - `git.is_ancestor`;
  - the docs and the CI recipe.

  doodlebug's own `target = "main"` is **not** part of this leg (see the release step).
- *Release:* a Flight Director step with the owner, not a leg:
  1. the flight review of Legs 1–2;
  2. the PR merged;
  3. 0.3.0 tagged;
  4. `uv tool install` upgrades this machine;
  5. then a one-line commit adds `target = "main"` to doodlebug's `doodlebug.toml` (DD5).
- [ ] `the-one-target-and-check`:
  - DD7's PR in the plain clone, merged by the owner after 0.3.0 is installed;
  - the red-first run in the clone, under the-one's safety rules (`scripts/run-tests.sh` only,
    `THE_ONE_TEST_NETNS=1`, `THE_ONE_TEST_HISTORY=0`, at most 3 lanes), with its stored diff
    and manifest checked (second fitness checkpoint).
- [ ] `hat-stored-diffs` *(optional; the owner opted in)*:
  - The owner opens the stored diffs from the clone's red-first run, and later from real
    the-one work, and judges whether each holds what a training query needs. Fixes happen
    along the way.
  - Its last step depends on the-one's owner doing real work after the PR merges. That
    dependency is named up front (Flight 1 debrief, Methodology Observation 2), and the leg may
    land without it if the owner says so.

---

## Post-Flight

### Completion Checklist
- [ ] All legs completed
- [ ] Code merged
- [ ] Tests passing
- [ ] Documentation updated

### Verification
- **The fast suite and `ruff` pass.** `tests/test_runstate.py` grows by no more than 3 s.
- **New tests cover:**
  - the tier order;
  - equal shares and the per-file limit;
  - truncation that `git apply --check` accepts;
  - the cut minimum;
  - the test reserve: used by tests when they need it, and returned to source when they
    don't;
  - determinism (the same state gives the same hash);
  - `git apply --check` for each truncation case: a modification cut after a context line, a
    hunk that cannot be divided, a new file, a deletion kept whole or cut, a type change kept
    or cut as one unit, a context line ending in a no-newline marker, and CRLF. The cases are
    batched into a few git calls to fit DD8;
  - a property test: every kept truncated prefix ends at a context line or at a hunk end;
  - the scan budget: content past it is never stored;
  - the count relations (`files + cut`, entries plus `unlisted`);
  - the `MAX_SCAN` and missing-blob size withholds, tested separately;
  - a run artifact committed on the branch kept out of the diff;
  - the manifest's entries and cap, its binding to its diff's hash, and the strict validation
    of the new `change` fields;
  - withheld counts by reason and kind;
  - a large blob with a small diff being kept;
  - a secret-shaped path withheld (built by concatenation, as `CLAUDE.md` requires);
  - `runstate/1` refused with a fallback;
  - `change.fingerprint` on pass-then-fail and on fail-then-fail;
  - the target precedence and the nearer base (descendant, diverged, one missing);
  - a `begin` with no target followed by a `record` that would infer one: the state's target
    wins;
  - status counting manifests.
- **Fitness on real output** (the debrief's lesson: check the content, not just that it
  exists):
  - the replay at `0e4dfa06` before the release;
  - the red-first run in the clone after it.

  Each lists the stored diff's files, and passes only if a source file is kept.
- **After the release:** doodlebug's own records made after `target = "main"` lands say
  `against: base`, and every stored diff of theirs has a manifest.
- **No behavior test.** The fitness checks are shell checks with an exact expected result, and
  the human judgment of "fit for a query" is the HAT.
