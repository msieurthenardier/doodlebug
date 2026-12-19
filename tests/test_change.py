"""The stored change's fill, truncation and manifest (``doodlebug.change``): pure functions over
parsed diff sections, plus one git-backed check that truncated diffs still apply. Secret-shaped
strings are built by concatenation, never written out."""

from __future__ import annotations

import ast
import json
import os
import random
import subprocess
from pathlib import Path

import pytest

from doodlebug import change, runstate
from doodlebug.change import Entry, ManifestError, Unit
from tests.conftest import git as git_

HEX = "ab" * 32
PAD = "p" * 30


# --- builders ------------------------------------------------------------------------------------
def head(path, mode=""):
    top = f"diff --git a/{path} b/{path}\n{mode}"
    return top + f"index 1111111..2222222 100644\n--- a/{path}\n+++ b/{path}\n"


def hunk(old_start, new_start, ops, tail=""):
    """A hunk with correct counts; ``ops`` are full body lines (a marker starts with a backslash)"""
    body = [o for o in ops if not o.startswith("\\")]
    old = sum(not o.startswith("+") for o in body)
    new = sum(not o.startswith("-") for o in body)
    return "".join(
        [f"@@ -{old_start},{old} +{new_start},{new} @@{tail}\n", *[o + "\n" for o in ops]]
    )


def mod(path, *hunks):
    return head(path) + "".join(hunks)


def new_file(path, lines, marker=False):
    body = "".join(f"+{x}\n" for x in lines) + ("\\ No newline at end of file\n" if marker else "")
    return (
        f"diff --git a/{path} b/{path}\nnew file mode 100644\nindex 0000000..1111111\n"
        f"--- /dev/null\n+++ b/{path}\n@@ -0,0 +1,{len(lines)} @@\n{body}"
    )


def deletion(path, lines):
    body = "".join(f"-{x}\n" for x in lines)
    return (
        f"diff --git a/{path} b/{path}\ndeleted file mode 100644\nindex 1111111..0000000\n"
        f"--- a/{path}\n+++ /dev/null\n@@ -1,{len(lines)} +0,0 @@\n{body}"
    )


def unit(path, sections, status="M", kind="source", recency="uncommitted"):
    if isinstance(sections, str):
        sections = (sections,)
    return Unit(path, status, kind, recency, tuple(sections))


def new_unit(path, n, kind="source", recency="uncommitted", width=20):
    return unit(
        path,
        new_file(path, [f"{i:0{width}d}"[-width:] for i in range(n)]),
        "A",
        kind,
        recency,
    )


def indivisible_unit(path, n, kind="source", recency="uncommitted"):
    """Three context lines, ``n`` changed lines each way, three context lines."""
    ops = [" c1", " c2", " c3"]
    ops += [f"-old{i:04d}" for i in range(n)] + [f"+new{i:04d}" for i in range(n)]
    ops += [" d1", " d2", " d3"]
    return unit(path, mod(path, hunk(10, 10, ops)), "M", kind, recency)


def by_path(filled):
    """The kept bytes of each path in a fill's text."""
    out = {}
    if filled.text:
        parts = filled.text.split("diff --git ")[1:]
        for part in parts:
            path = part.split("\n", 1)[0].split(" b/", 1)[1]
            out[path] = out.get(path, 0) + len(("diff --git " + part).encode())
    return out


def kept(filled):
    return {e.path: e.kept for e in filled.entries}


def check_invariants(filled, units, cap, per_file):
    assert filled.bytes <= cap
    assert filled.files + filled.cut == len(list(units))
    assert filled.truncated <= filled.files
    assert all(b <= per_file for b in by_path(filled).values())


# --- AC1: kinds ----------------------------------------------------------------------------------
def test_kind_of_follows_the_rules():
    tests = {"tests/test_a.py", "spec/a.js"}
    assert change.kind_of("tests/test_a.py", tests) == "test"  # a source extension, still a test
    assert change.kind_of("src/app.py", tests) == "source"
    assert change.kind_of("web/Index.HTML", tests) == "source"
    for p in ("README.md", "data.json", "Makefile", "a/b/config.yaml", "x."):
        assert change.kind_of(p, tests) == "other", p
    assert change.kind_of(".bashrc", tests) == "other"  # a dotfile has no extension
    assert change.kind_of("pkg/.env.py", tests) == "source"
    assert change.kind_of("a.d/Makefile", tests) == "other"


def test_source_extensions_hold_the_required_list_and_exclude_prose_and_data():
    need = (
        ".py .pyi .js .mjs .cjs .jsx .ts .tsx .html .htm .css .scss .sass .less .vue .svelte "
        ".go .rs .java .kt .kts .scala .c .h .cc .cpp .cxx .hpp .hh .cs .rb .php .swift .m .mm "
        ".sql .sh .bash .zsh .ps1 .lua .pl .r .jl .ex .exs .erl .hs .ml .clj .dart .groovy .tf "
        ".proto .graphql .j2 .jinja .jinja2 .tmpl .tpl .hbs .mustache .ejs .erb"
    ).split()
    assert set(need) <= change.SOURCE_EXTS
    assert not {".md", ".json", ".yaml", ".yml", ".toml", ".txt", ".csv", ".xml", ".lock"} & (
        change.SOURCE_EXTS
    )
    assert all(e == e.lower() and e.startswith(".") for e in change.SOURCE_EXTS)


# --- AC2: line counts ----------------------------------------------------------------------------
def counts(u):
    p = change._parse_unit(u)
    return p.added, p.removed


def test_the_round_trip_of_a_parsed_section_is_byte_exact():
    text = mod("a.py", hunk(1, 1, [" a", "-b", "+c", " d\r"], " def f():"), hunk(20, 20, ["+x"]))
    sec = change._parse(text)
    rebuilt = sec.head + "".join(h.text() for h in sec.hunks)
    assert rebuilt == text and sec.kind == "mod"


def test_counts_use_the_hunk_header_not_the_line_prefix():
    # A removed line "-- x" renders as "--- x"; an added line "++ y" renders as "+++ y".
    text = mod(
        "a.sql",
        hunk(1, 1, [" keep", "--- x", "-- gone", "+++ y", "+ok", "\\ No newline at end of file"]),
    )
    assert counts(unit("a.sql", text)) == (2, 2)


def test_counts_over_all_sections_of_a_type_change():
    t = unit("l", (deletion("l", ["a", "b"]), new_file("l", ["x", "y", "z"])), "T")
    assert counts(t) == (3, 2)


def test_counts_for_binary_mode_only_and_empty_files():
    binary = (
        "diff --git a/b.bin b/b.bin\nindex 1..2 100644\nBinary files a/b.bin and b/b.bin differ\n"
    )
    assert counts(unit("b.bin", binary)) == (None, None)
    patch = "diff --git a/p.bin b/p.bin\nindex 1..2 100644\nGIT binary patch\nliteral 3\nKcmZ\n\n"
    assert counts(unit("p.bin", patch)) == (None, None)
    mode = "diff --git a/s b/s\nold mode 100644\nnew mode 100755\n"
    assert counts(unit("s", mode)) == (0, 0)
    empty = "diff --git a/e b/e\nnew file mode 100644\nindex 0000000..e69de29\n"
    assert counts(unit("e", empty, "A")) == (0, 0)


def test_the_empty_string_after_the_final_newline_is_not_a_line():
    sec = change._parse(mod("a.py", hunk(1, 1, ["-a", "+b"])))
    assert sec.lines == 2


# --- AC3: tier order -----------------------------------------------------------------------------
def test_tier_of_is_the_single_definition_of_the_order():
    order = [
        ("source", "uncommitted"),
        ("source", "committed"),
        ("test", "uncommitted"),
        ("test", "committed"),
        ("other", "uncommitted"),
        ("other", "committed"),
    ]
    assert [change.tier_of(*kr) for kr in order] == [0, 1, 2, 3, 4, 5]
    with pytest.raises(ValueError):
        change.tier_of("source", "both")


def test_units_fill_in_tier_order_then_by_path():
    us = [
        new_unit("z_other_c.md", 2, "other", "committed"),
        new_unit("a_other_u.md", 2, "other", "uncommitted"),
        new_unit("t_test_c.py", 2, "test", "committed"),
        new_unit("b_test_u.py", 2, "test", "uncommitted"),
        new_unit("s_src_c.py", 2, "source", "committed"),
        new_unit("y_src_u.py", 2, "source", "uncommitted"),
        new_unit("a_src_u.py", 2, "source", "uncommitted"),
    ]
    f = change.fill(us)
    order = [line.split(" b/")[1] for line in f.text.splitlines() if line.startswith("diff --git ")]
    assert order == [
        "a_src_u.py",
        "y_src_u.py",
        "s_src_c.py",  # a committed source file before an uncommitted test
        "b_test_u.py",
        "t_test_c.py",
        "a_other_u.md",  # every other after every test
        "z_other_c.md",
    ]
    assert [e.path for e in f.entries] == sorted(order)


# --- AC4: the test reserve -----------------------------------------------------------------------
def test_tests_receive_the_reserve_when_source_is_far_over_the_cap():
    src = [new_unit(f"s{i}.py", 100) for i in range(4)]  # about 2.1 KB each
    tst = new_unit("t.py", 40, "test")  # about 1 KB
    cap = 3000
    with_reserve = change.fill([*src, tst], cap=cap, per_file=10_000, test_reserve=0.2)
    assert kept(with_reserve)["t.py"] != "cut"
    assert by_path(with_reserve)["t.py"] >= 560  # the reserve, 600, less one line of slack
    no_reserve = change.fill([*src, tst], cap=cap, per_file=10_000, test_reserve=0.0)
    assert kept(no_reserve)["t.py"] == "cut"


def test_an_unused_reserve_goes_back_to_source():
    src = [new_unit(f"s{i}.py", 100) for i in range(4)]
    tiny = new_unit("t.py", 1, "test")
    cap = 3000
    f = change.fill([*src, tiny], cap=cap, per_file=10_000)
    sizes = by_path(f)
    used_src = sum(v for k, v in sizes.items() if k.startswith("s"))
    assert kept(f)["t.py"] == "whole"
    assert cap - sizes["t.py"] - 120 <= used_src <= cap - sizes["t.py"]


def test_no_test_units_means_no_reserve():
    src = [new_unit(f"s{i}.py", 100) for i in range(4)]
    f = change.fill(src, cap=3000, per_file=10_000)
    assert 3000 - 120 <= f.bytes <= 3000


def test_other_gets_nothing_while_a_source_unit_is_cut_for_lack_of_budget():
    # Three big minimums: each share (166) is under its minimum, so one is cut for lack of budget.
    src = [indivisible_unit(f"s{i}.py", 3) for i in range(3)]
    other = new_unit("notes.md", 1, "other")
    assert all(change.minimum(u) <= 1000 for u in src)
    f = change.fill([*src, other], cap=500, per_file=1000, test_reserve=0)
    assert kept(f)["notes.md"] == "cut"
    assert "cut" in {kept(f)[f"s{i}.py"] for i in range(3)}  # the later path goes first
    assert kept(f)["s2.py"] == "cut"
    roomy = change.fill([*src, other], cap=5000, per_file=1000, test_reserve=0)
    assert kept(roomy)["notes.md"] == "whole"


def test_other_fills_when_the_only_source_cut_is_indivisible():
    big = indivisible_unit("big.py", 60)  # its minimum is over per_file
    other = new_unit("notes.md", 1, "other")
    assert change.minimum(big) > 400
    f = change.fill([big, other], cap=2000, per_file=400)
    assert kept(f)["big.py"] == "cut"
    assert kept(f)["notes.md"] == "whole"


def test_fill_arguments_are_validated():
    for kw in ({"cap": -1}, {"per_file": -1}, {"test_reserve": -0.1}, {"test_reserve": 1.1}):
        with pytest.raises(ValueError):
            change.fill([], **kw)
    two = unit("a.py", (new_file("a.py", ["x"]), new_file("a.py", ["y"])), "M")
    with pytest.raises(ValueError):
        change.fill([two])
    with pytest.raises(ValueError):
        change.fill([new_unit("a.py", 1), new_unit("a.py", 1)])
    assert change.fill([]).text is None


# --- AC5: equal shares ---------------------------------------------------------------------------
def test_shares_by_water_level():
    assert change._shares([100, 300, 5000], 10_000) == [100, 300, 5000]  # all fitting
    assert change._shares([500, 500, 500], 1000) == [333, 333, 333]  # equal shares
    assert change._shares([100, 300, 5000], 1000) == [100, 300, 600]  # a small one stays whole
    assert change._shares([5000, 5000], 7) == [3, 3]
    assert change._shares([0, 0], 5) == [0, 0]
    assert change._shares([], 5) == []
    for ceilings, budget in (([7, 90, 90, 1000], 123), ([1, 1, 1], 2), ([10, 10], 19)):
        got = change._shares(ceilings, budget)
        assert sum(got) <= budget
        level = max(got)
        assert sum(min(c, level + 1) for c in ceilings) > budget or got == ceilings


def test_everything_fitting_is_kept_whole():
    us = [new_unit(f"s{i}.py", 5) for i in range(3)]
    f = change.fill(us, cap=10_000, per_file=10_000)
    assert set(kept(f).values()) == {"whole"} and f.files == 3 and f.truncated == 0 and f.cut == 0
    assert f.text == "".join(u.sections[0] for u in us)


def test_a_small_file_is_whole_while_large_ones_share_the_rest():
    small = new_unit("small.py", 2)
    bigs = [new_unit(f"big{i}.py", 200) for i in range(2)]
    f = change.fill([small, *bigs], cap=2000, per_file=10_000, test_reserve=0)
    k = kept(f)
    assert k["small.py"] == "whole" and k["big0.py"] == k["big1.py"] == "truncated"
    sizes = by_path(f)
    assert abs(sizes["big0.py"] - sizes["big1.py"]) <= 24  # equal shares, to a line
    assert f.bytes >= 2000 - 24


def test_a_cut_frees_budget_for_the_others():
    stuck = indivisible_unit("a_stuck.py", 20)  # its minimum is about 400 bytes
    roomy = new_unit("b_roomy.py", 300)
    assert 300 < change.minimum(stuck) <= 1000
    f = change.fill([stuck, roomy], cap=600, per_file=1000, test_reserve=0)
    assert kept(f)["a_stuck.py"] == "cut"
    assert by_path(f)["b_roomy.py"] > 450  # not 300: the cut's share went to the other


def test_per_file_limits_a_lone_huge_file_even_with_budget_left():
    f = change.fill([new_unit("huge.py", 1000)], cap=50_000, per_file=500)
    assert kept(f)["huge.py"] == "truncated"
    assert 450 <= by_path(f)["huge.py"] <= 500


def test_a_removed_unit_is_not_reconsidered():
    # Pins the accepted waste: after the stuck unit is removed the level rises, but a unit
    # already removed (the largest minimum goes first) stays cut.
    a = indivisible_unit("a.py", 30)
    b = indivisible_unit("b.py", 20)
    c = new_unit("c.py", 200)
    f = change.fill([a, b, c], cap=1100, per_file=2000, test_reserve=0)
    assert kept(f)["a.py"] == "cut"


# --- AC6 and AC7 ---------------------------------------------------------------------------------
def test_the_cap_and_counts_hold_over_random_changes():
    rnd = random.Random(7)
    for _ in range(60):
        us = []
        for i in range(rnd.randint(1, 12)):
            kind = rnd.choice(["source", "test", "other"])
            rec = rnd.choice(["uncommitted", "committed"])
            if rnd.random() < 0.3:
                us.append(indivisible_unit(f"f{i}.py", rnd.randint(1, 40), kind, rec))
            else:
                us.append(new_unit(f"f{i}.py", rnd.randint(1, 150), kind, rec))
        cap = rnd.choice([0, 100, 700, 3000, 9000])
        per_file = rnd.choice([0, 300, 1500, 8000])
        f = change.fill(us, cap=cap, per_file=per_file, test_reserve=rnd.choice([0, 0.2, 0.5, 1]))
        check_invariants(f, us, cap, per_file)
        assert f.text is None or f.hash and f.bytes == len(f.text.encode())
        if f.text is None:
            assert f.hash is None and f.bytes == 0 and f.files == 0


def test_the_result_does_not_depend_on_input_order():
    rnd = random.Random(3)
    us = [
        new_unit(f"d{i}.py", 20 + 15 * i, rnd.choice(["source", "test", "other"]), rec)
        for i, rec in zip(range(12), ["uncommitted", "committed"] * 6, strict=True)
    ]
    ref = change.fill(us, cap=2500, per_file=900)
    ref_manifest = change.manifest_bytes(ref.entries, ref.hash)
    for _ in range(5):
        rnd.shuffle(us)
        again = change.fill(us, cap=2500, per_file=900)
        assert (again.text, again.hash) == (ref.text, ref.hash)
        assert again.entries == ref.entries
        assert change.manifest_bytes(again.entries, again.hash) == ref_manifest


def test_every_unit_cut_gives_no_text_and_no_manifest():
    f = change.fill([new_unit("a.py", 5)], cap=0)
    assert f.text is None and f.hash is None and f.bytes == 0 and f.cut == 1
    assert [e.kept for e in f.entries] == ["cut"]
    with pytest.raises(ValueError):
        change.manifest_bytes(f.entries, f.hash)


# --- AC8 and AC9: the truncation rules -----------------------------------------------------------
MOD_OPS = [" c1", " c2", "-old", "+new", " c3", " c4", "+x", " c5"]


def mod_unit():
    return unit("a.py", mod("a.py", hunk(10, 10, MOD_OPS, " def f():")))


def test_a_modification_is_cut_only_after_a_context_line_that_follows_a_change():
    u = mod_unit()
    base = head("a.py")
    # The minimum: leading context, the first change, the first context after it.
    mini = base + "@@ -10,4 +10,4 @@ def f():\n c1\n c2\n-old\n+new\n c3\n"
    assert change.minimum(u) == len(mini.encode())
    assert change.truncate(u, len(mini.encode()) - 1) is None
    assert change.truncate(u, len(mini.encode())) == (mini, 5)
    # One more context line is the next legal point; the "+x" line is not one.
    more = base + "@@ -10,5 +10,5 @@ def f():\n c1\n c2\n-old\n+new\n c3\n c4\n"
    for budget in range(len(more.encode()), len(u.sections[0].encode())):
        assert change.truncate(u, budget) == (more, 6), budget
    assert change.truncate(u, len(u.sections[0].encode())) == (u.sections[0], 8)


def test_the_header_counts_are_rewritten_and_the_tail_is_kept():
    u = unit("a.py", mod("a.py", hunk(5, 7, [" a", "+b", "+c", " d", "-e", " f"], " class K:")))
    text, lines = change.truncate(u, len(u.sections[0].encode()) - 1)
    assert "@@ -5,2 +7,4 @@ class K:\n a\n+b\n+c\n d\n" in text and text.endswith(" d\n")
    assert lines == 4


def test_an_earlier_hunk_is_kept_whole_and_a_hunk_boundary_is_a_cut_point():
    h1 = hunk(1, 1, [" a", "-b", "+c", " d"])
    h2 = hunk(30, 30, [" e", "-f", "+g", " h", " i", "-j"])
    u = unit("a.py", mod("a.py", h1, h2))
    first_only = head("a.py") + h1
    # h2's minimum is its whole hunk's first context line after a change ("h"); a budget that holds
    # h1 but not h2's minimum cuts at the boundary.
    assert change.truncate(u, len(first_only.encode()))[0] == first_only
    mid = head("a.py") + h1 + "@@ -30,3 +30,3 @@\n e\n-f\n+g\n h\n"
    assert change.truncate(u, len(mid.encode())) == (mid, 8)


def test_a_hunk_ending_on_a_change_cannot_be_cut_inside():
    u = unit("a.py", mod("a.py", hunk(1, 1, ["-a", "-b", "-c"])))
    assert change.minimum(u) == len(u.sections[0].encode())
    assert change.truncate(u, len(u.sections[0].encode()) - 1) is None


def test_the_minimum_of_a_long_change_run_is_the_run_plus_one_trailing_context_line():
    # AC9's shape ctx x3, + x500, ctx x3: no cut falls inside the run, so the minimum is the whole
    # run. The flight text calls this "the whole hunk"; the rule it states (a cut right after a
    # context line that follows a change) puts the minimum one context line into the trailing
    # three, so this pins the rule, not the loose wording.
    ops = [" a", " b", " c", *[f"+n{i}" for i in range(500)], " x", " y", " z"]
    u = unit("a.py", mod("a.py", hunk(10, 10, ops)))
    whole = len(u.sections[0].encode())
    mn = change.minimum(u)
    assert mn == whole - len(b" y\n z\n")
    assert change.truncate(u, mn - 1) is None
    text, lines = change.truncate(u, whole - 1)
    assert lines == 505 and text.endswith("+n499\n x\n y\n")


def test_a_new_file_is_cut_after_any_line_and_its_header_becomes_k():
    lines = [f"l{i}" for i in range(10)]
    u = unit("n.py", new_file("n.py", lines), "A")
    text, kept_lines = change.truncate(u, len(new_file("n.py", lines[:4]).encode()))
    assert text == new_file("n.py", lines[:4]) and kept_lines == 4
    assert change.minimum(u) == len(new_file("n.py", lines[:1]).encode())
    assert change.truncate(u, change.minimum(u) - 1) is None


def test_a_modification_of_an_empty_file_is_cut_like_a_new_file():
    ops = [f"+l{i}" for i in range(6)]
    sec = head("e.py") + "@@ -0,0 +1,6 @@\n" + "".join(o + "\n" for o in ops)
    u = unit("e.py", sec)
    text, k = change.truncate(u, len((head("e.py") + "@@ -0,0 +1,3 @@\n+l0\n+l1\n+l2\n").encode()))
    assert k == 3 and "@@ -0,0 +1,3 @@" in text


def test_deletions_and_sections_without_hunks_are_whole_or_cut():
    d = unit("d.py", deletion("d.py", ["a", "b", "c"]), "D")
    mode = unit("s.sh", "diff --git a/s.sh b/s.sh\nold mode 100644\nnew mode 100755\n")
    binary = unit(
        "b.bin",
        "diff --git a/b.bin b/b.bin\nindex 1..2 100644\nBinary files a/b.bin and b/b.bin differ\n",
    )
    for u in (d, mode, binary):
        whole = len(u.sections[0].encode())
        assert change.minimum(u) == whole
        assert change.truncate(u, whole - 1) is None
        assert change.truncate(u, whole)[0] == u.sections[0]


def test_a_type_change_is_one_unit_with_its_deletion_first():
    old = deletion("l", ["target"])
    new = new_file("l", [f"line{i}" for i in range(8)])
    for order in ((old, new), (new, old)):  # git's order is not relied upon
        u = unit("l", order, "T")
        mn = change.minimum(u)
        assert mn == len(old.encode()) + len(new_file("l", ["line0"]).encode())
        assert change.truncate(u, mn - 1) is None  # none of the new section: the whole unit is cut
        text, lines = change.truncate(u, mn + 20)
        assert text.startswith(old) and lines == 1 + text.count("\n+line") and "+line1\n" in text
        full, _ = change.truncate(u, 10_000)
        assert full == old + new


def test_a_marker_belongs_to_the_line_before_it_and_is_never_counted():
    ops = [" a", "-b", "+c", " d", "\\ No newline at end of file"]
    u = unit("a.py", mod("a.py", hunk(1, 1, ops)))
    sec = change._parse(u.sections[0])
    assert sec.lines == 4 and sec.hunks[0].ops[-1].text == " d\n\\ No newline at end of file\n"
    text, lines = change.truncate(u, 10_000)
    assert text == u.sections[0] and lines == 4
    nf = unit("n.py", new_file("n.py", ["a", "b"], marker=True), "A")
    mn = change.minimum(nf)  # the first line only, without the marker that follows the last
    assert mn == len(new_file("n.py", ["a"]).encode())
    assert change.truncate(nf, 10_000)[0].endswith("\\ No newline at end of file\n")


def test_lines_split_on_newline_only_and_carriage_returns_stay():
    ops = [" a\r", "-b\x0b\u2028c\r", "+d\x0c\r", " e\r", " f\r"]
    u = unit("a.py", mod("a.py", hunk(1, 1, ops)))
    mini = head("a.py") + "@@ -1,3 +1,3 @@\n a\r\n-b\x0b\u2028c\r\n+d\x0c\r\n e\r\n"
    assert change.truncate(u, len(mini.encode()) + 1) == (mini, 4)


def test_kept_text_always_ends_with_a_newline():
    u = mod_unit()
    for budget in range(0, len(u.sections[0].encode()) + 1):
        got = change.truncate(u, budget)
        assert got is None or got[0].endswith("\n")
    no_nl = unit("a.py", mod("a.py", hunk(1, 1, ["-a", "+b"])).rstrip("\n"))
    assert change.truncate(no_nl, 1000)[0].endswith("\n")


def test_an_unparseable_section_is_kept_whole_or_cut():
    bad = head("a.py") + "@@ -1,5 +1,5 @@\n a\n-b\n"  # the counts promise more than the body has
    u = unit("a.py", bad)
    assert change._parse(bad).kind == "plain"
    assert change.minimum(u) == len(bad.encode())


# --- AC10: valid patches (git) -------------------------------------------------------------------
def _rows(prefix, n):
    return [f"{prefix} line {i}\n" for i in range(n)]


def build_repo(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    git_(repo, "init", "-q", "-b", "main")
    git_(repo, "config", "core.autocrlf", "false")

    def put(rel, data):
        p = repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data.encode() if isinstance(data, str) else data)

    def lines(n, repl=None):
        repl = repl or {}
        return "".join(repl.get(i, f"line {i}") + "\n" for i in range(1, n + 1))

    base_c1 = lines(60)
    put("c1.txt", base_c1)
    put("c2.txt", lines(40))
    put("c3.txt", lines(70))
    put("c5.txt", "a\nb\nc\nd\n")
    put("c6.txt", lines(40))
    put("c8.txt", "".join(f"row {i} {PAD}\n" for i in range(1, 9)) + "row 9")
    put("c9.txt", "".join(f"crlf {i} {PAD}\r\n" for i in range(1, 41)))
    put("c10.py", "def f():\n" + "".join(f"    x{i} = {i}\n" for i in range(1, 50)))
    put("t2", "".join(f"plain {i}\n" for i in range(6)))
    try:
        os.symlink("target-file", repo / "t1")
    except (OSError, NotImplementedError):
        pytest.skip("symlinks are not available")
    git_(repo, "add", "-A")
    git_(repo, "commit", "-q", "-m", "base")
    git_(repo, "tag", "base")

    put("c1.txt", lines(60, {5: "five", 40: "forty", 43: "forty-three"}))
    put("c2.txt", lines(40, {i: f"changed {i}" for i in range(15, 27)}))
    put("c3.txt", lines(70, {10: "ten", 35: "thirty-five", 60: "sixty"}))
    put("c4.txt", lines(30))
    (repo / "c5.txt").unlink()
    (repo / "c6.txt").unlink()
    put(
        "c8.txt",
        "".join(f"row {i} {PAD}\n" for i in range(1, 9))
        .replace("row 3", "three")
        .replace("row 6", "six")
        + "row 9",
    )
    put(
        "c9.txt",
        "".join(f"crlf {i} {PAD}\r\n" for i in range(1, 41))
        .replace("crlf 8 ", "eight ")
        .replace("crlf 11 ", "eleven "),
    )
    put(
        "c10.py",
        "def f():\n"
        + "".join(f"    x{i} = {i}\n" for i in range(1, 50))
        .replace("x20 = 20", "x20 = 'a'")
        .replace("x23 = 23", "x23 = 'b'")
        .replace("x45 = 45", "x45 = 'c'"),
    )
    (repo / "t1").unlink()
    put("t1", "".join(f"now a file {i}\n" for i in range(25)))
    (repo / "t2").unlink()
    os.symlink("somewhere", repo / "t2")
    git_(repo, "add", "-A")
    git_(repo, "commit", "-q", "-m", "change")
    raw = subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "core.autocrlf=false",
            "diff",
            "--no-color",
            "--no-ext-diff",
            "--no-renames",
            "base",
            "HEAD",
        ],
        capture_output=True,
        check=True,
    ).stdout  # bytes: a text-mode read would turn CRLF into LF
    diff = raw.decode("utf-8", errors="replace")
    sections = runstate._sections(diff)
    assert sections is not None
    grouped: dict[str, list[str]] = {}
    for path, text in sections:
        grouped.setdefault(path, []).append(text)
    units = {}
    for path, texts in grouped.items():
        first = texts[0]
        status = (
            "T"
            if len(texts) == 2
            else "D"
            if "deleted file mode" in first
            else ("A" if "new file mode" in first else "M")
        )
        units[path] = unit(path, tuple(texts), status)
    git_(repo, "checkout", "-q", "base")
    return repo, units


CASES = {
    "c1.txt": "a cut after a context line inside the second hunk",
    "c2.txt": "a first hunk that cannot be divided",
    "c3.txt": "a cut at a hunk boundary",
    "c4.txt": "a new file cut after a few lines",
    "c5.txt": "a small deletion kept whole",
    "c6.txt": "a larger deletion cut",
    "t1": "a symlink replaced by a multi-line file",
    "t2": "a file replaced by a symlink",
    "c8.txt": "a context line ending in a no-newline marker",
    "c9.txt": "a CRLF file",
    "c10.py": "a function-context header",
}


def _apply(repo, names, texts, tmp_path):
    patch = tmp_path / "check.patch"
    patch.write_bytes("".join(texts[n] for n in names).encode())
    return subprocess.run(
        ["git", "-C", str(repo), "apply", "--check", str(patch)], capture_output=True, text=True
    )


def test_truncated_diffs_still_apply_with_git(tmp_path):
    """One scratch repository, three budgets, one ``git apply --check`` each. Limit: git apply
    accepts hunk header counts that are too low, so only the property test (below) catches an
    undercount."""
    repo, units = build_repo(tmp_path)
    assert set(units) == set(CASES)
    assert units["t1"].status == units["t2"].status == "T"
    outcomes = {}
    for label, budget in (("small", 300), ("middle", 450), ("large", 1_000_000)):
        texts = {}
        for name, u in units.items():
            got = change.truncate(u, budget)
            if got is not None:
                texts[name] = got[0]
                whole = "".join(sorted(u.sections, key=lambda x: "deleted file mode" not in x))
                outcomes[label, name] = "whole" if got[0] == whole else "truncated"
            else:
                outcomes[label, name] = "cut"
        res = _apply(repo, sorted(texts), texts, tmp_path)
        if res.returncode:  # name the failing case, then fail
            bad = [n for n in sorted(texts) if _apply(repo, [n], texts, tmp_path).returncode]
            pytest.fail(f"{label}: {[CASES[n] for n in bad]} do not apply: {res.stderr}")
    # The budgets exercise what each case is about.
    assert outcomes["large", "t2"] == "whole" and outcomes["small", "t2"] == "cut"
    assert outcomes["small", "c6.txt"] == "cut" and outcomes["large", "c6.txt"] == "whole"
    assert outcomes["large", "c5.txt"] == "whole" and outcomes["small", "c5.txt"] == "whole"
    for name in ("c1.txt", "c3.txt", "c4.txt", "t1", "c8.txt", "c9.txt", "c10.py"):
        assert "truncated" in {outcomes[b, name] for b in ("small", "middle")}, name
    assert outcomes["large", "c1.txt"] == "whole"


# --- AC11: the property test ---------------------------------------------------------------------
def random_section(rnd, path="g.py"):
    hunks = []
    start = 1
    for _ in range(rnd.randint(1, 4)):
        ops = [f" lead{i}" for i in range(rnd.randint(0, 3))]
        for _g in range(rnd.randint(1, 4)):
            for j in range(rnd.randint(1, 5)):
                ops.append(rnd.choice(["-", "+"]) + f"chg{j}")
                if rnd.random() < 0.05:
                    ops.append("\\ No newline at end of file")
            ops += [f" mid{i}" for i in range(rnd.randint(0, 3))]
        hunks.append(hunk(start, start + 1, ops, rnd.choice(["", " def f():"])))
        start += 100
    return mod(path, *hunks)


def test_every_truncated_prefix_is_legal_over_generated_hunks():
    rnd = random.Random(20261219)
    seen_hunks = 0
    for _ in range(220):
        text = random_section(rnd)
        u = unit("g.py", text)
        orig = change._parse(text)
        seen_hunks += len(orig.hunks)
        flat = [op.text for h in orig.hunks for op in h.ops]
        size = len(text.encode())
        for budget in (rnd.randint(0, size) for _ in range(6)):
            got = change.truncate(u, budget)
            if got is None:
                assert budget < change.minimum(u)
                continue
            out, lines = got
            assert len(out.encode()) <= budget and out.endswith("\n")
            sec = change._parse(out)  # the counts in every header equal the lines kept
            assert sec.kind == "mod" and sec.lines == lines
            kept_ops = [op for h in sec.hunks for op in h.ops]
            assert [op.text for op in kept_ops] == flat[:lines]
            last = sec.hunks[-1]
            whole_hunk = orig.hunks[len(sec.hunks) - 1]
            if len(last.ops) < len(whole_hunk.ops):
                tags = [op.tag for op in last.ops]
                assert tags[-1] == " " and any(t != " " for t in tags)
            assert len(sec.hunks) <= len(orig.hunks)
            assert all(
                a.header == b.header for a, b in zip(sec.hunks[:-1], orig.hunks, strict=False)
            )
    assert seen_hunks >= 500


# --- AC12: the serialisation ---------------------------------------------------------------------
def entry(path, kept="whole", kind="source", recency="uncommitted", **kw):
    lines = kw.pop("kept_lines", 3 if kept == "truncated" else None)
    return Entry(path, kw.pop("status", "M"), kind, recency, 2, 1, kept, lines)


def test_the_manifest_is_canonical_json_in_path_order():
    entries = [
        entry("b.py"),
        entry("a.py", "truncated", kept_lines=5),
        entry("c.md", "cut", kind="other"),
    ]
    data = change.manifest_bytes(entries, HEX)
    assert data.endswith(b"\n") and data.isascii()
    obj = json.loads(data)
    assert list(obj) == sorted(obj) and set(obj) == {
        "schema",
        "diff",
        "fill",
        "entries",
        "unlisted",
    }
    assert [e["path"] for e in obj["entries"]] == ["a.py", "b.py", "c.md"]
    assert obj["entries"][0]["kept_lines"] == 5 and "kept_lines" not in obj["entries"][1]
    assert obj["schema"] == "doodlebug.manifest/1" and obj["fill"] == "tiers-shares/1"
    assert obj["unlisted"] == 0 and obj["diff"] == HEX
    expect = json.dumps(obj, sort_keys=True, ensure_ascii=True, separators=(",", ":")) + "\n"
    assert data == expect.encode()
    assert change.manifest_bytes(entries[::-1], HEX) == data  # deterministic
    wide = change.manifest_bytes([entry("é/ü.py")], HEX)
    assert wide.isascii() and change.parse_manifest(wide, HEX, ok).entries[0].path == "é/ü.py"


def test_manifest_arguments_are_validated():
    with pytest.raises(ValueError):
        change.manifest_bytes([entry("a.py")], None)
    with pytest.raises(ValueError):
        change.manifest_bytes([entry("a.py")], "not-a-hash")
    with pytest.raises(ValueError):
        change.manifest_bytes([], HEX, max_bytes=change.MAX_MANIFEST + 1)
    with pytest.raises(ValueError):
        change.manifest_bytes([], HEX, max_bytes=20)
    with pytest.raises(ValueError):
        change.manifest_bytes([], HEX, max_entries=change.MAX_MANIFEST_ENTRIES + 1)
    assert json.loads(change.manifest_bytes([], HEX))["entries"] == []


def many(n):
    out = []
    for i in range(n):
        kept_ = ("whole", "truncated", "cut")[i % 3]
        out.append(
            entry(
                f"d{i % 7}/f{i:03d}.py",
                kept_,
                kind=("source", "test", "other")[i % 3],
                recency=("uncommitted", "committed")[i % 2],
            )
        )
    return out


def test_past_the_cap_entries_are_chosen_in_fill_order_and_selection_stops_at_the_first_misfit():
    entries = many(30)
    every = change.manifest_bytes(entries, HEX)
    cut = change.manifest_bytes(entries, HEX, max_entries=10)
    obj = json.loads(cut)
    assert len(obj["entries"]) == 10 and obj["unlisted"] == 20
    assert obj["entries"] == sorted(obj["entries"], key=lambda e: e["path"])
    # Whole units come first: with 10 of 30 chosen, all 10 are whole.
    assert {e["kept"] for e in obj["entries"]} == {"whole"}
    assert json.loads(change.manifest_bytes(entries, HEX, max_entries=20))["entries"][0]
    kept_20 = {
        e["kept"]
        for e in json.loads(change.manifest_bytes(entries, HEX, max_entries=20))["entries"]
    }
    assert kept_20 == {"whole", "truncated"}  # then truncated, before any cut
    # The byte boundary is exact: one byte more admits one more entry.
    sizes = []
    for k in range(1, 31):
        m = change.manifest_bytes(entries, HEX, max_entries=k)
        sizes.append(len(m))
    for k in (5, 12, 25):
        at = len(change.manifest_bytes(entries, HEX, max_entries=k))
        fits = json.loads(change.manifest_bytes(entries, HEX, max_bytes=at))
        less = json.loads(change.manifest_bytes(entries, HEX, max_bytes=at - 1))
        assert len(fits["entries"]) == k and len(less["entries"]) == k - 1
        assert len(change.manifest_bytes(entries, HEX, max_bytes=at - 1)) <= at - 1
        assert fits["unlisted"] == 30 - k
    assert len(every) >= sizes[-1]
    assert json.loads(every)["unlisted"] == 0


def test_the_byte_cap_stops_at_the_first_entry_that_does_not_fit():
    entries = [entry("a.py"), entry("b/" + "x" * 3000 + ".py"), entry("c.py")]
    base = len(change.manifest_bytes([entry("a.py")], HEX, max_entries=1))
    out = json.loads(change.manifest_bytes(entries, HEX, max_bytes=base + 300))
    # Whole units in tier order then path: a.py, then the long one, which does not fit. c.py is
    # smaller, but selection never skips ahead.
    assert [e["path"] for e in out["entries"]] == ["a.py"] and out["unlisted"] == 2


# --- AC13: the parser ----------------------------------------------------------------------------
def ok(path):
    return True


def good(entries=None, unlisted=0):
    entries = entries or [
        entry("a.py", "truncated", kept_lines=4),
        entry("b.md", "cut", kind="other"),
    ]
    return change.manifest_bytes(entries, HEX)


def mangle(**changes):
    obj = json.loads(good())
    for k, v in changes.items():
        if v is KeyError:
            del obj[k]
        else:
            obj[k] = v
    return (
        json.dumps(obj, sort_keys=True, ensure_ascii=True, separators=(",", ":")) + "\n"
    ).encode()


def mangle_entry(idx=0, **changes):
    obj = json.loads(good())
    for k, v in changes.items():
        if v is KeyError:
            del obj["entries"][idx][k]
        else:
            obj["entries"][idx][k] = v
    return (
        json.dumps(obj, sort_keys=True, ensure_ascii=True, separators=(",", ":")) + "\n"
    ).encode()


def test_the_parser_accepts_what_manifest_bytes_writes_and_round_trips():
    entries = [
        entry("a.py", "truncated", kept_lines=4),
        entry("b.md", "cut", kind="other"),
        entry("c.py"),
    ]
    data = change.manifest_bytes(entries, HEX)
    m = change.parse_manifest(data, HEX, ok)
    assert (
        m.entries == tuple(entries) and m.unlisted == 0 and m.diff == HEX and m.fill == change.FILL
    )
    capped = change.manifest_bytes(many(30), HEX, max_entries=7)
    assert change.parse_manifest(capped, HEX, ok).unlisted == 23
    f = change.fill([new_unit("a.py", 3), new_unit("b.py", 400)], cap=900, per_file=600)
    assert change.parse_manifest(change.manifest_bytes(f.entries, f.hash), f.hash, ok).entries == (
        f.entries
    )


@pytest.mark.parametrize(
    ("data", "reason"),
    [
        (b"x" * (change.MAX_MANIFEST + 1), "larger"),
        (b"\xff\xfe", "UTF-8"),
        (b"{not json", "UTF-8 JSON"),
        (b'{"a":NaN}\n', "constant"),
        (b'{"a":1,"a":2}\n', "repeats"),
        (b"[]\n", "not an object"),
        (mangle(schema="doodlebug.manifest/2"), "schema"),
        (mangle(fill="other"), "fill"),
        (mangle(diff="cd" * 32), "different diff"),
        (mangle(extra=1), "unknown keys"),
        (mangle(unlisted=KeyError), "missing keys"),
        (mangle(unlisted=-1), "unlisted"),
        (mangle(unlisted=True), "unlisted"),
        (mangle(unlisted="2"), "unlisted"),
        (mangle(entries={}), "not a list"),
        (mangle_entry(0, extra=1), "unknown keys"),
        (mangle_entry(0, kind=KeyError), "missing keys"),
        (mangle_entry(0, status="X"), "bad status"),
        (mangle_entry(0, kind="docs"), "bad kind"),
        (mangle_entry(0, recency="both"), "bad recency"),
        (mangle_entry(0, kept="partly"), "bad kept"),
        (mangle_entry(0, added=None), "both null"),
        (mangle_entry(0, added=-1), "both null"),
        (mangle_entry(0, added=1.5), "both null"),
        (mangle_entry(0, added=True), "both null"),
        (mangle_entry(0, kept_lines=0), "kept_lines"),
        (mangle_entry(0, kept_lines="3"), "kept_lines"),
        (mangle_entry(0, kept_lines=KeyError), "missing keys"),
        (mangle_entry(1, kept_lines=2), "unknown keys"),  # present on a cut entry
        (mangle_entry(0, path=""), "empty"),
        (mangle_entry(0, path="/abs.py"), "absolute"),
        (mangle_entry(0, path="a//b.py"), "empty segment"),
        (mangle_entry(0, path="a/"), "empty segment"),
        (mangle_entry(0, path="./a.py"), ". or .."),
        (mangle_entry(0, path="a/../b.py"), ". or .."),
        (mangle_entry(0, path="a\0b"), "NUL"),
        (mangle_entry(0, path="a\nb"), "NUL"),
        (mangle_entry(0, path="a\rb"), "NUL"),
        (mangle_entry(0, path="x" * 4097), "4096"),
        (mangle_entry(0, path=7), "string"),
        (mangle_entry(0, path="c.py"), "strictly after"),  # sorts after b.md
        (good().replace(b"\n", b" \n"), "canonical"),
        (good().rstrip(b"\n"), "canonical"),
        (good().replace(b'"a.py"', b'"\\u0061.py"'), "canonical"),
    ],
)
def test_the_parser_rejects_each_reason(data, reason):
    with pytest.raises(ManifestError, match=reason):
        change.parse_manifest(data, HEX, ok)


def test_the_parser_rejects_a_path_the_caller_refuses_too_many_entries_and_a_missing_hash():
    data = good()
    with pytest.raises(ManifestError, match="not allowed"):
        change.parse_manifest(data, HEX, lambda p: p != "a.py")
    with pytest.raises(ManifestError, match="more than 1 entries"):
        change.parse_manifest(data, HEX, ok, max_entries=1)
    with pytest.raises(ManifestError, match="different diff"):
        change.parse_manifest(data, None, ok)
    with pytest.raises(ManifestError):
        change.parse_manifest("text", HEX, ok)
    with pytest.raises(ValueError):
        change.parse_manifest(data, HEX, ok, max_entries=change.MAX_MANIFEST_ENTRIES + 1)
    deep = b"[" * 100_000
    with pytest.raises(ManifestError):
        change.parse_manifest(deep, HEX, ok)
    assert issubclass(ManifestError, ValueError)


# --- AC14: consistency with the diff -------------------------------------------------------------
def test_check_against_diff():
    entries = [entry("a.py"), entry("b.py", "truncated", kept_lines=2), entry("c.py", "cut")]
    m = change.parse_manifest(change.manifest_bytes(entries, HEX), HEX, ok)
    both = [("a.py", "x"), ("b.py", "y")]
    assert change.check_against_diff(m, both) is None
    assert "c.py" not in (change.check_against_diff(m, both) or "")
    assert "a.py" in change.check_against_diff(m, [("b.py", "y")])  # a path missing from the diff
    assert "z.py" in change.check_against_diff(m, [*both, ("z.py", "z")])  # an extra path
    assert change.check_against_diff(m, [*both, ("c.py", "c")])  # a cut path is not in the diff


# --- AC15: boundaries ----------------------------------------------------------------------------
def test_change_imports_only_the_standard_library():
    names = set()
    for node in ast.walk(ast.parse(Path(change.__file__).read_text())):
        if isinstance(node, ast.Import):
            names |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, "no relative imports"
            names.add((node.module or "").split(".")[0])
    import sys

    assert names <= set(sys.stdlib_module_names), names - set(sys.stdlib_module_names)
    assert "doodlebug" not in names


def test_only_runstate_and_later_results_import_change():
    src = Path(change.__file__).parent
    allowed = {"change.py", "runstate.py", "results.py"}
    users = set()
    for py in src.rglob("*.py"):
        if py.name == "change.py":
            continue
        for node in ast.walk(ast.parse(py.read_text())):
            if isinstance(node, ast.ImportFrom):
                mod_ = node.module or ""
                if mod_ == "doodlebug.change" or (
                    mod_ in ("doodlebug", "") and any(a.name == "change" for a in node.names)
                ):
                    users.add(py.name)
            elif isinstance(node, ast.Import) and any(
                a.name == "doodlebug.change" for a in node.names
            ):
                users.add(py.name)
    assert users <= allowed, users
    assert "runstate.py" in users


def test_unlisted_extra_is_counted_in_the_size_estimate_across_a_digit_boundary():
    entries = many(30)
    plain = json.loads(change.manifest_bytes(entries, HEX))
    assert plain["unlisted"] == 0
    # 70 already unlisted: choosing one entry leaves 99 unlisted, choosing none leaves 100.
    one = change.manifest_bytes(entries, HEX, max_entries=1, unlisted_extra=70)
    assert json.loads(one)["unlisted"] == 99 + 0 and len(json.loads(one)["entries"]) == 1
    none = change.manifest_bytes(entries, HEX, max_entries=0, unlisted_extra=70)
    assert json.loads(none)["unlisted"] == 100
    seen = set()
    for cap in range(len(none), len(one) + 3):
        out = change.manifest_bytes(entries, HEX, max_bytes=cap, unlisted_extra=70)
        obj = json.loads(out)
        assert len(out) <= cap  # the digit count is estimated with the extra, never over
        assert obj["unlisted"] == 30 - len(obj["entries"]) + 70
        seen.add(len(obj["entries"]))
    assert {0, 1} <= seen
    # exactly at the boundary: one byte short of the one-entry size gives none
    short = json.loads(
        change.manifest_bytes(entries, HEX, max_bytes=len(one) - 1, unlisted_extra=70)
    )
    assert short["entries"] == [] and short["unlisted"] == 100
    with pytest.raises(ValueError):
        change.manifest_bytes(entries, HEX, unlisted_extra=-1)


# --- widening (DD14) -----------------------------------------------------------------------------
def _wide(path, total, at, ctx):
    """A modification of line ``at`` of a ``total``-line file, with ``ctx`` lines of context."""
    lo, hi = max(1, at - ctx), min(total, at + ctx)
    body = [f" l{i}" for i in range(lo, at)] + [f"-old{at}", f"+new{at}"]
    body += [f" l{i}" for i in range(at + 1, hi + 1)]
    return mod(path, hunk(lo, lo, body))


def _fake(files, seen=None):
    """A ``fetch`` over ``files`` ``{path: (total lines, changed line)}``; records its calls."""

    def fetch(level, paths, limits):
        if seen is not None:
            seen.append((level, list(paths), dict(limits)))
        return {p: _wide(p, *files[p], level) for p in paths}

    return fetch


def _units(files):
    return [
        Unit(p, "M", "source", "uncommitted", (_wide(p, n, k, 3),)) for p, (n, k) in files.items()
    ]


def test_widen_applies_levels_in_order_and_respects_the_target():
    import hashlib

    files = {"src/a.py": (200, 100), "src/b.py": (200, 100)}
    units = _units(files)
    filled = change.fill(units)
    seen: list = []
    full = change.widen(filled, units, _fake(files, seen), target=10**6)
    assert [lv for lv, _, _ in seen] == [10, 25, 50, change.WHOLE_FILE]
    assert dict(full.widened) == {"src/a.py": change.WHOLE_FILE, "src/b.py": change.WHOLE_FILE}
    assert [p for p, _ in full.parts] == ["src/a.py", "src/b.py"]  # (tier, path) order
    assert full.text == "".join(t for _, t in full.parts)
    raw = full.text.encode()
    assert full.bytes == len(raw) and full.hash == hashlib.sha256(raw).hexdigest()
    assert (full.entries, full.files, full.truncated, full.cut) == (
        filled.entries, filled.files, filled.truncated, filled.cut,
    )  # fmt: skip
    # a target past the first file's widening only: the second keeps a narrower level
    one = len(_wide("src/a.py", 200, 100, 50).encode())
    tight = change.widen(filled, units, _fake(files), target=filled.bytes + 2 * one)
    assert tight.bytes <= filled.bytes + 2 * one
    got = dict(tight.widened)
    assert got["src/a.py"] >= got["src/b.py"]
    assert change.widen(filled, units, _fake(files), target=filled.bytes) is filled


def test_widen_keeps_a_files_last_fitting_level_and_stops_at_a_short_file():
    files = {"src/a.py": (200, 100), "src/b.py": (12, 6)}
    units = _units(files)
    filled = change.fill(units)
    seen: list = []
    out = change.widen(filled, units, _fake(files, seen), target=10**6)
    # the 12-line file reaches both ends at level 10 and leaves at 25 the candidates
    assert [lv for lv, ps, _ in seen if "src/b.py" in ps] == [10, 25]
    assert dict(out.widened)["src/a.py"] == change.WHOLE_FILE
    # a file whose wider text no longer fits keeps the one before
    sizes = {lv: len(_wide("src/a.py", 200, 100, lv).encode()) for lv in (3, 10, 25)}
    only_a = {"src/a.py": files["src/a.py"]}
    a_units = _units(only_a)
    a_filled = change.fill(a_units)
    target = a_filled.bytes - sizes[3] + sizes[25] - 1
    capped = change.widen(a_filled, a_units, _fake(only_a), target=target)
    assert dict(capped.widened) == {"src/a.py": 10}


def test_widen_leaves_other_units_alone_and_refuses_changed_counts():
    big = mod("src/big.py", hunk(1, 1, ["-a", "+b", *[f" {'x' * 400}" for _ in range(40)]]))
    deleted = (
        "diff --git a/src/del.py b/src/del.py\ndeleted file mode 100644\nindex 1..0 100644\n"
        "--- a/src/del.py\n+++ /dev/null\n@@ -1 +0,0 @@\n-a\n"
    )
    binary = (
        "diff --git a/src/bin.py b/src/bin.py\nindex 1..2 100644\n"
        "Binary files a/src/bin.py and b/src/bin.py differ\n"
    )
    units = [
        Unit("src/mod.py", "M", "source", "uncommitted", (_wide("src/mod.py", 90, 45, 3),)),
        Unit("src/new.py", "A", "source", "uncommitted", (new_file("src/new.py", ["a"]),)),
        Unit("src/del.py", "D", "source", "uncommitted", (deleted,)),
        Unit("src/bin.py", "M", "source", "uncommitted", (binary,)),
        Unit("src/big.py", "M", "source", "uncommitted", (big,)),
    ]
    filled = change.fill(units, per_file=1500)
    assert {e.path: e.kept for e in filled.entries}["src/big.py"] == "truncated"
    seen: list = []
    change.widen(filled, units, _fake({"src/mod.py": (90, 45)}, seen), target=10**6)
    assert {p for _, ps, _ in seen for p in ps} == {"src/mod.py"}

    def liar(level, paths, limits):  # an extra added line: not the entry's counts
        return {p: _wide(p, 90, 45, level).replace("+new45\n", "+new45\n+extra\n") for p in paths}

    same = change.widen(filled, units, liar, target=10**6)
    assert same.text == filled.text and same.widened == ()


def test_widen_goes_tier_by_tier_and_never_widens_other():
    files = {
        "docs/guide.md": (300, 150),
        "src/a.py": (200, 100),
        "tests/test_a.py": (200, 100),
    }
    kinds = {"docs/guide.md": "other", "src/a.py": "source", "tests/test_a.py": "test"}
    units = [
        Unit(p, "M", kinds[p], "uncommitted", (_wide(p, n, k, 3),)) for p, (n, k) in files.items()
    ]
    filled = change.fill(units)
    seen: list = []
    out = change.widen(filled, units, _fake(files, seen), target=10**6)
    got = dict(out.widened)
    assert "docs/guide.md" not in got and not any("docs/guide.md" in ps for _, ps, _ in seen)
    assert got == {"src/a.py": change.WHOLE_FILE, "tests/test_a.py": change.WHOLE_FILE}
    # the source file goes through every level before the test file is asked for any
    order = [(lv, ps) for lv, ps, _ in seen]
    assert order == [(lv, ["src/a.py"]) for lv in (10, 25, 50, change.WHOLE_FILE)] + [
        (lv, ["tests/test_a.py"]) for lv in (10, 25, 50, change.WHOLE_FILE)
    ]
    assert dict(out.parts)["docs/guide.md"] == dict(filled.parts)["docs/guide.md"]
    # room for the source file's whole text only: the test file stays at -U3
    whole = len(_wide("src/a.py", 200, 100, 10**6).encode())
    base = len(_wide("src/a.py", 200, 100, 3).encode())
    tight = change.widen(filled, units, _fake(files), target=filled.bytes + whole - base)
    assert dict(tight.widened) == {"src/a.py": change.WHOLE_FILE}
