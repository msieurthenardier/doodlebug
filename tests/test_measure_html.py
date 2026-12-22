"""The ``--html`` page (``doodlebug.measure_html``): a pure function of the report."""

import html as html_mod
import re

from doodlebug import measure, measure_html


def _budget_block(n, recall=0.5):
    return {
        b: {"recall": recall, "hit": recall, "random_recall": 0.1, "random_hit": 0.1}
        for b, _ in measure.budgets(n)
    }


def _boot(computed, keys=2):
    if not computed:
        return {"computed": False, "keys": keys}
    names = [b for b, _ in measure.budgets(10)]
    return {
        "computed": True,
        "keys": keys,
        "low": dict.fromkeys(names, 0.1),
        "high": dict.fromkeys(names, 0.9),
    }


def _ranker(n, computed=False):
    out = {}
    for g in measure.GROUP_NAMES:
        e = {
            "summary": {
                "cases": 3 if g == "all" else 0,
                "keys": 2 if g == "all" else 0,
                "labels": 3,
                "unrankable": {},
                "budgets": _budget_block(n),
            },
            "bootstrap": {"recall": _boot(computed), "hit": _boot(computed)},
        }
        if not computed:
            e["per_key"] = [
                {
                    "key_text": "<k>",
                    "first": "2026-01-01T00:00:00Z",
                    "last": "2026-01-02T00:00:00Z",
                    "cases": 2,
                    "budgets": {b: {"recall": 0.5, "hit": 1.0} for b, _ in measure.budgets(n)},
                }
            ]
        out[g] = e
    return {"primary": out, "diff": out, "paths": out}


def _paired_block(computed=False):
    names = [b for b, _ in measure.budgets(10)]
    d = {
        "pairs": 3,
        "keys": 2,
        "recall": dict.fromkeys(names, 0.1),
        "hit": dict.fromkeys(names, 0.0),
        "bootstrap": {"recall": _boot(computed), "hit": _boot(computed)},
    }
    return {g: d for g in measure.GROUP_NAMES}


def _case(suite, cid="tests/<script>x</script>.py"):
    return {
        "key_text": '{"pr":1}',
        "state": "s",
        "created": "2026-01-01T00:00:00Z",
        "tree": "a" * 40,
        "tree_from": "commit",
        "against": "head",
        "labels": [
            {
                "id": cid,
                "group": "new",
                "ranks": {"stock": {"diff": 2}, "keyword": {"diff": None}},
                "unrankable": None,
            },
            {"id": "t/gone.py", "group": "existing", "ranks": {}, "unrankable": "absent at tree"},
        ],
        "query_source": "diff",
        "paths_rescue": False,
        "no_query": {"diff": None, "paths": None},
        "suite": suite,
        "excluded_from_stock": {"paths": {"reason": "no vectors", "notes": []}},
        "pieces": 16,
        "at_cap": True,
        "coverage": {"content_share": 0.5},
    }


def fake_report(n=100, keyword_only=False, computed=False):
    cov = {
        "cases": 3,
        "content_share_mean": 0.5,
        "content_share_mean_diff_cases": 0.9,
        "source_present": {"yes": 1, "no": 1, "unknown": 1},
        "over_budget": 0,
        "unparsed": 0,
        "unlisted": 1,
        "labels_in_change": 2,
        "pieces": {"queries": 2, "mean": 8.0, "max": 16},
        "at_cap": 1,
    }
    side = {
        "keys": [
            {
                "key_text": '{"pr":1}',
                "first": "2026-01-01T00:00:00Z",
                "last": "2026-01-02T00:00:00Z",
                "cases": 3,
            }
        ],
        "cases": 3,
        "labels": 3,
        "first": "2026-01-01T00:00:00Z",
        "last": "2026-01-02T00:00:00Z",
    }
    rankers = {"keyword": _ranker(n, computed)}
    paired = {"diff_minus_paths": {"ranker": "keyword", **_paired_block(computed)}}
    if not keyword_only:
        rankers["stock"] = _ranker(n, computed)
        paired["stock_minus_keyword"] = _paired_block(computed)
    report = {
        "schema": "doodlebug.measure/1",
        "verdict": {"verdict": "small", "missing": ["eval side: 5 cases of the 20 needed"]},
        "split": {"train": side, "eval": side},
        "rankers": rankers,
        "paired": paired,
        "coverage": {g: cov for g in measure.GROUP_NAMES},
        "counts": {
            "cases": 3, "cases_total": 3, "scored": 3, "ranked_unscored": 0,
            "no_query": {"no changed files": 2}, "unrankable": {"absent at tree": 1},
            "excluded_from_stock": {"no vectors": 1}, "keyword_failed": {},
            "skipped_no_tree": 0, "skipped_tree_error": 0, "skipped_empty_tree": 0,
            "unparsed": 0, "no_query_mismatch": {"diff": 0, "paths": 0}, "paths_rescue": 1,
        },
        "trees": [{"tree": "a" * 40, "cases": 3, "tests_in_scope": n}],
        "cases": [_case(n)],
        "notes": ["a <note> & more"],
        "run": {"seconds": 1.5, "searches": 4, "model_loads": 0, "scope": "default",
                "effective_scope": "expensive", "keyword_only": keyword_only},
    }  # fmt: skip
    if not keyword_only:
        report["fused_share"] = 0.5
    return report


def _page(report=None, **kw):
    return measure_html.render_html(
        report or fake_report(**kw), project="proj", generated="2026-01-01"
    )


def test_the_page_has_every_section_and_is_self_contained():
    page = _page()
    assert page.startswith("<!DOCTYPE html>")
    for text in (
        "Verdict", "Not enough data yet to compare rankers.",
        "3 scored cases from 1 change (branches or PRs)",
        "Evaluation set: 3 cases of the 20 needed",
        "Training set: 3 failing tests of the 20 needed",
        "Failing tests: new", "random expectation", "Paired differences", "Stock minus keyword",
        "The split", "What the queries could see", "Cases", "Notes", "proj", "2026-01-01",
        "fused share", "model loads", "no changed files", "absent at tree", "not returned",
        "at cap", "stock excluded", "1.50 seconds".replace("1.50", "1.5"),
    ):  # fmt: skip
        assert text in page, text
    assert "<script" not in page and "http" not in page and "<img" not in page
    assert "<p>none</p>" in page  # an empty label group


def test_the_page_escapes_every_report_value():
    page = _page()
    assert "<script>x</script>" not in page
    assert html_mod.escape("tests/<script>x</script>.py") in page
    assert "a &lt;note&gt; &amp; more" in page
    assert "&lt;k&gt;" in page


def test_the_page_merges_budgets_that_coincide_and_otherwise_notes_them():
    big = _page(n=1000)
    assert "1% (top 1% of suite) / 5%" not in big and "@10 (top 10 tests) / @25" not in big
    assert "capped" not in big
    small = _page(n=10)  # 1%, 5% and 10% are all 1 test; @10 and @25 are 10
    assert "1% (top 1% of suite) / 5% (top 5% of suite) / 10%" in small
    assert "@10 (top 10 tests) / @25 (top 25 tests)" in small
    assert "same number of tests" in small
    # a second scored tree whose k differs un-merges the columns, and the notes appear
    r = fake_report(n=10)
    r["cases"].append(_case(100))
    r["trees"].append({"tree": "b" * 40, "cases": 1, "tests_in_scope": 100})
    page = _page(r)
    assert "1% (top 1% of suite) / 5%" not in page and "same number of tests" not in page
    assert "N = 10:" in page


def test_the_page_states_intervals_and_unscored_groups():
    page = _page()
    assert (
        f"95% bootstrap confidence interval not computed. It needs at least {measure.MIN_KEYS} "
        "changes, and there are 2 changes here. Per-change results are below."
    ) in page
    assert "&lt;k&gt;" in page
    page = _page(computed=True)
    assert "95% bootstrap CI: low\u2013high" in page and "not computed" not in page


def test_the_page_defines_its_terms_and_headers():
    page = _page(n=1000)
    dl = page[page.index("<dl") : page.index("</dl>")]
    terms = (
        "Ranker", "stock", "keyword", "Random expectation (baseline)", "@k (top k)",
        "Recall@k", "Hit@k", "Label", "Primary query", "95% bootstrap confidence interval",
        "Training set / evaluation set",
    )  # fmt: skip
    for term in terms:
        assert f"<dt>{term}</dt>" in dl, term
    assert "on this page&#x27;s suite of 1000 tests, 5% is the first 50" in dl
    assert "<th>@25 (top 25 tests)</th>" in page and "<th>5% (top 5% of suite)</th>" in page
    assert "<th>ranker</th>" in page


def test_the_page_under_keyword_only_has_no_stock_row():
    page = _page(keyword_only=True)
    assert "--keyword-only" in page and "Stock minus keyword" not in page
    assert "<td>stock</td>" not in page and "<td>keyword</td>" in page
    assert "not run" in page


def test_the_page_renders_a_report_with_no_scored_cases():
    r = fake_report()
    r["cases"] = []
    r["counts"]["scored"] = 0
    r["trees"] = []
    page = _page(r)
    assert "0 scored cases from 0 changes" in page and "Failing tests: all" in page


def test_the_page_renders_a_supported_verdict():
    r = fake_report()
    r["verdict"] = {"verdict": "supported", "missing": []}
    page = _page(r)
    assert "Enough data to compare rankers." in page and "Still short" not in page
    assert "Records are split by date, whole changes only" in page


def test_the_page_states_the_rule_and_the_new_lead():
    page = _page()
    assert "Not enough data yet to compare rankers." in page
    assert (
        "A comparison needs at least 20 cases from at least 5 changes in the evaluation set, "
        "and at least 20 failing tests (labels) in the training set." in page
    )
    assert (
        "Tests ranked: the default scope, the expensive tests only (`--all` ranks every test)."
        in page
    )
    r = fake_report()
    r["run"]["scope"] = "all"
    assert "Tests ranked: all tests (`--all`)." in _page(r)
    r = fake_report()
    r["run"]["effective_scope"] = "all"
    assert "Tests ranked: all tests (the config marks none expensive)." in _page(r)


def test_the_atk_example_uses_the_reports_own_suite_size():
    r = fake_report(n=25)
    r["trees"].append({"tree": "b" * 40, "cases": 1, "tests_in_scope": 10})
    page = _page(r)
    assert "on this page&#x27;s suite of 25 tests, 5% is the first 2)" in page
    r["trees"] = []
    page = _page(r)
    assert "on this page's suite" not in page and "25%) or a fixed count" in page


def test_the_page_uses_the_singular_and_plain_terms():
    page = _page()
    assert "Evaluation set: 1 change of the 5 needed" in page
    assert "pr: 1" in page
    text = re.sub(r"<dl.*?</dl>", " ", page, flags=re.S)
    text = re.sub(r"<[^>]*>", " ", text).replace("failing tests (labels)", "failing tests")
    assert not re.search(r"\b(keys?|labels?|eval side|train side)\b", text, re.I)


def _with_trained(n=100):
    rep = fake_report(n)
    rep["rankers"]["trained"] = _ranker(n)
    rep["paired"]["trained_minus_stock"] = _paired_block()
    rep["counts"]["excluded_from_trained"] = {"error": 1}
    rep["fused_share_trained"] = 1.0
    rep["cases"][0]["excluded_from_trained"] = {"diff": {"reason": "error", "notes": []}}
    rep["run"]["model"] = {
        "repo": "local/" + "b" * 40,
        "revision": "abcdef0123" + "0" * 54,
        "meta": {"side": "compare", "examples": {"new": 4, "existing": 6}},
    }
    return rep


def test_the_page_takes_its_rankers_from_the_report():
    plain = _page()
    for gone in ("<dt>trained</dt>", "trained excluded", "Trained minus stock", "<td>trained</td>"):
        assert gone not in plain
    assert "compares two rankers" in plain
    page = _page(_with_trained())
    assert "compares three rankers" in page
    assert "<dt>trained</dt>" in page
    assert "trained on the train side&#x27;s records only" in page
    assert "model abcdef01" in page and "existing: 6, new: 4 examples" in page
    assert "Trained minus stock" in page
    assert "<th>trained excluded</th>" in page and "excluded from trained, by reason" in page
    assert "fused share of trained searches" in page
    assert "<td>trained</td>" in page


# --- the Training section and the trained definition (flight 4, leg 3) ---------------------------
def _training():
    ex = {"total": 3, "new": 1, "existing": 2}
    return {
        "examples": {
            "all": ex,
            "train": ex,
            "eval": {"total": 1, "new": 0, "existing": 1},
            "skipped": {"no query": 2},
            "minimum": 20,
        },
        "minimum": 20,
        "compare": "abcd1234",
        "shipped": "3 of 20 examples",
        "overlap": 1,
        "cost": {
            "device": "cpu",
            "seconds": {"compare_fit": 1.5, "shipped_fit": 0, "total": 9},
            "peak_memory": {"compare": {"bytes": 2_000_000_000, "kind": "cpu"}, "shipped": None},
            "steps": {"compare": 4, "shipped": None},
        },
        "comparison_valid": True,
    }


def test_a_page_without_training_is_unchanged_and_with_it_has_the_section():
    rep = _with_trained()
    plain = measure_html.render_html(rep, project="p", generated="g")
    assert plain == measure_html.render_html(rep, project="p", generated="g", training=None)
    assert "Training</h2>" not in plain
    page = measure_html.render_html(rep, project="p", generated="g", training=_training())
    assert page.index("<h2>Training</h2>") < page.index("<h2>Verdict</h2>")
    for word in ("<dt>example</dt>", "<dt>comparison model</dt>", "<dt>shipped model</dt>"):
        assert word in page
    assert "3 of 20 examples" in page and "abcd1234" in page and "2.00 GB" in page
    bad = _training() | {"comparison_valid": False}
    assert "This comparison is not valid" in measure_html.render_html(
        rep, project="p", generated="g", training=bad
    )


def test_the_trained_definition_follows_the_models_side():
    def text(meta):
        rep = _with_trained()
        rep["run"]["model"]["meta"] = meta
        return measure_html._trained_def(rep)

    assert "train side's records only" in text({"side": "compare"})
    assert "trained on every record, including the cases scored here" in text({"side": "shipped"})
    assert "every record" in text({"sides": ["compare", "shipped"]})
    assert "train side" not in text({}) and "every record" not in text({})
