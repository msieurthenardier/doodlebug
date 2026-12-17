# Test suites in GitLab, Discourse, Mastodon, Elasticsearch

Survey for doodlebug (codebase-only test search). Data gathered 2026-12-11 from shallow blobless clones
(scratchpad `oss/<repo>`, read-only; nothing run) plus a few web pages. Counts come from `git ls-tree -r --name-only HEAD`
filtered by path regex (file counts, not test-case counts). "Link rate" figures come from a small script that checks, for each
`spec/<kind>/x_spec.rb`, whether `app|lib/<kind>/x.rb` (with the edition/plugin prefix) exists.

Commit dates seen: GitLab mirror HEAD 2026-10-23.

**Caveat on GitLab:** the GitHub mirror `gitlabhq/gitlabhq` is FOSS-only (0 paths under `ee/`), so all GitLab counts below
exclude `ee/` (which the real repo has and which `tests.yml` refers to). Real totals are larger.

---

## 1. GitLab (gitlab-org/gitlab; counted on gitlabhq/gitlabhq mirror, 75,007 files)

### Test kinds and counts (FOSS only)
| Kind | Count | How counted |
|---|---|---|
| All `*_spec.rb` | 12,991 | `grep _spec.rb$` on tree |
| of which `spec/**/_spec.rb` | 12,314 | |
| RSpec by dir: lib 3,666; services 1,453; requests 1,088; models 977; graphql 954; **features (Capybara system) 872**; workers 587; controllers 280; views 236; migrations 227 | | `spec/<dir>/` |
| Backend unit-ish (requests/controllers/models/services/lib/workers/graphql/finders/policies) | 9,329 | |
| Jest | 3,645 `spec/frontend/**/*_spec.js` | note `_spec.js`, not `.test.js` |
| QA end-to-end (`qa/`) | 334 `_spec.rb`; 214 under `qa/qa/specs/features` (api 45, browser_ui 170) | |

Test level is also derived from the path (`tooling/quality/test_level.rb`, referenced by `tooling/bin/file_based_spec_selection`): unit, integration, system, migration, background_migration, etc.

### CI cost and parallelism
- Backend RSpec jobs are split by level and DB/redis/gitaly variants (`.gitlab/ci/rails.gitlab-ci.yml`: ~50 job definitions such as `rspec unit pg17`, `rspec system pg17`, `rspec-ee ...`, `rspec ... single-db`, `praefect`, `gitaly-mvcc`, `clickhouse25`).
- Fixed `parallel:` counts in `.gitlab/ci/rails/shared.gitlab-ci.yml`: `.rspec-unit-parallel: 35`, `.rspec-ee-unit-parallel: 47`, `.rspec-integration-parallel: 20` (ee 12), `.rspec-system-parallel: 27` (ee 15), `.rspec-migration-parallel: 8`, `.rspec-background-migration-parallel: 12`.
- Sharding is Knapsack: "The `knapsack/report-master.json` file is fetched from the latest `main` pipeline which runs `update-tests-metadata`" (`doc/development/pipelines/_index.md`, "Test suite parallelization"). E2E (`qa/`) also uses Knapsack (`qa/qa/specs/knapsack_runner.rb`, `qa/knapsack/master_report.json`) and scales job counts dynamically from recorded runtimes (`qa/tasks/ci.rake`, `PipelineCreator`).
- Pipeline tiers: tier-1 (no approvals, predictive tests only), tier-2 (some approvals), tier-3 (all approvals, full suite). Doc: "before a merge request is approved, the pipeline will run a predictive set of RSpec & Jest tests... After a merge request has been approved, the pipeline would contain the full RSpec & Jest tests."
- Failed specs are retried once in a new process; quarantine tags (`--tag ~quarantine`).
- Wall time: **not found** in repo docs or handbook pages I could read (no figure published in `doc/development/pipelines/*`).

### How a test points to code
- Mirrored paths are the dominant link: `app/models/x.rb` -> `spec/models/x_spec.rb`; same for `lib/` -> `spec/lib/`, with `ee/` prefix mirrored. My script: **98%** (7,735 / 7,894) of `spec/{models,services,lib,helpers,workers,serializers,policies,finders,presenters,validators,controllers,mailers,uploaders}` specs have a same-named source file. (Upper bound for "explicit": these dirs are the easy ones.)
- Request specs mirror routes/API files: `app/graphql/mutations/x.rb` -> `spec/requests/api/graphql/mutations/x_spec.rb`; `app/controllers/x.rb` -> `spec/requests/x_spec.rb` (from `tests.yml`).
- Feature (system) specs are indirect: link by view path (`app/views/groups/x.html.haml` -> `spec/features/groups/x_spec.rb`) or by keyword in the file name (JS folder name singularized, matched against spec paths).
- Jest specs mirror `app/assets/javascripts/**` under `spec/frontend/**`, and import the component under test (graph resolved by Jest).
- Backend fixtures feed Jest (`frontend fixtures`; `tooling/lib/tooling/find_changes.rb` maps backend changes to Jest via a fixtures mapping).

### Existing test selection (the important part)
Entry point: CI job `detect-tests` (`.gitlab/ci/setup.gitlab-ci.yml`) running `tooling/bin/predictive_tests`; orchestration in `tooling/lib/tooling/predictive_tests/executor.rb` and `test_selector.rb`.

`TestSelector#rspec_spec_list` takes the union of four sources (`test_selector.rb`):
1. `test_file_finder_specs` = `Tooling::FindTests` (`tooling/lib/tooling/find_tests.rb`): the `test_file_finder` gem with two strategies registered in order:
   - `DirectMatching.load_json(mappings_file, limit_percentage: 50, limit_min: 14)`: dynamic, from a Crystalball map downloaded from GitLab Pages (`mapping_fetcher.rb`: `https://gitlab-org.gitlab.io/gitlab/crystalball/packed-mapping.json.gz` for `:described_class`, `packed-mapping-alt.json` for `:coverage`). The `limit_percentage` option caps how many mapped specs a single source file may pull in (issue 450374 referenced in `test_selector.rb`).
   - `PatternMatching.load('tests.yml')`: static regex rules.
2. `graphql_type_mapping_specs` (`mappings/graphql_base_type_mappings.rb`): changed base GraphQL type -> specs of types that include it.
3. `js_changes_specs` (`mappings/js_to_system_specs_mappings.rb`): changed JS under `app/assets/javascripts` -> all `spec/features/**` specs whose **path contains** the singularized first folder name (`Regexp.union(keywords).match?(spec_path)`). Keyword search over file paths.
4. `view_changes_specs` (`mappings/view_to_system_specs_mappings.rb`): changed `.html.haml` -> exact feature spec of same path, else all specs in the parent folder. Also `partial_to_views_mappings.rb`, `view_to_js_mappings.rb`, `find_files_using_feature_flags.rb` (feature flag file changed -> the Ruby files that use the flag are added to the changed set).

**Crystalball maps** (`spec/crystalball_env.rb`): enabled when `CRYSTALBALL=true`. Primary strategy `Crystalball::MapGenerator::DescribedClassStrategy` ("Primary strategy currently used for predictive testing"): maps each spec to the classes named in `describe`/`described_class` plus their source files via an `ObjectSourcesDetector`. Optional `CoverageStrategy` (line coverage, hook_type :context) when `CRYSTALBALL_COVERAGE_STRATEGY=true`. Maps written as `crystalball/described/<job>.yml` per CI job, packed (`tooling/lib/tooling/test_map_packer.rb`) and published to Pages.

**Static mapping `tests.yml`** (root; ~hundreds of rules). Format: `mapping: - source: <regex with named groups>  test: <template or list>`. Examples (quoted):
- `source: '(?<prefix>ee/)?app/(?<rest>.+)\.rb'` -> `test: '%{prefix}spec/%{rest}_spec.rb'`
- `source: '(?<prefix>ee/)?lib/sidebars/(?<rest>.+)\.rb'` -> `'%{prefix}spec/features/**/{navbar,sidebar}_spec.rb'` (comment: "map to specs that contain the words `sidebar` or `navbar`")
- `db/structure.sql` -> `spec/db/schema_spec.rb`; migrations -> `spec/migrations/%{name}_spec.rb`
- `app/models/.+\.rb` -> `spec/models/every_model_spec.rb` (cross-cutting "every_*" specs)
- hand-listed cases from incidents: "The list below was computed by searching for ... `[MASKED]` in any `spec` folder" for `lib/gitlab/ci/mask_secret.rb` -> five specs by grep of text in specs.
- factories -> model specs; `spec/support/**` -> `spec/support_specs/**`; a changed `_spec.rb` maps to itself.

**Jest**: `scripts/frontend/find_jest_predictive_tests.js` runs `node_modules/.bin/jest --ci --config jest.config.js --listTests --findRelatedTests <changed files + JS files matched from views/fixtures>`; "we don't have a crystalball mapping file... we need to find them using the dependency graph generated at runtime". Full Jest when `package.json`, `yarn.lock`, webpack config or vendored JS changes.

**Fallbacks to the full suite** (doc/development/pipelines/_index.md "Exceptional cases"): labels `pipeline:run-all-rspec`, `pipeline:run-all-jest`, `pipeline:mr-approved` (auto-set on approval); automation-created MRs; MRs in security mirror; any `.gitlab-ci.yml` / `.gitlab/ci/**` change; frontend dependency files.

**Newer, coverage-table based selector** (`tooling/lib/tooling/predictive_tests/file_based_selector.rb`, `tooling/bin/file_based_spec_selection`): queries ClickHouse `code_coverage.test_files_by_source_file` (spec files that loaded each changed source file, refreshed "about every 2 hours"). It gives up and returns "the full suite" with a reason if: any changed file is not `app|lib|rubocop|tooling|scripts|danger/*.rb` or a spec (frontend and docs are ignored), the map is older than 6 hours, any changed source has no map row, or more than 500 specs changed since last capture. Prints specs and counts by test level. This is a run-it-and-compare tool at present (it "does not run them").

**LLM selection** (`tooling/lib/tooling/predictive_tests/duo_*`, doc "GitLab Duo system test selection"): on tier-2, GitLab Duo CLI is given the MR diff and asked for feature specs only (`duo_test_selection_prompt.txt`: "ONLY return specs from spec/features/ ee/spec/features/", mechanical directory-listing algorithm). If confident, union with `detect-tests`; if not confident or fails, "The full system test suite runs in a dedicated child pipeline". Disabled by `GLCI_DUO_SYSTEM_TESTS_DISABLED`. On tier-3 it runs only to collect metrics (`tooling/bin/predictive_test_metrics`).

**E2E (`qa/`) selective execution** (`doc/development/testing_guide/end_to_end/_index.md`): backend MRs use code-path mappings recorded with the `coverband` gem during scheduled `e2e:test-on-cng` runs ("Source code paths are mapped before each E2E example starts... and after each finishes"), stored in a GCS bucket; changes to the `qa` framework run the whole suite; changing one `qa` spec runs only it; `pipeline:run-all-e2e` / `pipeline:skip-e2e` labels.

**Published effectiveness numbers:** none found. A web search returned only an internal proposal to measure "MR pipelines predictive tests accuracy" and "master pipelines predictive tests accuracy" with a proposed target of 99.5% (https://gitlab.com/gitlab-org/quality/engineering-productivity/team/-/issues/465, search snippet only, not read in full) and a note that most selection gaps occur in MR pipelines (issue 202). The handbook "Test Intelligence" page (https://handbook.gitlab.com/handbook/engineering/infrastructure-platforms/developer-experience/test-intelligence) is 229k chars; I read only the first 100k and found no figures. Treat effectiveness as unknown.

### Coverage in CI
`doc/development/pipelines/_index.md` "Coverage types": backend SimpleCov -> LCOV (RSpec); Coverband (E2E backend); Istanbul (Jest and E2E frontend); Go coverage (Workhorse). Merged by `rspec:coverage` and `coverage-frontend`, exported to **ClickHouse** by `test-coverage:export-rspec-and-e2e` etc. Per-test coverage scripts: `scripts/per_test_coverage/select_tests.rb`, `scripts/coverage/merge_e2e_backend_test_mapping.rb`.

---

## 2. Discourse (discourse/discourse, 28,635 files)

### Test kinds and counts
| Kind | Count |
|---|---|
| Core RSpec (`spec/`): lib 724; system 317; models 225; services 221; requests 206; jobs 154; serializers 94; integration 78 | ~2,300 |
| Plugin RSpec (`plugins/*/spec`): lib 752; system 387; services 317; requests 302; models 142; jobs 138 | ~2,400 |
| System specs (Capybara + headless Chromium via `mini_capybara_driver`), core+plugins | 317 + 387 = 704 |
| Page objects for system specs (`spec/system/page_objects/**`) | 373 files |
| QUnit/Ember (`frontend/discourse/tests/**`): integration/components 339, integration/ui-kit 150, unit/lib 183, acceptance 251 | `-test.js/gjs` files repo-wide 1,749 (incl. plugins and themes) |
| Total `_spec.rb` | 5,300+ (sum of the table above is 4,700 for the listed dirs) |

### CI
`.github/workflows/tests.yml`: one matrix of 10 jobs: `core|plugins|core-plugins|chat|official-plugins|themes` x `backend|frontend|system`; 16-core runners for core system, 8-core elsewhere; `timeout-minutes` 30 for the big system jobs, else 20. Within each job RSpec is parallelized by process (`bin/turbo_rspec --use-runtime-info`, runtime log cached across runs: "Fetch turbo_rspec_runtime.log cache"; `PARALLEL_TEST_PROCESSORS=$(nproc)/2+2` for system), QUnit via `QUNIT_PARALLEL=$(nproc)/2`. Flaky retry via `DISCOURSE_TURBO_RSPEC_RETRY_AND_LOG_FLAKY_TESTS`. Pipeline wall time: budgets above are timeouts, actual not published in repo.

### Test -> code link
- Mirrored names: my script found **82%** (2,355 / 2,869) of `spec/{models,services,lib,jobs,...}` specs have a same-named `app|lib` file (misses: jobs in `app/jobs/regular|scheduled`, sub-engine plugin layouts, `lib/` specs of `lib/` subdirs).
- System specs: Capybara by URL (`page.visit "/new-topic"`) and CSS (`composer.preview.find("a.mention")`), with the UI wrapped in page objects (`PageObjects::Components::Composer`), so selector text lives in `spec/system/page_objects/`, not in the spec. Opening line is a free-text `describe "Composer"`, not a class constant.
- Fixtures are `fab!(:user) { Fabricate(:user) }` (fabricators in `spec/fabricators/`).
- QUnit tests: path-mirrored `frontend/discourse/tests/unit/models/x-test.js` -> `app/models/x`, and acceptance tests visit URLs.

### Selection tricks and coverage
- No test selection logic found in CI: `tests.yml` triggers on every PR (`paths-ignore` only for dependabot/labeler files). Only partitioning is by suite (target x build_type) and runtime-balanced parallelism. Other workflows use path filters for docs/lint (`developer-docs-lint.yml`, `linting.yml`) and `lefthook.yml` runs linters on staged files (`glob`), not tests.
- Coverage is opt-in locally: `spec/rails_helper.rb` `if ENV["COVERAGE"] ... require "simplecov"`; `Gemfile` has `gem "simplecov"`. Not run in `tests.yml` (no coverage upload step found).

---

## 3. Mastodon (mastodon/mastodon, 10,134 files)

### Test kinds and counts
| Kind | Count |
|---|---|
| RSpec total (`_spec.rb`) | ~1,400 (requests 274, models 164, lib 143, **system 120**, workers 95, services 91, serializers 91, policies 48, helpers 25, controllers 23...) |
| Frontend (Vitest, colocated) | 22 `*.test.ts(x)` e.g. `app/javascript/mastodon/actions/timelines.test.ts`; `vitest.config.mts` |
| E2E | `spec/system` with `--tag streaming --tag js` run via Playwright Chromium; Storybook tests (`yarn test:storybook`) |
| Elasticsearch integration | `spec/chewy` (5) run in a dedicated job |

### CI
`.github/workflows/test-ruby.yml`: jobs `build` (precompile assets, archived as artifact), `test` (Postgres 14 service, `COVERAGE: true`, `bin/flatware rspec` which forks N workers over the loaded DB), a matrix over Ruby versions and Postgres, `End to End testing` (`bin/rspec spec/system --tag streaming --tag js` + Storybook), `Elastic Search integration testing`. RSpec persistence file is cached to balance. `test-js.yml` is the only path-filtered workflow: it triggers only when `package.json`, `yarn.lock`, `.nvmrc`, `**/*.js|jsx|ts|tsx|.snap` change (`on.pull_request.paths: *paths`). `test-ruby.yml` runs on every PR. `test-migrations.yml` exists separately. Total wall time is not published in repo.

### Test -> code link
- Mirrored names: **98%** (692 / 707) of the checked dirs have same-named source.
- `RSpec.describe 'Accounts Lists API'` (request spec) has no class; it links by URL in the body (`get '/api/v1/accounts/...'`) and the path `spec/requests/api/v1/accounts/lists_spec.rb` mirrors the route/controller `app/controllers/api/v1/accounts/lists_controller.rb`.
- System specs: `visit root_path`; `have_css('body', class: 'app-body')`, `find('.app-holder#mastodon')` (CSS/ID selectors, rendered text via i18n keys).
- Frontend tests colocated as `x.test.ts` beside `x.ts`: explicit by filename.

### Selection and coverage
- No test selection other than the JS paths filter above.
- Coverage: `.simplecov`, `COVERAGE: true` in `test-ruby.yml`, uploaded to Codecov ("Upload coverage reports to Codecov"; `.github/codecov.yml` sets `informational: true`, `comment: false`): reporting only, no per-test data.

---

## 4. Elasticsearch (elastic/elasticsearch, 53,388 files, 35,006 `.java`)

### Test kinds and counts (java files by source set, `*/src/<set>/`)
| Kind | Count | Notes |
|---|---|---|
| Unit tests `src/test/**` | 11,593 java; `*Tests.java` 10,864 | `FooTests` convention; randomized testing (`ESTestCase`) |
| `*IT.java` | 2,727 | integration (spans internalClusterTest and javaRestTest) |
| `src/internalClusterTest` | 1,935 java | embedded multi-node cluster in one JVM |
| `src/javaRestTest` | 1,046 java | REST against a real test cluster |
| `src/yamlRestTest` java runners | 181 | |
| **YAML REST specs** (`.../rest-api-spec/test/**/*.yml`) | 1,885 yml (e.g. `rest-api-spec/src/yamlRestTest/resources/rest-api-spec/test/search/10_source_filtering.yml`); API definitions: 634 JSON under `rest-api-spec/api/` | includes x-pack |
| Packaging (`destructiveDistroTest`), BWC, FIPS, example plugins, micro-benchmarks, ESQL consistency / generative | CI-level | |

`TESTING.asciidoc`: `./gradlew :rest-api-spec:yamlRestTest`, `internalClusterTest`, filtering with `--tests ClassName`, `-Dtests.method`, `-Dtests.seed`, and "yamlRestTest's and javaRestTest's are easy to identify, since they are found in a [project]'s `src/` dir".

### CI (Buildkite, `.buildkite/pipelines/`)
- `pull-request/` has 62 YAML files; each is a separate PR check with its own trigger config. Gradle checks are split into `part-1` .. `part-5` (`.ci/scripts/run-gradle.sh ... checkPart1`) with variants for `-arm`, `-windows`, `-fips`, `-fips-140-3`. Machines: `n4-standard-32` spot/preemptible, 300 minute timeouts.
- **Path-based triggers** in each file's `config:`: `docs-check.yml`: `included-regions: ^docs/.*, ^x-pack/docs/.*`; `esql-consistency.yml`: `any-included-regions: ^x-pack/plugin/esql/.*`; label gating `allow-labels: ":Delivery/Packaging"`, `skip-labels: ">test-mute"`, comment triggers `trigger-phrase: '.*run\W+elasticsearch-ci/bwc.*'`. So whole suites are chosen by path/label.
- `intake.yml` (post-merge) runs `sanity-check` (precommit), `build-logic`, `part1..5`, etc.; manual retry reason text: "Retry with smart test selection if desired".
- BWC matrix over versions (`bwc-snapshots.yml` `matrix.BWC_VERSION`).
- Develocity: `settings.gradle` applies `id "com.gradle.develocity" version "4.2.2"`; builds pass `-Dscan.capture-file-fingerprints` and `-Dorg.elasticsearch.build.cache.push=true` (remote build cache). The "smart test selection" retry wording hints at Develocity Predictive Test Selection (a commercial ML selector, https://docs.gradle.com/develocity/predictive-test-selection), but I could not confirm its configuration in the repo (a repo-wide `git grep` was too slow on the blobless clone). Gradle's own up-to-date checks and build cache skip tests whose inputs (classpath) are unchanged, which is the main non-ML "selection".
- Wall time: not published in files read.

### Test -> code link
- `FooTests` in `src/test/java/<pkg>/FooTests.java` mirrors `src/main/java/<pkg>/Foo.java`: random sample of 600 `*Tests.java` found a same-package same-name main file for **339 (57%)**. Misses: many tests are for abstract bases, test-framework code, tests in a different module, and `*IT` tests which are integration over many classes.
- `*IT` (internalClusterTest) classes name a feature rather than a class (`SearchWhileCreatingIndexIT`), link via the APIs/classes imported.
- YAML REST specs name the API as a key: `- do: { search: { body: {...} } }`, `indices.create`, `indices.refresh` map 1:1 to `rest-api-spec/api/<name>.json` and to a `Rest*Action` handler; directory name usually equals the API (`rest-api-spec/test/search/`). Assertions (`match: { hits.hits.0._source.count: 1 }`) are on response fields. Most YAML tests exercise several APIs (setup uses `indices.create`, `index`, `indices.refresh`).
- Coverage: JaCoCo support exists (`.buildkite/hooks/post-command`: `if [[ "${JACOCO_REPORTING_ENABLED:-}" == "true" ]]` converts `build/reports/jacoco/{task}/{name}.xml` and notes "JaCoCo's own HTML report for :server is ~15k files"), optional, not a default CI step and not used for selection.

---

## 5. Patterns relevant to a codebase-only test search engine

**Link signals available from files alone, ranked by reliability**
1. **Path mirroring** (the cheapest, strongest signal): 98% (GitLab, Mastodon) and 82% (Discourse) of backend specs have a same-named source; ES `FooTests` -> `Foo` hit 57% in a random sample. GitLab's `tests.yml` is basically this plus ~40 hand rules; the file `source: '(?<prefix>ee/)?app/(?<rest>.+)\.rb'` -> `'%{prefix}spec/%{rest}_spec.rb'` is the bulk of it. Per-project mapping rules (dir swap, suffix `_spec`/`Tests`/`-test`, `ee/` prefix, plugin root) can be **inferred from the existing tree** by learning (source dir, test dir) pairs from names that already match, rather than hand-written.
2. **Names in the test body**: `describe ClassName`/`described_class` (Crystalball's DescribedClassStrategy makes this the primary dynamic signal in GitLab), imports (`import X from`; Jest `--findRelatedTests` is exactly an import-graph reverse lookup), `Fabricate(:user)`/`create(:project)` factory names -> model, constants and method names. Cheap to extract with a regex/tree-sitter pass.
3. **Route and API names**: request specs mirror the route path (Mastodon `spec/requests/api/v1/accounts/lists_spec.rb`); `get '/api/v1/...'` strings; GraphQL query/mutation names; ES YAML `- do: { <api.name>: ... }` keys that name REST endpoints and map to `rest-api-spec/api/<name>.json`. A diff touching a route file, controller or `Rest*Action` should search test text for the URL / api name.
4. **UI selectors and visible text**: Capybara/Playwright specs use CSS classes, ids, `data-testid`/`data-qa-selector`, labels, i18n keys (`text: /Mastodon/`, `#user-card`, `a.mention`), URLs (`page.visit "/new-topic"`). A diff touching a Vue/HAML/Ember template exposes the same strings (class names, ids, text); matching them against system-spec text is the only link for these tests. GitLab does it with a coarse path keyword (`js folder name singularized` in spec path) plus view-path mirroring, and had to fall back to LLM ("Duo") to improve.
5. **Config/data files with cross-cutting specs**: `db/structure.sql` -> schema spec, `config/metrics/*.yml` -> "every_metric_definition" spec, `app/models/*.rb` -> `every_model_spec.rb`. These are hand-curated in GitLab's `tests.yml` and not inferable from names; they are inferable by searching for spec text that mentions the changed file's directory or glob (e.g., `Dir.glob('config/metrics/**/*.yml')`) or the file's path/name in strings.

**Observations about what selection systems actually do**
- GitLab layers: static path rules + coverage-derived map ("described class", or line coverage) + keyword-path heuristics + import graph (Jest) + LLM for system specs; each layer exists because the previous one missed a class of tests (comments in `tests.yml` cite master-broken incidents). Selection is always paired with a **full-suite safety net** (on approval/merge, labels, infra file changes, stale/unmapped map).
- Even the coverage-table selector refuses to answer (returns "full suite") when a changed file is non-Ruby, unmapped, or the data is stale. A codebase-only tool should return a confidence/reason rather than a silent short list.
- Other projects do **no per-test selection**; they shard by suite and path-filter whole workflows (Mastodon `test-js.yml` paths, ES `included-regions`, Discourse none). Whole-suite path triggers are an additional cheap hint: which suite (Ruby vs JS vs docs) a file belongs to.
- Expensive kinds worth prioritizing for selection are system/browser specs (GitLab: 27 shards for system, 35 for unit; Discourse system jobs are the 30-minute ones; ES `*IT`, YAML REST, BWC and packaging tests), where mirrored naming is weakest.

**What would be hard**
- Indirect tests: system/feature and `*IT` / YAML REST tests that exercise many classes through the UI or HTTP and name none of them. Link only via selectors, URLs, API names, visible text.
- Page objects and shared helpers (Discourse `PageObjects::Components::Composer`, GitLab `spec/support/shared_examples`, ES `ESTestCase` bases): one hop of indirection; the selector lives in a helper file, and a diff to a helper should fan out to many tests, and a diff to a template should reach the helper then the specs.
- Over-wide matches: `app/models/*.rb -> every_model_spec` or shared base classes; GitLab caps these (`limit_percentage: 50`, `limit_min: 14`). A search engine needs a budget and a ranking, not just a match set.
- Non-code diffs (SQL schema, YAML config, templates, locale files, `package.json`) have no names to mirror; GitLab handles them with hand rules or full runs.
- Dynamic dispatch and metaprogramming (Rails routes, GraphQL types, concerns/mixins, `ee/` `prepend` extensions) hide the class-to-file link; GitLab's `ee/app/.../ee/x.rb` -> both CE and EE spec rule exists for this.
- Multi-edition/plugin layouts (`ee/`, `jh/`, `plugins/<name>/`) change the mirror prefix; naming conventions differ by language (`_spec.rb`, `Tests.java`/`IT.java`, `-test.js`, `.test.ts`, `_spec.js`) and mirror rate in Java (57%) is far below Ruby (82 to 98%).
- Test cost is not in the files: runtimes come from Knapsack reports, `turbo_rspec_runtime.log`, RSpec persistence files; these are CI artifacts and may not exist, so cost estimates have to be proxied by test kind (path under `features`/`system`/`IT`/YAML) and size.
- No published effectiveness numbers from any of the four projects; the only external figure seen is Meta's (95% of failures caught, arXiv 1810.05286), which is about learned history-based selection, not codebase-only search.

## Sources (local and web)
- Local clones: `/tmp/claude-1000/s/311121325945/scratchpad/oss/{gitlabhq,discourse,mastodon,elasticsearch}`; path lists `gl.paths d.paths m.paths e.paths`; GitLab pipelines doc copy `gl_pipelines.md`.
- https://docs.gitlab.com/development/pipelines/ (same as `doc/development/pipelines/_index.md`)
- https://gitlab.com/gitlab-org/ruby/gems/test_file_finder (README), https://gitlab.com/gitlab-org/ruby/gems/crystalball
- https://handbook.gitlab.com/handbook/engineering/infrastructure-platforms/developer-experience/test-intelligence (partially read)
- https://gitlab.com/gitlab-org/quality/engineering-productivity/team/-/issues/465 and /202 (search snippets)
- https://docs.gradle.com/develocity/predictive-test-selection (generic; no Elasticsearch-specific page found)
