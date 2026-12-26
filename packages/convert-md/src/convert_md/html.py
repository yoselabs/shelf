from __future__ import annotations

from typing import Literal

from convert_md.base import ConversionResult
from convert_md.results import engine_version, graded

SourceKind = Literal["web_page", "clean"]


def convert_html(
    html: str,
    *,
    url: str | None = None,
    source_kind: SourceKind = "web_page",
    include_links: bool = False,
    include_comments: bool = False,
    include_tables: bool = True,
) -> ConversionResult:
    source_size = len(html.encode("utf-8", errors="replace"))  # lossy-ok: measure

    if source_kind == "web_page":
        markdown = _extract_trafilatura(
            html,
            url=url,
            include_links=include_links,
            include_comments=include_comments,
            include_tables=include_tables,
        )
        if markdown.strip():
            return graded(markdown, f"trafilatura@{engine_version('trafilatura')}", source_size)

    markdown = _extract_html2text(html)
    if markdown.strip():
        return graded(markdown, f"html2text@{engine_version('html2text')}", source_size)

    return ConversionResult(
        body_markdown="",
        engine=f"html2text@{engine_version('html2text')}",
        fidelity="failed",
        lost=["all"],
        warnings=["conversion_failed"],
    )


def _extract_trafilatura(
    html: str,
    *,
    url: str | None,
    include_links: bool = False,
    include_comments: bool = False,
    include_tables: bool = True,
) -> str:
    try:
        import trafilatura  # noqa: PLC0415
    except ImportError:  # pragma: no cover
        return ""
    return (
        trafilatura.extract(
            html,
            url=url,
            output_format="markdown",
            include_tables=include_tables,
            include_comments=include_comments,
            include_links=include_links,
        )
        or ""
    )


def _extract_html2text(html: str) -> str:
    try:
        import html2text  # noqa: PLC0415
    except ImportError:  # pragma: no cover
        return ""
    converter = html2text.HTML2Text()
    converter.body_width = 0
    return converter.handle(html) or ""


__all__ = ["SourceKind", "convert_html"]
