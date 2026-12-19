# CI recipe: results records on GitHub Actions

Checked against GitHub's documentation, not exercised on a real repository. The commands the
recipe runs (`dbug record`, `dbug tag`) are covered by doodlebug's tests; the workflow files are
not. Expect to adjust them the first time.

## 1. What it does

doodlebug only writes files. `dbug record` turns a run's JUnit XML into one JSON file
(`doodlebug.record/2`) that lists which tests ran and the ones that failed, with their retries;
`dbug tag` triages
the entries. Your CI stores the files: they are committed under `.doodlebug/results/` (or
`[results] dir`) and travel in the pull request's branch, so a squash merge brings them into
`main`. doodlebug needs no git write access, never runs tests, and never opens the network.
`dbug init` creates the directory and a short README in it.

If a `.gitignore` rule covers the results directory (the repository's own `.doodlebug/` rule, for
instance), records there cannot be committed until the rule changes. `dbug init` says so.

## 2. Runner settings

A record is only as good as the JUnit it reads. For each test, `record` needs a `file` attribute
(or a dotted name it can map by path suffix) and, to see flaky tests, the retries.

- **pytest.** Run with `-o junit_family=xunit1`: that family writes a `file` attribute. Without
  it, `record` maps through the dotted `classname` (`tests.e2e.test_x` to `tests/e2e/test_x.py`),
  which fails for a flat layout where the module name is not unique. Retries (a rerun plugin)
  appear as repeated test cases or `rerun` children.
- **Playwright.** The JUnit reporter hides retries unless it has `includeRetries: true`, and
  gives no `file` attribute unless it has `addFileAttribute: true`:
  `reporter: [['junit', { outputFile: 'junit/junit-e2e.xml', includeRetries: true, addFileAttribute: true }]]`.
  The same test in two Playwright projects is one identity in a record.
- **jest-junit.** Set `addFileAttribute: "true"` (a string), or cases carry no file and stay
  unmapped.
- **Surefire (Maven) and nextest.** Used as they are. Some nextest binaries map ambiguously when
  two crates hold a test file of the same name; `record` reports the count as `ambiguous`.
- **Go.** Cases are not mapped to files; they are recorded, unmapped.
- A file whose root element is not `testsuites` or `testsuite` (an HTML report, say) is refused
  as not JUnit XML; a valid file with no test cases yields none, with a note.

Each JUnit file needs a name that is unique across shards: artifacts merged later overwrite
files of the same name, and `record` keys its re-run digest on file base names.

## 3. The shared part

Every example is for `pull_request` events. Never use `pull_request_target` for this: it runs
with a write token and secrets against code from the pull request.

Rules the examples follow (GitHub's script-injection guidance):

- `${{ }}` expressions appear only in `with:`, `env:`, `if:` and `name:`, never in a `run:`
  line. Values reach the script through `env:` and are quoted: `--key "pr:$PR_NUMBER"`.
  `head_ref` and `base_ref` are text the pull request's author controls.
- Job-level `permissions:` give `contents: read` everywhere; only option (b)'s commit job has
  `contents: write`.
- Actions are shown with version tags for readability. **Pin them to full commit SHAs** in your
  own workflow.
- The upload step and the record job use `if: ${{ !cancelled() }}`, not `always()`: a run
  cancelled by a newer push does not record.
- `doodlebug` is installed at a pinned version without the `semantic` extra: `record` and `tag`
  need no model. Where it comes from is your choice; the example takes the requirement from an
  environment variable, such as a git URL at a tag.

```yaml
name: tests
on: pull_request

env:
  # Your source of doodlebug, pinned: for example a git URL at a tag.
  DOODLEBUG_SPEC: "doodlebug @ git+https://git.example.org/doodlebug.git@v0.1.0"

jobs:
  tests:
    runs-on: ubuntu-latest
    permissions:
      contents: read
    strategy:
      fail-fast: false
      matrix:
        shard: [1, 2]
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - name: Run the tests
        env:
          SHARD: ${{ matrix.shard }}
        run: |
          mkdir -p junit
          pytest -o junit_family=xunit1 --junitxml="junit/junit-$SHARD.xml"
      - uses: actions/upload-artifact@v4
        if: ${{ !cancelled() }}
        with:
          name: junit-${{ matrix.shard }}-${{ github.run_attempt }}
          path: junit/*.xml
          if-no-files-found: warn
          retention-days: 7

  record:
    needs: tests
    if: ${{ !cancelled() }}
    runs-on: ubuntu-latest
    permissions:
      contents: read
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0
          persist-credentials: false
      - uses: actions/download-artifact@v4
        with:
          pattern: junit-*-${{ github.run_attempt }}
          merge-multiple: true
          path: junit
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - name: Install doodlebug
        run: python -m pip install "$DOODLEBUG_SPEC"
      - name: Record
        env:
          PR_NUMBER: ${{ github.event.pull_request.number }}
          RUN_ID: ${{ github.run_id }}
          RUN_ATTEMPT: ${{ github.run_attempt }}
          RUN_URL: ${{ github.server_url }}/${{ github.repository }}/actions/runs/${{ github.run_id }}
          HEAD_SHA: ${{ github.event.pull_request.head.sha }}
          MERGE_SHA: ${{ github.sha }}
          BASE_REF: ${{ github.base_ref }}
        run: |
          shopt -s nullglob
          files=(junit/*.xml)
          if [ "${#files[@]}" -eq 0 ]; then
            echo "no JUnit files were downloaded; nothing to record"
            exit 0
          fi
          dbug record "${files[@]}" \
            --key "pr:$PR_NUMBER" \
            --run-id "$RUN_ID" \
            --attempt "$RUN_ATTEMPT" \
            --url "$RUN_URL" \
            --commit "$HEAD_SHA" \
            --tested-commit "$MERGE_SHA" \
            --target "$BASE_REF"
          # --target is explicit, so it wins over [results] target and over origin/HEAD
          # (which a shallow or detached CI checkout may not have).
          # CI sets CI=true, so the record's run.label is "ci" without a flag; --label overrides it
      - uses: actions/upload-artifact@v4
        if: ${{ !cancelled() }}
        with:
          name: record-${{ github.run_attempt }}
          path: .doodlebug/results/
          include-hidden-files: true
          if-no-files-found: ignore
          retention-days: 7
```

Notes on the example:

- `record` runs once, with every JUnit file of every shard. Sharded jobs pass all their files.
- The upload step still runs when the tests failed (`if: ${{ !cancelled() }}`), and so does the
  record job (`needs:` plus the same condition): a failed test job is the case that matters.
- `fetch-depth: 0` makes both commits resolvable in the default merge checkout: `HEAD_SHA` is
  the merge commit's second parent, `MERGE_SHA` is the merge commit. `--commit` is the pull
  request head, the commit the record is about; `--tested-commit` is the merge commit the tests
  ran on. `record` reads git offline and never fetches.
- `include-hidden-files: true` is needed to upload `.doodlebug/results/`, a hidden path. It
  needs `actions/upload-artifact` v4.4 or later. If you set `[results] dir` to a visible
  directory, drop it.
- A green run is recorded too: the file lists what ran, and no entries. Only input with no test
  cases writes nothing (`"written": false`).
- **The state and the change.** There is no working tree to read in this job: `--commit` names
  the pull request head, which is not the checked-out merge commit, so `record` takes that
  commit's tree as the fingerprint (`state.captured: "commit"`, not dirty) and stores the diff
  `base..commit`, where the base is the merge base with the target (`--target`, else
  `[results] target`, else `origin/HEAD`'s branch; the recipe passes `--target`, which wins;
  `fetch-depth: 0` makes it
  resolvable; without a base the change is empty and a note says so). It also writes the diff to
  `<results dir>/changes/<sha256>.diff`, at most 64 KB, with the privacy rules in
  [interface.md](interface.md) (a deny list, a size limit and a secret scan; a withheld file is
  counted, never named). The `include-hidden-files` upload above carries `changes/` too. If the
  job had `--commit` omitted (or HEAD), `record` would fingerprint the checkout, including
  untracked files the job created: keep run output outside the repository, or pass the JUnit
  files (they are left out of the state by name). `[results] diff = false` turns the diff off.
- Artifacts expire after `retention-days`.

## 4. (a) The agent commits (the default)

The record job above uploads the record directory (or, if you prefer, only the JUnit). The coding
agent that opened the pull request:

1. finds the run: `gh run list --branch BRANCH` (or `--commit SHA`), then downloads it:
   `gh run download RUN_ID --pattern 'record-*'` (or `--pattern 'junit-*'` if only JUnit was
   uploaded);
2. runs `dbug record junit/*.xml --key pr:N --run-id RUN_ID ...` if only JUnit was uploaded;
3. triages each entry: `dbug tag .doodlebug/results/FILE.json TEST --as real|flaky|broken_base|infra
   --reason "one line"`;
4. commits the files with its next push: `git add -- '.doodlebug/results/*.json'
   '.doodlebug/results/changes/*.diff'` (with `-f` only if you have chosen to ignore the path).

A local run can capture the tested state before the tests run, so a red-first test that is not
committed yet maps and counts as `new`: `dbug begin --out-state "$(mktemp)"` before, then
`dbug record junit.xml --state THE_FILE` after (one state file per run, outside the repository).

A diff is stored only for a run with a failure: a green run's record has its state and fingerprint
but no `change` and no file in `changes/`. A rerun of the same state only confirms a flake when
the record knows every file ran whole: add `--complete` to `dbug record` when the rerun was not
filtered (no `-k`, `-m` or node ids); without it a rerun's passes are not counted as evidence.

No write token is needed by CI, forks work, and a pushed head keeps its checks. A squash merge
brings the record into `main`. Record, then tag, in sequence: two writers on one file are
last-writer-wins.

## 5. (b) CI commits

For projects that want no agent step. Costs, stated plainly:

- a head pushed by the workflow has **no checks** if branch protection requires them on the
  head (the token's push starts no workflow run);
- it cannot push to **fork** pull requests (their token is read-only whatever `permissions:`
  says);
- the commit adds one more commit to every pull request.

Record and commit in separate jobs, so the write token is never in the job that parses JUnit.
The record job above uploads the record (as `record-<attempt>`); this job downloads it, checks
out the pull request branch and pushes the record file:

```yaml
  commit-record:
    needs: record
    if: ${{ !cancelled() && github.event.pull_request.head.repo.full_name == github.repository }}
    runs-on: ubuntu-latest
    permissions:
      contents: write
    concurrency:
      group: record-pr-${{ github.event.pull_request.number }}
      cancel-in-progress: false
    steps:
      - uses: actions/download-artifact@v4
        with:
          name: record-${{ github.run_attempt }}
          path: new-records
      - uses: actions/checkout@v4
        with:
          path: pr-branch
          ref: ${{ github.head_ref }}
      - name: Commit the record
        env:
          HEAD_REF: ${{ github.head_ref }}
        run: |
          cd pr-branch
          mkdir -p .doodlebug/results/changes
          cp ../new-records/*.json .doodlebug/results/ || { echo "no record to commit"; exit 0; }
          cp ../new-records/changes/*.diff .doodlebug/results/changes/ 2>/dev/null || true
          git config user.name "github-actions[bot]"
          git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
          git add -- '.doodlebug/results/*.json' '.doodlebug/results/changes/*.diff'
          git diff --cached --quiet && { echo "record unchanged"; exit 0; }
          git commit -m "Record test results"
          for attempt in 1 2 3; do
            if git push origin "HEAD:refs/heads/$HEAD_REF"; then exit 0; fi
            git fetch origin "$HEAD_REF"
            git rebase "origin/$HEAD_REF"
          done
          echo "could not push the record after 3 tries"
          exit 1
```

- The job's `if:` keeps it to pull requests from the same repository; a fork's pull request is
  skipped.
- Only `*.json` and `changes/*.diff` under the results directory are added. The `record` job's checkout used
  `persist-credentials: false`; this job needs the credentials to push, and it runs nothing that
  parses JUnit.
- The `concurrency` group serialises pushes for one pull request; fetch, rebase and push are
  tried up to 3 times when the head moved.
- Both jobs belong to one workflow in this example; the `record-<attempt>` artifact is the
  hand-off between them. `actions/download-artifact` and `upload-artifact` need no extra
  permission within the same run.

## 6. Re-runs

A re-run keeps the run id and raises `github.run_attempt`: pass it as `--attempt`. Attempts are
merged into the same record file: a test that failed in attempt 1 and passed in attempt 2 reads
`failed`, `passed`, which is what makes a `flaky` tag **verified** (its attempts hold both a
failure and a pass, in any order). Rules:

- attempts must be recorded in order; an attempt number already recorded with the same input is
  a no-op, with different input an error;
- `record` merges into a file that exists in the checkout. A re-run on a fresh checkout that
  does not hold the earlier file writes a file whose first attempt is the new one;
- a repeated record job (the same JUnit files) is a no-op, so retrying it is safe.

## 7. Failures on `main`

Whether `main` runs the full suite is your choice. When a test fails there, the fix goes through
a branch. On that branch the agent records `main`'s JUnit under the fix pull request's key, then
tags it with the commit that broke it:

```bash
dbug record junit/*.xml --key pr:FIX_PR --run-id MAIN_RUN_ID \
  --commit MAIN_COMMIT --tested-commit MAIN_COMMIT --target main
dbug tag .doodlebug/results/pr-FIX_PR-MAIN_RUN_ID.json path/to/test --as real --broken-by BREAKING_COMMIT
```

`--commit` and `--tested-commit` are both the `main` commit that was tested; the commit must be
available locally (the fix branch forks from it). `--broken-by` takes the full 40 or 64 hex
characters; the commit need not be local. doodlebug records it and does not find it.

## 8. Linking a record to its squash commit

The record is committed in the pull request's branch, so it arrives in `main` with the squash
commit. To find that commit:

```bash
git log --diff-filter=A --format='%H %s' -- .doodlebug/results/pr-7-123456.json
```

The first-parent commit that added the file is the squash commit; its subject usually ends with
`(#N)`, the pull request number, which is also in the file's `key`. The record's `commit` is the
pull request head, which GitHub keeps reachable at `refs/pull/N/head` after the merge, so
`git fetch origin refs/pull/N/head` recovers it.

## 9. Label leakage

A record holds labels: which tests failed and why. When you build training data or a benchmark
from a merged change's diff, exclude `.doodlebug/results/` (and `[results] dir`) from that diff,
or the labels leak into the input.

## 10. Known limits

- No failure messages or output are recorded; a record holds identities, outcomes, durations
  and one-line reasons.
- At most 500 entries per record; more are counted (`truncated`) and a note says so.
- A run with no test cases in its input writes nothing; a green run is recorded.
- The same test in two Playwright projects is one identity.
- A flake is verified only by an attempt within one run (its attempts hold both a failure and a pass). Another CI run
  of the same pull request cannot verify it.
- Parametrised cases that share an identity are indistinguishable from retries.
