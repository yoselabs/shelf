from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from datetime import date, datetime
from functools import partial

import trafilatura
from convert_md import convert_html
from selectolax.parser import HTMLParser, Node


@dataclass(slots=True, frozen=True)
class ExtractedHeading:
    level: int
    text: str


@dataclass(slots=True, frozen=True)
class ExtractedLink:
    anchor: str
    href: str
    role: str = "primary"


@dataclass(slots=True, frozen=True)
class ExtractedContent:
    content_md: str
    title: str | None = None
    byline: str | None = None
    published: date | None = None
    headings: list[ExtractedHeading] = field(default_factory=list)
    links: list[ExtractedLink] = field(default_factory=list)
    score: float | None = None


_ROLE_TAG_MAP: dict[str, str] = {
    "nav": "nav",
    "footer": "footer",
    "header": "meta",
    "aside": "meta",
    "article": "primary",
    "main": "primary",
}


def _classify_link_role(node: Node) -> str:
    parent = node.parent
    while parent is not None:
        tag = (parent.tag or "").lower()
        if tag in _ROLE_TAG_MAP:
            return _ROLE_TAG_MAP[tag]
        attrs = parent.attributes
        if attrs:
            role = (attrs.get("role") or "").lower()
            if role == "navigation":
                return "nav"
            if role == "contentinfo":
                return "footer"
            if role == "banner":
                return "meta"
            if role in {"main", "article"}:
                return "primary"
        parent = parent.parent
    return "primary"


def _contact_label(href: str) -> str | None:
    lowered = href.lower()
    for scheme in ("mailto:", "tel:"):
        if lowered.startswith(scheme):
            value = href[len(scheme) :].split("?", 1)[0].strip()
            return value or None
    return None


def _parse_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return datetime.strptime(value[:10], "%Y-%m-%d").date()  # noqa: DTZ007
    except ValueError:
        return None


def _extract_sync(
    html: str,
    url: str,
    *,
    include_links: bool = False,
    include_comments: bool = False,
    include_tables: bool = True,
) -> ExtractedContent:
    result = convert_html(
        html,
        url=url,
        include_links=include_links,
        include_comments=include_comments,
        include_tables=include_tables,
    )
    content_md = result.body_markdown

    title: str | None = None
    byline: str | None = None
    published: date | None = None
    metadata = trafilatura.extract_metadata(html)
    if metadata is not None:
        title = metadata.title or None
        byline = metadata.author or None
        published = _parse_date(getattr(metadata, "date", None))

    headings: list[ExtractedHeading] = []
    links: list[ExtractedLink] = []
    tree = HTMLParser(html)
    for node in tree.css("h1, h2, h3, h4, h5, h6"):
        level = int(node.tag[1])
        text = (node.text() or "").strip()
        if text:
            headings.append(ExtractedHeading(level=level, text=text))
    for a in tree.css("a[href]"):
        href = a.attributes.get("href") or ""
        anchor = (a.text() or "").strip()
        if not href:
            continue
        if not anchor:
            derived = _contact_label(href)
            if derived is None:
                continue
            anchor = derived
        role = _classify_link_role(a)
        links.append(ExtractedLink(anchor=anchor, href=href, role=role))

    return ExtractedContent(
        content_md=content_md,
        title=title,
        byline=byline,
        published=published,
        headings=headings,
        links=links,
        score=None,
    )


async def extract_markdown(
    html: str,
    url: str,
    *,
    include_links: bool = False,
    include_comments: bool = False,
    include_tables: bool = True,
) -> ExtractedContent:
    return await asyncio.to_thread(
        partial(
            _extract_sync,
            html,
            url,
            include_links=include_links,
            include_comments=include_comments,
            include_tables=include_tables,
        )
    )


def _flatten_jsonld(obj: object, prefix: str, out: dict[str, str]) -> None:
    if not isinstance(obj, dict):
        return
    for key, value in obj.items():
        if isinstance(value, str | int | float | bool):
            out[f"{prefix}.{key}"] = str(value)


def parse_metadata(html: str) -> dict[str, str]:
    out: dict[str, str] = {}
    tree = HTMLParser(html)

    for meta in tree.css("meta[property^='og:']"):
        prop = meta.attributes.get("property") or ""
        content = meta.attributes.get("content") or ""
        if prop and content:
            key = prop.replace(":", ".", 1)
            out[key] = content

    for meta in tree.css("meta[name^='twitter:']"):
        name = meta.attributes.get("name") or ""
        content = meta.attributes.get("content") or ""
        if name and content:
            key = name.replace(":", ".", 1)
            out[key] = content

    jsonld_nodes = tree.css("script[type='application/ld+json']")
    if jsonld_nodes:
        raw = (jsonld_nodes[0].text() or "").strip()
        if raw:
            try:
                obj = json.loads(raw)
                first = obj[0] if isinstance(obj, list) and obj else obj
                _flatten_jsonld(first, "jsonld[0]", out)
            except (ValueError, IndexError):
                pass

    return out


__all__ = (
    "ExtractedContent",
    "ExtractedHeading",
    "ExtractedLink",
    "extract_markdown",
    "parse_metadata",
)
