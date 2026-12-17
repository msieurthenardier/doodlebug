# Test suites of four JS/TS open-source projects: notes for a codebase-only test search engine

Survey date 2026-12-11. Method: `gh api repos/<r>/git/trees/HEAD?recursive=1` for file lists, plus shallow
blobless clones at HEAD (read-only; nothing was run or installed). Counts are from path lists and `grep -E`
over the checked-out trees, so they are approximate. "Cases" means lines matching `^\s*(it|test)(.each)?(`,
which undercounts parametrised tests and data-driven fixtures. Clones: `/tmp/claude-1000/s/311121325945/scratchpad/oss/<repo>/`.
CI durations come from `gh run list` / `gh api .../actions/workflows/<f>/runs` (wall time = updatedAt - createdAt; it
includes queueing). Small samples of runs (5 to 12); read them as orders of magnitude.

---------------------------------------------------------------------------------------------------

## 1. vercel/next.js

### Test kinds and counts
| Kind | Location | Files | Cases (regex) |
|---|---|---|---|
| e2e, app fixtures, run in dev and start (and deploy) mode, browser via Playwright (`next.browser()`) or HTTP (`next.fetch`) | `test/e2e/**/*.test.{ts,tsx,js}` | ~1,680 (339 top-level dirs; `test/e2e/app-dir` alone has 598 feature dirs) | ~7,150 |
| production-only (build + `next start`) | `test/production/**` | 591 | ~1,620 |
| development-only (HMR, dev overlay, error UI) | `test/development/**` | 449 | ~1,340 |
| unit (Jest, no server) | `test/unit/**` | 158 | ~1,280 |
| package unit tests, colocated | `packages/**/*.test.*` (173 in `packages/next`, 22 `next-codemod`, 10 `next-routing`) | 217 | not counted |
| Rust (turbopack/swc crates) | `turbopack/**`, `crates/**` | 1,152 `.rs` files under `*/tests?/` or crates | not counted |
| Turbopack snapshot/execution fixtures | `turbopack/crates/turbopack-tests/tests/{snapshot,execution}/**` | 236 and 2,396 fixture files (each test is a directory with `input/` and expected output, not a `.test` file) | n/a |
| Jest snapshots | `*.snap` | 2 under `test/`, 3 in `examples/` | n/a |
| Rspack/deploy manifests | `test/*-tests-manifest.json` | 7 | n/a |

`test/integration/` no longer exists (0 files). So Next.js's old "integration" kind has been migrated to `test/e2e`
(`test/AGENTS.md`: "Tests for behavior that affects deployed applications must live in `test/e2e/`... Reserve
`test/production/` for behavior inherently specific to self-hosted servers"). Total about 3,100 JS/TS test files, ~12,000 cases.

Almost all non-unit tests use `nextTestSetup({ files: __dirname })` or `createNext` (2,094 of the files under
e2e/production/development), i.e. the directory the test sits in IS the application under test. Example:
`test/e2e/app-dir/action-forward-loop/` holds `action-forward-loop.test.ts`, `app/`, `next.config.js`, `proxy.ts`.
The test never imports the code under test.

### What is expensive, and how CI runs it
Expensive: all of `test/e2e`, `test/production`, `test/development` (each suite builds/starts a Next app, many drive
Chromium), plus Rust builds. `test/unit` and `packages/*/**.test.*` are cheap.

`.github/workflows/build_and_test.yml`:
- Turbopack dev: matrix `group: [1/7 ... 7/7]` x `react: ['', '18.3.1']` (18 excluded on PRs); `node run-tests.js --test-pattern '^(test\/(development|e2e))/.*\.test\.(js|jsx|ts|tsx)$' --timings --require-timings -g <group>`, runner `ubuntu-latest-16-core-arm-oss`.
- Turbopack production: same 7 groups, `--type production`. Rspack dev: 5 groups; Rspack production: 7 groups. Unit tests per Node version (`--type unit`), plus Windows unit job.
- So about 7+7+5+7 = 26 shard jobs (x2 with React 18 on canary) for the end-to-end family, plus "test new and changed tests for flakes" (dev, prod: 5 groups each, plus deploy).
- Sharding is by recorded per-file timings (`run-tests.js`: `--timings`, `--require-timings`, a `fetch-test-timings` job, `test-timings.json` artifact; KV fallback `KV_TIMINGS_KEY = 'test-timings'`, then round-robin). Shard by weight, not by relevance.
- Wall time: `gh run list -w build_and_test.yml`: pull_request runs ~16 to 34 min (e.g. 04:23 to 04:39; 03:26 to 03:59), canary push runs ~46 to 47 min (02:24 to 03:11; 02:15 to 03:01). Runs cancelled by newer pushes are common.

### How a test points to code
- Mostly the directory/feature name and fixtures; the test runs a whole Next.js app. Unit tests under `test/unit` import `next/dist/...` or `packages/next/src/...` (103 of 158 files). Colocated unit tests in `packages/next/src/...` have a same-name source in the same directory for 179 of 217 (82%), e.g. `packages/next/src/server/lib/dedupe-fetch.test.ts` next to `dedupe-fetch.ts`.
- e2e/production/development tests: a test file has relative imports in only ~372 of ~1,680 e2e files, and those are helpers/fixture files in the same dir; 729 e2e files call `next.browser(...)`, ~480 use `fetch(...)`, ~543 call `next.fetch/render`. Their target is a URL path in the fixture app (`next.browser('/with-action')`) and a CSS id (`elementById('run-action')`, `#action-not-found-error`), defined in the fixture's own `app/` dir. The link from the fixture to `packages/next/src` code is the framework feature itself (e.g. `"use cache"`, `proxy.ts`, `after()`), never an import.
- Estimate: explicit (import/colocation) for ~280 of ~3,100 test files (about 9%); indirect (feature name in directory, fixture contents, config keys like `cacheComponents`, route URLs, error-message strings) for ~90%.
- Feature names do correlate across: `test/e2e/app-dir/use-cache*` vs `packages/next/src/server/use-cache/`; error messages in `errors/*.mdx` and strings asserted in tests (`expect(next.cliOutput).toContain(...)`) are another bridge.

### Existing selection logic
1. `scripts/run-for-change.mjs`: CI gating by path prefix groups (`CHANGE_ITEM_GROUPS`: `docs`, `bundled-docs`, `cna`, `next-codemod`, `next-swc`, `switchyard`, `turbopack`, ...). Runs `git diff <rev> --name-only`, tests each file for a prefix match against the group (a `!` prefix excludes); `--not` inverts ("run if any changed file is NOT in the group"). Used for "docs only: skip the test matrix" and "turbopack-only change: skip webpack".
2. `scripts/get-changed-tests.mjs` + `scripts/test-new-tests.mjs`: for flake detection only. `git diff --name-only` against the merge base; a changed file matching `^test/.*?\.test\.(js|ts|tsx)$` that exists is added to dev/prod/deploy lists (`test/e2e/` to all three, `test/production` to prod, `test/development` to dev); also tests newly enabled in `test/deploy-tests-manifest.json`. Each is run 3 times (5 groups). It never maps a source change to tests: "a changed test file" is the only trigger.
3. `test/get-test-filter.js` and `test/*-tests-manifest.json`: per-bundler include/exclude rules and per-test passed/failed/flakey lists (not selection by change).
4. `run-tests.js` accepts file paths, `--type unit|production|development|e2e`, `--test-pattern`, `-g n/m`.
So Next.js runs the whole e2e family on every non-docs PR and relies on parallel hardware (about 30 min).

### Coverage
None in CI for JS (grep of `.github/workflows` for coverage/codecov/lcov finds only CodSpeed benchmarks for turbopack). No `--coverage` in `jest.config.js`.

### Search-engine notes (Next.js)
Good text: feature name in directory (`test/e2e/app-dir/<feature>`), fixture config keys (`next.config.js` options), exported API names in fixture `app/**`, strings (error messages, CLI output) asserted in tests, `@gate`/`@force-gate` annotations, `files: __dirname`. Hard: the e2e test is a black box over the framework; a diff in `packages/next/src/server/...` shares no identifiers with `test/e2e/app-dir/foo/app/page.tsx` except feature/API names and error strings. Expect that a coarse change (router, render pipeline) legitimately maps to hundreds of e2e suites.

---------------------------------------------------------------------------------------------------

## 2. microsoft/vscode

### Test kinds and counts
| Kind | Location | Files | Cases |
|---|---|---|---|
| Unit, in the same layered tree (`common`, `browser`, `node`, `electron-*`) | `src/vs/**/test/**/*.test.ts` | 3,385 (browser 1,892; common 725; node 584; electron-* 180 across all of src) | ~66,000 (`test(`/`it(`) |
| Extension unit and host tests | `extensions/**/src/test/*.test.ts` | 274 (copilot extension is most of them) | ~2,600 |
| Build-script tests (node:test) | `build/**/test/*.test.ts` | ~100 | n/a |
| Node/Electron integration | `test/integration/{agentHost,browser,electron}` | 4 TS runners plus suites | n/a |
| Smoke (Playwright/Electron driving the real app via `test/automation` page objects) | `test/smoke/src/areas/<area>/*.test.ts` | 43 files | ~120 |
| Sanity (product install checks) | `test/sanity` | 26 | n/a |
| Component fixtures + screenshots | `test/componentFixtures`, `*.fixture.ts` | 168 `.fixture.ts` in src | screenshot compare, run in a workflow |
| Data-driven fixtures/goldens | `extensions/vscode-colorize-tests/test/{colorize-fixtures,colorize-results,...}` (hundreds of files, one per language), 52 `fixtures`/`__snapshots__`/`testdata` dirs in src+extensions | n/a | n/a |

### Expensive and CI
Expensive: smoke, sanity, Electron-hosted unit run, browser unit runs in chromium and webkit, extension host tests, integration.
`.github/workflows/pr.yml` ("Code OSS") + `pr-linux-test.yml`, `pr-darwin-test.yml`, `pr-win32-test.yml`: per OS, Electron unit (`./scripts/test.sh --workers 4 --rerun-failed-files 2 --runList .build/test-plan/unit.txt`, timeout 25 min), node unit (`pnpm run test-node --workers 4`), Browser Chromium and WebKit (30 min timeout), node integration, extension host tests, Agent Host E2E, and Electron smoke in `SMOKE_SHARD_INDEX/TOTAL` shards. Wall time: `gh api .../workflows/pr.yml/runs`: pull_request runs ~7 min (04:44 to 04:52, 04:31 to 04:38), merge_group ~14 min (04:24 to 04:38). Short because of selection (below).

### How tests point to code
- Unit tests live in a `test/` folder that mirrors the layer folder next to the module: `src/vs/base/test/common/strings.test.ts` imports `../../common/strings.js`. By basename mirror (`<parent>/<rel after test/>/<name>.ts` exists), 2,135 of 3,385 (63%) have a source file of the same name; nearly all unit tests import their subject with a relative path.
- Smoke tests reach code only through `test/automation` page objects (`Application`, `Code`, `QuickAccess`, ...) and the UI.
- Extension tests under `extensions/<name>/src/test` are named after the feature (`git/src/test/blame.test.ts`).
- Estimate: explicit (relative import, usually plus mirrored name) ~95% of the ~3,700 unit tests; smoke/integration/sanity/fixture suites (~few hundred files, under 5%) are indirect.

### Existing selection logic: "ripple" (`build/ripple/`) - a real affected-test engine
- `build/ripple/README.md`: "A content-addressed change impact engine for TypeScript repositories, written in Rust on top of oxc. Given two commits, it computes which test files a change can affect, at the level of individual declarations, in about a second."
- Wired in `pr.yml` job `changes` (step "Plan tests"): `ripple plan --config build/ripple/vscode.jsonc --base "$PLAN_BASE" --head HEAD --out-dir .build/test-plan`. It writes `unit.txt` and `integration.txt`, passed to every runner as `--runList` (`test/unit/README.md` section "Run only the tests a change can affect"). Jobs are skipped when nothing is selected.
- How it decides: (1) read both trees from the git object DB, parse each `src/**/*.ts` with oxc; (2) per-declaration hashes over tokens (comments, whitespace, types ignored); (3) build a graph (~160k nodes, ~500k edges) of value-level references through imports and re-exports, module initializers with load-time effects, mutable module state writers, instance methods gated by whether the method name is used, path strings (`'extensions/json/syntaxes/JSON.tmLanguage.json'`), test data folders (`__snapshots__`, `fixtures`, found because the folder name appears in a test string), computed-path template literals, and npm package/lockfile diffs; (4) changed nodes = declarations whose hash changed; reverse traversal gives candidate tests, forward traversal confirms them. `runEverything` file lists (test runners, transpiler, `pnpm-lock.yaml`) fall back to all tests; a module that does not parse falls back to all tests.
- Validation reported in the README (708 merged PRs): mean selects 9.1% of unit test work, median 2.0%, p90 24.1%, 13.4% select nothing; against "File-level imports, including types" at 21.5%/8.0%/66.4%. Recall check on 75 failing PR runs: of 36 failures caused by the PR, 34 selected; the two misses were order/leak dependencies (global registries populated by other test files). Known limits section: shared mutable global state across files, computed paths, dynamic property access. Smoke, browser, remote and extension host suites are NOT selected (always run in full).
- Other gates: `.github/actions/detect-changes/detect.ts` (`shouldSkipTestJobs`, skip tests for docs-only changes); `.github/actions/detect-agent-host-e2e-changes/detect.ts` (path-prefix allow-list `src/vs/platform/`, `src/vs/base/`, `build/`, ... decides whether the Agent Host E2E suite runs, profile `pr` vs `full`); `build/lib/changedFiles.ts` (lint scope: full vs changed files only).
- Isolation: changed unit test files are also run alone (`--isolate`) to catch tests that pass only because other files register things.
- Runners support file selection: `--run <file>`, `--runGlob`, `--grep`, `--runList=<file>`.

### Coverage
Optional local coverage: `./scripts/test.sh --coverage` (istanbul via `test/unit/coverage.js`, instrumenter skips `**/test/**`); `package.json` script `test-agent-host-e2e-coverage`. No coverage upload/threshold in `pr.yml`/Azure files (grep for `--coverage`/codecov/PublishCodeCoverage in `.github` and `build/azure-pipelines` found only docs in skills). So no recorded coverage is used for selection.

### Search-engine notes (vscode)
Static import graph + mirrored `test/` dirs already solve most unit selection. Hard parts: a service class touched by many tests (DI containers), contributions registered via side-effect imports, instance methods called by name, string-keyed registries and `FileAccess.asFileUri('bootstrap-fork')` style paths (listed as known limits in `build/ripple/README.md`); smoke/e2e through `test/automation` page objects and command ids/string keys.

---------------------------------------------------------------------------------------------------

## 3. grafana/grafana (Go backend + TS frontend)

### Test kinds and counts
| Kind | Location | Files | Cases |
|---|---|---|---|
| Go tests (unit and `TestIntegration*`) | `pkg/**`, `apps/**`, `*_test.go` | 2,955 (pkg/services 1,006; pkg/registry 431; pkg/tests 387; pkg/storage 336; apps/* 400+) vs 4,878 non-test `.go` | 13,353 `func Test...`, of which 1,663 `func TestIntegration...`; only 11 files call `testing.Short()` |
| Jest/RTL unit and component | `public/**`, `packages/**`, `apps/**` `*.test.ts(x)` | 3,100 `.test.ts(x)` plus 254 `.spec.ts(x)` (the specs are the Playwright ones) | ~36,700 |
| Playwright e2e | `e2e-playwright/**/*.spec.ts` (suites: dashboards-suite, panels-suite, various-suite, alerting-suite, dashboard-new-layouts, plugin-e2e, test-plugins fixtures, storybook) | 254 | ~813 `test(` |
| Storybook a11y/visual | `*.story/stories.tsx` | 157 stories | n/a |
| Golden/snapshots | `apps/dashboard/pkg/migration/testdata/**` (goldens regenerated in CI by `make generate-golden-files`), `__snapshots__` | 74 `.snap`/`__snapshots__` files; 2,611 `testdata`/`golden` paths | n/a |
| Compat/contract | `pr-test-compat.yml`, `run-compat-tests.yml`, `pr-unified-storage-compatibility.yml` | n/a | n/a |
Old Cypress `e2e/` directory: 0 specs remain; all browser tests are Playwright.

### Expensive and CI
- Go unit: `backend-unit-tests.yml`, 8 shards (`shard.sh -N 1/8`; `go test -vet=off -short -timeout=30m <packages in shard>`), sharded by Go package with optional weight file (`scripts/ci/backend-tests/shard.sh -w`, "Balance by package weight").
- Go integration: `pr-test-integration.yml`: matrix SQLite / MySQL / Postgres (+Enterprise and pgvector variants) with shards; `run-sql-integration-shard.sh` discovers packages by `TestIntegration` name (`pkgs-with-tests-named.sh -b TestIntegration -i`) and runs `go test -run '^TestIntegration' -timeout=12m` on runner `ubuntu-x64-large-io`, testcontainers for databases.
- Jest: `pr-frontend-unit-tests.yml`, 8 shards `jest --shard=n/8` (`test:ci`) on `ubuntu-x64-large`; the enterprise workflow runs it for non-fork PRs.
- Playwright: `pr-e2e-tests.yml` builds backend+frontend, then 8 shards `pnpm run e2e:playwright --shard=n/8`, `timeout-minutes: 20`, each spinning up a Grafana server.
- Wall time (gh run list, PRs on 2026-12-11): End-to-end tests ~13 to 14 min; Frontend tests ~12 min (one 30 s skipped); Backend Unit Tests ~7 to 11 min (some ~30 s when skipped).

### How tests point to code
- Go: the test is in the same package directory (100% by directory); same-name source file `foo.go` for `foo_test.go` in 1,975 of 2,951 (67%); 126 files use external `package x_test`. Imports are fully qualified package paths (`github.com/grafana/grafana/pkg/services/accesscontrol/...`).
- TS: 2,842 of the ~3,100+ `.test.ts(x)` files (about 90%, counted over `public/app` + `packages`) have a same-name `.ts`/`.tsx` sibling.
- Playwright specs: 154 of 254 import selector constants from `@grafana/e2e-selectors` (`selectors.components.OptionsGroup.toggle`), defined in `packages/grafana-e2e-selectors/src/selectors/{components,pages}.ts` and used in `public/app/**.tsx` as `data-testid={selectors...}`. So selector constant names and their string values are a greppable bridge to the UI source. 201 use `page.goto(...)`/`gotoDashboardPage` with URL routes (`/api/dashboards/import` shows backend API use); 169 use `getByTestId/getByRole/getByText`; test data dashboards are JSON fixtures (`e2e-playwright/dashboards/*.json`); feature toggles are set per test (`test.use({ featureToggles: { dashboardNewLayouts: true } })`); suites are named after areas.
- Estimate: explicit link (colocation/import) for ~95% of Go and ~90% of Jest tests; Playwright (254 files, about 3% of all test files but the slowest) is indirect: selectors + routes + feature names, with the selector constant file as the best intermediate.

### Existing selection logic
- `.github/actions/change-detection/action.yml`: `tj-actions/changed-files` with named categories (`backend`, `backend-src` excluding test-only, `frontend`, `frontend-src`, `e2e`, `docs`, `docker_build`, ...). Workflows run the full sharded suite iff the category changed (`backend` includes `**.go`, `pkg/**`, `apps/**`, `go.mod`; `e2e` is true if e2e files OR any backend OR frontend files changed). Granularity is whole suites, not tests. Docs-only PRs skip everything.
- `package.json` has `"test:coverage:changes": "jest --coverage --changedSince=origin/main"` (local dev; not used in CI), and `"test:ci": ... --shard=...`.
- No Nx-affected (`nx.json` exists, only used for package builds: `nx run-many -t build`).

### Coverage
- Frontend: `jest-monocart-coverage`; scheduled `report-frontend-coverage-to-bench.yaml` (daily cron) runs `pnpm run test:coverage:by-codeowner` per code owner and posts `coverage-summary.json` to Grafana Bench. Not per PR.
- Go: `Makefile` target runs integration tests with `-covermode=atomic -coverprofile=$(GO_INTEGRATION_COVER_PROFILE)` (line 558); no per-PR use found.

### Search-engine notes (Grafana)
Go: `go list`-style package graph; a test imports its package or is in it, so changed package -> tests in the package plus reverse-dependent packages' tests (Go import graph is cheap). The `TestIntegration` prefix is the expensive-test marker; `-short` skips others. TS: import graph (Jest `--findRelatedTests` equivalent). Hard: cross-language (frontend calls `/api/...` and k8s-style `/apis/...` routes served by Go handlers in `pkg/api`, `pkg/registry/apis`, `apps/*`; Playwright specs hit those only by URL string), feature toggles in `pkg/services/featuremgmt` (Go) vs `featureToggles` in specs, generic page objects in `@grafana/plugin-e2e`, shared `@grafana/e2e-selectors` strings.

---------------------------------------------------------------------------------------------------

## 4. calcom/cal.com

### Test kinds and counts
| Kind | Location | Files | Cases |
|---|---|---|---|
| Vitest unit (jsdom for UI, node for the rest) | `packages/**`, `apps/**` `*.test.ts(x)`/`*.spec.ts` | 418 `.test.ts(x)` + 18 `.spec.ts` (packages/features 187, apps/web 64, packages/lib 45, packages/ui 32, app-store 32, trpc 31, apps/api 17) | ~4,310 |
| Timezone-dependent unit | `*.timezone.test.ts` re-run with `TZ=...` and `VITEST_MODE=timezone` | 4 | n/a |
| Integration (real Postgres via Prisma) | `*.integration-test.ts`, `VITEST_MODE=integration` | 15 | ~114 |
| Playwright e2e | `*.e2e.ts` in `apps/web/playwright`, `packages/app-store`, `packages/embeds/embed-core`, `embed-react` (projects in `playwright.config.ts`) | 66 | ~448 |
| API v2 e2e/unit | `apps/api/v2` (`e2e-api-v2.yml`, `api-v2-unit-tests.yml`) | n/a | n/a |
| Snapshots | `apps/web/playwright/icons.e2e.ts-snapshots`, `integrations.e2e.ts-snapshots` (screenshot snapshots) | few | n/a |
| Production checks | `__checks__/` Checkly synthetic checks | 1+ | n/a |

### Expensive and CI
- `.github/workflows/pr.yml` ("PR Update"): `Prepare` job uses `dorny/paths-filter` ("has-files-requiring-all-checks" = anything except md/mdx/docs/help/i18n locale files). Unit tests (`unit-tests.yml`: `yarn test -- --no-isolate`, plus a `TZ=America/Los_Angeles VITEST_MODE=timezone` rerun, timeout 20 min) always run; the heavy jobs (`integration-test`, `e2e`, `e2e-api-v2`, `e2e-app-store`, `e2e-embed`, `e2e-embed-react`, production builds) run only if the PR has the `ready-for-e2e` label for the current SHA and a non-docs file changed.
- E2E: `e2e.yml` 8 shards `yarn e2e --shard=n/8 --workers=4`, `timeout-minutes: 20`, with Postgres and Redis service containers, runner `ubuntu-latest`, Playwright starting the web server (`webServer` in `playwright.config.ts`).
- Wall time not obtainable: `gh api .../workflows/pr.yml/runs` lists only `pull_request_target` runs that ended in `startup_failure` (0 s) in the sample, i.e. no measured durations. Only the timeouts (20 min) are known.

### How tests point to code
- Unit tests: 250 of 436 test files have a same-name source file next to them (57%); 376 of 418 `.test.ts*` files import relatively (`./`, `../`); 241 import `@calcom/...` workspace packages (monorepo aliases map directly to `packages/<name>`); 192 call `vi.mock(` (mocked module paths are another explicit link to code).
- `__tests__` dirs and `*.integration-test.ts` for service-level tests (e.g. booking flows) tie to features by name.
- E2E: `apps/web/playwright/*.e2e.ts` named after features (`booking-limits.e2e.ts`, `login.e2e.ts`), 318 `page.goto(` uses with URL routes, 572 mentions of `data-testid`, 472 `getByTestId`, 79 `getByText`, 49 `getByRole`; fixtures in `apps/web/playwright/fixtures` and `lib/fixtures.ts` (`users`, `bookings`, `page`-object style helpers such as `bookTimeSlot`, `createUserWithLimits` in `lib/testUtils.ts`); 16 of 66 e2e files import code from `@calcom/{features,lib,trpc,app-store}` directly (they use `prisma`, `dayjs`, enums to seed or assert).
- Estimate: explicit ~90% of the 418 `.test.ts*` files (relative or `@calcom/` imports), ~100% of the 15 integration tests (they import the service); e2e (66 files, ~13% of test files, the expensive ones) is mostly indirect: routes (`/event-types`, `/booking/...`), `data-testid`s, visible text, helper fixtures.

### Existing selection logic
Only path-level gating: `dorny/paths-filter` in `pr.yml` (`has-files-requiring-all-checks`, `has-api-v2-changes`, `has-prisma-changes`) and a human label (`ready-for-e2e`). `turbo.json` exists but tests are not run with `--filter=...[origin/main]`. No per-test mapping. Playwright projects partition by directory, not by change.

### Coverage
`vitest.config.mts`: `coverage: { provider: "v8" }` and `@vitest/coverage-v8` dependency; no workflow in `.github/workflows` uploads coverage (grep for coverage/codecov in `.github/workflows/*.yml` found none).

### Search-engine notes (cal.com)
Import graph over workspace aliases (`@calcom/lib/...`) is the main link; Prisma schema changes (`packages/prisma/schema.prisma`) and tRPC routes are strong cross-package edges; the e2e tests link by routes (Next.js app router paths in `apps/web/app/**` give URL to page file) and `data-testid` strings that appear in `apps/web`/`packages/features` TSX.

---------------------------------------------------------------------------------------------------

## Patterns relevant to a codebase-only test search engine

1. Test kinds split into two populations in every project. (a) Cheap unit tests (3,000 to 66,000 cases) whose link to code is explicit: relative import, same-name colocation or a mirrored `test/` directory (vscode 63% mirrored basename, ~95% import; Grafana Go package-by-directory 100% and same-name 67%, TS ~90% sibling; cal.com 57% sibling, ~90% import; Next.js packages 82% sibling). (b) Few but costly end-to-end/browser/integration tests (Next.js ~2,700 e2e/prod/dev files; Grafana 254 Playwright; cal.com 66 e2e plus 15 integration; vscode smoke 43) whose link is indirect (routes, selectors, feature names, fixture app, config keys). In three of the four, the expensive population is the minority of files but most of the CI time (e2e wall 12 to 14 min for Grafana sharded 8 ways; Next.js ~30 min at 26+ shards).
2. Static import-graph selection is proven at scale: vscode's `ripple` selects a median 2.0% (mean 9.1%, p90 24.1%) of unit test work and caught 34 of 36 PR-caused failures (README numbers, 708 PRs / 75 failing runs). What ripple does and does not do is a useful baseline: declaration-level hash diffs, test data folders found by name appearing in strings, computed-path templates, instance methods gated by name use. Its stated blind spots: shared mutable global state/registries, computed paths, dynamic property access. It does not select smoke/browser/extension-host tests (they always run in full).
3. No project selects e2e tests by change. Next.js runs everything but docs-only changes; Grafana runs the whole sharded e2e when any backend/frontend/e2e file changes; cal.com gates e2e on a label plus a path filter; vscode runs smoke in full. So e2e selection by relevance is an open problem in all four; what exists is path-prefix gating (Next `run-for-change.mjs`, Grafana `change-detection`, cal.com `dorny/paths-filter`, vscode `detect-changes`).
4. Next.js and Grafana shard by recorded timing/weight (Next `--timings`; Grafana `shard.sh -w`), meaning a per-test cost signal exists in CI artifacts, but is not in the repository as source. A codebase-only tool can proxy cost by kind: file path (`test/e2e`, `e2e-playwright`, `*.e2e.ts`, `*.integration-test.ts`, `TestIntegration*`, `smoke`), use of `browser`/Playwright imports, `nextTestSetup`/`createNext`, testcontainers/Prisma.
5. Coverage is not recorded per run for selection in any of the four: vscode has opt-in local istanbul coverage (`--coverage`), Grafana has jest-monocart coverage in a daily report job and a Go `-coverprofile` in a Makefile target, cal.com has a v8 provider configured but no upload, Next.js has none. Failure history is not in the repo for any (only Next's `test/*-tests-manifest.json` of known-failed/flaky per-test lists, usable as a cost/flake hint).
6. What text/structure best connects a diff to tests:
   - Import/require specifiers and path aliases (`vs/...`, `@calcom/...`, `@grafana/...`, Go import paths): resolve to files, build a reverse graph, include re-exports.
   - Same-name and mirrored paths (`foo.test.ts`, `foo_test.go`, `src/x/test/y/foo.test.ts` for `src/x/y/foo.ts`).
   - Identifier names exported or changed in the diff, matched against test bodies (symbol-level instead of file-level, as ripple does).
   - String literals shared between code and tests: error messages, route paths (`/api/dashboards/import`, `/event-types`), CLI output, feature-toggle/config key names (`cacheComponents`, `dashboardNewLayouts`), i18n keys, command ids.
   - UI anchors: `data-testid` values and selector constant names (Grafana `@grafana/e2e-selectors` -> `components.ts` -> `public/**/*.tsx`; cal.com 572 `data-testid` mentions), aria roles and visible text for `getByRole/getByText`.
   - Fixture directories and data folders next to tests (`files: __dirname`, `testdata`, `__snapshots__`, `colorize-fixtures`), plus path strings in test bodies.
   - Directory/feature names (`test/e2e/app-dir/<feature>`, `e2e-playwright/<suite>`, `apps/web/playwright/<feature>.e2e.ts`, extension names), and CODEOWNERS/area labels.
   - Test-runner config (vitest `include`/modes, jest `testMatch`, Playwright projects `testDir/testMatch`, Go `-run '^TestIntegration'`) to classify kind and runnable command.
7. Hard cases:
   - Black-box e2e over a framework (Next.js): the diff in `packages/next/src/**` shares only feature names and error strings with fixtures; coarse changes map to hundreds of suites. Needs ranking, not exactness.
   - Browser e2e (Grafana, cal.com, vscode smoke) reach code through URLs, selectors and visible text; generic page objects and fixtures (`test/automation`, `@grafana/plugin-e2e`, `lib/fixtures.ts`, `lib/testUtils.ts`) hide the real target behind a shared helper, so a helper change should fan out to all its users while a source change should fan out through the selector/route strings only.
   - Cross-language Grafana: Go handler/route changes (`pkg/api`, `pkg/registry/apis`) are tested from TS only via URL strings in Playwright specs or mocked `fetch` in Jest; Go packages cross-reference only via Go imports. Feature toggles are the shared vocabulary (Go `featuremgmt` vs TS `featureToggles`).
   - Shared state and side-effect registration (vscode contributions, global registries, Next.js config plugins), dynamic imports/computed paths (ripple's listed limits).
   - Test files that exist only as data (Turbopack snapshot dirs: 236 + 2,396 fixture files, vscode colorize fixtures, Grafana golden `testdata` regenerated in CI): the "test" is a directory; a change to the fixture or to the tool maps to the directory, not to a `*.test.*` file.
   - Mocking (cal.com `vi.mock` in 192 of 418 files) means the import graph over-approximates: a mocked module's own changes do not reach the test, yet the string path appears in it.
