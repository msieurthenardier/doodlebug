# History check: do path rules or string rules link a change to the expensive tests?

Date run: 2026-12-11. Read-only on git; no test was run, nothing from any clone was executed or installed.
Scripts next to this file: `histcheck.py` (per-repo analysis, writes JSON) and `aggregate.py` (turns the JSON into the tables below).
Run: `python3 -I histcheck.py <the-one|calcom|grafana|discourse|nextjs|rust> <clone_dir> <out.json> [max_commits]`, then `python3 -I aggregate.py <outdir> <clones_dir>`.

## Method

Unit: a non-merge commit on the default branch's first-parent line (rust: the bors merge commit, diffed against its first parent, so a unit is a whole PR or rollup; its PR commits' parents fall outside the shallow window) that modifies (git status M, `--no-renames`) at least one expensive-test file and at least one code file. Each (commit, modified expensive test) is a link pair. Added (A) expensive tests are counted but excluded from recall; a rename shows as delete+add, so it is also not a "modified" pair. Commits whose parent is missing (shallow boundary) are skipped. Per repo the newest 400 qualifying commits are used (cap); only discourse (528 qualified) and rust (cap 150 commits requested, 100 qualified) were affected or near the cap.

Clones: `git clone --shallow-since=<date> --no-checkout`, full blobs, except rust (`--filter=blob:none`; test blobs batch-fetched by `git diff --numstat` against the empty tree). Windows were widened for the quiet repos (cal.com since 2025-06-01, grafana since 2026-06-01, the-one is the whole local history since 2026-04) to get 100+ commits. Clones live in `workspaces/hist/` (gitignored).

Expensive-test globs (verified against the tree at HEAD, final):
- the-one: `tests/browser/**/test_*.py` (255 files at HEAD, flat dir)
- cal.com: `*.e2e.ts` (66 at HEAD, mostly `apps/web/playwright/`)
- grafana: `e2e-playwright/**/*.spec.ts` (the dir is `e2e-playwright`, not `e2e`)
- discourse: `spec/system/**/*_spec.rb` plus `plugins/*/spec/system/**/*_spec.rb` (about 700 and 390 files)
- next.js: `test/{e2e,production,development}/**/*.test.{ts,js,tsx,jsx}` (fixture app files under those dirs are not tests)
- rust: `tests/ui/**/*.rs` excluding `auxiliary/`; a test's content is its `.rs` plus the `.stderr`/`.stdout` siblings at the parent. A modified sibling counts as modifying the test. About 21k tests, so selection sizes are in the thousands.

Code files (everything else is dropped): extension in {py js jsx ts tsx mjs cjs rb rs go css scss erb hbs gjs gts vue java kt svelte html sh}; excluded if any directory segment is one of test/tests/spec/specs/__tests__/__mocks__/e2e/e2e-playwright/playwright/cypress/fixtures/testdata/__snapshots__/snapshots/mocks/docs/doc/node_modules/generated/vendor/missions/evals/sorties/squawks/maintenance/.github/test-utils/testing/benches/ui-tests, or the name matches `.test.`, `.spec.`, `.e2e.`, `_test.`, `_spec.`, `test_*.py`, `.stories.`, `.snap`, `.d.ts`, `.gen.`, `.generated.`, `.min.js`, `conftest.py`, `_gen.go`, `.pb.go`. Config/yaml/json/locale/migration-data/markdown/lockfiles are therefore not "code" (so translation-string edits do not count as code changes). Tests of any kind under the expensive dirs are never code.

All test text and paths are taken at the PARENT commit (blob content via `ls-tree` + `cat-file`). Code tokens come from `git diff -U0 parent commit` over the code files only (added and removed lines).

## Rules as implemented

Each rule picks, per commit, a subset of all expensive tests at the parent.
- **P1 name mirror**: stem of each changed code file (filename without extension, `.test/.spec/.e2e` infix removed), split on camelCase/snake/kebab, lowercased, generic words dropped (test spec e2e index utils util helpers types main mod lib common base default constants config setup init api and language/extension words). If the remaining stem has at least 3 characters, the test is selected when the stem tokens appear as a contiguous run in the test's path tokens (whole path, same normalisation).
- **P2 path-token overlap**: path tokens (dirs and filename words, camel/snake/kebab split, lowercased) of changed code files vs. test path tokens. A token counts if it is at least 3 chars, not numeric, not in the static stoplist (src app apps lib libs test tests spec e2e components pkg packages public internal core utils index main common shared base helpers types web browser system plugins ui, extensions, compiler, library, ... see `STOP_PATH`), and not in more than 20% of the expensive-test paths at that parent. Any shared token selects the test.
- **I1 import**: the test text at the parent is scanned with regexes for `from/import '...'`, `require(...)`, `require_relative`, `import(...)`, and Python `import a.b` / `from a.b import c`. Relative specifiers are resolved against the test's directory; others lose a leading `@scope/`, `~/`, `#`, dots become slashes for Python modules. A test is selected if a resolved specifier equals a changed code module path (extension and trailing `/index` removed) or, for non-relative ones, the module path ends with `/<spec>`. Approximate: no tsconfig/path-alias, Python package or Rails autoload resolution. Not applicable for rust (UI tests do not import repo files; recall is 0 by construction). Ruby system specs rarely `require` app code, so I1 is structurally near zero for discourse.
- **S1 identifier/string match**: from the code diff lines (added and removed, lines over 2000 chars skipped): string literals (single, double or backtick quoted, 4 to 200 chars, kept whole) and identifiers (`[A-Za-z_]\w{4,}`, kept whole, length at least 5), minus a keyword/common-word list. A token is dropped if it occurs in more than 5% of the expensive-test files at that parent (identifiers: whole-word occurrence; literals: substring). A test is selected if its parent content contains any surviving token (identifier as a whole word, literal as a substring).
- **ANY**: union of P1, P2, I1, S1.
- **RANDOM**: for each commit pick |S1| tests uniformly at random, 20 draws (seed 12345); a pair's score is the fraction of draws that contain its test. The tables also give the expected recall of random selection at the same size as every rule (`size/N` averaged over pairs), which is the fair comparison for P1, P2, I1, ANY too.
- Selection size is reported as the number and the percentage of all expensive tests at the parent, mean and median over commits.

## Limits of the co-change proxy (read before using any number)

- A test edited in the same commit as the code is biased toward obvious links: the author changed the test because the change broke or exposed it, usually a spec for that very feature. This inflates path and name rules. Equally, tests that are related but did not need editing (the real target for a selector) are invisible here: recall measures "tests that had to change", not "tests that would have failed".
- Many co-changes are not semantic links: test-suite-wide refactors, flaky-test sweeps, perf changes, API renames, rollups (rust merges bundle many unrelated PRs), formatting passes. A single big commit contributes many pairs; the "excluding bulk commits (>30 code files)" row per repo shows how much that matters. Big diffs also yield many tokens, which makes S1 select a large share of the suite, which inflates S1 recall mechanically; this is why random-at-same-size is the reference, not the raw recall.
- Test-only renames/moves and fixture or helper edits are not captured (fixtures are excluded from code, helper-only changes have no code file).
- Tests are matched at the parent, so a test edited to reference a new route or id would not match a token the code introduced; the added lines of the code diff are matched against old test text. Strings that are new in the commit therefore only match if the old test already mentioned them (for example by a different usage). This is deliberate (no leakage) and also means S1 is evaluated on a harder setting than at real selection time, where the change is unseen by the tests but the tests are the same.
- Small samples: the-one (99 commits) and rust (100) are not large; cal.com has 109 commits and only 248 pairs. Counts are per (commit, test) pair, so pairs from the same commit are correlated; no confidence intervals were computed.
- I1 is a heuristic resolver; its near-zero numbers say little about imports in general.
- The S1 thresholds (5% document frequency, token lengths) were not tuned. S1 selects 30 to 70% of the suite in these runs, which is too many to be a useful selection by itself. The numbers show whether the signal exists, not that this S1 is a good selector.
- Single-window runs, no held-out split; the rules have no fitted parameters other than the fixed stoplists above.

## Cross-repo table

Recall columns are shares of link pairs found. "mean sel%" is the mean share of all expensive tests selected, in the order P1/P2/I1/S1/ANY. rnd@P2 and rnd@S1 are the expected recall of random selection at the same size as P2 and S1. RANDOM is the 20-draw baseline at S1's size.

| repo | commits | pairs | P1 | P2 | I1 | S1 | ANY | RANDOM (S1 size) | mean sel% P1/P2/I1/S1/ANY | rnd@P2 size | rnd@S1 size | S1 on not-P1/P2 | P1/P2 on not-S1 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| the-one | 99 | 700 | 59% | 70% | 2% | 94% | 97% | 87% | 22/33/1/71/77 | 46% | 87% | 88% (n=179) | 52% (n=44) |
| cal.com | 109 | 248 | 20% | 61% | 10% | 65% | 81% | 40% | 7/16/2/31/41 | 28% | 40% | 43% (n=82) | 47% (n=88) |
| grafana | 130 | 325 | 19% | 44% | 0% | 58% | 75% | 30% | 4/18/0/34/45 | 17% | 30% | 44% (n=142) | 42% (n=137) |
| discourse | 400 | 1050 | 41% | 72% | 0% | 71% | 88% | 37% | 4/16/0/34/43 | 24% | 37% | 57% (n=294) | 58% (n=303) |
| next.js | 307 | 777 | 25% | 45% | 1% | 84% | 87% | 38% | 9/8/0/33/41 | 14% | 37% | 75% (n=396) | 23% (n=127) |
| rust | 100 | 1695 | 27% | 63% | 0% | 93% | 97% | 72% | 8/37/0/63/73 | 47% | 72% | 91% (n=625) | 53% (n=117) |

### Reading the table (as measured; N per repo above)

- Path rules carry real signal: P2 beats random at its own size in every repo (for example next.js 45% vs 14%, grafana 44% vs 17%, cal.com 61% vs 28%), at 8 to 37% of the suite selected. P1 (name mirror) is precise but low recall (19 to 59%).
- S1 recall is high (58 to 94%) but it selects 30 to 71% of the suite, so its edge over random at the same size is moderate: next.js 84% vs 37%, rust 93% vs 72%, discourse 71% vs 37%, cal.com 65% vs 40%, grafana 58% vs 30%, the-one 94% vs 87% (little lift; the suite is small and the commits large).
- Strings add beyond paths: S1 found 43 to 91% of the pairs that P1 and P2 both missed (next.js 75%, discourse 57%); paths found 23 to 58% of what S1 missed. ANY is above either alone in every repo (75 to 97%) but selects 41 to 77% of the suite, so these recalls are for large selections, not budget-sized ones.
- I1 (imports) is near zero except cal.com (10%); expected for browser tests that drive an app over HTTP.
- Caveat on "found by nothing" examples: they are mostly commits where the test edit belongs to another change bundled in the commit (rollups, perf/flaky sweeps) or where the code diff has no surviving tokens; per-pair "why" in the examples is an automated count of surviving tokens, not a manual diagnosis. Examples are every k-th pair of each category, one per commit, not hand-picked.

# Per-repo results

## the-one

- Glob: `tests/browser/**/test_*.py`
- Window of used commits: 2026-05-04 .. 2026-12-10; commits scanned 333, qualifying 99, used 99 (newest first, cap)
- **N commits = 99**, **link pairs = 700**, added expensive tests excluded = 220, expensive tests at parent: mean 129 (min 22, max 253)
- Small-N flag: YES, small set (N<100 commits)

| rule | recall | random recall at same size (expected) | mean sel. (tests) | median sel. | mean % of all | median % of all |
|---|---|---|---|---|---|---|
| P1 | 58.6% | 34.2% | 24.7 | 14 | 22.3% | 20.0% |
| P2 | 70.0% | 45.6% | 41.8 | 35 | 33.0% | 32.4% |
| I1 | 2.3% | 0.8% | 0.7 | 0 | 0.5% | 0.0% |
| S1 | 93.7% | 86.5% | 89.8 | 81 | 70.9% | 82.5% |
| ANY | 97.0% | 90.2% | 96.8 | 88 | 76.8% | 88.4% |
| RANDOM | 86.9% | 86.5% | 89.8 | 81 | 70.9% | 82.5% |

- S1 recall on the 179 pairs NOT found by P1 or P2: **88.3%**
- P1|P2 recall on the 44 pairs NOT found by S1: **52.3%**

Sensitivity, excluding bulk commits (>30 code files): 75 commits, 315 pairs; recall P1 47.3%, P2 62.5% (mean sel 26.6%), I1 1.3%, S1 86.7% (mean sel 62.8%), ANY 93.3% (mean sel 70.1%), RANDOM 73.8%.

### Examples

**Found only by strings (S1; none of P1/P2/I1)** (157 pairs)
- `3b405adea` 'sortie/26: An About page in Settings (#428)': test `tests/browser/test_flow_jump_to.py` <- code `scripts/ui_capture.py, the_one/about.py`, token `date-and-time`, `Encryption`, `encryption`
- `b497312f8` 'flight/1: test-suite runtime II — unit tier 437 s to 229 s, lane re-budget (#348)': test `tests/browser/test_flow_agent_routines.py` <- code `scripts/run-tests.sh, the_one/mcp/_pool.py`, token `finish`
- `b1e47aee5` 'flight/4: Settings on the library (Mission 31) (#309)': test `tests/browser/test_ui_radio_group_contract.py` <- code `scripts/run-tests.sh, scripts/ui_capture.py`, token `data-ui-own-label`, `ui-radio-option`, `setDescription`
- `db3f7a8c1` 'Mission 25 · Flight 6: Alignment (#227)': test `tests/browser/test_ui_nav_groups_contract.py` <- code `scripts/run-tests.sh, scripts/windows_test_copy.py`, token `marginTop`, `Heading`, `handled`
- `560aa9bd0` 'Mission 25 · Flight 2: Shell and Router (#218)': test `tests/browser/test_flow_picker.py` <- code `scripts/run-tests.sh, the_one/interfaces/web/static/css/admin.css`, token `popover`, `topbar`

**Found only by paths/imports (P1/P2/I1; not S1)** (23 pairs)
- `19fa99cbf` 'squawk/0479: prompt boxes sized for long prompts (#419)': test `tests/browser/test_flow_agent_general_tab.py` <- code `the_one/interfaces/web/static/js/areas/studio/general-tab.js, the_one/interfaces/web/static/js/areas/studio/routines-form.js`
- `85292a4e0` 'squawk: turnaround 2026-11-14 (#372)': test `tests/browser/test_studio_self_configuration_queue.py` <- code `the_one/interfaces/web/app.py, the_one/interfaces/web/static/js/areas/admin/tools-editor.js`
- `3b3d42ac1` 'sortie/06: Safe names for agents, providers, knowledge bases and MCP servers (#329)': test `tests/browser/test_flow_provider_focus_after.py` <- code `the_one/db/migration.py, the_one/db/name_repair.py`
- `89c713486` 'flight/01: Code Hygiene + Concourse Removal (M09) (#56)': test `tests/browser/test_flow_agent_tabs.py` <- code `ci/deploy.sh, the_one/agent/_context.py`
- `391877210` 'chore: inline new-entity CTA, align chat headers, rename System → General': test `tests/browser/test_flow_admin_navigation.py` <- code `the_one/interfaces/web/static/css/chat.css, the_one/interfaces/web/static/css/components.css`

**Found by nothing (ANY missed)** (21 pairs)
- `7518aefac` 'squawk: turnaround 2026-11-25-2 (#391)': test `tests/browser/test_flow_chat_drawer.py` <- code `the_one/mcp/_pool.py, the_one/mcp/oauth/handlers.py` [2 code files; 11 ident / 0 literal tokens survived the frequency filter, none present in this test]
- `85292a4e0` 'squawk: turnaround 2026-11-14 (#372)': test `tests/browser/test_flow_agents_focus_after.py` <- code `the_one/interfaces/web/app.py, the_one/interfaces/web/static/js/areas/admin/tools-editor.js` [7 code files; 39 ident / 6 literal tokens survived the frequency filter, none present in this test]
- `b1a007671` 'squawk: turnaround 2026-10-13 (#280)': test `tests/browser/test_flow_agent_rules.py` <- code `the_one/db/repositories.py, the_one/interfaces/desktop/chrome.py` [13 code files; 76 ident / 10 literal tokens survived the frequency filter, none present in this test]
- `02bf53f60` 'flight/02: Accessibility Carry-forward + F1 Tech-Debt Cleanup (M09) [rebased on main] (#58': test `tests/browser/test_flow_hash_routing.py` <- code `the_one/interfaces/web/static/css/base.css, the_one/interfaces/web/static/css/chat.css` [18 code files; 57 ident / 10 literal tokens survived the frequency filter, none present in this test]
- `3d9930b0d` 'flight/04: Studio Polish (#49)': test `tests/browser/test_flow_provider_grid.py` <- code `the_one/agent/store.py, the_one/db/repositories.py` [14 code files; 195 ident / 40 literal tokens survived the frequency filter, none present in this test]

## cal.com

- Glob: `*.e2e.ts (apps/web/playwright etc.)`
- Window of used commits: 2025-06-07 .. 2026-06-22; commits scanned 3344, qualifying 109, used 109 (newest first, cap)
- **N commits = 109**, **link pairs = 248**, added expensive tests excluded = 6, expensive tests at parent: mean 91 (min 66, max 100)
- Small-N flag: no

| rule | recall | random recall at same size (expected) | mean sel. (tests) | median sel. | mean % of all | median % of all |
|---|---|---|---|---|---|---|
| P1 | 19.8% | 15.0% | 6.4 | 0 | 7.2% | 0.0% |
| P2 | 61.3% | 27.9% | 14.9 | 11 | 16.4% | 11.3% |
| I1 | 10.5% | 3.2% | 1.4 | 0 | 1.5% | 0.0% |
| S1 | 64.5% | 40.0% | 28.1 | 20 | 30.7% | 22.7% |
| ANY | 81.0% | 52.4% | 37.0 | 29 | 40.7% | 31.9% |
| RANDOM | 40.5% | 40.0% | 28.1 | 20 | 30.7% | 22.7% |

- S1 recall on the 82 pairs NOT found by P1 or P2: **42.7%**
- P1|P2 recall on the 88 pairs NOT found by S1: **46.6%**

Sensitivity, excluding bulk commits (>30 code files): 94 commits, 177 pairs; recall P1 12.4%, P2 51.4% (mean sel 11.0%), I1 4.0%, S1 54.2% (mean sel 25.4%), ANY 74.0% (mean sel 34.1%), RANDOM 26.2%.

### Examples

**Found only by strings (S1; none of P1/P2/I1)** (34 pairs)
- `d278d6c9b` 'refactor: remove dead insights references (#29029)': test `apps/web/playwright/booking-pages.e2e.ts` <- code `apps/web/app/notFoundClient.tsx, apps/web/next.config.ts`, token `/insights`, `insights`
- `c5fbafd9f` 'Revert "feat: redesign team creation flow to match onboarding-v2 design (#26733)"': test `apps/web/playwright/auth/auth-index.e2e.ts` <- code `...web/app/(use-page-wrapper)/settings/teams/new/invite/email/page.tsx, apps/web/app/(use-page-wrapper)/settings/teams/new/invite/page.tsx`, token `/settings/teams/new`, `team-name-input`, `teamName`
- `3986d61f4` 'feat(bookings): improve bookings redesign (#25251)': test `apps/web/playwright/locale.e2e.ts` <- code `...use-page-wrapper)/(main-nav)/bookings/[status]/ViewToggleButton.tsx, apps/web/app/(use-page-wrapper)/(main-nav)/bookings/[status]/page.tsx`, token `attributes`, `bg-default`, `config`
- `ae6b1d402` 'feat: add create invite link endpoint (#24073)': test `apps/web/playwright/signup.e2e.ts` <- code `apps/api/v2/src/modules/organizations/organizations.module.ts, ...ions/teams/invite/organizations-teams-invite.controller.e2e-spec.ts`, token `verificationToken`, `randomBytes`, `findUnique`
- `86dcd6f0f` "perf: Create 'heavy' eventTypes router (#23664)": test `apps/web/playwright/organization/organization-invitation.e2e.ts` <- code `apps/web/app/_trpc/trpc-client.ts, apps/web/components/getting-started/steps-views/UserProfile.tsx`, token `organizationSettings`, `findUnique`, `because`

**Found only by paths/imports (P1/P2/I1; not S1)** (41 pairs)
- `0d164da8d` 'fix: implement missing password validation (#27634)': test `apps/web/playwright/auth/delete-account.e2e.ts` <- code `packages/features/auth/lib/ErrorCode.ts, packages/trpc/server/routers/viewer/me/deleteMe.handler.ts`
- `37847c006` 'feat: redesign team creation flow to match onboarding-v3 design (#26733)': test `apps/web/playwright/organization/team-management.e2e.ts` <- code `...web/app/(use-page-wrapper)/settings/teams/new/invite/email/page.tsx, apps/web/app/(use-page-wrapper)/settings/teams/new/invite/page.tsx`
- `27623926f` 'test: improve flaky E2E tests  (#26473)': test `apps/web/playwright/reschedule.e2e.ts` <- code `apps/web/components/getting-started/steps-views/UserSettings.tsx, playwright.config.ts`
- `033211872` 'feat: add e2e tests for insights charts (#23777)': test `apps/web/playwright/insights.e2e.ts` <- code `...s/features/insights/components/booking/HighestRatedMembersTable.tsx, ...es/features/insights/components/booking/LowestRatedMembersTable.tsx`
- `d49843de0` 'fix: update e2e tests for event types (#23322)': test `...examples/base/tests/create-event-type-atom/create-event-type.e2e.ts` <- code `packages/platform/examples/base/src/lib/generateRandomText.ts, packages/platform/examples/base/src/lib/words.ts`

**Found by nothing (ANY missed)** (47 pairs)
- `0d164da8d` 'fix: implement missing password validation (#27634)': test `apps/web/playwright/change-password.e2e.ts` <- code `packages/features/auth/lib/ErrorCode.ts, packages/trpc/server/routers/viewer/me/deleteMe.handler.ts` [2 code files; 2 ident / 1 literal tokens survived the frequency filter, none present in this test]
- `f5a813f53` 'Revert "revert (#27933)" (#27938)': test `apps/web/playwright/signup.e2e.ts` <- code `apps/web/modules/onboarding/getting-started/onboarding-view.tsx, ...web/modules/onboarding/personal/calendar/personal-calendar-view.tsx` [2 code files; 0 ident / 0 literal tokens survived the frequency filter, none present in this test]
- `7aefefc31` 'feat: enable onboarding-v3 globally and update e2e tests (#27922)': test `apps/web/playwright/organization/organization-invitation.e2e.ts` <- code `apps/web/modules/onboarding/getting-started/onboarding-view.tsx, ...web/modules/onboarding/personal/calendar/personal-calendar-view.tsx` [2 code files; 0 ident / 0 literal tokens survived the frequency filter, none present in this test]
- `99b82c55d` 'chore: update direct dependencies (#26172)': test `packages/embeds/embed-react/playwright/tests/basic.e2e.ts` <- code `packages/features/auth/lib/next-auth-custom-adapter.ts` [1 code files; 2 ident / 1 literal tokens survived the frequency filter, none present in this test]
- `ae87fdcc9` 'perf: rename eventTypes.heavy to eventTypesHeavy (#24630)': test `apps/web/playwright/organization/organization-invitation.e2e.ts` <- code `apps/web/app/_trpc/trpc-client.ts, apps/web/components/getting-started/steps-views/UserProfile.tsx` [14 code files; 8 ident / 2 literal tokens survived the frequency filter, none present in this test]

## grafana

- Glob: `e2e-playwright/**/*.spec.ts`
- Window of used commits: 2026-06-02 .. 2026-12-09; commits scanned 7864, qualifying 130, used 130 (newest first, cap)
- **N commits = 130**, **link pairs = 325**, added expensive tests excluded = 19, expensive tests at parent: mean 223 (min 200, max 253)
- Small-N flag: no

| rule | recall | random recall at same size (expected) | mean sel. (tests) | median sel. | mean % of all | median % of all |
|---|---|---|---|---|---|---|
| P1 | 19.4% | 10.9% | 9.0 | 0 | 4.1% | 0.0% |
| P2 | 44.0% | 17.4% | 40.6 | 37 | 18.2% | 17.0% |
| I1 | 0.0% | 0.0% | 0.0 | 0 | 0.0% | 0.0% |
| S1 | 57.8% | 30.1% | 75.6 | 68 | 34.1% | 31.1% |
| ANY | 75.4% | 46.8% | 100.4 | 98 | 45.2% | 42.1% |
| RANDOM | 29.6% | 30.1% | 75.6 | 68 | 34.1% | 31.1% |

- S1 recall on the 142 pairs NOT found by P1 or P2: **43.7%**
- P1|P2 recall on the 137 pairs NOT found by S1: **41.6%**

Sensitivity, excluding bulk commits (>30 code files): 121 commits, 294 pairs; recall P1 17.7%, P2 42.2% (mean sel 16.0%), I1 0.0%, S1 55.4% (mean sel 31.4%), ANY 73.5% (mean sel 42.3%), RANDOM 26.4%.

### Examples

**Found only by strings (S1; none of P1/P2/I1)** (62 pairs)
- `082d4e0c8` 'Dashboards: Ignore rendered plugin version in unsaved changes (#137736)': test `...wright/dashboard-new-layouts/dashboards-repeats-tabs-layout.spec.ts` <- code `public/app/features/dashboard-scene/saving/DetectChangesWorker.ts, public/app/features/dashboard-scene/saving/getDashboardChanges.ts`, token `version`, `version`
- `86dc7c8dd` 'Scopes: Migrate scopeFilters frontend reads to OpenFeature (#135737)': test `e2e-playwright/dashboard-cujs/dashboard-navigation-mega-menu.spec.ts` <- code `public/app/features/commandPalette/scopes/recentScopesActions.ts, public/app/features/commandPalette/scopes/scopeActions.tsx`, token `scopeFilters`
- `499431da3` 'Dashboards: Remove groupByVariable feature toggle (#135490)': test `e2e-playwright/dashboard-new-layouts/dashboard-sidepane.spec.ts` <- code `pkg/services/featuremgmt/registry.go, public/app/features/dashboard-scene/scene/DashboardScene.tsx`, token `outline`, `outline`
- `804159455` 'Dashboards: Cleanup GA unified filters toggle (#134256)': test `e2e-playwright/dashboard-cujs/dashboard-navigation.spec.ts` <- code `public/app/features/dashboard-scene/saving/getDashboardChanges.ts, public/app/features/dashboard-scene/scene/DashboardControls.tsx`, token `dashboardUnifiedDrilldownControls`, `dashboardUnifiedDrilldownControls`, `filters`
- `5417094cb` 'Navigation: Inject orgId into all navigations (#120978)': test `e2e-playwright/dashboards-suite/dashboard-restore-v1.spec.ts` <- code `packages/grafana-runtime/src/services/LocationService.tsx, public/app/app.ts`, token `redirect`, `toString`

**Found only by paths/imports (P1/P2/I1; not S1)** (57 pairs)
- `5e3266400` 'Dashboards: Remove dashboardUndoRedo feature toggle (#139882)': test `...shboard-new-layouts/dashboards-edit-panel-title-description.spec.ts` <- code `pkg/services/featuremgmt/registry.go, ...rd-scene/scene/new-toolbar/actions/DashboardEditHistoryControls.tsx`
- `9ba928d83` 'Dashboards: Test that new variables of every type survive save and reload (E2E) (#134533)': test `...shboard-new-layouts/variables/dashboards-group-by-variables.spec.ts` <- code `packages/grafana-e2e-selectors/src/selectors/pages.ts, ...bleEditor/VariableOptionsSpreadsheet/VariableOptionsSpreadsheet.tsx`
- `1e57984dd` 'test: Remove dashboardNewLayouts false overrides from E2E tests (#125799)': test `e2e-playwright/panels-suite/annotations-clustering.spec.ts` <- code `playwright.config.ts`
- `2ed348a44` 'Devenv: migrate gdev dashboards to dashboard.grafana.app/v2 (#126927)': test `e2e-playwright/dashboards-suite/dashboard-keybindings.spec.ts` <- code `pkg/services/store/kind/dashboard/dashboard.go`

**Found by nothing (ANY missed)** (80 pairs)
- `bdac04148` 'Dashboards: Fix undo and redo after using the panel editor (#139699)': test `...wright/dashboard-new-layouts/dashboards-repeats-custom-grid.spec.ts` <- code `...scene/conditional-rendering/conditions/ConditionalRenderingData.tsx, public/app/features/dashboard-scene/panel-edit/PanelEditor.tsx` [3 code files; 18 ident / 0 literal tokens survived the frequency filter, none present in this test]
- `5e3266400` 'Dashboards: Remove dashboardUndoRedo feature toggle (#139882)': test `...-layouts/drag-and-drop/dashboard-panels-cross-row-drag-drop.spec.ts` <- code `pkg/services/featuremgmt/registry.go, ...rd-scene/scene/new-toolbar/actions/DashboardEditHistoryControls.tsx` [2 code files; 9 ident / 0 literal tokens survived the frequency filter, none present in this test]
- `9d30d3d48` 'Visual refresh: Enable by default on-prem (#137551)': test `e2e-playwright/panels-suite/annotations-clustering.spec.ts` <- code `pkg/services/featuremgmt/registry.go` [1 code files; 1 ident / 0 literal tokens survived the frequency filter, none present in this test]
- `0446e9d70` 'Home: Enable unified homepage for all users (remove flag) (#129054)': test `e2e-playwright/various-suite/keybinds.spec.ts` <- code `pkg/services/featuremgmt/registry.go, ...p/core/components/SharedPreferences/SharedPreferencesFunctional.tsx` [6 code files; 12 ident / 0 literal tokens survived the frequency filter, none present in this test]
- `2ed348a44` 'Devenv: migrate gdev dashboards to dashboard.grafana.app/v2 (#126927)': test `e2e-playwright/panels-suite/annotations-clustering.spec.ts` <- code `pkg/services/store/kind/dashboard/dashboard.go` [1 code files; 6 ident / 1 literal tokens survived the frequency filter, none present in this test]

## discourse

- Glob: `spec/system/**/*_spec.rb + plugins/*/spec/system/**/*_spec.rb`
- Window of used commits: 2026-07-27 .. 2026-12-10; commits scanned 4767, qualifying 528, used 400 (newest first, cap)
- **N commits = 400**, **link pairs = 1050**, added expensive tests excluded = 38, expensive tests at parent: mean 627 (min 563, max 704)
- Small-N flag: no

| rule | recall | random recall at same size (expected) | mean sel. (tests) | median sel. | mean % of all | median % of all |
|---|---|---|---|---|---|---|
| P1 | 41.0% | 6.7% | 24.9 | 5 | 3.9% | 0.8% |
| P2 | 71.9% | 24.0% | 104.2 | 100 | 16.5% | 15.9% |
| I1 | 0.1% | 0.0% | 0.0 | 0 | 0.0% | 0.0% |
| S1 | 71.1% | 36.6% | 214.5 | 188 | 33.9% | 29.8% |
| ANY | 88.0% | 50.3% | 273.6 | 256 | 43.3% | 40.5% |
| RANDOM | 37.2% | 36.6% | 214.5 | 188 | 33.9% | 29.8% |

- S1 recall on the 294 pairs NOT found by P1 or P2: **57.1%**
- P1|P2 recall on the 303 pairs NOT found by S1: **58.4%**

Sensitivity, excluding bulk commits (>30 code files): 372 commits, 961 pairs; recall P1 37.1%, P2 69.7% (mean sel 15.0%), I1 0.1%, S1 68.5% (mean sel 30.8%), ANY 86.9% (mean sel 40.2%), RANDOM 33.5%.

### Examples

**Found only by strings (S1; none of P1/P2/I1)** (168 pairs)
- `ea49bc51b` 'FIX: Handle normalized email alias collisions during signup (#47607)': test `spec/system/social_authentication_spec.rb` <- code `app/controllers/users_controller.rb, app/services/user_activator.rb`, token `authentication`, `account`, `cookies`
- `c79d55525` 'DEV: Fix 106 flaky specs found in CI (#47345)': test `spec/system/social_authentication_spec.rb` <- code `app/controllers/tags_controller.rb, app/jobs/scheduled/notify_admins_of_available_upcoming_changes.rb`, token `suspended_till`, `user_id`, `fields`
- `0e3154655` 'PERF: Speed up system specs (#47029)': test `spec/system/post_menu_spec.rb` <- code `config/initializers/200-first_middlewares.rb, frontend/discourse/admin/components/admin-search.gjs`, token `debounce`, `to_sym`, `order`
- `f7ae46f17` 'PERF: Improve plugin system test perf (#47007)': test `plugins/live/spec/system/live_rooms_spec.rb` <- code `frontend/discourse/app/components/post-text-selection.gjs, frontend/discourse/app/components/search-menu.gjs`, token `height`, `height`, `width`
- `58f631dfb` 'DEV: Remove the old admin dashboard (#45324)': test `spec/system/detect_human_activity_spec.rb` <- code `app/assets/stylesheets/admin/admin_base.scss, app/assets/stylesheets/admin/admin_report_counters.scss`, token `dashboard_improvements`, `dashboard_improvements`, `dashboard`

**Found only by paths/imports (P1/P2/I1; not S1)** (177 pairs)
- `76f180e36` 'DEV: Followup documentation plugin merge (#47584)': test `plugins/documentation/spec/system/documentation_site_settings_spec.rb` <- code `...0261210044650_backfill_topic_backed_documentation_category_types.rb`
- `f7ae46f17` 'PERF: Improve plugin system test perf (#47007)': test `...iscourse-ai/spec/system/ai_helper/ai_split_topic_suggestion_spec.rb` <- code `frontend/discourse/app/components/post-text-selection.gjs, frontend/discourse/app/components/search-menu.gjs`
- `92a3f576c` 'PERF: improve chat system test performance (#47004)': test `plugins/chat/spec/system/chat/composer/thread_spec.rb` <- code `plugins/chat/app/services/chat/publisher.rb, ...ns/chat/assets/javascripts/discourse/components/browse-channels.gjs`
- `7a0a3b6a1` 'FIX: Send anonymous visitors of login-required workflow forms to login (#46786)': test `plugins/discourse-workflows/spec/system/form_trigger_spec.rb` <- code `...rse-workflows/assets/javascripts/discourse/routes/workflows-form.js`
- `8295113dc` 'UX: More Zoom livestream UI issues (#41824)': test `...ns/discourse-calendar/spec/system/livestream_calendar_event_spec.rb` <- code `...ets/javascripts/discourse/components/discourse-post-event/index.gjs, .../javascripts/discourse/components/discourse-post-event/location.gjs`

**Found by nothing (ANY missed)** (126 pairs)
- `705809635` 'DEV: Make JS deprecations fail core and bundled plugin tests again (#47446)': test `spec/system/ember_deprecation_spec.rb` <- code `...ntend/discourse/admin/templates/admin-config/login/discourse-id.gjs, frontend/discourse/app/initializers/discourse-bootstrap.js` [7 code files; 5 ident / 0 literal tokens survived the frequency filter, none present in this test]
- `0e3154655` 'PERF: Speed up system specs (#47029)': test `spec/system/content_localization_language_switcher_spec.rb` <- code `config/initializers/200-first_middlewares.rb, frontend/discourse/admin/components/admin-search.gjs` [9 code files; 100 ident / 8 literal tokens survived the frequency filter, none present in this test]
- `f7ae46f17` 'PERF: Improve plugin system test perf (#47007)': test `plugins/discourse-adplugin/spec/system/dfp_ads_spec.rb` <- code `frontend/discourse/app/components/post-text-selection.gjs, frontend/discourse/app/components/search-menu.gjs` [12 code files; 41 ident / 3 literal tokens survived the frequency filter, none present in this test]
- `5eb2603b3` 'DEV: Stabilize system specs and AI usage dates (#46962)': test `plugins/chat/spec/system/single_thread_spec.rb` <- code `...ourse-ai/admin/assets/javascripts/discourse/components/ai-usage.gjs` [1 code files; 2 ident / 0 literal tokens survived the frequency filter, none present in this test]
- `ee7dd1707` 'DEV: Enforce explicit RSpec example definitions (#45333)': test `spec/system/header_spec.rb` <- code `lib/upcoming_changes/status_report.rb, .../converters/lib/migrations/converters/markdown_engine/host_shims.rb` [3 code files; 0 ident / 0 literal tokens survived the frequency filter, none present in this test]

## next.js

- Glob: `test/{e2e,production,development}/**/*.test.{ts,js,tsx,jsx}`
- Window of used commits: 2026-09-15 .. 2026-12-10; commits scanned 1681, qualifying 307, used 307 (newest first, cap)
- **N commits = 307**, **link pairs = 777**, added expensive tests excluded = 690, expensive tests at parent: mean 1984 (min 1841, max 2690)
- Small-N flag: no

| rule | recall | random recall at same size (expected) | mean sel. (tests) | median sel. | mean % of all | median % of all |
|---|---|---|---|---|---|---|
| P1 | 24.7% | 13.8% | 172.5 | 6 | 8.7% | 0.3% |
| P2 | 44.5% | 14.5% | 158.7 | 107 | 8.1% | 5.3% |
| I1 | 0.8% | 0.1% | 1.0 | 0 | 0.1% | 0.0% |
| S1 | 83.7% | 37.5% | 658.3 | 608 | 33.1% | 31.1% |
| ANY | 87.4% | 46.8% | 804.3 | 747 | 40.5% | 37.6% |
| RANDOM | 37.7% | 37.5% | 658.3 | 608 | 33.1% | 31.1% |

- S1 recall on the 396 pairs NOT found by P1 or P2: **75.3%**
- P1|P2 recall on the 127 pairs NOT found by S1: **22.8%**

Sensitivity, excluding bulk commits (>30 code files): 304 commits, 692 pairs; recall P1 17.9%, P2 41.2% (mean sel 7.7%), I1 0.9%, S1 82.9% (mean sel 32.9%), ANY 86.3% (mean sel 40.2%), RANDOM 35.7%.

### Examples

**Found only by strings (S1; none of P1/P2/I1)** (298 pairs)
- `c7783028b` 'Turbopack: report a clear error when turbopack.root does not contain the project (#102757)': test `test/production/next-server-nft/next-server-nft.test.ts` <- code `packages/next/src/build/turbopack-analyze/index.ts, packages/next/src/build/turbopack-build/impl.ts`, token `configured`, `startsWith`, `directory`
- `6fa775ecb` 'Parallelize long-running Turbopack integration tests (#103073)': test `...e/app-dir/next-analyze-source-maps/next-analyze-source-maps.test.ts` <- code `run-tests.js, scripts/storm/run-tests.mjs`, token `readFileSync`, `node:crypto`, `createHash`
- `927ab3644` 'Fix RSC navigation and runtime prefetches in `next start` (#101357)': test `...app-dir/segment-cache/cached-navigations/cached-navigations.test.ts` <- code `packages/next/src/build/templates/app-page-runtime.ts`, token `independently`, `Navigations`, `navigations`
- `58f4af6ab` 'Upgrade from pnpm v10 to v12 (#99827)': test `test/e2e/handle-non-hoisted-swc-helpers/index.test.ts` <- code `.agents/skills/sandbox-bench/scripts/sandbox-e2e.mjs, packages/next/next-devtools.webpack-config.js`, token `hoisted`
- `93bb22ad0` 'Preserve committed app route response status during fallback (#98649)': test `test/e2e/opentelemetry/instrumentation/opentelemetry.test.ts` <- code `packages/next/src/build/templates/app-route.ts`, token `error.type`

**Found only by paths/imports (P1/P2/I1; not S1)** (29 pairs)
- `8f693c6b4` 'Fix DevTools badge cursor states (#103105)': test `...r/instant-insights-tab-overlay/instant-insights-tab-overlay.test.ts` <- code `...xt-devtools/dev-overlay/components/devtools-indicator/next-logo.tsx`
- `e12bdb87a` 'Lint against new `as any` casts and require a reason to disable it (#101255)': test `test/e2e/app-dir/set-cookies/set-cookies.test.ts` <- code `eslint.config.mjs, packages/devlow-bench/src/describe.ts`
- `1f9fda624` 'Fix `ImageResponse` prerendering with `--debug-prerender` (#101678)': test `...te-prerender-errors/cache-components-route-prerender-errors.test.ts` <- code `packages/next/src/server/app-render/react-server.node.ts, packages/next/src/server/og/cache-image-response.ts`
- `3c6129bf6` '[create-next-app] Output next steps commands when creating app from template (#99769)': test `test/production/create-next-app/index.test.ts` <- code `packages/create-next-app/create-app.ts`
- `ab5db580c` "Don't blame the Pages Router for next/headers imported through a Client Component (#100087": test `test/development/acceptance-app/rsc-build-errors-next-apis.test.ts` <- code `...ext-core/src/next_shared/transforms/next_react_server_components.rs, ...es/next-custom-transforms/src/transforms/react_server_components.rs`

**Found by nothing (ANY missed)** (98 pairs)
- `362d01dfb` 'fix(standalone): do not copy *.nft.json trace files into standalone output (#102507)': test `test/production/standalone-mode/basic/index.test.ts` <- code `packages/next/src/build/index.ts` [1 code files; 3 ident / 1 literal tokens survived the frequency filter, none present in this test]
- `6fa775ecb` 'Parallelize long-running Turbopack integration tests (#103073)': test `...ir/cache-components-errors/sync-dynamic.partial-prefetching.test.ts` <- code `run-tests.js, scripts/storm/run-tests.mjs` [3 code files; 48 ident / 6 literal tokens survived the frequency filter, none present in this test]
- `9774f32cf` 'Fix duplicate useServerInsertedHTML output in prerendered HTML with cacheComponents (#1011': test `...r/ppr-use-server-inserted-html/ppr-use-server-inserted-html.test.ts` <- code `packages/next/src/server/app-render/app-render.tsx` [1 code files; 0 ident / 0 literal tokens survived the frequency filter, none present in this test]
- `d7a18cc14` '[PPF] Use RDC in runtime prerenders (#98025)': test `...e2e/app-dir/segment-cache/prefetch-runtime/prefetch-runtime.test.ts` <- code `packages/next/src/server/app-render/app-render.tsx` [1 code files; 3 ident / 0 literal tokens survived the frequency filter, none present in this test]

## rust

- Glob: `tests/ui/**/*.rs (not auxiliary/), content = .rs + .stderr/.stdout siblings`
- Window of used commits: 2026-10-25 .. 2026-12-11; commits scanned 195, qualifying 100, used 100 (newest first, cap)
- **N commits = 100**, **link pairs = 1695**, added expensive tests excluded = 400, expensive tests at parent: mean 20776 (min 20556, max 20949)
- Small-N flag: no

| rule | recall | random recall at same size (expected) | mean sel. (tests) | median sel. | mean % of all | median % of all |
|---|---|---|---|---|---|---|
| P1 | 27.5% | 11.2% | 1755.2 | 1364 | 8.5% | 6.6% |
| P2 | 62.7% | 46.7% | 7695.8 | 7558 | 37.1% | 36.1% |
| I1 | 0.0% | 0.0% | 0.0 | 0 | 0.0% | 0.0% |
| S1 | 93.1% | 72.2% | 13097.4 | 13606 | 63.1% | 65.6% |
| ANY | 96.8% | 82.5% | 15245.7 | 16404 | 73.4% | 79.2% |
| RANDOM | 71.9% | 72.2% | 13097.4 | 13606 | 63.1% | 65.6% |

- S1 recall on the 625 pairs NOT found by P1 or P2: **91.2%**
- P1|P2 recall on the 117 pairs NOT found by S1: **53.0%**

Sensitivity, excluding bulk commits (>30 code files): 45 commits, 406 pairs; recall P1 17.0%, P2 54.4% (mean sel 20.9%), I1 0.0%, S1 83.0% (mean sel 45.5%), ANY 90.9% (mean sel 55.5%), RANDOM 46.0%.

### Examples

**Found only by strings (S1; none of P1/P2/I1)** (570 pairs)
- `f5a03ee29` 'Auto merge of #167414 - JonathanBrouwer:rollup-wrGucp4, r=JonathanBrouwer': test `tests/ui/error-codes/E0034.rs` <- code `compiler/rustc_abi/src/callconv/reg.rs, compiler/rustc_abi/src/layout.rs`, token `syntax`
- `20fe935d5` 'Auto merge of #166415 - jhpratt:rollup-KEoskuu, r=jhpratt': test `tests/ui/unsafe-binders/discriminant-for-variant.rs` <- code `compiler/rustc_abi/src/callconv/reg.rs, compiler/rustc_abi/src/layout.rs`, token `unsafe_binders`
- `3ef0c22cd` 'Auto merge of #165821 - JonathanBrouwer:rollup-TeJSwaI, r=JonathanBrouwer': test `tests/ui/stack-protector/warn-stack-protector-unsupported.rs` <- code `compiler/rustc_codegen_gcc/src/gcc_util.rs, compiler/rustc_codegen_llvm/src/attributes.rs`, token `protector`, `=basic`, `strong`
- `6f1c7ee0e` 'Auto merge of #165760 - JonathanBrouwer:rollup-oDapPEe, r=JonathanBrouwer': test `tests/ui/typeck/invalid-sugg-for-derive-macro-issue-136343.rs` <- code `compiler/rustc_abi/src/callconv/reg.rs, compiler/rustc_abi/src/layout/ty.rs`, token `different`, `invalid`, `builds`
- `f9ceb4a4d` 'Auto merge of #165243 - JonathanBrouwer:rollup-aA1G1JF, r=JonathanBrouwer': test `tests/ui/const-generics/issues/issue-68366.rs` <- code `compiler/rustc_ast/src/attr/mod.rs, compiler/rustc_attr_ir/src/attr.rs`, token `cfg_attr`

**Found only by paths/imports (P1/P2/I1; not S1)** (62 pairs)
- `f5a03ee29` 'Auto merge of #167414 - JonathanBrouwer:rollup-wrGucp4, r=JonathanBrouwer': test `tests/ui/async-await/issue-65634-raw-ident-suggestion.rs` <- code `compiler/rustc_abi/src/callconv/reg.rs, compiler/rustc_abi/src/layout.rs`
- `61893d563` 'Auto merge of #164209 - lcnr:stabilize-next-solver-globally, r=jackh726': test `tests/ui/async-await/witness-auto-trait/higher-ranked-auto-trait-1.rs` <- code `compiler/rustc_ast_passes/src/diagnostics.rs, compiler/rustc_interface/src/tests.rs`
- `412be32a6` 'Auto merge of #166141 - JonathanBrouwer:rollup-ZQcXVqU, r=JonathanBrouwer': test `tests/ui/asm/aarch64/const.rs` <- code `compiler/rustc_abi/src/layout.rs, compiler/rustc_abi/src/layout/coroutine.rs`
- `495625e3c` 'Auto merge of #165678 - Zalathar:rollup-Ax8lWOr, r=Zalathar': test `tests/ui/try-block/try-block-unused-delims.rs` <- code `compiler/rustc_abi/src/layout.rs, compiler/rustc_abi/src/layout/enum_layout.rs`
- `2a01bd6f8` 'Auto merge of #165313 - jhpratt:rollup-SQF7eQJ, r=jhpratt': test `tests/ui/lint/unused/lint-unused-mut-variables.rs` <- code `compiler/rustc_abi/src/lib.rs, compiler/rustc_borrowck/src/lib.rs`

**Found by nothing (ANY missed)** (55 pairs)
- `dc658f125` 'Auto merge of #167328 - JonathanBrouwer:rollup-WSabucA, r=JonathanBrouwer': test `tests/ui/numbers-arithmetic/float_math.rs` <- code `compiler/rustc_attr_ir/src/data_structures.rs, compiler/rustc_attr_parsing/src/attributes/cfg.rs` [16 code files; 83 ident / 3 literal tokens survived the frequency filter, none present in this test]
- `62bb1f563` 'Auto merge of #166548 - jhpratt:rollup-MxMveoX, r=jhpratt': test `tests/ui/asm/x86_64/issue-96797.rs` <- code `compiler/rustc_lint/src/diagnostics.rs, library/core/src/time.rs` [4 code files; 34 ident / 1 literal tokens survived the frequency filter, none present in this test]
- `b4fe65c19` 'Auto merge of #165708 - Muscraft:support-no-graphics, r=estebank': test `tests/ui/rustc-env/min-stack-banana.rs` <- code `compiler/rustc_errors/src/annotate_snippet_emitter_writer.rs, compiler/rustc_errors/src/emitter.rs` [12 code files; 18 ident / 8 literal tokens survived the frequency filter, none present in this test]
- `b6c79e88a` 'Auto merge of #164014 - Jules-Bertholet:no-noop-reborrows, r=oli-obk': test `tests/ui/const-generics/const-generic-default-wont-borrowck.rs` <- code `compiler/rustc_hir_typeck/src/coercion.rs, compiler/rustc_mir_build/src/thir/cx/expr.rs` [6 code files; 87 ident / 2 literal tokens survived the frequency filter, none present in this test]
- `3e92e1a2d` 'Auto merge of #165286 - JonathanBrouwer:rollup-YvLOWxp, r=JonathanBrouwer': test `tests/ui/pattern/issue-106862.rs` <- code `compiler/rustc_resolve/src/late/diagnostics.rs, library/alloc/src/boxed/convert.rs` [12 code files; 223 ident / 14 literal tokens survived the frequency filter, none present in this test]

