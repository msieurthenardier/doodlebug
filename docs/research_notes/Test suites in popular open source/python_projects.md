# How four large Python projects organize and select tests

Surveyed 2026-12-11 for doodlebug's design (a codebase-only test search engine called by an AI agent).
Method: `gh api repos/OWNER/REPO/git/trees/HEAD?recursive=1` for path lists, plus blobless sparse clones under
`/tmp/claude-1000/s/311121325945/scratchpad/oss/<repo>/` for reading workflow files and counting with `grep`/`find`.
Nothing from the clones was run or imported. Counts are `grep`-level approximations:
"test functions" = lines matching `^\s*(async )?def test_` (a `parametrize` multiplies them at run time, and JS
counts are `it(`/`test(` lines). "Test files" = `test_*.py`, `*_test.py`, `tests.py`, or `*.test|spec.(ts|js)`.
Caveat: the GitHub tree API returned `truncated: true` for PostHog, so PostHog counts come from `git ls-files` in the clone.
Snapshot of each repo's default branch (django `main`, sentry `master`, core `dev`, posthog `master`) at survey time.

Summary table

| | Django | Sentry | Home Assistant core | PostHog |
|---|---|---|---|---|
| Python test files | ~847 (+ helper modules) | 2,642 `tests/sentry` + ~270 elsewhere | 6,960 (6,653 in `tests/components`) | 7,490 |
| Python test functions | ~17,960 | ~42,770 | ~61,390 | ~112,800 (products+posthog+ee) |
| JS/TS test files | 10 (QUnit admin) | ~2,865 (Jest) | 1 Playwright spec | ~7,100 (Jest/Vitest) |
| Browser E2E | Playwright (replaced Selenium), 20 files, label/scheduled | Selenium-era "acceptance", 52 files + page objects | 1 Playwright spec vs built images | Playwright, 28 specs |
| Committed snapshots | none (fixtures only) | ~1,000 grouping snapshot files | 2,494 `.ambr` (syrupy) | 313 `.ambr` + 160 PNG storybook baselines |
| Existing selection logic | none (labels / `runtests.py <label>`) | coverage-DB selection + import grep | path-filter per integration | import-graph + AST + Django heuristics; area map for Playwright; runtime-map shadow |
| Coverage in CI | opt-in label, diff-cover | yes, per-test contexts (`--cov-context=test`) | yes, `--cov` + codecov | yes on PRs, diff-cover style report |

---

## 1. django/django

### Test kinds (evidence)
- Layout: `tests/` has 216 app-like directories (one per feature, e.g. `tests/aggregation`, `tests/db_functions`, `tests/template_tests`), found via `ls tests`. Runner is `tests/runtests.py`, which discovers every dir with `__init__.py` (`get_test_modules`, runtests.py:108).
- Unit/integration (the same files): 847 `test*.py`/`tests.py` files, ~17,960 `def test_` lines. Biggest dirs by test-file count: `template_tests` 123, `forms_tests` 65, `db_functions` 56, `utils_tests` 36, `gis_tests` 31, `backends` 28 (path tree).
- Distinction is by base class, not directory: `SimpleTestCase` (no DB) in ~438 files; `TestCase`/`TransactionTestCase` in ~822 files (grep, overlapping).
- Browser: Selenium is gone; Playwright replaced it. `tests/playwright_tests/{base,admin}.py`; 20 files define `Playwright*TestCase` subclasses (`admin_views`, `admin_inlines`, `admin_widgets`, `admin_changelist`, `middleware/test_csp.py`, ...). Those files hold ~860 test functions in total, a minority of which are browser tests (the number is a whole-file count, an upper bound).
- JS: `js_tests/admin/*.test.js`, 10 QUnit-style files, run by the `javascript-tests` job.
- Data-driven: `tests/fixtures*` dirs (fixtures JSON/XML/YAML, 67 files); 826 `skip(Unless|If)DBFeature` decorators gate tests by DB capability. `template_tests/syntax_tests`, `filter_tests`, `templates/` are data-like.
- Performance: not in-repo; `benchmark.yml` checks out the separate `django/django-asv` repo, runs only when PR has the `benchmark` label.
- Snapshot/golden: none committed. 
- Markers: `@tag(...)` is nearly unused (a handful of uses, one `@tag("playwright")`). Selection by tag is supported (`--tag`, `--exclude-tag`, runtests.py:640-646) but not applied in the repo.

### Expensive tests and CI
- `.github/workflows/tests.yml` (PRs and pushes, `paths-ignore: docs/**`): Windows+SQLite, free-threaded Ubuntu, JavaScript, scripts jobs; each `python -Wall tests/runtests.py -v2` is a full run, `timeout-minutes: 60`. `python_matrix.yml` repeats on several Python versions. `postgis.yml` runs only `gis_tests` (`tests/runtests.py -v2 gis_tests --settings=test_postgis`).
- Expensive paths are label- or schedule-gated: `playwright.yml` (`if: contains(labels, 'playwright')`, `--parallel 1`, SQLite + PostgreSQL), `coverage_tests.yml` (label `coverage`), `benchmark.yml` (label `benchmark`); `schedule_tests.yml` (nightly via `schedules.yml` cron `42 2 * * *`) runs Windows, pyc-only, Playwright on several browsers, PostgreSQL full.
- No sharding: each job runs the whole suite (`runtests.py` uses its own `--parallel`).
- Wall time (`gh run list -R django/django -w Tests`, 8 PR runs): 329 to 440 s on success (one failure 847 s, two cancelled). So the full PR suite is ~6-7 minutes.

### Test to code links
- Mostly feature-named, not module-mirrored: `tests/db_functions/text/test_md5.py` tests `django/db/models/functions/text.py` (no same-name file). Dirs map loosely to packages: `auth_tests` -> `django/contrib/auth`, `admin_views`/`admin_inlines` -> `django/contrib/admin`, `template_tests` -> `django/template`.
- Imports are the strongest link: 837 of 847 test files import from `django.*`; 773 (91%) import a non-`django.test` submodule (`django.db`, `django.forms`, `django.contrib`, `django.template`, ...); 74 (9%) import only `django.test` plus the app's local `models.py` (151 dirs have `models.py`). Example: `test_md5.py` imports `django.db.models.functions.MD5`.
- Indirect: 101 files use `reverse(`/`self.client.get|post`; 95 set `ROOT_URLCONF`/`override_settings`, binding test to `tests/<app>/urls.py`, which routes to views.
- Fixture/data coupling: `tests/fixtures*`, `tests/*/templates`.
- Estimated explicit (import or name): ~90%; indirect-only (URL/template/settings strings): ~10%.

### Existing selection logic
- None in CI: every PR runs the whole suite (so selection is a developer convenience): `runtests.py <label>` runs a dir (`runtests.py aggregation`), plus `--bisect`, `--pair`, `--reverse`, `--tag` (runtests.py:571-646). Docs tell contributors to run the affected app's tests locally.
- `labels.yml`/`check_pr_*` workflows are PR hygiene, not selection.

### Coverage
- Opt-in only: `coverage_tests.yml` runs `coverage` with `tests/.coveragerc` on PostgreSQL, then `diff-cover tests/coverage.xml --compare-branch=origin/main --fail-under=0` and `coverage_comment.yml` posts "Uncovered lines in changed files". It reports coverage for changed lines, not a test map; no per-test contexts.

---

## 2. getsentry/sentry

### Test kinds (evidence)
- Python: 3,199 `.py` under `tests/sentry`, `tests/snuba`, ... of which 2,642 are `tests/sentry/**/test_*.py` (39,316 `def test_`), `tests/snuba` 91 files/2,432 funcs, `tests/apidocs` 69/175, `tests/acceptance` 52/204, `tests/relay_integration` 6/71, `tests/symbolicator` 3/15, `tests/integration` 3/19 (find+grep). Total ~42,770 test functions.
- Directory breadth in `tests/sentry`: `integrations` 320, `api` 220, `seer` 158, `workflow_engine` 140, `issues` 110, `utils` 106, `preprod` 87, `notifications` 84, `sentry_apps` 75.
- Frontend: 2,424 `*.spec.*`/`*.test.*` files in `static/app` (~20,400 `it(`/`test(` lines) plus `static/gsApp` 138, `static/gsAdmin` 66, `static/packages` 174, `tests/js` helpers.
- Browser/E2E: `tests/acceptance/` (52 test files; 51 use `self.browser`/selenium), page objects in `fixtures/page_objects/`, `.github/workflows/acceptance.yml`, Playwright install script `.github/workflows/scripts/install-playwright.sh`; visual snapshots workflow `frontend-snapshots.yml` (uploads, not committed in-repo).
- Snapshot/golden files are committed: `tests/sentry/grouping/snapshots/**` (~200 files per variant per config, e.g. `newstyle@2026_01_20`); 63 Python files use `insta_snapshot`/`assert_snapshot`-style calls. Backup goldens `fixtures/backup/*.json`.
- Data-driven: `fixtures/search-syntax/` (80 files, "74 parametrized JSON fixtures loaded via os.listdir()", comment in `compute-sentry-selected-tests.py`), `fixtures/events` (58), `fixtures/integration-docs` (54), `fixtures/emails`.
- Markers: custom silo decorators are the dominant "kind" marker: `@control_silo_test` 719, `@cell_silo_test` 317, `@no_silo_test` 155, `@all_silo_test` 111; `@pytest.mark.snuba` 68 (+ 225 files use Snuba base classes, i.e. need ClickHouse/Snuba); `parametrize` 1,158.

### Expensive tests and CI
- `.github/workflows/backend.yml`: dynamic matrix of up to 30 shards (`MAX_SHARDS` 30, `calculate-shards` job, `.github/workflows/scripts/calculate-backend-test-shards.py`), `timeout-minutes: 60` per shard, per-shard devservices (Postgres, Snuba, Kafka, ClickHouse), per-worker Snuba instances, durations file `backend-test-durations.json`. Separate jobs: `tests/apidocs`, migrations, API client.
- `acceptance.yml` builds the frontend and drives a browser against a live Django; `frontend.yml` runs Jest in shards (`CI_NODE_INDEX/TOTAL`, `createJestConfig.ts`).
- Wall times (`gh run list -R getsentry/sentry -w backend.yml`, 12 runs): PRs 247-513 s; master push 460 s; some 27 s runs are skipped/no-op. Acceptance PR run 208 s, push 275 s. Frontend 26-42 s per run listed.

### Test to code links
- Path mirroring is strong: `tests/sentry/<dir>/test_<name>.py` has an existing `src/sentry/<dir>/<name>.py` for 1,876 of 2,626 nested test files (71%, by `sentry.paths` lookup). Tests importing exactly that mirrored module: 1,302 of 2,642 (49%, grep of `from|import sentry.<dir>.<name>`).
- 2,617 of 2,642 (99%) `tests/sentry` files import something from `sentry.*`.
- API tests reach endpoints by URL name/path: 743 test files use `reverse(`/`get_success_response`/`api/0/`.
- Frontend: specs are colocated: 2,333 of 2,417 (97%) `*.spec.*` sit next to a same-named source file. Queries are by role/text (`getByRole|getByText|screen.` in 1,483 spec files) rather than test ids (330 files).
- Acceptance tests map to frontend dirs by hand: `TEST_PAGES` dict in `compute-acceptance-selected-tests.py`, e.g. `"tests/acceptance/test_account_settings.py": ("static/app/views/settings/account/",)`.
- Explicit (import/name) is ~85-90% for Python; frontend ~97% colocated; acceptance links are only indirect (page URL and DOM).

### Existing selection logic (most developed of the four, and public)
1. Path filters: `dorny/paths-filter` with `.github/file-filters.yml` decides `backend`, `frontend`, `api_docs`, `migration_tests`... Label "Trigger: Override Selective Testing" forces full.
2. Backend, `select-tests` job in `backend.yml` + `.github/workflows/scripts/compute-sentry-selected-tests.py` (358 lines), only on same-repo PRs:
   - Downloads a coverage SQLite DB (recorded with per-test contexts, `--cov-context=test`; schema `line_bits`/`context`) from GCS.
   - If any changed file matches `PYTHON_FULL_SUITE_TRIGGERS` (`selected_tests_common.py`: `conftest.py`, `src/sentry/conf/server.py`, `options/`, `features/`, `receivers/`, `signals.py`, migrations, `pyproject.toml`, `uv.lock`, testutils...) run everything.
   - Else: for each changed file (and old names for renames) `SELECT` contexts whose recorded lines cover that file (path-suffix match) -> test files from context `../sentry/tests/...::Class::test|run`.
   - Union with a static import grep (`find_test_imports.py`: regex `from <module> import|import <module>` over `tests/**/*.py` where module = `src/` path with dots), so files invisible to coverage are still caught.
   - Union with hand tables: `EXTRA_FILE_TO_TEST_MAPPING` (e.g. `fixtures/backup/*.json` -> backup tests; `src/sentry/issues/event.schema.json` -> `test_json_schemas.py`), `EXTRA_DIR_TO_TEST_MAPPING` (`fixtures/search-syntax/` -> `tests/sentry/api/test_event_search.py`), `ALWAYS_RUN_TESTS` (tests that check global invariants at import/collection time, with comments explaining why coverage cannot see them: apigw routing, silo decorators on all endpoints, options registry, `__subclasses__()` walkers), changed test files themselves.
   - Output file feeds `pytest-selected.py` and `calculate-backend-test-shards.py` to size shards. Master pushes always run the full suite; the 300-test `LARGE_SELECTION_THRESHOLD` triggers a confirm step.
3. Acceptance: `compute-acceptance-selected-tests.py`: Python under `src/` via coverage from a nightly full run (cron `0 6 * * *`); frontend via a static import graph over `static/` closed over each test's page directories (`TEST_PAGES`); anything unclassifiable runs the whole suite (fail-closed).
4. Frontend Jest: `jest-test-config.sh` runs `pnpm exec sentry-test --listTests --json --findRelatedTests $FRONTEND_ALL_FILES` (Jest's own import-graph related-test finder); too many files (>1000) or non-frontend files -> full run.
5. Sibling: `.github/workflows/codeowners-coverage.yml` (CODEOWNERS completeness), not selection.

### Coverage in CI
- Backend coverage with `--cov-context=test` is collected on the scheduled acceptance run (`acceptance.yml` line 316: `--cov=src --cov-context=test`) and in the getsentry combined DB that `download-coverage-db.sh` fetches; stored as SQLite (`.coverage.combined`) and `acceptance.coverage`. Selection quality depends on it being fresh (`find-acceptance-coverage-run.ts` locates the newest).

---

## 3. home-assistant/core

### Test kinds (evidence)
- Python: 6,960 `test_*.py` under `tests/` (6,653 in `tests/components`, one dir per integration; 1,278 integration test dirs for 1,604 integrations with a `manifest.json`), ~61,390 `def test_` (55,975 in `tests/components`; 58,145 are `async def`). Others: `tests/helpers` 107, `tests/util` 39, `tests/pylint` 72 (lint-plugin tests), `tests/hassfest`-like script tests.
- Biggest dirs: `tuya` 385, `smartthings` 244, `matter` 195, `zwave_js` 137 files (path tree).
- Snapshot/golden: syrupy `.ambr` files: 2,494 committed (`tests/components/*/snapshots/*.ambr`); ~2,300 `== snapshot` assertion lines in 2,557 files mentioning snapshot. (Note: this differs from the doodlebug policy of not committing baselines; HA does commit them, and they are regenerated with `--snapshot-update`.)
- Data-driven: per-integration `fixtures/` dirs: 3,132 files, 2,889 JSON (recorded device/API payloads). 151 YAML files under `tests/`.
- Parametrize: ~20,040 `@pytest.mark.parametrize`; `@pytest.mark.usefixtures` 13,054; `freeze_time` 839.
- E2E: one Playwright spec `tests/e2e/onboarding.spec.ts`, run by `.github/workflows/e2e-tests.yml` (`workflow_dispatch`/`workflow_call` after image builds; boots the real image as a service; 13 image prefixes).
- Performance: `benchmarks/` (4 `test_*.py`, `test_core_events.py` etc.) plus `tests/components/zwave_js/test_endpoint_benchmarks.py`; CI uses CodSpeed (`.core_files.yaml`, `benchmarks:` group).
- DB variants: recorder tests run against MariaDB, PostgreSQL and SQLite service containers (`mariadb_groups`, `postgresql_groups`, `sqlite_groups` in `ci.yaml`), marker `skip_on_db_engine` (53).

### Expensive tests and CI
- Almost all tests are cheap and in-process (mocked devices); `pytest --timeout=9` per test, `--dist=loadfile`, `--numprocesses logical` (`ci.yaml` ~line 1040). Test marker count is tiny (only `timeout`, `skipif`, `xfail`).
- Full run: 10 groups x each Python version (`test_groups="[1, 2, ..., 10]"`), buckets built by `script/split_tests.py` ("splits tests/components ... into n buckets", duration cache `pytest-counts-*`). Plus 3 DB engines x Python versions.
- Partial run: only for PRs that touch integrations: `test_group_count=1`, one matrix entry per changed integration (`tests_glob`), no DB-engine groups.
- Wall times (`gh run list -R home-assistant/core -w CI`, 10 recent): successful PR runs 813-886 s; failures abort in 172-213 s. (Full-suite wall time was not observed in the sample.)

### Test to code links
- Per-integration folders: `homeassistant/components/<name>/` <-> `tests/components/<name>/` (1,257 of 1,278 test dirs import their own component package by name). This is the dominant link.
- File-level mirror: of 6,619 `tests/components/<c>/test_<x>.py`, 5,338 (81%) have `homeassistant/components/<c>/<x>.py` (e.g. `test_config_flow.py` <-> `config_flow.py`, `test_sensor.py` <-> `sensor.py`, from `core.paths`). 6,211 of 6,655 files (93%) import their own component or a relative sibling.
- Core tests: `tests/helpers/test_<x>.py` <-> `homeassistant/helpers/<x>.py`, `tests/util`, `tests/test_core.py` <-> `homeassistant/core.py`.
- Indirect: integration tests exercise shared core (`homeassistant/helpers/**`) and base platforms (`light`, `sensor`, ...) implicitly; entity/platform names appear as strings (`"sensor.foo"`, `Platform.SENSOR`), config-entry domain strings, `conftest.py` fixtures (`hass`, `mock_config_entry`), snapshot files by name.
- Estimated explicit (name/folder/import): ~93-95%. Indirect, via core/helpers/base-platform coupling: the remainder, and large in blast radius, which is why CI treats those as full-suite triggers.

### Existing selection logic (path based, with dependency graph)
- `ci.yaml` job `info`: `dorny/paths-filter` twice.
  1. `.core_files.yaml` (`core`, `base_platforms`, `components`, `tests`, `requirements`, `other` groups; 117 `components/<x>/**` entries and all of `homeassistant/helpers/**`, `homeassistant/util/**`, `auth/**`, `homeassistant/*.py`, `pyproject.toml`, `tests/*.py`, `tests/components/conftest.py`, `tests/auth`, `packages/pytest-homeassistant/**`...). Any hit (`CORE_ANY`) -> full suite. Also full on branches `dev`/`master`/`rc`, label `ci-full-run`, or when more than 256 matrix jobs would result.
  2. `.integration_paths.yaml` generated by `script/gen_integration_paths.py`: for each integration `homeassistant/components/<i>/**`, `tests/components/<i>/**`, plus source of its transitive `manifest.json` `dependencies` and of integrations imported directly in its source (regex `from|import homeassistant.components.x`; imports not followed transitively "since the import graph runs through the hub integrations and would select most of the repository"; core integrations are skipped).
- Tests run = changed integrations for which `tests/components/<i>` exists; there is no function-level selection.
- Other path-triggered jobs: pylint/mypy only on `INTEGRATIONS_GLOB`; `hassfest` validates manifests. CODEOWNERS (`CODEOWNERS`, hassfest-generated) exists but is not used for selection.

### Coverage in CI
- Yes: `pytest --cov=homeassistant` (group 1 reports never-imported files) or `--cov` with `--cov-report=xml` per group, uploaded to Codecov (`codecov.yml`); skipped on `ci-skip-coverage` label. Not per-test contexts.

---

## 4. PostHog/posthog

### Test kinds (evidence, from `git ls-files`)
- Python: 7,490 test files (5,759 under `products/`, 1,340 `posthog/`, 228 `ee/`, 94 `tools/`), ~112,800 `def test_` in `posthog`+`ee`+`products`. Many dirs are named `test` (2,598 files) or `tests` (3,471).
- Needs services: 4,111 files use `APIBaseTest|BaseTest|django_db|TestCase` (Postgres); 740 use ClickHouse mixins (`ClickhouseTestMixin`, `flush_persons_and_events`, `snapshot_clickhouse_queries`); 435 use Temporal; markers `django_db` 2,816, `asyncio` 3,286, `parametrize` 10,721, `ee` 134.
- Snapshot/golden: 313 `.ambr` files (ClickHouse query text snapshots via `snapshot_clickhouse_queries`, 689 files reference snapshots); 160 PNG storybook baselines under `frontend/__snapshots__/`; `playwright/snapshots.yml` (snapshot manifest, name only inspected); 1,391 `*.stories.tsx`.
- JS/TS tests: 7,107 files (`frontend/src` 1,456, `products/desktop` 1,093, `nodejs/src` 797, `services/mcp` 315, `products/ai_observability` 304, `packages/agent` 265, ...); ~10,290 `it(`/`test(` lines in `frontend/src` alone.
- E2E: Playwright in `playwright/e2e` (28 specs, ~87 test cases), page models in `playwright/page-models`; quarantine list `.test_quarantine.json` + `playwright.quarantine.ts`. Cypress: none (one stray path).
- Other: Rust (1,996 `.rs` files, tests in `rust/*/tests/` 300 files plus inline), Hog language tests (`hog/test`, `common/hogvm`, ~394 files including JSON/`.hoge`/`.stdout` golden files), Go 78.
- Performance: query performance tooling (`tools/query-performance-ai`), `query_perf` filter in ci-python.yml; no benchmark suite found.

### Expensive tests and CI
- Backend CI is `.depot/workflows/ci-backend.yml` (5,983 lines; runs on Depot runners, so `gh run list` cannot show it). Sharded with `pytest-split` and a `.test_durations` file refreshed hourly (`ci-backend-update-test-timing.yml`, cron `17 * * * *`); `turbo-discover.js` sizes shards (`DJANGO_MAX_SHARDS = 50`), per-segment (Core / Temporal / products) matrices; master runs the full matrix every 3 h (`cron: 23 */3 * * *`) and a core-only slice in between; merge queue (`trunk-merge/**`) always runs full.
- Frontend: `ci-frontend.yml` shards Jest with `.github/scripts/jest-select.js` (`TEST_FILES_PER_SHARD = 171`, `MAX_SHARDS = 8`; comments quote ~102 s fixed cost + 31 s + 1.38 s/test file).
- E2E: `ci-e2e-playwright.yml` (1,497 lines), `ci-storybook.yml` (1,936 lines, visual snapshots).
- Observed durations (`gh run list`, other workflows): 9-190 s for lighter jobs; one failure 940 s; no full-suite wall time visible.

### Test to code links
- Explicit imports: 7,215 of 7,327 Python test files import `posthog|products|ee` code (98%).
- Name mirroring is weaker: for `posthog/**/test/test_X.py` with sibling `../X.py`, 490 of 790 (62%) match by name. Products use `products/<p>/backend/tests/test_*.py` against `products/<p>/backend/*.py`; the product folder is the strongest anchor.
- URL/API links: 889 Python test files hit `/api/(projects|environments|organizations)...`; many use `APIBaseTest` client calls and `reverse`. The selector's own docstring says import graph alone covers about 33% of real test dependencies, AST heuristics for URL dispatch ~4%, Django-aware expansion (signals, middleware, same-app fallback) ~12% (`tools/snob_backend_test_selection_shadow.py` header, validated against pytest-testmon data in PR #56370).
- Frontend: Kea logic tests colocated: 1,338 of 1,454 `frontend/src/**/*.test.ts(x)` have a same-name sibling (92%), e.g. `exporterViewLogic.test.ts`.
- Playwright specs map to UI areas by hand in `tools/playwright_area_map.json` (402 lines): scenes and products -> spec files.
- Estimated explicit (import/name): ~60-70% for backend by the selector's own measure (33% pure import graph is a lower bound for dependencies a runtime tracer sees; but test-file-level import links exist for 98%); the rest depends on routes, signals, settings, fixtures.

### Existing selection logic (three selectors, public and documented)
1. `tools/snob_backend_test_selection_shadow.py` (1,145 lines; "shadow" is historical, `ci-backend.yml` now acts on it; `pytest-snob>=0.1.14`): (a) import graph via snob, (b) AST test features per test file (`TestFeatures`: `imports_api_client`, `calls_http_client`, `uses_api_url`, `uses_reverse`, `uses_temporal`, `uses_clickhouse`, `api_tokens` extracted from strings and from `test_<name>` stems) matched against tokens derived from the changed file's path, (c) Django expansion: middleware, DB routers, signals (`@receiver`, `post_save`...), settings (only inert settings edits are narrowed), same-app fallback (`same_app:<app>` group), and `FULL_RUN_PATTERNS` (`posthog/test/`, `pyproject.toml`, `pytest.ini`, `docker-compose`, `products/db_routing.yaml`, `common/hogvm/`, schema JSON...). `MAX_CHANGED_FILES = 50` beyond which full. Principle quoted: "Recall beats precision: when in doubt, add a FULL_RUN_PATTERNS entry." `tools/testmon_high_fanout_files.txt` lists 39 files that fan out to many tests.
2. `tools/runtime_test_selection.py` (572 lines) + `runtime_test_map.py`: diffs changed Python by AST into units (function, method, class body, module body) and selects test files that ran those units according to a recorded runtime map built on the scheduled full run; also tests that "read" or "listed the directory of" a non-Python file; it falls back to snob. It runs in shadow and is scored against JUnit (`tools/test_selection_verdict.py`).
3. `tools/playwright_spec_selection.py` (482 lines) + `tools/playwright_area_map.json`: "FAIL-CLOSED per file: any changed file not explicitly mapped forces the FULL suite"; carve-outs `ignore`, `scenes_smoke_only`, `backend_smoke`.
4. `tools/dagster_test_selection.py`: snob import graph only, "Dagster tests reach code exclusively through imports".
5. Frontend: `.github/scripts/jest-select.js` narrows Jest; `.github/scripts/trunk-impacted-targets.js` maps paths to lane names for the Trunk merge queue; `ci-paths-filter.yml` + `dorny`-style `.depot/actions/paths-filter`; labels `run-ci-backend`/`run-ci-frontend` force full; kill switch repo var `DISABLE_BACKEND_TEST_SELECTION`.
- PRs only; merge queue and master runs always full as the backstop for selector misses.

### Coverage in CI
- PR coverage on selected shards: `--cov=backend --cov-report=` for products and `--cov=posthog --cov=ee --cov-config=.github/coverage-core.cfg` for core (`ci-backend.yml` lines ~1653, 4311); combined into `combined-coverage.xml` and a PR patch-coverage comment by `.github/scripts/coverage_report.py` (`--compare-branch origin/master`). `relative_files` so diff-cover matches git diff paths. No per-test contexts in coverage; the per-test map is the separate runtime map.

---

## Patterns relevant to a codebase-only test search engine

1. **A test's link to code is mostly lexical and structural, and highest-signal first.**
   - Import of the changed module: Sentry 99% of `tests/sentry` files import `sentry.*`; 49% import the exact mirrored module. PostHog 98% import first-party code. Django 91% import a non-`django.test` submodule. HA 93% import their own component. A static import-grep over tests is the single best cheap signal, and Sentry (`find_test_imports.py`) and PostHog (snob) already use it as a floor.
   - Name and directory mirroring: Sentry 71% of nested tests have an exact source file twin; HA 81% `test_X.py` <-> `X.py` inside the integration; frontend colocation 92-97% (Sentry/PostHog `.spec`/`.test` beside source). Django and PostHog backend mirroring is weaker (feature-named dirs: `tests/aggregation`, `products/<p>/backend/tests`).
   - Package/folder as a unit ("integration", "product", "app"): HA `tests/components/<name>` <-> `homeassistant/components/<name>`, PostHog `products/<p>`, Django `tests/<app>`, Sentry `tests/sentry/<area>`. Matching on this unit gives a safe coarse fallback (PostHog `same_app:<app>` group; HA runs the entire integration folder).
2. **What to index per test file:** the set of imported first-party modules (resolved to file paths), the file path tokens and stem (`test_<name>`), test function names, class names, base classes (`APIBaseTest`, `SimpleTestCase`, `SnubaTestCase`), decorators/markers (`@control_silo_test`, `@pytest.mark.snuba`), URL strings and `reverse("name")` targets, string literals that look like API paths, fixture filenames read (`open("...json")`, `os.listdir`), snapshot filenames, and `from . import`/relative imports. PostHog's selector extracts exactly these (`TestFeatures`, `api_tokens`).
3. **What to extract from a diff:** changed file path plus its dotted module name, changed top-level symbols (function/class names via AST diff, as PostHog's runtime selector and Sentry-style import searches do), renamed files (Sentry passes `previous-filenames`), changed non-Python data files (JSON/YAML/fixtures), URL route and endpoint names, decorators like `@receiver`/signal names, setting names. Symbol-level matching (does any test text mention the changed function/class name) tightens file-level import matches considerably in big modules.
4. **Hard cases, each visible in the repos' own workarounds:**
   - Behavior-named or hub tests with no import link: Sentry's `ALWAYS_RUN_TESTS` list (tests that walk registries via `__subclasses__()`, parse all of `src/` with `ast`, count options), PostHog `posthog/test/repo_invariants/`. These cannot be found by text search; a tool needs an "always consider" tier, or rule-based detection (tests that `glob`/`walk`/`ast.parse` the source tree, `__subclasses__`).
   - Generic fixtures/conftest and framework-level indirection: HA `tests/conftest.py`, `tests/components/conftest.py`, `homeassistant/helpers/**`; Sentry `conftest.py`, `testutils`, `conf/server.py`, signals and receivers, option registrations; PostHog middleware, settings, DB routers, models fields. All three treat changes there as full-suite triggers. Doodlebug should treat such files as "high fan-out" and return a broad, budget-ranked set rather than a narrow one (PostHog keeps `testmon_high_fanout_files.txt` of 39 files).
   - URL/endpoint dispatch (Django views, DRF viewsets): imports don't link a view to its API test. PostHog measured the import graph covering only ~33% of true dependencies; heuristics on `reverse(`, `/api/...` strings, and matching tokens from `viewset.py` -> `test_<token>` recover ~4%. Search should index route strings from both urls and test bodies.
   - Cross-language: Sentry acceptance tests (Python driving a browser) to `static/app/views/...` tsx pages are linked only via a hand-written `TEST_PAGES` dict; PostHog Playwright specs via `playwright_area_map.json`; they are invisible to import analysis. Signals available to a codebase-only tool: routes in tsx (React Router paths) vs `page.goto("/...")` URLs in specs, visible text and `data-attr`/`data-test-id` selectors in components vs selectors/`getByText` in tests, directory names (`views/settings/account` vs `test_account_settings.py`).
   - Non-code inputs: fixtures and snapshots (HA 2,889 fixture JSON, 2,494 `.ambr`; Sentry `fixtures/search-syntax`; Django fixtures). Sentry maps them by hand; a text search can find the test that references the filename or its parent dir.
   - Parametrized and data-driven cases mean test function counts overstate cost-bearing units; select at file or class granularity.
5. **Expensive tests are identifiable from structure, without runtime data.** Base classes and imports flag them: Snuba/ClickHouse (Sentry 225 files, PostHog 740), Temporal (435), browser (`PlaywrightTestCase`, Django 20 files; `self.browser`, Sentry 51; Playwright specs), DB-engine matrices (HA recorder), `@pytest.mark.snuba`. A budget-aware picker can use a cost prior derived from these markers plus file size and parametrize counts. All four projects keep expensive tests off the default path (labels in Django, scheduled in Django/Sentry, queue-only in PostHog, `tests/e2e` in HA).
6. **Trust model of existing selectors is conservative and worth copying:** every one of them is fail-open to "run everything" on unknown paths, uses a backstop full run on the default branch or merge queue, and applies a hard cap on changed-file count (PostHog `MAX_CHANGED_FILES = 50`, Sentry >1000 files for Jest). A codebase-only tool lacks that backstop, so it should report its confidence per selected test (explicit import, name mirror, string match, same-folder fallback) and flag changes it cannot link (non-code assets, config, conftest) rather than silently returning a thin list.
7. **Ground truth exists to evaluate against:** Sentry's `--cov-context=test` SQLite DB, PostHog's runtime map and `test_selection_verdict.py` scoring, and HA's per-integration folders are candidate oracles; Sentry and PostHog both publish measurements of recall (PostHog: import graph ~33% of dependencies alone, with heuristics ~49%, plus full-run patterns for the remainder).
