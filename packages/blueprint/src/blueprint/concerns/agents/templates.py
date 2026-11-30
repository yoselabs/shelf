"""`agents.templates-current`: the docs/agents files copied from a shelf template are not behind it (shelf-ycd).

Waivable like any row (ADR 0018). Copies that predate the marker are `unmarked` and fail until `blueprint template --update`
adopts them, keeping their text below the additions marker.
"""

from __future__ import annotations

from blueprint import template
from blueprint.model import Context, Finding, FixedBy, check, failing, not_applicable, not_checked, passing

_FIX = (
    "`uv run blueprint template --diff` shows the change; `uv run blueprint template --update` applies it "
    "and keeps what is below the additions marker"
)


@check(
    "agents.templates-current",
    "each docs/agents file copied from a shelf template carries its version marker and is not behind the template",
    layer="agent",
)
def templates_current(ctx: Context) -> Finding:
    """One finding for every copy not `current`: behind, edited above the marker, or with no marker."""
    if not ctx.path(template.FOLDER).is_dir():
        return not_applicable(f"no {template.FOLDER}/ folder")
    folder = template.templates_dir()
    if folder is None:
        return not_checked("the shelf's agent-doc templates (the any-knowledge package) are not installed here")
    found = template.copies(ctx.repo, folder)
    if not found:
        return not_applicable(f"no file in {template.FOLDER}/ has a template")
    late = [
        f"{template.FOLDER}/{name}.md ({kind})"
        for name, copy, source in found
        if (kind := template.status(copy.read_text(encoding="utf-8"), source)) != "current"
    ]
    if late:
        return failing(f"behind or unmarked: {', '.join(late)}", _FIX, FixedBy.AGENT)
    return passing(f"{len(found)} copied templates, each at the template's version")
