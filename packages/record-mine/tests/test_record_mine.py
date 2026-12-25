from __future__ import annotations

import pathlib

import pytest
from record_mine import extract_records


def _repo_card(i: int) -> str:
    return (
        '<article class="Box-row">'
        f'<a href="/login?return_to=%2Fowner{i}%2Frepo{i}">Star</a>'
        f'<h2 class="h3"><a href="/owner{i}/repo{i}">owner{i} / repo{i}</a></h2>'
        f"<p>A description of repository number {i} explaining what it does.</p>"
        "</article>"
    )


_FLAT_LISTING = (
    "<html><body>"
    '<ul class="MarketingNavigation">'
    + "".join(
        f'<li><a href="/features/{x}">{x} — build better software with help</a></li>'
        for x in ("copilot", "actions", "codespaces", "security", "issues", "sponsors")
    )
    + "</ul>"
    '<div class="Box">' + "".join(_repo_card(i) for i in range(8)) + "</div>"
    "</body></html>"
)


def _comment(i: int, body: str, replies: str = "") -> str:
    return (
        '<li class="comment">'
        f'<h4 class="byline"><a href="/u/user{i}">user{i}</a></h4>'
        f'<div class="comment_text">{body}</div>'
        f'<ol class="comments">{replies}</ol>'
        "</li>"
    )


_THREAD = (
    '<html><body><ol class="comments">'
    + _comment(
        0,
        "Top comment zero with a real sentence of discussion text here.",
        _comment(10, "A reply to comment zero that also says something substantive."),
    )
    + _comment(
        1,
        "Top comment one offering an opinion about the topic at some length.",
        _comment(11, "A reply to comment one continuing the thread with more words."),
    )
    + _comment(
        2,
        "Top comment two raising a separate point worth a few words of text.",
        _comment(12, "A reply to comment two wrapping up the discussion nicely here."),
    )
    + "</ol></body></html>"
)

_REFERENCE_DOC = (
    "<html><body><article>"
    + "".join(
        f'<section><h2>Section {i}</h2><p>Reference text for section {i} with a <a href="/api/{i}">symbol link</a> here.</p></section>'
        for i in range(6)
    )
    + "</article></body></html>"
)

_SCATTERED_CHROME = (
    "<html><body>"
    + "".join(
        f'<div class="col-{i}">'
        f'<div class="menu-item"><h3>Menu {i}</h3>'
        f'<a href="/go/{i}">navigate to section {i} of the site here</a></div>'
        "</div>"
        for i in range(8)
    )
    + "</body></html>"
)

_ARTICLE_PROSE = (
    "<html><body><article><h1>The Article Title</h1>"
    + "".join(
        f'<p class="para">Paragraph {i} of ordinary article prose that mentions '
        f'<a href="/ref/{i}">a reference</a> and continues for a while longer.</p>'
        for i in range(8)
    )
    + "</article></body></html>"
)

_SHELL = '<html><body><div id="root"></div><script>window.__APP__={}</script></body></html>'


def test_flat_listing_is_located_at_depth_zero() -> None:
    rs = extract_records(_FLAT_LISTING)
    assert rs is not None
    assert len(rs.records) == 8
    assert "article" in rs.child_signature
    assert "Box-row" in rs.child_signature
    assert all(r.depth == 0 for r in rs.records)
    assert rs.max_depth == 0
    assert rs.is_threaded is False


def test_threaded_discussion_carries_depth() -> None:
    rs = extract_records(_THREAD)
    assert rs is not None
    assert len(rs.records) == 6
    assert rs.is_threaded is True
    assert rs.max_depth == 1
    assert rs.records[0].depth == 0
    assert rs.records[1].depth == 1


def test_threaded_record_text_is_own_scope_no_double_counting() -> None:
    rs = extract_records(_THREAD)
    assert rs is not None
    top, reply = rs.records[0], rs.records[1]
    assert "Top comment zero" in top.text
    assert "reply to comment zero" not in top.text
    assert "reply to comment zero" in reply.text


def test_reference_doc_sections_are_rejected() -> None:
    assert extract_records(_REFERENCE_DOC) is None


def test_scattered_chrome_is_rejected() -> None:
    assert extract_records(_SCATTERED_CHROME) is None


def test_article_prose_paragraphs_are_rejected() -> None:
    assert extract_records(_ARTICLE_PROSE) is None


def test_near_empty_shell_yields_no_region() -> None:
    assert extract_records(_SHELL) is None


def test_empty_and_malformed_yield_no_region() -> None:
    assert extract_records("") is None
    assert extract_records("   ") is None


def test_each_record_keeps_slug_text_and_all_links() -> None:
    rs = extract_records(_FLAT_LISTING)
    assert rs is not None
    first = rs.records[0]
    assert "owner0 / repo0" in first.markdown
    hrefs = {href for _, href in first.links}
    assert any("/login" in h for h in hrefs)
    assert any(h.endswith("/owner0/repo0") for h in hrefs)
    assert len(first.links) >= 2


def test_heading_link_is_the_heading_link_not_index_zero() -> None:
    rs = extract_records(_FLAT_LISTING)
    assert rs is not None
    first = rs.records[0]
    assert first.heading_link is not None
    assert first.heading_link[1].endswith("/owner0/repo0")
    assert first.heading_text == "owner0 / repo0"


def test_base_url_resolves_relative_hrefs() -> None:
    rs = extract_records(_FLAT_LISTING, base_url="https://github.com")
    assert rs is not None
    assert rs.records[0].heading_link == ("owner0 / repo0", "https://github.com/owner0/repo0")


def test_record_markdown_leads_with_heading_link_then_body_without_duplication() -> None:
    rs = extract_records(_FLAT_LISTING, base_url="https://github.com")
    assert rs is not None
    first = rs.records[0]
    lines = first.markdown.split("\n")
    assert lines[0] == "- [owner0 / repo0](https://github.com/owner0/repo0)"
    body_lines = lines[1:]
    body_blob = " ".join(body_lines)
    assert "owner0 / repo0" not in body_blob


def test_to_markdown_labels_flat_vs_threaded() -> None:
    flat = extract_records(_FLAT_LISTING)
    threaded = extract_records(_THREAD)
    assert flat is not None
    assert threaded is not None
    assert flat.to_markdown().startswith("### Listing (8 records)")
    assert threaded.to_markdown().startswith("### Discussion (6 comments)")


_FIXTURES = pathlib.Path(__file__).parent / "fixtures"


def _definition_listing(n: int) -> str:
    rows = "".join(
        f"<dt><a href='/abs/26{i:02d}.0001'>arXiv:26{i:02d}.0001</a></dt>"
        f"<dd><div class='meta'><span>Title: Record number {i} on some subject</span>"
        f"<span>Authors: A. Author, B. Author</span>"
        f"<p>An abstract-like description of record {i}, long enough to be content-bearing.</p>"
        "</div></dd>"
        for i in range(n)
    )
    return f"<html><body><dl id='articles'>{rows}</dl></body></html>"


def test_definition_list_listing_is_a_record_region() -> None:
    rs = extract_records(_definition_listing(12))

    assert rs is not None, "a 12-record definition list read as no record region"
    assert len(rs.records) == 12
    assert rs.records[0].heading_text
    assert rs.records[0].heading_link
    assert "/abs/2600.0001" in rs.records[0].heading_link[1]


def test_definition_list_below_the_floor_is_not_a_region() -> None:
    assert extract_records(_definition_listing(2)) is None


def test_captured_arxiv_listing_yields_its_records() -> None:
    html = (_FIXTURES / "arxiv_list_cs_CL_recent.html").read_text()

    rs = extract_records(html, base_url="https://arxiv.org/list/cs.CL/recent")

    assert rs is not None, "the captured arXiv listing read as no record region"
    assert len(rs.records) >= 25
    joined = " ".join(r.markdown for r in rs.records)
    assert "arxiv.org/abs/" in joined or "/abs/" in joined


_NORMATIVE_HEADINGS = (
    ('<h1 class="t">', "</h1>"),
    ('<h2 class="t">', "</h2>"),
    ('<h3 class="t">', "</h3>"),
    ('<h4 class="t">', "</h4>"),
    ('<h5 class="t">', "</h5>"),
    ('<h6 class="t">', "</h6>"),
    ('<div role="heading" aria-level="2" class="t">', "</div>"),
)


def _card_titled(i: int, open_tag: str, close_tag: str) -> str:
    return (
        '<article class="Box-row">'
        f'<a href="/login?return_to=%2Fowner{i}%2Frepo{i}">Star</a>'
        f'{open_tag}<a href="/owner{i}/repo{i}">owner{i} / repo{i}</a>{close_tag}'
        f"<p>A description of repository number {i} explaining what it does.</p>"
        "</article>"
    )


def _listing_titled(open_tag: str, close_tag: str) -> str:
    return '<html><body><div class="Box">' + "".join(_card_titled(i, open_tag, close_tag) for i in range(8)) + "</div></body></html>"


@pytest.mark.parametrize(("open_tag", "close_tag"), _NORMATIVE_HEADINGS)
def test_every_normative_heading_spelling_satisfies_the_guard(open_tag: str, close_tag: str) -> None:
    rs = extract_records(_listing_titled(open_tag, close_tag))

    assert rs is not None, f"{open_tag!r} was not read as a heading"
    assert len(rs.records) == 8
    assert rs.records[0].heading_text == "owner0 / repo0"
    assert rs.records[0].heading_link is not None
    assert rs.records[0].heading_link[1] == "/owner0/repo0"


def test_a_non_heading_title_is_rejected() -> None:
    assert extract_records(_listing_titled('<span class="t">', "</span>")) is None
