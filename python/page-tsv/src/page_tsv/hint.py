from __future__ import annotations

from typing import TYPE_CHECKING

from page_tsv.inference import EncodingPlan
from page_tsv.render import render_llm
from page_tsv.response import Page, Response

if TYPE_CHECKING:
    from page_tsv.formats import FormatHint


def _plan_for_hint(format_hint: FormatHint) -> EncodingPlan:
    if format_hint == "tsv":
        return EncodingPlan("tsv")
    if format_hint == "page-tsv":
        return EncodingPlan("page-tsv")
    return EncodingPlan("json")


def format_response(raw: object, *, format_hint: FormatHint = "auto") -> Response:
    if format_hint == "page-tsv" and not isinstance(raw, Page):
        msg = f"format_hint='page-tsv' requires a Page instance, got {type(raw).__name__}"
        raise TypeError(msg)

    rendered = render_llm(raw, plan=_plan_for_hint(format_hint))
    return Response(data=rendered.text, format=rendered.format)


__all__ = ["format_response"]
