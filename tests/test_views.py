"""Checks for the web view model — `python tests/test_views.py`.
No Hermes, no network, no HTTP: pure functions over markdown strings.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from toolbox.web import views  # noqa: E402

PAGE = """# Asyncio Tasks

Intro paragraph about tasks in general.

## Cancellation

To cancel a task call `task.cancel()`. The task then raises CancelledError
at the next await point.

```python
task.cancel()
await task
```

### Notes

Cancellation is cooperative. Never swallow CancelledError.

## Timeouts

Use asyncio.timeout for a deadline, which cancels the inner task.
"""


def test_parse_headings_and_ids():
    doc = views.parse(PAGE)
    assert [h.sid for h in doc.headings] == ["s1", "s2", "s3", "s4"]
    assert [h.level for h in doc.headings] == [1, 2, 3, 2]
    assert doc.headings[2].path == ("Asyncio Tasks", "Cancellation", "Notes")
    assert doc.headings[3].path == ("Asyncio Tasks", "Timeouts")


def test_parse_blocks_classified_and_fenced_heading_ignored():
    doc = views.parse(PAGE)
    kinds = [b.kind for b in doc.blocks]
    assert "code" in kinds and "para" in kinds
    # A '#' line inside a fence must not become a heading.
    tricky = views.parse("```\n# not a heading\n```\n\n## Real\n\nbody\n")
    assert [h.title for h in tricky.headings] == ["Real"]
    assert tricky.headings[0].level == 2


def test_parse_blocks_carry_section_path():
    doc = views.parse(PAGE)
    notes = [b for b in doc.blocks if b.path[-1:] == ("Notes",)]
    assert notes and all(b.sid == "s3" for b in notes)


def test_toc_sizes_and_no_body():
    out = views.toc(views.parse(PAGE))
    assert out["view"] == "toc"
    assert out["returned"] == 4
    sizes = {s["id"]: s["chars"] for s in out["sections"]}
    assert sizes["s4"] < sizes["s2"] + 1  # last section is short
    assert "markdown" not in out
    assert out["total_chars"] == len(PAGE)


def test_toc_max_depth():
    out = views.toc(views.parse(PAGE), max_depth=2)
    assert [s["id"] for s in out["sections"]] == ["s1", "s2", "s4"]


def test_section_by_id_and_by_title_roundtrip():
    doc = views.parse(PAGE)
    by_id = views.section(doc, "s2")
    by_title = views.section(doc, "cancellation")
    assert by_id["markdown"] == by_title["markdown"]
    assert by_id["markdown"].startswith("## Cancellation")
    assert "## Timeouts" not in by_id["markdown"]  # stops at same level
    assert "### Notes" in by_id["markdown"]        # keeps subsections


def test_section_ambiguous_and_missing():
    doc = views.parse("# Doc\n\n## Model Setup\n\nx\n\n## Model Teardown\n\ny\n")
    try:
        views.section(doc, "Model")
    except views.ViewError as exc:
        assert "ambiguous" in str(exc)
    else:
        raise AssertionError("ambiguous ref must raise")
    # An exact title beats a substring match.
    assert views.section(doc, "Model Setup")["id"] == "s2"
    try:
        views.section(doc, "s99")
    except views.ViewError as exc:
        assert "no section" in str(exc)
    else:
        raise AssertionError("missing ref must raise")


def test_focus_ranks_the_answering_passage_first():
    out = views.focus(views.parse(PAGE), "cancel task")
    assert out["view"] == "focus" and not out["fallback"]
    top = out["passages"][0]
    assert "task.cancel()" in top["text"]
    scores = [p["score"] for p in out["passages"]]
    assert scores == sorted(scores, reverse=True)


def test_focus_keeps_code_blocks_whole():
    out = views.focus(views.parse(PAGE), "task.cancel await")
    code = [p for p in out["passages"] if p["kind"] == "code"]
    assert code and code[0]["text"].lstrip().startswith("```")


def test_focus_miss_falls_back_to_outline():
    out = views.focus(views.parse(PAGE), "zzz nonexistent term")
    assert out["fallback"] is True
    assert out["passages"] == []
    assert out["outline"]  # never empty-handed


def test_focus_scoped_to_section():
    out = views.focus(views.parse(PAGE), "timeout", section_ref="s2")
    assert out["passages"] == [] or all(
        p["section"][-1] == "Cancellation" for p in out["passages"])


def test_must_contain_verdicts():
    out = views.must_contain(views.parse(PAGE),
                             ["CancelledError", "nonexistent", "/task\\.cancel/"])
    verdicts = {v["needle"]: v["verdict"] for v in out["verdicts"]}
    assert verdicts["CancelledError"] == "match"
    assert verdicts["nonexistent"] == "no_match"
    assert verdicts["/task\\.cancel/"] == "match"
    assert out["overall"] == "partial"
    first = out["verdicts"][0]
    assert first["count"] == 2 and first["excerpts"]


def test_must_contain_absent_from_section_is_partial_not_no_match():
    out = views.must_contain(views.parse(PAGE), ["asyncio.timeout"],
                             section_ref="s2")
    verdict = out["verdicts"][0]
    assert verdict["verdict"] == "partial"
    assert verdict["count"] == 0 and verdict["count_on_page"] == 1


def test_must_contain_limits_and_errors():
    doc = views.parse(PAGE)
    try:
        views.must_contain(doc, [f"n{i}" for i in range(views.MAX_NEEDLES + 1)])
    except views.ViewError as exc:
        assert str(views.MAX_NEEDLES) in str(exc)
    else:
        raise AssertionError("too many needles must raise")
    try:
        views.must_contain(doc, [])
    except views.ViewError:
        pass
    else:
        raise AssertionError("empty needles must raise")


def test_truncate_offsets_have_no_gap_or_overlap():
    text = PAGE
    seen, offset = [], 0
    while True:
        chunk = views.truncate(text, 100, offset)
        seen.append(chunk["text"])
        if chunk["next_offset"] is None:
            assert chunk["truncated"] is False
            break
        assert chunk["truncated"] is True
        offset = chunk["next_offset"]
    assert "".join(seen) == text


def test_apply_full_read_caps_and_resumes():
    page = {"url": "https://x.example/a", "title": "T", "markdown": PAGE}
    out = views.apply(page, {"max_chars": 50})
    assert out["markdown"] == PAGE[:50]
    assert out["chars"] == len(PAGE)
    assert out["returned"] == 50 and out["truncated"] is True
    assert out["next_offset"] == 50
    # Page facts survive.
    assert out["url"] == "https://x.example/a" and out["title"] == "T"


def test_apply_default_read_returns_whole_short_page():
    page = {"url": "u", "markdown": "short"}
    out = views.apply(page, {})
    assert out["markdown"] == "short"
    assert out["truncated"] is False and out["next_offset"] is None


def test_apply_views_are_mutually_exclusive():
    page = {"markdown": PAGE}
    for args in ({"focus": "x", "toc": True},
                 {"focus": "x", "must_contain": ["y"]},
                 {"toc": True, "must_contain": ["y"]},
                 {"toc": True, "section": "s2"}):
        try:
            views.apply(page, args)
        except views.ViewError:
            continue
        raise AssertionError(f"{args} must be rejected")


def test_apply_section_narrows_focus_rather_than_winning():
    page = {"markdown": PAGE}
    out = views.apply(page, {"focus": "cancel task", "section": "s2"})
    assert out["view"] == "focus"


def test_apply_view_replaces_body():
    page = {"url": "u", "markdown": PAGE}
    out = views.apply(page, {"toc": True})
    assert out["view"] == "toc" and "markdown" not in out
    out = views.apply(page, {"must_contain": ["CancelledError"]})
    assert out["view"] == "must_contain" and "markdown" not in out


def test_apply_pages_skips_non_dicts():
    pages = [{"markdown": "a" * 20}, None, "junk", {"markdown": "b"}]
    out = views.apply_to_pages(pages, {"max_chars": 5})
    assert len(out) == 2
    assert [p["returned"] for p in out] == [5, 1]


def test_apply_without_content_key_is_untouched():
    page = {"url": "u", "status_code": 403, "warning": "no content"}
    assert views.apply(page, {"focus": "x"}) == page


# --- regressions found by driving the real Hermes registry ----------------

def test_must_contain_accepts_a_bare_string():
    """A model may send one string. Iterating it asks about single
    characters and reports a match on any page containing them."""
    out = views.apply({"markdown": PAGE}, {"must_contain": "CancelledError"})
    assert [v["needle"] for v in out["verdicts"]] == ["CancelledError"]
    assert out["overall"] == "match"
    out = views.apply({"markdown": PAGE}, {"must_contain": "zzz-absent"})
    assert out["overall"] == "no_match"


def test_must_contain_string_never_splits_into_characters():
    out = views.apply({"markdown": "# Title\n\nplain body\n"},
                      {"must_contain": "shield"})
    needles = [v["needle"] for v in out["verdicts"]]
    assert needles == ["shield"]
    assert out["overall"] == "no_match"


def test_non_numeric_max_chars_is_a_clean_view_error():
    page = {"markdown": PAGE}
    for bad in ("big", True, 0, -5):
        try:
            views.apply(page, {"max_chars": bad})
        except views.ViewError as exc:
            assert "max_chars" in str(exc)
        else:
            raise AssertionError(f"max_chars={bad!r} must be refused")
    # A numeric string is a legitimate form and must still work.
    assert views.apply(page, {"max_chars": "40"})["returned"] == 40


def test_focus_matches_accented_words():
    doc = views.parse("# Docs\n\nPerché il timeout è importante per "
                      "l'attività in corso.\n")
    out = views.focus(doc, "perché attività")
    assert out["passages"] and out["fallback"] is False


def test_views_refuse_non_markdown_content():
    page = {"url": "u", "html": "<h1>x</h1><p>body</p>"}
    for args in ({"toc": True}, {"focus": "body"}, {"must_contain": ["x"]},
                 {"section": "x"}):
        try:
            views.apply(page, args)
        except views.ViewError as exc:
            assert "markdown" in str(exc)
        else:
            raise AssertionError(f"{args} on html must be refused")
    # Without a view the html read is still capped and resumable.
    out = views.apply(page, {"max_chars": 5})
    assert out["html"] == "<h1>x" and out["truncated"] is True


def test_focus_stays_within_one_total_budget():
    md = ("# T\n\n" + "task " * 2000 + "\n\n## S\n\n" + "cancel task " * 500)
    out = views.focus(views.parse(md), "cancel task", max_chars=600)
    total = sum(len(p["text"]) for p in out["passages"])
    assert total <= 620, total  # 600 plus one ellipsis per passage
    assert out["returned"] >= 1


def test_must_contain_counts_agree_within_scope():
    """A keyword that only appears in a heading is still on the page: an
    unscoped read must report one consistent count, not block-count."""
    out = views.must_contain(views.parse("# Timeouts\n\nno keyword here\n"),
                             ["Timeouts"])
    verdict = out["verdicts"][0]
    assert verdict["verdict"] == "match"
    assert verdict["count"] == verdict["count_on_page"] == 1


def test_toc_is_capped():
    md = "".join(f"## Section number {i}\n\nbody {i}\n\n" for i in range(300))
    out = views.toc(views.parse(md), max_chars=500)
    assert out["total_sections"] == 300
    assert out["truncated"] is True
    assert 0 < out["returned"] < out["total_sections"]


def test_toc_not_truncated_when_it_fits():
    out = views.toc(views.parse(PAGE))
    assert out["truncated"] is False
    assert out["total_sections"] == out["returned"] == 4


def test_apply_pages_shares_one_total_budget():
    """A 30-page crawl must not return 30 x max_chars."""
    pages = [{"markdown": "word " * 3000} for _ in range(30)]
    out = views.apply_to_pages(pages, {}, default_max_chars=12000,
                               total_chars=48000)
    total = sum(p["returned"] for p in out)
    assert total <= 48000 + 30 * 2, total  # ellipsis slack per page
    assert all(p["next_offset"] for p in out)  # each page still resumable


def test_apply_pages_respects_the_smaller_of_the_two_caps():
    pages = [{"markdown": "x" * 50000} for _ in range(3)]
    out = views.apply_to_pages(pages, {"max_chars": 1000}, total_chars=48000)
    assert [p["returned"] for p in out] == [1000, 1000, 1000]
    out = views.apply_to_pages(pages, {}, default_max_chars=12000,
                               total_chars=1500)
    assert all(p["returned"] <= 500 for p in out)  # floor keeps pages readable
    assert sum(p["returned"] for p in out) <= 1500


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"PASS {name}")
    print("all checks passed")
