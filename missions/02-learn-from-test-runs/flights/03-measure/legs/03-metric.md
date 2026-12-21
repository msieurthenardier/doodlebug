# Leg: metric

**Status**: completed
**Flight**: [Measure](../flight.md)

## Objective
The pure scoring half of `dbug measure`. Given ranks per case, compute these:
- recall@k and hit@k per label group, with the random expectation;
- per-key rows;
- the key bootstrap with `MIN_KEYS`;
- paired differences;
- the time split;
- the verdict.

Every definition is a constant in `measure.py`, pinned by a test, before any real data is
scored (flight DD5 and DD7). Nothing here ranks, reads a repository or loads a model. Leg
`rank-and-report` feeds it real ranks.

## Context
- **The design:** flight DD5 (the metric, intervals, paired differences) and DD7 (the split,
  the verdict). Read both.
- **The inputs are leg 1's cases.** `Case` carries `key_text`, `created` and `labels` (with
  their groups). Leg 2's `Queries` decides which query scores a case. This leg defines the
  ranked input as its own small type, so it can be tested without either.
- **The budgets** follow `config.Budget.resolve`: a fraction gives `min(n, max(1, ceil(n × p /
  100)))`, and a count gives `min(k, n)`. The research metric
  (`docs/research_notes/Real CI failures/aggregate.py`) uses the same `ceil` with a floor of 1.
- **No `numpy`** (CLAUDE.md). The bootstrap uses `random.Random(SEED)`.

## Inputs
- `src/doodlebug/measure.py` (legs 1 and 2) and `src/doodlebug/config.py` (`Budget`).
- `tests/test_measure.py`.

## Outputs
- Constants and pure functions in `measure.py`: `Ranked`, `budgets`, `rank_budget`,
  `case_scores`, `group_summary`, `per_key`, `bootstrap`, `paired`, `split` and `verdict`.
- Tests in `tests/test_measure.py`.

## Acceptance Criteria
- [ ] **AC1, the constants.** These are module constants, each with a comment naming the flight
  DD:
  - `BUDGET_PCTS = (1, 5, 10, 25)` and `BUDGET_COUNTS = (10, 25)`;
  - `RANK_FLOOR = 25` and `RANK_PCT = 25`;
  - `RESAMPLES = 2000`, `CONFIDENCE = 0.95` and `SEED = 20261220`;
  - `MIN_KEYS = 8`;
  - `EVAL_SHARE = (1, 3)`, a fraction kept exact;
  - `VERDICT_EVAL_CASES = 20`, `VERDICT_EVAL_KEYS = 5` and `VERDICT_TRAIN_LABELS = 20`.

  One test asserts every value. A change to any of them must fail that test.
- [ ] **AC2, the ranked input.** `Ranked` (frozen) holds:
  - `case_id`: (`key_text`, `state`);
  - `key_text` and `created`;
  - `suite`: the ranked suite's size, N;
  - `labels`: a tuple of (`id`, `group`, `rank`, `unrankable`).
    - `rank` is the 1-based position, or None when the label was not returned. It then counts as
      greater than every *k*.
    - `unrankable` is None, `"absent at tree"` or `"outside scope"`. An unrankable label has
      `rank` None.
- [ ] **AC3, the budgets.**
  - `budgets(n)` returns, in a fixed order, `("1%", k)`, `("5%", k)`, `("10%", k)`, `("25%",
    k)`, `("@10", k)` and `("@25", k)`. Each *k* comes from `config.Budget(...).resolve(n)`, so
    *k* is at most `n`.
  - `rank_budget(n) = min(n, max(RANK_FLOOR, ceil(n × RANK_PCT / 100)))`: the result size leg
    `rank-and-report` asks for. It is at least every *k* above.
  - **All six budgets are always present** in every result, a stable shape for Flight 4.
  - **Where budgets coincide,** the metric adds a note rather than dropping one. For example,
    "N = 25: 1% and 5% are both 1 test". The same goes for a count capped at *n*: "N = 20: @25
    is capped at 20". The HTML (leg `html-docs-release`) may merge the coinciding columns.
- [ ] **AC4, a case's scores.** `case_scores(ranked, group=None)` returns, per budget name:
  - `recall`: the share of the case's **rankable** labels (in `group`, or all) with `rank ≤
    k`;
  - `hit`: 1 if any of those labels has `rank ≤ k`, else 0;
  - `random_recall`: `k / n`;
  - `random_hit`: `1 − C(n − m, k) / C(n, k)`, with `m` the number of rankable labels.

  When the case has no rankable label in that group it returns None and is not scored. Its
  unrankable labels are counted by reason.
- [ ] **AC5, a group's summary.** `group_summary(rankeds, group)` returns:
  - `cases` and `keys` (scored);
  - `labels` (rankable);
  - `unrankable` by reason;
  - per budget, the mean `recall`, `hit`, `random_recall` and `random_hit` over the scored
    cases.

  It covers `group` in `("new", "existing", "unknown", None)`, where None means all.
- [ ] **AC6, per-key rows.** `per_key(rankeds, group)` gives one row per key: `key_text`, its
  earliest and latest `created`, its scored cases, and its mean `recall` and `hit` per budget.
  Rows are sorted by earliest `created`.
- [ ] **AC7, the bootstrap.** `bootstrap(rankeds, group, statistic)` works as follows.
  - When fewer than `MIN_KEYS` keys have a scored case, it returns `{"computed": False,
    "keys": n}`.
  - Otherwise it resamples keys with replacement `RESAMPLES` times, using
    `random.Random(SEED)`. Each resample takes all of each drawn key's scored cases. It returns
    the 2.5th and 97.5th percentiles (nearest-rank, stated in the docstring) of the
    statistic's mean over the pooled cases, per budget, as `{"computed": True, "keys": n,
    "low": {...}, "high": {...}}`.
  - The same seed and input always give the same output, and a test pins this.
- [ ] **AC8, paired differences.** `paired(a, b, group)` compares two lists of `Ranked`, for
  example stock and keyword, or diff and paths.
  - It pairs cases by `case_id` and keeps only cases scored in both.
  - Per budget, it reports `pairs`, `keys`, the mean of `a − b` for `recall` and `hit`, and a
    bootstrap of that mean. The bootstrap uses the same key resamples and seed, and the same
    `MIN_KEYS` rule.
- [ ] **AC9, the split** (DD7). `split(cases)` takes leg 1's `Case`s.
  1. It orders keys by their earliest `created`, with ties broken by `key_text`.
  2. Starting from the newest, it moves whole keys to the eval side until the eval side holds
     at least `ceil(total × 1/3)` cases. The train side is the rest.

  It returns each side's `keys` (with each key's date range), `cases`, `labels` (the count of
  case labels) and its date range.
  - **A single key:** all of it is on the eval side, and the train side is empty.
  - **No cases:** both sides are empty.
  - A key never appears on both sides, and a test pins this.
- [ ] **AC10, the verdict** (DD7). `verdict(split)` returns `"supported"` when every one of
  these holds:
  - eval `cases ≥ 20`;
  - eval `keys ≥ 5`;
  - train `labels ≥ 20`.

  Otherwise it returns `"small"`, with `missing`, a list naming each minimum that is short and
  by how much, for example "eval side: 3 keys of the 5 needed".
- [ ] **AC11, purity.** None of these functions reads a file, runs git, imports `engine`, or
  uses `numpy`. The layering test still passes.
- [ ] **AC12, the checks.** `uv run pytest -m "not slow"` and ruff check and format pass.

## Edge Cases
- **A suite of 1 test:** every *k* is 1, and the notes say the budgets coincide.
- **A case whose only label is unrankable:** it is not scored, and it is counted under that
  reason.
- **A case with labels in two groups:** it is scored in each group over that group's labels, and
  once under "all" over every label.
- **Two cases on one key:** the bootstrap draws them together, always.
- **`k` equal to `n`:** recall is 1 for every rankable label returned, and `random_hit` is 1.
- **A paired comparison with no pairs:** `pairs = 0`, and the means are None.

## Verification Steps
- `uv run pytest tests/test_measure.py -x`, with a timeout. Every AC has hand-built `Ranked`
  lists and hand-computed expected values. For example, ranks [1, 7, None] in a suite of 25
  give @10 recall 2/3, hit 1, `random_recall` 10/25, and `random_hit` 1 − C(22,10)/C(25,10).
- The whole quick suite and lint.
- **No real-data run in this leg.** Leg `rank-and-report` produces the first real numbers, after
  these constants are pinned. That ordering is checkpoint 1 in the flight.

## Implementation Guidance
1. The constants and their pinning test (AC1), first.
2. `Ranked`, `budgets` and `rank_budget`.
3. `case_scores`, then `group_summary` and `per_key`.
4. `bootstrap`, then `paired`.
5. `split` and `verdict`.
6. Tests, the quick suite and lint. Log in the flight log, including the note that the
   constants were pinned before any real data was scored.

## Citation Audit
Citations are by symbol (`config.Budget.resolve`, and `aggregate.py`'s `kof`). They were checked
against `main` at `dd4cbca` on 2026-12-20. The leg 1 and 2 symbols are as specified in their
legs.

---

## Post-Completion
Completion steps are Flight Control protocol, driven by the execution workflow.
