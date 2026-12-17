# Test suites in popular open source

A survey of 16 popular open-source projects (December 2026), read from their trees, CI configuration
and selection scripts; nothing was run. It asks what a search engine that knows only the codebase
would have to work with. Per-project detail, counts and file references are in
`research_notes/Test suites in popular open source/` (`python_projects.md`, `js_ts_projects.md`,
`ruby_jvm_projects.md`, `systems_projects.md`). Counts are grep-level approximations.

| Group | Projects |
|---|---|
| Python | Django, Sentry, Home Assistant, PostHog |
| JS/TS | Next.js, VS Code, Grafana, Cal.com |
| Ruby / JVM | GitLab, Discourse, Mastodon, Elasticsearch |
| Systems | Kubernetes, Rust, TypeScript (now the Go port), Playwright |

## 1. Every project has two populations of tests

- **Many cheap tests with explicit links to code.** Unit tests number in the thousands to tens of
  thousands (VS Code ~66k cases, PostHog ~113k Python test functions, Home Assistant ~61k). They
  import the code they test (Sentry 99%, PostHog 98%, Home Assistant 93%, Django 91%, VS Code ~95%)
  and usually mirror its name or sit beside it (GitLab and Mastodon 98%, Discourse 82%, Home
  Assistant 81%, Sentry 71%, VS Code 63%, Elasticsearch ~57% in a sample; frontend colocation
  92–97%; Go `foo_test.go` beside `foo.go`).
- **Fewer expensive tests with indirect links.** Browser, end-to-end, system and integration tests
  (Next.js ~2,700 e2e/production/development files, GitLab 872 feature specs, Discourse 704 system
  specs, Grafana 254 Playwright specs, Cal.com 66 e2e files, Kubernetes 751 e2e files,
  Elasticsearch ~2,700 `*IT` files and 1,885 YAML REST specs). They are a minority of files and
  most of the CI time. They reach code through **routes and URLs, selectors and `data-testid`
  values, visible text and i18n keys, feature-toggle and config names, API names, fixture apps and
  page objects**, rarely through imports or names (Next.js: about 9% of tests link to code
  explicitly; its e2e tests run a fixture app and never import the code under test).
- **A third shape: tests as data.** Rust's `tests/ui` (~22k `.rs` inputs, ~14k `.stderr` expected
  outputs), TypeScript's compiler baselines (~13k inputs, ~51k baselines), snapshot directories
  (Turbopack, Home Assistant's 2,494 `.ambr` files). The test is a file or directory of data; its
  link to code is **shared strings**: error codes (`E0308`, `TSnnnn`), diagnostic message text
  (with placeholders), flags, feature-gate and lint names. File names are often issue numbers and
  carry no meaning.

## 2. Selection today: precise for unit tests, coarse or absent for expensive ones

| Project | What it does | Granularity |
|---|---|---|
| VS Code `build/ripple/` | Declaration-level diff, reference graph (imports, load-time effects, path strings, fixture folders), reverse traversal | Unit tests: median 2.0% of work selected, 34 of 36 PR-caused failures caught (README, 708 PRs). Smoke, browser and extension tests always run in full |
| GitLab | Union of: regex path rules (`tests.yml`), coverage-derived "described class" map (capped at 50% of specs per file), view-path and JS-keyword rules for system specs, Jest `--findRelatedTests`, a ClickHouse coverage table, an LLM selector for system specs | Spec files; full suite after approval and on any unmapped or stale case. No published effectiveness numbers found |
| PostHog | Import graph, AST heuristics for URL dispatch, Django-aware expansion (signals, middleware, same app), a runtime map by function and class, a fail-closed Playwright area map | Its own header: the import graph alone covers ~33% of real dependencies, ~49% with heuristics |
| Sentry | Per-test coverage DB (`--cov-context=test`), static import grep, hand mapping tables, an always-run list for registry-walking tests; acceptance tests via coverage plus a hand `TEST_PAGES` map | Full suite on conftest, settings or migration changes |
| Home Assistant | Changed integration plus its manifest dependencies and direct imports → `tests/components/<name>`; `.core_files.yaml` → full suite | Integration folders |
| Playwright | `--only-changed`: reverse import-graph lookup, documented as a heuristic | Test files |
| Kubernetes | Prow `run_if_changed` path regexes on 102 of 515 presubmits (config lives in another repo) | CI jobs |
| Next.js, Grafana, Cal.com, Mastodon, Elasticsearch | Path-prefix or category gating (`run-for-change.mjs`, `tj-actions/changed-files`, `dorny/paths-filter` plus a `ready-for-e2e` label, Buildkite regions) | Whole suites; in practice "docs only or everything" |
| Django, Discourse, Rust, TypeScript | None by diff | Full runs (Rust: ~40 min PR jobs, ~2 h+ `auto`) |

**No project in the survey selects end-to-end or browser tests by relevance from the codebase.**
Where anything exists for them it is a hand-written map (Sentry `TEST_PAGES`, PostHog
`playwright_area_map.json`), path gating that runs the whole suite, or, at GitLab, an LLM.
Every selector that exists keeps a full run behind it (merge queue, after approval, or on the
default branch) and fails open to "run everything" on files it cannot map.

## 3. Coverage and history are mostly not there

Per-test coverage used for selection: Sentry (per-test contexts) and GitLab (Crystalball,
ClickHouse), PostHog (runtime map). Elsewhere coverage is absent (Next.js, Rust, Playwright,
Discourse in CI), opt-in local (VS Code, Django), daily or informational (Grafana, Mastodon,
TypeScript, Home Assistant), or optional jobs (Kubernetes, Elasticsearch). Failure history and test
runtimes live in CI artifacts (Knapsack reports, timing files, flaky manifests), not in the repo.
A codebase-only tool cannot assume either.

## 4. What connects a change to tests, from the files alone

Roughly from cheapest and most precise to most indirect:

1. **Names and places**: sibling and mirrored files, shared path words, feature or integration
   folders. Mirroring rules can be inferred from the pairs that already match in the tree, rather
   than written by hand (GitLab's `tests.yml` is mostly one such rule).
2. **Imports**, resolved to files, including aliases and re-exports; reversed into "who imports
   this". Over-approximates under mocking (Cal.com mocks in 192 of 418 unit files) and misses
   dispatch through routes, signals, registries and dependency injection.
3. **Symbols**: names of the functions, classes and constants a diff changes, matched against test
   bodies (`describe ClassName`, factory names, called helpers). Tightens file-level matches in big
   modules.
4. **Shared strings**: routes and API paths, selectors and test ids, visible text and i18n keys,
   feature-toggle and config keys, error codes and message text (with placeholders as
   wildcards), GraphQL operation names, CLI output. The only link for most expensive tests and for
   tests as data. Expected-output files (`.stderr`, `.errors.txt`, snapshots) belong in the
   corpus.
5. **Labels and tags**: Kubernetes `[sig-x]` and feature tags, markers, base classes, CODEOWNERS
   areas.
6. **Hand-written hints already in the repo**: CI path filters and regexes, `tests.yml`-style maps,
   area maps, always-run lists. Coarse, but written by people who know the repo.

## 5. What is hard

- **Shared helpers and page objects** hide the real target one hop away; a helper change should fan
  out to all its users, a template change should reach the helper and then the specs.
- **High fan-out files** (conftest, settings, framework base classes, global registries): every
  project treats them as full-run triggers. A ranked, budgeted answer is the alternative.
- **Tests that walk the source tree** (registries, `__subclasses__`, `ast.parse` of all of `src/`,
  "every model" specs) have no textual link to a change.
- **Non-code changes**: SQL schema, YAML config, templates, CSS, locale files, fixtures.
- **Refactors that change no strings** give string matching nothing to work with.
- **Cross-language links**: Go handlers tested from TypeScript only through URL strings; Python
  acceptance tests driving React pages; Go files embedding TypeScript source.
- **One input, many configurations** (browser projects, compiler targets, DB-engine matrices):
  picking the file is not picking the configuration.
- **Cost is not in the files**; it can be estimated from kind (path, base class, markers such as
  browser, database or container use) and size.

## 6. Questions this leaves for doodlebug

- Unit tests are well served by names and imports, and some projects already have good tools for
  them (ripple). Is doodlebug's value concentrated on the expensive population, with names and
  imports as its cheap first layer?
- The strongest link for expensive tests is shared strings. How far does matching on what a diff
  says (routes, selectors, test ids, error codes, messages, symbols) get, against path rules alone?
  The history check (`research_notes/History check paths vs strings/`) is the first rough
  measurement.
- Existing selectors answer with a set, and fall back to everything when unsure. An agent calling
  a search engine can instead get a ranking with a reason per test (import, name, string, folder)
  and a flag for what it could not link. What should that answer look like?
- What is a "test" to index: a function, a file, a directory of data, a markdown spec?
- How can any of this be measured across many repos without running their suites?
