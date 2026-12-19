# Flight: Usable stored changes

**Status**: completed
**Mission**: [Learn from test runs](../../mission.md)

## Contributing to Criteria
- [ ] **Every test run is recorded**, the remaining part: "a record keeps enough to rebuild, at
  training time, the change the run tested, even after the branch is squash-merged and deleted".
  Flight 1 stored diffs, but none of the-one's 4 holds a source or test file (Flight 1 debrief,
  Recommendation 1). A green run stores no change, so after a squash nothing tied it to its code
  (DD10).
- [ ] **Every test run is recorded**, the budget part: "the files recording adds to a project
  stay within a budget for count and size". Flight 1 budgeted each file, not a branch. One
  the-one sortie added 35 records and 5 stored diffs, 766 KB in all (DD9, DD11).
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

A record with a base is anchored to a commit that survives a squash, and it holds either a
stored change or a capped list of the paths it changed. A record with no base says so. What one
branch stores is bounded. A run of almost a whole tier is
stored as that tier and its exceptions. `dbug query` is unchanged, because the-one's gate pins
it.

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
- [x] Should a branch keep one stored diff per failing run (the-one's sortie 31 debrief)? → No.
  A byte budget per key, filled first come first served (DD9).
- [x] What survives a squash merge, for a green run? → its base and a capped list of the paths
  it changed (DD10).
- [x] Why are green records 27 KB? → a run of all but 7 files of a tier lists all 557. Store it
  as the tier and its exceptions (DD11).
- [x] Can 0.3.0 change `dbug query`? → No. the-one's gate pins it (DD12).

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

In `capture`, recency costs **one** extra `diff-tree -r --raw -z --no-renames` call, HEAD to
the state, beside the main base-to-state list. A file in both is `uncommitted`, and a file only
in the main list is `committed`. A clean tree needs no extra call. The extra call carries the
same pathspecs (the results directory and `[results] exclude`), inside the existing scratch
environment. *(Corrected at the debrief: it said two calls.)*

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
kinds, never on which tests failed (DD1). The `state-file-v2` replay reports how the reserve was used.

Within a tier:
- **Equal shares.** Every file is offered the same share of what is left: the level at which
  `sum(min(section size, level, PER_FILE))` equals the remaining budget. A file smaller than its
  share is kept whole. The rest is offered to the next tier.
- **The per-file limit** (`PER_FILE`) starts at about 8 KB. The `state-file-v2` replay settles it by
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
    change run, so its minimum is `ctx×3, +×500` and the first trailing context line, two lines
    short of the whole hunk. *(Corrected at the debrief: the rule, as Leg 1 implemented it.)*;
  - for a new file, its first line.

  A file whose minimum does not fit its share, or is over `PER_FILE`, is **cut**: it gets no
  content and appears in the manifest. When a file is cut for this reason, its unused share
  flows back into the tier, and the cut does **not** stop later tiers from filling. Only a
  source file cut for lack of budget does that. The `state-file-v2` replay reports how many files are cut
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
    - **either blob is over `MAX_SCAN`, about 1 MB.** The `withhold-and-fill` leg fixes the value. This bounds the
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
  - **A cumulative scan budget** (`SCAN_BUDGET`, about 16–32 MB; the `withhold-and-fill` leg fixes it) bounds the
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
- **Cap.** The `fill-and-truncate` leg sets a cap on entries and bytes. The budget is at most 128 KB for the-one's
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

**DD9: What one branch stores is bounded.**
- **Measured** on the-one's sortie 31 (PR #444, squash-merged 2026-12-19):
  - 35 records, 479 KB;
  - 5 distinct stored diffs, 287 KB (63.5, 64.2, 49.3, 64.2 and 46.1 KB);
  - three of the diffs are 63–64 KB, written within 3 minutes of each other at the same commit,
    and differ only in small edits.

  Flight 1 budgeted each file (records 8 KB or 64 KB, diffs 64 KB) but not a branch. The-one's
  debrief asks doodlebug "whether a branch should keep one saved diff per run". After DD5, each
  diff holds the whole branch, so successive diffs on one branch repeat more of each other.
- **The goal:** about two full stored changes per key. On sortie 31 that keeps the first two of
  the five diffs and drops the near-duplicates, about half the bytes. A budget that kept four of
  the five would save only about 11% (design review, cycle 3).
- **The rule.** Each key has a change budget, `KEY_CHANGE_BUDGET`. It is about 160 KB, a module
  default; the `lean-changes` leg fixes it from the replay.
  - **The first slot.** A key with no stored change yet stores the next failing run's change.
    That is a rule, not arithmetic: one diff plus its manifest can exceed a low budget.
  - **A change with nothing to store** (every file withheld, `hash: null`) stores nothing and
    does not use the first slot.
  - **Within the budget,** a failing run's change is stored as now.
  - **A repeat costs nothing.** A change whose diff and manifest pair is already stored is always
    referred to. The same diff with a different recency gives a different manifest, so the pair
    is the unit.
  - **Past the budget,** the change is recorded with nothing stored. Its shape is the one 0.2.0
    already accepts for a change with no hash:
    - `hash: null`, `manifest: null`, `bytes: 0`, `files: 0`;
    - `cut` set to every non-withheld file;
    - the withheld counts as usual;
    - `fingerprint` and `against` set;
    - a new typed field, `stored`, saying why.

    `stored` is a closed set with one value, `over_budget`. 0.3.0 accepts it only with that
    shape. DD4's count relations still hold: `files + cut` = non-withheld files. The record
    carries a trace instead (DD10).
- **Counting a key's bytes**, at record time, in `results.py`, just before the `store_change`
  call (`results.py:1770`):
  - **Which records.** Records are matched on their `key` field, never on file names: a branch
    `foo` is a file-name prefix of `foo-bar`, and odd names are hashed. A file-name prefilter is
    allowed when each candidate's `key` is then checked. Reading stays bounded by the existing
    `MAX_FILES` and `MAX_READ`, and an unreadable record is skipped, as `_read_records` does.
  - **Which bytes.** Each distinct diff and manifest the key's records refer to counts once, by
    its file size. A missing or corrupt file counts 0. A 0.2.0 record's diff counts, and it has
    no manifest.
  - **A soft budget.** `record_run` takes no lock, so two recorders racing on one key can each
    see room and overshoot by about a diff each. `store_change` stays atomic. The docs call the
    budget soft.
- **A module default, not a config key.** A new `[results]` key would break the installed 0.2.0
  tool, as DD7 explains, and nothing yet needs per-project tuning.
- **DD1 still holds.** What a stored change holds depends only on the state. Whether it is
  stored depends only on the order of runs and the bytes already stored, never on which tests
  failed.
- **`dbug status`** reports the total of changes not stored because of the budget, and a capped
  list of the keys concerned. It stays bounded and recomputed on every call (Flight 1's DD7).
- **Rejected alternatives:**
  - *Replace a key's older diff with the newer one.* Committed records refer to their diffs by
    hash, so they would point to nothing.
  - *Store each file once, shared between diffs.* That means many small files, the opposite of
    the concern. Equal shares also change between runs (DD2), so a truncated file's text rarely
    repeats.
- Rationale: the red-first run, which the mission needs most, comes first on a branch.
  Near-duplicates later on stop adding bytes.
- Trade-off: on a long branch, late failures keep only their trace. Measure gets fewer, more
  distinct examples per branch.

**DD10: A record says what survives a squash, and what it touched.**
- **Measured.** PR #444 was squash-merged as `6bc4ddb8`.
  - 34 of sortie 31's records name `8cec1e34`. That commit is on `main`, because the work stayed
    uncommitted until the end, so these records survive.
  - The last record names `994fbe9c`, which is only on the sortie branch. Its `tree` matches no
    surviving commit. It is green, so it has no change. Once the branch is deleted, nothing ties
    it to the code it tested. GitHub keeps `refs/pull/444/head`, but a plain clone does not
    fetch it, so doodlebug does not rely on it.
- **`commit` and `key.branch` stay, as labels.** The docs say they may not resolve after a
  squash. What rebuilds a run is `base` plus the stored change, or, with less detail, the trace.
- **When a record is anchored.** A record is anchored when it has a `base`. The base is on the
  target, so it survives a squash.
  - Today a green record gets `base` only when a target was given (`new_record(base=state.base)`).
    After DD5 it gets one whenever a target resolves. A test pins that for a green record.
  - **Not anchored:** with no base (`against: head`, a `--commit` run with no base, or a shallow
    CI clone), the trace holds the HEAD-to-state paths and anchors nothing after a squash. Those
    records say `base: null`, and the docs say so.
  - **A known limit of DD5:** a local `main` ahead of `origin/main` can give a base that was
    never pushed.
- **The trace is a capped view of the manifest, made at record time.** It is a new optional
  top-level `trace`, written by `results.py` from the manifest the state already carries (DD4,
  `runstate/2`).
  - **No new state-file field and no new git call.** The trace inherits the manifest's privacy:
    - files withheld by name, size or content never appear in it;
    - a file that `check_state` newly withholds is already gone from the manifest.
  - **What it holds:** the manifest's paths in DD2's fill order (kind, recency, then path),
    capped at `MAX_TRACE` (about 1 KB of paths; the `lean-changes` leg fixes it), and three counts: `total`
    (the manifest's entries plus its `unlisted`), `unlisted` (paths past the trace's cap) and
    `withheld` (from the change's counts).
  - **When it is written:** on a record with a built manifest but no stored manifest. That is a
    green run, or a failing run past DD9's budget.
  - **When it is absent:** when no diff was built, for any of these reasons:
    - `[results] diff = false`, which the trace respects;
    - more than `MAX_DIFF_FILES` eligible files;
    - the "patch did not match" return in `_build_diff`;
    - a capture without a diff.

    The existing notes say why. These are the only cases in which a failing record has neither
    a stored manifest nor a trace.
  - **Green, then failing.** When a later attempt fails and its change is stored
    (`results.py:1747`), the trace is dropped. A record never holds both a stored manifest and a
    trace.
- **Measured cost.** Sortie 31 changed 94 paths, 6 KB of names. At 1 KB, a trace lists about
  the first 15 paths, source files first, and counts the rest. It adds about 1.3 KB to a green
  record, about 36 KB over sortie 31's 28 green records.
- **What it buys.** A green run now says "a change touching these files passed these tests". For
  Measure that is a weak negative example, and its paths link it to the key's stored changes.
- Trade-off: a green run's code still cannot be rebuilt exactly after a squash, only its base
  and leading paths. Storing content for every green run is the growth DD9 bounds.

**DD11: A run of almost a whole tier is stored as the tier and its exceptions.**
- **Measured.**
  - At `8cec1e34` and at `994fbe9c`, the-one's `cheap` tier (`tests/test_*.py`) holds 564 files.
  - Its unit runs ran 557, 559 or 560 of them, so 4–7 tests were left out each time. The last
    run left out 7 live and sandbox tests (`test_aiat.py`, `test_anthropic_live.py`,
    `test_box_isolation.py`, `test_builtin_tool_sandbox.py`,
    `test_input_tokens_cross_provider_live.py`, `test_ollama_recovery_live.py` and
    `test_pty_sandbox.py`).
  - The tier shorthand needs an exact match, so all the ids are listed. The 28 green records of
    sortie 31 take 428 KB of its 479 KB, almost all of it `ran.ids`.
- **The rule.** When an attempt's ids are a subset of a tier, missing at most `MAX_EXCEPT` of
  its ids, the attempt stores a new optional field, `ran.tier_except: {tier, ids}`.
  - `MAX_EXCEPT` is a count, about 100, at most `MAX_RAN`. The `lean-ran` leg fixes it.
  - `count` and `hash` still describe the whole list, as now.
  - An exact tier still wins. Otherwise the tier with the fewest exceptions wins, with ties
    broken in `TIERS` order. `_build_ran` gains the subset test; today it tests only exact
    equality.
- **Old readers stay correct.** 0.2.0 keeps unknown keys as extras. The new form therefore
  writes `tier: null`, `ids: []` and `truncated` equal to `count`. A 0.2.0 reader sees "this
  many ran, names not kept" and derives no passes from it:
  - `_validate_ran` accepts it, and skips the skipped-in-ids check while `truncated` is set;
  - `_Facts.add` derives passes only when `not ran.truncated`;
  - `_tier_pass` is never reached.

  It never reads the record as "the whole tier ran". The design review, cycle 3, checked every
  reader of `ran` (only `results.py` reads it).
- **What 0.3.0 changes,** each place with its own test:
  - **`_validate_ran`:** a third branch, besides "a tier" and "a list". `tier` is null,
    `truncated` equals `count`, `ids` is empty, and `tier_except` holds a known tier and sorted,
    unique ids.
  - **`_Facts.add`:** an attempt with `tier_except` counts as `(tier, skipped | partial | except
    ids, cut, failing)`, so the tier passes minus the exceptions. It is exempt from the `not
    ran.truncated` gate.
  - **`_tier_pass`:** an excepted id never counts as a pass.
  - **`add_attempt`:** no "N test id(s) were not listed in `ran`" note for this form
    (`results.py:1402`).
  - **The id budgets:** the exception ids count toward `MAX_RAN_TOTAL`, like `skipped` and
    `partial`.
- **Gain:** a green unit-run record drops from 27 KB to about 2 KB. A record with its ids
  removed measured about 1.5 KB.

**DD12: `dbug query` does not change in this flight.**
- **The pins.** Since sortie 31, the-one's gate calls doodlebug through
  `scripts/test_history/picker.py`, which pins:
  - schema `doodlebug.query/1`;
  - `dbug --version` at 0.2.0 or later, read within 10 s;
  - the argv `query --repo R --config R/doodlebug.toml --budget 100% --shape a
    --refresh-budget N [--rev REV] -- QUERY`;
  - a 60 s limit on the call;
  - these answer fields: `id.path`, `rank`, `passage.start_line` and `passage.end_line`,
    `query.mode` and `index.without_vectors`.
- **Why it matters.** On any mismatch, the gate prints `picker: none (<reason>)` and passes
  quietly. The-one's debrief rates that silence Important.
- **The rule.** This flight changes none of these: not `dbug query`'s flags, its output schema,
  its `--version` format, or the fields above.
- **The config is on the query path.** `config.load` parses `[results]` and rejects unknown keys
  (`config.py:205-214`), so DD5's `[results] target` is on it too. An invalid `target` would
  make the picker quietly return "none". The `default-target` leg adds a test: a query under a config with a valid
  `[results] target` answers normally.

  A leg that needs to change any of this diverts.
- **The check,** at the release (see Legs). It runs `dbug` directly in the plain clone, never
  `picker.py`, once with the development build (`.venv/bin/dbug`) and once with the installed
  0.3.0.
  - **The environment is the picker's:** `HF_HUB_OFFLINE=1` and `DOODLEBUG_AUTO_INDEX=0`, with
    `DOODLEBUG_CONFIG` unset.
  - **The input is fixed:** the picker's argv with `--refresh-budget 20`, and the fixed query
    `subagent manager tool registration and run limits`.
  - **What passes:**
    - `dbug --version` parses as at least 0.2.0;
    - the answer's `schema` is `doodlebug.query/1`;
    - each field above is present in the answer;
    - the ranking is non-empty;
    - the call takes under 60 s on a warm index (after `dbug index`).

    The cold time is recorded for reference.

**DD13: A project can keep paths out of its stored changes.** *(Added mid-flight at the HAT,
2026-12-19, at the owner's direction.)*
- **Why.** In the `0e4dfa06` change, the-one's 35 eval fixture pages
  (`evals/subagents/fixtures/web/*.html`) are `source` by extension. They took 15,582 B (24%) of
  the 64 KB whole, while `web/api.py` (237 changed lines) kept 7 lines. The owner: "none of those
  evals should be in there."
- **The key:** `[results] exclude`, a list of globs in the same syntax as `[[tests]] exclude`
  (git glob pathspecs from the repository root, `:(top,glob,exclude)`). It is optional, and empty
  by default.
- **What it changes:** only the stored change. An excluded path is left out of the diff, the
  manifest and the trace, before every withholding rule and the fill, exactly as the results
  directory already is. It never reaches the budget.
- **What it does not change:**
  - the fingerprint, so flake evidence still groups by the same state;
  - test discovery and the query;
  - the per-key budget (DD9), except that excluded bytes are never counted.
- **It is counted, never named:** the change records `excluded` (the number of changed files
  left out by the config), so a reader knows something was left out on purpose.
- **Where it is read:** wherever the change is built (`begin`, `record`'s fresh capture,
  `for_commit`, `tests/recording.py`). A state file carries the result, not the list.
- **Order:** 0.3.0 refuses an unknown `[results]` key, so the-one adds `exclude` only after the
  next release is installed (DD7's order again).
- **Out of scope:** `.html` stays `source` in `change.kind_of`. A project that wants its data
  kept out names it here.

**DD14: Unused room buys wider context.** *(Added mid-flight at the HAT, 2026-12-19; the owner
left the call to the Flight Director, who put it in this flight so the-one upgrades once.)*
- **Why.** The red-first diff used 5,604 B of the 64 KB, and the owner called it "super sparse".
  DD2 stores git's 3 lines of context whatever room is left, so a small change, the common case
  for one failing test, never shows the code around it.
- **The rule:** after DD2's fill, if room is left, files kept **whole** are widened in fill
  order (tier, then path). Each file takes the widest context that still fits, and widening
  stops at a target total (`WIDEN_TO`, proposed at 32 KB: a diff query uses at most about
  30 KB, and DD9's per-key budget counts every stored byte).
- **Kept from DD2:** the tiers, the reserve, the cap, truncation and the cut. Truncated and cut
  files are never widened, since they mean no room was left.
- **Kept from DD1 and DD3:** the result depends only on the state. Widened text is
  secret-scanned like any other. A file whose widened text trips a pattern stays at its last
  passing level, and nothing more is stored or named. *(Amended at the design review: wider
  text contains the narrower, so the last passing level is safe.)*
- **By tier, then by level** *(amended after Leg 12's replays)*: all source files are widened
  level by level to the whole file before any test file, and `other` files (docs, config,
  data) are never widened. The red-first replay under a plain level-by-level rule spent 19,923
  of 23,975 B on 50 lines of the-one's `CLAUDE.md`, while `time_zones.py` never reached the
  whole file.
- **By line counts:** levels of 10, 25 and 50 lines, then the whole file. Each level is one git
  call (`--unified=<n>`), so git's own output is stored exactly. *(Settled at the design review.
  Pure re-hunking could not reproduce git's function-context hunk tails.)*
- **The fill id stays `tiers-shares/1`.** It names how files were chosen. A new id would make
  0.3.0 skip new records, and a wider `whole` patch is invisible to every reader.
- **The cost under DD9:** a small change's diff grows (red-first: 5.6 KB to about 18 KB), so a
  key holds about 5–8 distinct widened diffs before `over_budget`.

### Prerequisites
- [x] Commit `08912b1` (Mission 02's Flight 2 insertion and renumbering) reaches `main`. PR #4
  was squash-merged before that commit, so it exists only on `flight/01-debrief`. PR #5 carries
  it, as `077cc08`, together with this spec. The flight branch is cut from a `main` that has
  it.
- [x] Our plain clone of the-one (`workspaces/rec/the-one`, at `8cec1e34`) holds `e060aa96`,
  `0e4dfa06` and `origin/flight/01-the-engine`, and `origin/HEAD -> origin/main`. Verified
  2026-12-18.
- [x] doodlebug 0.2.0 is installed as a tool (`dbug --version`).
- [x] the-one's `doodlebug.toml` has no `[results]` table today, so DD7 adds one.
- [ ] The plain clone holds sortie 31's records. It is at `8cec1e34` today, without `6bc4ddb8`.
  A `git fetch origin main` in the clone brings `main` at or after `6bc4ddb8`, whose
  `.doodlebug/results/` holds them. The replays read them at `6bc4ddb8`, so they are
  reproducible. "Offline" means after this fetch. Needed by the `lean-ran` and `lean-changes`
  legs.
- [ ] The-one's owner is available to review and merge the DD7 PR after the release.

### Pre-Flight Checklist
- [x] All open questions resolved
- [x] Design decisions documented
- [ ] Prerequisites verified (`08912b1` on `main` via PR #5, done 2026-12-19; the clone fetch
  before the lean legs; the owner's availability for the PR)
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
    - The per-file limit and the caps are function parameters with module defaults, so the replay's
      measurement needs no code change.
- **`results.py`:**
  - `Change` and its JSON gain DD4's optional fields and DD6's fingerprint, validated strictly
    but optional on read.
  - The summary counts manifests and sums `withheld_by`.
  - `record_run` applies DD9's key budget just before `store_change` (`results.py:1770`),
    matching records on their `key` field. It writes the over-budget shape and `stored`, and
    writes the trace from the state's manifest (DD10). The trace is dropped when a later
    attempt's change is stored.
  - `Ran` gains `tier_except` (DD11), with its own branches in `_build_ran`, `_validate_ran`,
    `_Facts.add`, `_tier_pass`, `add_attempt`'s note and the id budgets.
  - The summary reports changes not stored because of the budget: a total and a capped list of
    keys.
- **`config.py`:** `[results] target`.
- **`cli.py` and `tests/recording.py`:** call `resolve_target` and report its note.
- **Docs:**
  - `docs/interface.md`: the change section is rewritten for the fill, the kinds, truncation,
    the manifest, the new withholding rule and the target. The record format gains the key
    budget, the trace, `tier_except`, and a sentence on what survives a squash merge.
  - `CLAUDE.md`: its "A stored diff withholds, whole, any file … over 64 KB" sentence.
  - The scaffold README's `changes/` text.
  - `docs/ci-recipe.md`: where a target comes from in CI.
  - The README, where it mentions stored changes.

### Checkpoints
- [x] The fill, truncation and manifest are covered by pure tests. A truncated diff passes `git
  apply --check` against its reference tree.
- [x] Withheld counts are split by reason and kind, and a large blob with a small diff is kept.
- [x] **Fitness on real output, before release.** In a fresh plain clone of the-one, run the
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
- [x] The target resolves in the order `--target`, then the config, then `origin/HEAD`. The
  nearer base is used. An explicit `--target` alone can refuse a state.
- [x] **Lean `ran` on real data** (the `lean-ran` leg). Every sortie 31 record at `6bc4ddb8` is re-encoded
  with DD11, and its old and new byte counts are listed. Expected: each of the 557-, 559- and
  560-file unit runs uses `tier_except`, and every green unit-run record is under 2.5 KB without
  a trace.
- [x] **Lean changes on real data** (the `lean-changes` leg). Sortie 31's failing records are replayed in order
  under DD9. The report lists which changes would be stored, which would keep only a trace, and
  the bytes saved, and with a trace added, green records are under 4 KB.
  - Expected: about two of the five changes stored and about half the diff bytes saved. A
    "within the budget" result alone proves nothing, since the budget holds by construction.
  - This replay approximates. The old diffs have no manifests, and the uncommitted states are
    not in git, so it uses diff sizes and an estimated manifest size. It says so.
  - The figures go in the flight log.
- [x] **The query interface is unchanged** (DD12). The check described there passes in the
  plain clone, with the development build before the tag and the installed tool after it.
- [x] Flight review done, PR merged, 0.3.0 tagged and installed. doodlebug's own
  `target = "main"` is then committed, and the next development run's record says `against:
  base`.
- [x] the-one's DD7 PR is merged by its owner, after 0.3.0 is installed.
- [x] **Fitness on a real red-first run.** In the clone, on a scratch branch: committed source,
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
- Any leg needs to change `dbug query`'s flags, output schema or `--version` format (DD12). That
  needs a coordinated change in the-one first.
- DD11's encoding cannot be made to read conservatively under 0.2.0. Then it waits for a record
  version bump, which is not this flight's.
- The over-budget change shape (DD9) fails 0.2.0's `_validate_change`. It must stay readable by
  0.2.0.

**Acceptable variations**:
- The extension list, the `PER_FILE` value (6–16 KB), `TEST_RESERVE` (15–25%), `MAX_SCAN`,
  `SCAN_BUDGET`, the manifest caps, `KEY_CHANGE_BUDGET` (128–256 KB), `MAX_TRACE` (0.5–2 KB),
  `MAX_EXCEPT` (a count up to `MAX_RAN`), and field names.
- Moving the fill and manifest code into a new module.
- The `fill` marker's spelling.

### Legs

> **Note:** These are tentative suggestions, not commitments. Legs are planned and created one at
> a time as the flight progresses. This list will evolve based on discoveries during
> implementation.

Each leg updates the docs for what it changes.

Split on 2026-12-19, at the start of the flight, from one leg, `fill-and-manifest`, into three,
and the second of those split again into two at its design review (see the flight log). The
four together deliver DD1–DD4, DD6 and DD8.

- [x] `fill-and-truncate` (high risk). A new pure module, `change.py`:
  - kinds;
  - the tier order with the test reserve;
  - equal shares;
  - the truncation state machine and its minimum;
  - the manifest model, with its serialisation, cap and parsing.

  The module has pure tests and batched `git apply --check` tests. Nothing calls it yet.
- [x] `withhold-and-fill` (high risk). `runstate` uses the module:
  - DD3's withholding: `MAX_SCAN`, missing blobs, `SCAN_BUDGET`, secret-shaped paths, and
    counts by reason and kind;
  - recency, from one extra `diff-tree` list, with the run-artifact filter in `capture`;
  - the fill replacing `_finish`;
  - the manifest in `RunState`;
  - the inverted tests.
- [x] `state-file-v2` (high risk):
  - `runstate/2` (with `target_source`), the strict reader, and `check_state`'s recheck;
  - `begin`'s summary.

  It ends with the real-output replay at `0e4dfa06` (the first fitness checkpoint).
  `withhold-and-fill` and `state-file-v2` were split from one planned leg, `state-v2`, at its
  design review.
- [x] `records-and-status` (high risk). The manifest reaches the results directory:
  - `store_change` writes both files, and a manifest reader;
  - the typed `change` fields and DD6's `fingerprint`, validated strictly and still read by
    0.2.0;
  - the status counts;
  - the docs (`docs/interface.md`, `CLAUDE.md`, the scaffold README, the README).
- [x] `default-target` (medium risk). Delivers DD5:
  - `[results] target`;
  - `origin/HEAD` inference;
  - the nearer merge base;
  - `resolve_target` used by all four callers, with `target_source` recorded;
  - `git.is_ancestor`;
  - the docs and the CI recipe.

  doodlebug's own `target = "main"` is **not** part of this leg (see the release step).
- [x] `lean-ran` (low risk). Delivers DD11:
  - `ran.tier_except`, with the conservative form for 0.2.0 readers;
  - the 0.3.0 branches in `_build_ran`, `_validate_ran`, `_Facts.add`, `_tier_pass`, the note
    and the id budgets;
  - the docs.

  It depends on no other leg and may be flown earlier if that helps. It ends with the lean-`ran`
  replay.
- [x] `lean-changes` (medium risk). **Split at design review into `key-budget` (DD9: the
  budget, `stored` and status) and `trace` (DD10, and the replay). See the flight log.**
  Delivers DD9 and DD10. It comes after `records-and-status`,
  which supplies the manifest the trace is cut from, and after `default-target`, which makes
  `base` present:
  - the key change budget, matched on `key`, soft;
  - the over-budget shape and `stored`;
  - the trace from the state's manifest, and its absence rules;
  - `base` on green records, pinned by a test;
  - the status total and the capped list of keys;
  - the docs: `commit` and `key.branch` as labels, what survives a squash, and which records are
    not anchored.

  It ends with the lean-changes replay.
- *Release:* a Flight Director step with the owner, not a leg:
  1. the flight review of the six legs above;
  2. the query interface check with the development build (DD12);
  3. the PR merged;
  4. 0.3.0 tagged;
  5. `uv tool install` upgrades this machine, and the DD12 check runs again with the installed
     tool;
  6. then a one-line commit adds `target = "main"` to doodlebug's `doodlebug.toml` (DD5).
- [x] `the-one-target-and-check`:
  - DD7's PR in the plain clone, merged by the owner after 0.3.0 is installed;
  - the red-first run in the clone, under the-one's safety rules (`scripts/run-tests.sh` only,
    `THE_ONE_TEST_NETNS=1`, `THE_ONE_TEST_HISTORY=0`, at most 3 lanes), with its stored diff
    and manifest checked (second fitness checkpoint).
- [x] `exclude-paths` (high risk; added mid-flight at the HAT, DD13): `[results] exclude` in the
  config, applied wherever a change is built, the `excluded` count, docs and scaffold. Then a
  flight review and commit, the next release, and the-one's PR adding `exclude`. The HAT's H2
  is judged again on a replay of `0e4dfa06` with the exclusion.
- [x] `wider-context` (high risk; added mid-flight at the HAT, DD14): after Leg 11 lands, since
  it edits the same code. Then one flight review and commit for Legs 11 and 12, the 0.4.0
  release, and the-one's PR.
- [x] `hat-stored-diffs` *(optional; the owner opted in)*:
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
  - status counting manifests;
  - the key budget:
    - the first slot, including a first failure with everything withheld, which does not use
      it;
    - a repeated diff and manifest pair costing nothing;
    - matching on `key`, where branch `foo` does not count `foo-bar`'s bytes;
    - a missing file counting 0;
    - a 0.2.0 record's diff counted;
  - the over-budget shape: `hash` null, `bytes` and `files` 0, `cut` equal to the non-withheld
    files, accepted by 0.2.0's `_validate_change` rules. Also `stored` as a closed set, and the
    status total and capped key list;
  - the trace:
    - fill order, its cap and its counts;
    - a file withheld for its content absent from it and counted in `withheld`;
    - absent under `[results] diff = false`;
    - dropped when a later failing attempt's change is stored;
    - `base` on a green record;
  - `tier_except`:
    - chosen over a full list, with an exact tier preferred and the subset rule applied;
    - the 0.2.0-compatible fields (`tier: null`, `ids: []`, `truncated == count`) and strict
      validation;
    - `_Facts.add` deriving tier passes minus the exceptions, and an excepted test never
      counted as a pass;
    - no "not listed" note;
    - the exceptions counted in `MAX_RAN_TOTAL`;
  - a query under a config with a valid `[results] target` answers normally (DD12).
- **The query interface is unchanged** (DD12), checked at the release with the picker's argv.
- **Fitness on real output** (the debrief's lesson: check the content, not just that it
  exists):
  - the replay at `0e4dfa06` before the release;
  - the red-first run in the clone after it.

  Each lists the stored diff's files, and passes only if a source file is kept.
- **After the release:** doodlebug's own records made after `target = "main"` lands say
  `against: base`, and every stored diff of theirs has a manifest.
- **No behavior test.** The fitness checks are shell checks with an exact expected result, and
  the human judgment of "fit for a query" is the HAT.
