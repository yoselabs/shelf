from __future__ import annotations

import re
from html import unescape
from urllib.parse import urljoin

import lxml.html

__all__ = ["to_markdown", "to_text"]

_NBSP_RE = re.compile("[\xa0\u202f]")
_WS_COLLAPSE_RE = re.compile(r"[ \t]+")
_BLANK_LINES_RE = re.compile(r"\n{3,}")
_TRAILING_WS_RE = re.compile(r"[ \t]+\n")

_BLOCK_TAGS = frozenset({"p", "div", "section", "article", "header", "footer", "aside", "blockquote", "pre"})
_HEADING_TAGS = frozenset({"h1", "h2", "h3", "h4", "h5", "h6"})
_INLINE_WRAP = {"em": "*", "i": "*", "strong": "**", "b": "**"}


def to_text(html: str) -> str:
    if not html or not html.strip():
        return ""
    root = lxml.html.fragment_fromstring(html, create_parent="div")
    text = root.text_content()
    text = unescape(text)
    text = _NBSP_RE.sub(" ", text)
    text = _WS_COLLAPSE_RE.sub(" ", text)
    return text.strip()


def to_markdown(html: str, *, base_url: str | None = None) -> str:
    if not html or not html.strip():
        return ""
    root = lxml.html.fragment_fromstring(html, create_parent="div")
    out: list[str] = []
    _render(root, out, base_url=base_url, inside_block=False)
    text = "".join(out)
    text = unescape(text)
    text = _NBSP_RE.sub(" ", text)
    text = _TRAILING_WS_RE.sub("\n", text)
    text = _BLANK_LINES_RE.sub("\n\n", text)
    return text.strip()


def _render(el: lxml.html.HtmlElement, out: list[str], *, base_url: str | None, inside_block: bool) -> None:
    tag = (el.tag or "").lower() if isinstance(el.tag, str) else ""

    marker = _INLINE_WRAP.get(tag)
    if marker is not None:
        out.append(marker)
        _render_text_and_children(el, out, base_url=base_url, inside_block=inside_block)
        out.append(marker)
    elif tag == "br":
        out.append("\n")
    elif tag == "li":
        out.append("\n- ")
        _render_text_and_children(el, out, base_url=base_url, inside_block=True)
        out.append("\n")
    elif tag == "a":
        _render_anchor(el, out, base_url=base_url)
    else:
        _render_flow(el, out, base_url=base_url, inside_block=inside_block, tag=tag)

    if el.tail:
        out.append(el.tail)


def _render_anchor(el: lxml.html.HtmlElement, out: list[str], *, base_url: str | None) -> None:
    href = el.get("href") or ""
    if base_url and href:
        href = urljoin(base_url, href)
    inner: list[str] = []
    _render_text_and_children(el, inner, base_url=base_url, inside_block=True)
    label = "".join(inner).strip()
    out.append(f"[{label}]({href})" if href else label)


def _render_flow(el: lxml.html.HtmlElement, out: list[str], *, base_url: str | None, inside_block: bool, tag: str) -> None:
    is_block = tag in _BLOCK_TAGS or tag in _HEADING_TAGS
    if is_block and inside_block is False and out and "".join(out) and not "".join(out).endswith("\n\n"):
        out.append("\n\n")

    _render_text_and_children(el, out, base_url=base_url, inside_block=inside_block or is_block)

    if is_block:
        out.append("\n\n")


def _render_text_and_children(el: lxml.html.HtmlElement, out: list[str], *, base_url: str | None, inside_block: bool) -> None:
    if el.text:
        out.append(el.text)
    _render_children(el, out, base_url=base_url, inside_block=inside_block)


def _render_children(el: lxml.html.HtmlElement, out: list[str], *, base_url: str | None, inside_block: bool) -> None:
    for child in el:
        _render(child, out, base_url=base_url, inside_block=inside_block)
