import math
from collections import Counter

import pytest

from doodlebug import keyword, versions
from doodlebug.cache import Cache


def idf(n, df):
    return math.log(1 + (n - df + 0.5) / (df + 0.5))


def bm(tf, dl, avg, k1=1.2, b=0.75):
    return tf * (k1 + 1) / (tf + k1 * (1 - b + b * dl / avg))


def test_count_terms_identifiers_literals_and_binary():
    text = "def check_total(x):\r\n    return 'Welcome back'  # for const\r\n" + "z" * 2100 + "\n"
    c = keyword.count_terms(keyword.normalize(text.encode()))
    assert c["check_total"] == 1 and c["L:Welcome back"] == 1
    assert c["Welcome"] == 1  # an identifier inside a literal counts too
    assert "const" not in c and not any(len(t) > 1000 for t in c)  # keywords, long lines skipped
    assert keyword.normalize(b"ab\0cd") is None and keyword.count_terms(None) == Counter()


def test_bm25_matches_the_formula_with_multiset_members():
    cache = Cache.open()
    cache.store(
        [
            ("b1", Counter(alpha=2, beta=1)),
            ("b2", Counter(alpha=1)),
            ("b3", Counter(gamma=3)),
            ("b0", Counter()),
        ]
    )
    # d1 has the same blob twice: it counts twice. d3 only has an empty blob: length 1.
    docs = [("b1",), ("b2", "b2"), ("b3",), ("b0",)]
    scores, contrib = keyword.bm25(cache, docs, ["alpha", "gamma", "missing"])
    n, lens = 4, [3, 2, 3, 1]
    avg = sum(lens) / n
    assert scores[0] == pytest.approx(idf(n, 2) * bm(2, 3, avg), rel=1e-9)
    assert scores[1] == pytest.approx(
        idf(n, 2) * bm(2, 2, avg), rel=1e-9
    )  # tf summed as a multiset
    assert scores[2] == pytest.approx(idf(n, 1) * bm(3, 3, avg), rel=1e-9)
    assert scores[3] == 0.0 and contrib[2][0][0] == "gamma"
    cache.close()


def test_df_counts_distinct_documents_and_identical_contents_tie():
    cache = Cache.open()
    cache.store([("same", Counter(alpha=1)), ("other", Counter(beta=1))])
    scores, _ = keyword.bm25(cache, [("same",), ("other",)], ["alpha"])
    assert scores[0] > 0 == scores[1]
    cache.close()


def test_tokenizer_version_changes_the_key(monkeypatch):
    cache = Cache.open()
    cache.store([("b1", Counter(alpha=1))])
    assert cache.have(["b1"]) == {"b1"}
    monkeypatch.setattr(versions, "TOKENIZER_VERSION", 2)
    assert cache.have(["b1"]) == set()
    cache.close()


def test_average_ranks_share_the_mean_and_ties_break_by_id():
    assert keyword.average_ranks([3.0, 1.0, 3.0, 2.0]) == [1.5, 4.0, 1.5, 3.0]
    ids = ["b", "a", "c"]
    assert keyword.fuse([0, 0, 0], [0, 0, 0], ids)[1] == [2, 1, 3]  # all tied: by id
    sp, final = keyword.fuse([0, 0, 0], [0.5, 0, 0], ids)
    k = keyword.RRF_K
    assert sp[0] == pytest.approx(1 / (k + 2) + 1 / (k + 1))
    assert sp[1] == pytest.approx(1 / (k + 2) + 1 / (k + 2.5))  # tied S1 ranks share 2.5
    assert final == [1, 2, 3]


def test_path_scores_follow_p2():
    ids = [
        f"d{i}/{n}.py"
        for i, n in enumerate(
            [
                "cart_checkout",
                "cart_view",
                "login_form",
                "misc_one",
                "misc_two",
                "misc_three",
                "x_y",
                "etc",
                "more",
                "last",
            ]
        )
    ]
    ids += ["d1/login_extra.py", "d2/login_more.py"]
    n = len(ids)  # 12: "login" is in 3 paths (25%, dropped); "cart" in 2 (kept); "checkout" in 1
    scores, matched = keyword.path_scores(ids, ["cart", "checkout", "login", "src", "12345", "ab"])
    assert scores[0] == pytest.approx(math.log(n / 2) + math.log(n / 1))
    assert scores[1] == pytest.approx(math.log(n / 2)) and scores[2] == 0
    assert set(matched[0]) == {"cart", "checkout"}


DIFF = """diff --git a/src/app/cart.py b/src/app/cart.py
index 111..222 100644
--- a/src/app/cart.py
+++ b/src/app/cart.py
@@ -1,4 +1,4 @@
 def keep_me():
-    old_helper_name()
-- not a header, just a removed SQL comment
+    new_helper_name('literal text')
 tail
diff --git a/old/name.py b/new/name.py
similarity index 90%
rename from old/name.py
rename to new/name.py
--- a/old/name.py
+++ b/new/name.py
@@ -1 +1 @@
-renamed_before()
+renamed_after()
diff --git a/tests/test_x.py b/tests/test_x.py
--- a/tests/test_x.py
+++ b/tests/test_x.py
@@ -1 +1 @@
-test_only_line()
+test_only_line2()
diff --git a/docs/readme.md b/docs/readme.md
--- a/docs/readme.md
+++ b/docs/readme.md
@@ -1 +1 @@
-prose_words_here
+prose_words_there
"""


def test_parse_diff_is_hunk_aware_and_registers_both_paths():
    files = keyword.parse_diff(DIFF)
    assert files["src/app/cart.py"] == [
        "    old_helper_name()",
        "- not a header, just a removed SQL comment",
        "    new_helper_name('literal text')",
    ]
    assert {"old/name.py", "new/name.py"} <= set(files)
    assert keyword.parse_diff("--- x/one.py\n+++ y.py\n@@ -1 +1 @@\n-a\n+b\n").keys() == {
        "x/one.py",
        "y.py",
    }
    assert "plain/path.py" in keyword.parse_diff(
        "--- plain/path.py\n+++ plain/path.py\n@@ -1 +1 @@\n-a\n+b\n"
    )


def test_analyze_diff_uses_only_code_files_not_in_tests():
    q = keyword.analyze(DIFF, ["tests/test_x.py"])
    assert q.kind == "diff" and q.files == ["src/app/cart.py", "old/name.py", "new/name.py"]
    assert {"old_helper_name", "new_helper_name", "renamed_before"} <= q.idents
    assert (
        q.lits == {"literal text"}
        and "test_only_line" not in q.idents
        and "prose_words_here" not in q.idents
    )
    assert {"cart", "app", "name"} <= set(q.words)
    assert keyword.analyze(
        DIFF, ["src/app/cart.py", "old/name.py", "new/name.py"]
    ).no_query.startswith("the diff changes no code")
    assert "no file" in keyword.analyze("diff --git weird\n", []).no_query


def test_analyze_text():
    q = keyword.analyze("fix the CartCheckout flow, see 'Welcome back'", [])
    assert q.kind == "text" and q.idents >= {"CartCheckout"} and q.lits == {"Welcome back"}
    assert "cart" in q.words and q.no_query is None
    assert keyword.analyze("   ... the and\n", []).no_query == "the text has no usable words"


def test_best_passage_picks_the_line_with_most_terms_and_caps_text():
    text = "one\nalpha_term here\nalpha_term and beta_term\nfour\nfive\nsix"
    p = keyword.best_passage([("f.py", text)], {"alpha_term", "beta_term"}, set())
    assert (p["path"], p["start_line"], p["end_line"]) == ("f.py", 1, 5)
    assert keyword.best_passage([("f.py", "nothing")], {"alpha_term"}, set()) is None
    long = keyword.best_passage([("f.py", "alpha_term " + "x" * 500)], {"alpha_term"}, set())
    assert len(long["text"]) == 300
