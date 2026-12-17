# Test suites in four systems projects: kubernetes, rust, TypeScript, playwright

Surveyed 2026-12-11 against each repo's default branch (HEAD) via `gh api .../git/trees` and shallow
blobless sparse clones (read and grep only; nothing built or run). Counts come from file-tree listings
or grep over sparse checkouts, as stated per item. They are approximate; N is given where small.

Caveat that matters: **microsoft/TypeScript HEAD is now the Go port** (the former typescript-go). Top level is
`tsc/`, `packages/`, `tools/`; there is no `src/compiler` or `src/harness` any more. The older JS-era layout
(`tests/cases`, `tests/baselines/reference`, `src/testRunner`) now lives under `tsc/testdata/...`. The suite
design (compiler baselines plus fourslash) is carried over.

---

## 1. kubernetes/kubernetes

### Test kinds and counts
Counted from the recursive tree (`gh api repos/kubernetes/kubernetes/git/trees/HEAD?recursive=1`, 38,303 entries, not truncated).

| Kind | Where | Count |
|---|---|---|
| Go unit tests (colocated `_test.go`) | `pkg/` 1038, `staging/` 1597, `cmd/` 144, `plugin/` 49 | 3,733 `_test.go` files in the whole repo (891 of them under `test/`) |
| Integration (in-process apiserver/etcd, no cluster) | `test/integration/` | 806 files, 412 `_test.go` |
| e2e (Ginkgo, needs a cluster) | `test/e2e/` | 751 files, 557 `.go` |
| e2e node | `test/e2e_node/` (+ `_windows`) | 176 (+31) files |
| other e2e | `test/e2e_kubeadm` 19, `test/e2e_dra` 13 | |
| Conformance | subset of e2e tagged `[Conformance]`, listed in `test/conformance/testdata/conformance.yaml` | 467 entries (`grep -c '^- testname'`); 463 `framework.ConformanceIt(` call sites in `test/e2e` |
| Fuzz, declarative validation, images | `test/fuzz` 1478, `test/declarative_validation` 308, `test/images` 241 | |
| e2e `It(` call sites | grep of `(ginkgo\|framework).It(` in sparse-checked `test/e2e` | about 1,259, plus 463 ConformanceIt |

### Expense and CI
- Prow job definitions are **not in the repo**; they are in kubernetes/test-infra, `config/jobs/kubernetes/**`.
  Parsing all YAML there, `presubmits: kubernetes/kubernetes` has **515 jobs: 84 `always_run: true`,
  102 `run_if_changed`, 329 manual/trigger-only (comment `/test <name>`), 405 marked `optional`**.
- Unit/integration jobs are `always_run`, e.g. `pull-kubernetes-integration` runs `./hack/jenkins/test-integration-dockerized.sh`
  with 7 CPU / 20Gi, docker-in-docker (`config/jobs/kubernetes/sig-testing/integration.yaml`).
- e2e jobs run on kind/GCE clusters; most are opt-in or path-triggered.
- Wall time: not found in repo or job YAML (test-infra only carries a `KUBE_TIMEOUT` of `-timeout=1h30m` on the integration canary). Treat as unknown.

### How a test points to code
- **Unit tests: explicit by colocation.** `foo.go` + `foo_test.go` in the same package directory. This is the strongest link, and it is path-based.
- **e2e: indirect by label.** `framework.SIGDescribe("storage")` (`test/e2e/framework/ginkgowrapper.go:133`) produces `[sig-storage]`; the
  directory (`test/e2e/storage/`) usually matches the SIG. Feature tags are now function calls rather than strings. Counts in `test/e2e`:
  `framework.WithFeatureGate(` 148, `WithFeature(` 104, `WithSerial(` 49, `WithSlow(` 40, `WithProvider(` 30,
  `WithNodeConformance(` 17, `WithDisruptive(` 16. Legacy string tags are still around (`[Feature:` 21, `[Serial]` 12).
  FeatureGate names tie to `pkg/features/kube_features.go` (see the Prow regex `^pkg/features/`, 20 occurrences).
- **Conformance link is data.** `conformance.yaml` entries carry `codename`, `description` and `file: test/e2e/apimachinery/flowcontrol.go`.
- Integration tests under `test/integration/<area>` colocate by subsystem name (apiserver, scheduler, ...), not by file.

### Existing selection logic
- Prow `run_if_changed` is a **regex over changed file paths**, hand-written per job. The most common patterns for k/k jobs
  in test-infra: `^pkg/features/`; the DRA regex
  `/(dra|dynamicresources|resourceclaim|deviceclass|resourceslice|resourceclaimtemplate|dynamic-resource-allocation|apis/resource|api/resource)/.*\.(go|yaml)`
  (about 19 jobs); storage `^(pkg\/controller\/volume|pkg\/kubelet\/volumemanager|pkg\/volume|pkg\/util\/mount|test\/e2e\/storage|test\/e2e\/testing-manifests\/storage-csi)`;
  `^test/e2e_node/`; `/staging/src/k8s.io/component-base/logs/`. 14 jobs use `skip_if_only_changed` across the config tree.
- Within a triggered job, selection is by Ginkgo focus/skip expressions on the labels (not on paths).
- Unit tests: `make test WHAT=./pkg/foo` (`hack/make-rules/test.sh`); no changed-file logic in the repo.

### Coverage
- Optional: `KUBE_COVER=y` in `hack/make-rules/test.sh` (line 79, `-coverprofile` at about line 258). Prow has
  `pull-kubernetes-coverage-unit` (`always_run: false`) and hourly `ci-kubernetes-coverage-conformance` / `ci-kubernetes-coverage-e2e-gci-gce`
  (`KUBE_BUILD_WITH_COVERAGE`) in `sig-testing/coverage.yaml`. Go cover profiles, not used for PR selection.

---

## 2. rust-lang/rust

### Test kinds and counts
From `git ls-tree -r HEAD` in a blobless clone (65,309 paths). The GitHub tree API was truncated for this repo, so a clone was used.

| Suite (`tests/`) | Files in dir | Notes |
|---|---|---|
| `ui` | 37,282 (22,030 `.rs`, 14,197 `.stderr`, 226 `.stdout`) | expected compiler output next to the input |
| `mir-opt` | 1,864 | |
| `run-make` | 1,700 (1,426 `.rs`) | scripts that drive rustc |
| `rustdoc-html` 1,097, `rustdoc-ui` 870, `rustdoc-gui` 218, `rustdoc-json` 211, `rustdoc-js` 175 | | |
| `codegen-llvm` | 922 | FileCheck-style |
| `coverage` 347, `incremental` 218, `debuginfo` 203, `assembly-llvm` 187, `pretty` 170, `crashes` 140, `ui-fulldeps` 128 | | |
| Library unit tests | about 448 `.rs` files under `library/` with `tests` in the path | |

Compiler-crate unit tests and tools (clippy, rustfmt, cargo) add more. Suites are registered in
`src/bootstrap/src/core/build_steps/test.rs` (e.g. `test!(Ui { path: "tests/ui", mode: CompiletestMode::Ui, suite: "ui", default: true })` at line 2043).

### Expense and CI
- `.github/workflows/ci.yml` triggers on branches `automation/bors/auto`, `automation/bors/try`, `automation/bors/try-perf`; job `timeout-minutes: 360`.
- Job definitions: `src/ci/github-actions/jobs.yml` (parsed by `src/ci/citool`) has sections `pr`, `try`, `optional`, `auto`
  (85 name entries after `auto:`, roughly 85 jobs across OS/target/LLVM combinations).
- Per `src/doc/rustc-dev-guide/src/tests/ci.md`: PR runs a small set of Linux jobs, "~40 minutes";
  `auto` "can take several hours until all the `auto` CI jobs finish", "~2 hours for a full run", and "The maximum number of PRs we can merge in a day is around ~10"; rollups exist to batch PRs ("Rollups are created manually ... 'create a rollup'").
- The expensive suites are the whole-matrix runs of `ui` (22k compile runs) times every host/target; PR CI only runs the `pr` set.

### How a test points to code
This is "tests as data": `foo.rs` with inline `//~ ERROR <message>` annotations plus `foo.stderr` with the rendered diagnostics.
- **Error codes (explicit, shared string).** `compiler/rustc_hir_analysis/src/check/compare_impl_item.rs:1013-1018` emits
  `struct_span_code_err!(..., E0053, "method `{}` has an incompatible type for trait", ...)`. The test
  `tests/ui/mismatched_types/E0053.rs` has `//~^ ERROR method `foo` has an incompatible type for trait` and `E0053.stderr` begins
  `error[E0053]: method `foo` has an incompatible type for trait`. Code and message text appear in the source, the `.rs` and the `.stderr`.
- **Tidy enforces error-code coverage.** `src/tools/tidy/src/error_codes.rs`: each code needs a long-form doc in
  `compiler/rustc_error_codes/src/error_codes/` (518 `E*.md` files), a `tests/ui/error-codes/Exxxx.rs` plus `.stderr`
  (236 `.rs` in that directory), and must be emitted under `compiler/`.
- **Inline diagnostic strings.** There are no `.ftl` files in the tree (0 matches); messages are string literals in
  `#[diag("...")]` attributes (e.g. `compiler/rustc_hir_analysis/src/diagnostics.rs:20`) or macro calls. So the
  message text is greppable from compiler source to `.stderr`, but with placeholders: `{$ident}` or `{}` vs. the concrete name in `.stderr`.
- **Feature gates and flags.** `tests/ui/feature-gates/` holds 624 files; tests declare `//@ compile-flags:` and `#![feature(x)]`,
  so the feature name ties compiler source (`rustc_feature`) to the test.
- **Directory-as-topic.** Test directory names track compiler topics (`tests/ui/mismatched_types`, `explicit-tail-calls`); triagebot.toml
  path lists tie compiler crates to test dirs (e.g. lines about `tests/ui/explicit-tail-calls` next to `compiler/rustc_ast/src/expand/autodiff_attrs.rs`).
- Sample (directory `tests/ui/mismatched_types`, N=93 `.stderr`): **90 contain `error[E`**, and 87 of 90 `.rs` files contain `//~` annotations.
  This directory is code-heavy, so the share across all 22k UI tests is lower; I did not measure it. In the other suites
  (codegen, mir-opt, run-make) the link is indirect: via flag names (`-C opt-level`), MIR pass names, or lint names.
- Explicit-link estimate: small, label as a rough guess. For `ui`, a large minority name an error code and nearly all
  carry message text; link by crate path is not stated anywhere.

### Existing selection logic
- **`x.py test <path>`**: each step declares `should_run(run.path("tests/ui")...)`; `PathSet::Suite` matches a
  path prefix, so `x test tests/ui/mismatched_types` or `x test tests/ui/foo.rs` runs a subset
  (`src/bootstrap/src/core/builder/`, `PathSet::Suite` at line 617). `--skip`, `--test-args <filter>` pass through to compiletest.
- **compiletest `--only-modified`** (`src/tools/compiletest/src/cli.rs:385`, `discovery.rs:157-163,256`): run only tests whose files git
  reports as modified. This selects by edited test files, not by edited compiler code.
- **CI**: not by changed path. PRs get a fixed `pr` job set; reviewers request `@bors try jobs=...` for specific jobs;
  everything runs at merge via `auto`. Tier by cost, not by diff.
- **triagebot.toml** maps paths to teams for pings (labels/mentions), not to tests.

### Coverage
No coverage upload in `.github` or `src/ci` (grep for codecov/llvm-cov returned nothing). `tests/coverage` tests the coverage
feature itself; it is not a record of what the suite covers.

---

## 3. microsoft/TypeScript (Go port at HEAD)

### Test kinds and counts
From the recursive tree (truncated in the API, so counted via `git ls-tree` in a blobless clone; 69,908 paths).
- **Compiler baseline tests:** inputs `tsc/testdata/tests/cases/compiler/` (7,297 files) and `.../conformance/` (5,949 files). Expected output
  in `tsc/testdata/baselines/reference/` (50,660 files): by extension `.js` 13,748, `.symbols` 13,433, `.types` 13,433, `.errors.txt` 7,701 (about 58% of inputs have diagnostics), `.txt` 7,909, `.jsonc` 1,141.
  Subdirs: compiler 25,292, conformance 22,359, fourslash 1,789, tsc 366, tsbuild 301.
- **Fourslash (language service):** Go files `tsc/internal/fourslash/tests/*_test.go` (4,403 files). Each embeds a TS snippet
  with `/*1*/` markers and calls `f.VerifyErrorExistsBetweenMarkers(...)`; some write baselines (`tsc/testdata/baselines/reference/fourslash`).
- **Go unit tests:** 4,656 `_test.go` files out of 5,275 `.go` files in the repo (this count includes the fourslash ones).
  Package dirs under `tsc/internal/` (checker, parser, printer, ls, project, ...).
- Other: transpile cases (25), `tsbuild`/`tscWatch` baselines, API tests, extension and tools tests.
- Guide: `.github/skills/compiler-and-fourslash-tests/SKILL.md`.

### Expense and CI
`.github/workflows/ci.yml` (on push/PR to `main`, `release-*`, plus `merge_group`): jobs `build`, `go-test` (no-Node, standalone module),
`go-test-wasm`, `test` matrix (linux, windows, linux-arm64, windows-arm64, macos (skipped on PR), race mode, noembed, concurrent-programs), `test-extra`, `lint` (cross-OS).
Each runs `npx hereby test:tsc`. Per the skill file the full suite is "very quick", so no wall time published; the cost is the OS matrix, not the suite.

### How a test points to code
- **Diagnostic table is the bridge.** `tsc/internal/diagnostics/diagnosticMessages.json` (2,247 entries) is code-generated into
  `diagnostics_generated.go`, e.g. line 1017: `var Type_0_is_not_assignable_to_type_1 = &Message{code: 2322, ..., text: "Type '{0}' is not assignable to type '{1}'."}`.
  The checker references diagnostics by **Go identifier** (`diagnostics.Cannot_create_an_instance_of_an_abstract_class` at
  `tsc/internal/checker/checker.go:8866`; about 820 `diagnostics.` references in the file).
- Expected output `.errors.txt` contains **code and text**: `abstractClassUnionInstantiation.ts(14,1): error TS2511: Cannot create an instance of an abstract class.`
  (`tsc/testdata/baselines/reference/compiler/abstractClassUnionInstantiation.errors.txt`). So code `TS2511` and the message string link `checker.go` to the baseline; the input `.ts` itself contains neither.
- File names of tests tend to describe the feature (`abstractClassUnionInstantiation.ts`), also the baseline names mirror input names 1:1.
- Fourslash tests link through API names (`VerifyBaselineHover`, `VerifyBaselineFindAllReferences`) to `tsc/internal/ls/*`.
- The link from a compiler-test input to checker code is **indirect** (language feature -> diagnostics emitted); only through the baseline's TS code/text is it explicit.

### Existing selection logic
- `go test ./internal/testrunner/ -run 'TestLocal/<name>'` (SKILL.md section 1.3); the filter logic is in
  `tsc/internal/testrunner/compiler_test_filter.go` (anchored `^name`, substring, config suffix `_target=es2020`).
- `npx hereby test` runs everything (documented as the recommended default). No changed-file selection; PRs run the full suite.

### Coverage
Recorded in CI: `TS_HEREBY_COVERAGE` true on most matrix legs, uploaded with `codecov/codecov-action` from `./coverage`
(`.github/workflows/ci.yml`). `.github/codecov.yml`: status checks `informational: true`, `comment: false`. Used for reporting, not selection.
Baselines are committed (`tsc/testdata/baselines/reference`); the generated `baselines/local` is not.

---

## 4. microsoft/playwright

### Test kinds and counts
From the tree API (3,524 entries, not truncated) and grep of `it(`/`test(` calls in a sparse checkout.
- `tests/library` (250 files in tree, 164 `.spec.ts`): about 2,573 test calls; `tests/page` (348 files, 136 `.spec.ts`): about 2,515; both run against chromium, firefox, webkit
  (`tests/library/playwright.config.ts` creates `<browser>-library` and `<browser>-page` projects).
- `tests/playwright-test` (123 files): about 4,476 test calls (the test runner itself); `tests/mcp` 970; `installation`, `electron`, `android`, `bidi`, `webview` smaller.
  583 `.spec.ts` in total.
- Snapshots: committed in `*-snapshots` dirs next to specs (9 under library+page).

### Expense and CI
`.github/workflows/pr-tests-primary.yml`: `test_linux` matrix browser [chromium, firefox, webkit] on a 64-core Linux runner running
`npm run test -- --project=${{ matrix.browser }}-*`; `test_test_runner` (ubuntu and windows), bun variant, macOS with `--shard 1/2` and `PWTEST_SHARD_WEIGHTS: '58:42'`,
web components, vscode extension, package installs. Job timeout 45 min (line 181). Other workflows: `pr-tests-bidi`, `pr-tests-mcp`, docker, chromium-roll, daily jobs. No total wall time published.

### How a test points to code
- **File per API surface:** `tests/page/page-click.spec.ts`, `elementhandle-click.spec.ts`, `page-*.spec.ts`, mirroring docs classes in
  `docs/src/api/class-page.md` (57 `class-*.md` files). Test titles carry IDs like `CL-001 should click the button @smoke`.
- The tests call the public API (`page.click`); the implementation is in `packages/playwright-core/src/...` and reaches the test only through that API name. Naming convention is the link.
- Browser-specific code (`packages/playwright-core/src/server/chromium|firefox|webkit`) has no per-test link; a change there should select the same specs under that browser's project.

### Existing selection logic
- `npx playwright test --only-changed[=ref]` (`packages/playwright/src/program.ts:227`, `packages/playwright/src/runner/vcs.ts`): takes `git diff <ref> --name-only` plus untracked files and returns
  `cc.affectedTestFiles(...)`, an **import-graph reverse lookup**, test files that transitively import changed files. Docs (`docs/src/ci.md:425-427`): "This is a heuristic and might miss tests ... always run the full test suite after".
  Release notes: "`--only-changed` does not follow imports" for watch mode only (line 163).
- Other filters: `--grep`, `--project`, `--shard i/n` with `PWTEST_SHARD_WEIGHTS`, `@smoke` tags.
- This works for user projects; for Playwright's own repo the library under test is built code outside the test import graph in the sense the heuristic can use, so the repo's own CI runs everything.

### Coverage
No coverage upload found in `.github/workflows` (grep: none). A `daily-update-test-results-db.yml` workflow stores test results instead.

---

## Patterns relevant to a codebase-only test search engine

1. **Pairing by filename and directory is the cheapest high-precision link.** Go `foo_test.go` beside `foo.go` (k8s), Playwright `page-click.spec.ts`
   for `page.click`, TS baseline names that mirror input names, Rust `tests/ui/<topic>/` mirroring compiler topics. A search engine should
   treat path-token overlap and sibling files as a first-class signal.
2. **Shared literal strings are the best bridge for tests-as-data.**
   - Rust: `E0053` + message text appear in compiler source (`compare_impl_item.rs`), `.rs` annotation (`//~ ERROR`), and `.stderr`. Messages are inline literals now (no `.ftl`), with `{}` / `{$x}` holes, so index message text with placeholders turned into wildcards.
   - TypeScript: message text and `TSnnnn` code appear in the generated table and in `.errors.txt`; the checker uses the Go identifier (`Cannot_create_an_instance_of_an_abstract_class`), which is the message text with underscores. Normalise identifiers to text to join them.
   - Keys: error codes, diagnostic ids, feature-gate names, compiler flags (`compile-flags`, `// @target:`), lint names, MIR pass names, API method names.
3. **A diff often touches the string, not the test.** A new or changed message edits the source literal; the expected-output file contains the rendered string. The engine should search expected-output files (.stderr, .errors.txt, .types, conformance.yaml) as text corpora, not only test inputs.
4. **Labels and tags are a second linking channel.** k8s `[sig-x]`, `WithFeature(...)`, `WithFeatureGate(...)` (join to `pkg/features`), `@smoke`. Directory names (`test/e2e/storage`) and CI regexes (`^pkg/volume`) both encode source dir -> test group; extracting those regexes from CI config (test-infra here, `jobs.yml`, `.github/workflows`) gives hand-curated path-to-suite maps when they exist.
5. **Existing selectors are coarse, and mostly absent.** k8s: regex on paths per job (102 of 515 presubmits). Rust: none by diff (fixed PR set, full `auto`). TS: none (full run). Playwright: import-graph reverse lookup (`--only-changed`), advertised as a heuristic. So a ranking layer adds real value, and an import graph is a baseline for tests in code (Go/TS/Playwright); it does not work for data-style suites (Rust ui, TS baselines).
6. **Coverage is mostly absent or non-selective.** TS uploads to Codecov (informational); k8s has optional coverage jobs; Rust and Playwright none. Do not assume coverage.
7. **Committed expected-output files are numerous** (Rust 14k `.stderr`, TS 50k baselines, Playwright snapshots). These are part of the repo under test, so the engine will see them; they are inputs to search, not something doodlebug commits.

### What would be hard
- **Scale and granularity.** 22k-37k files in one Rust suite, 13k TS inputs; a test is a file, and file names are often issue numbers (`issue-13033.rs`), so names carry no semantics. Content tokens (message text, annotations) are required.
- **Weak locality for features exercised.** A change in the Rust type checker affects hundreds of UI tests; a precise pick needs the diagnostic text or code in the diff. Refactors that emit no new strings give no signal.
- **Messages with holes, and rendered output.** Placeholders vs concrete values, line wrapping in `.stderr`, `$DIR` and `LL` normalisation, suggestions built from several literals.
- **Cross-language links.** TS fourslash tests are Go files containing embedded TS source; Rust `run-make` drives rustc by script; k8s e2e names depend on helper wrappers (`SIGDescribe`), so literals differ from test titles.
- **Matrix and config dimension.** One input expands to many (`// @target: es2015, esnext`, browser projects, compare-modes); choosing the test file is not choosing the configuration.
- **Selection rules living outside the repo** (k8s Prow config is in test-infra) and counts of what is expensive depend on CI facts the repo may not contain.
- **Generated code and indirection** (TS `diagnostics_generated.go`, Rust macros and `#[derive(Diagnostic)]`) break naive grep unless generators are modelled.
