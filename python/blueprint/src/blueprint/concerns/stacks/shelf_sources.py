from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint import shelf_sources
from blueprint.model import check, failing, not_applicable, passing
from blueprint.tools import uv as uv_tool

if TYPE_CHECKING:
    from blueprint.model import Context, Finding


@check(
    "stack.shelf-sources",
    "every shelf git source in [tool.uv.sources] shares one tag and one URL spelling, and override-dependencies re-pins no shelf package",
    layer="stack",
)
def shelf_sources_agree(ctx: Context) -> Finding:
    pyproject = ctx.toml(ctx.py(uv_tool.PROJECT))
    shelf = shelf_sources.sources(pyproject)
    if not shelf:
        return not_applicable("no shelf git source in pyproject.toml")
    found = shelf_sources.problems(pyproject)
    if found:
        remedy = (
            f"in {ctx.py(uv_tool.PROJECT)}, remove shelf package re-pins from [tool.{uv_tool.TABLE}] override-dependencies; "
            f"give the shelf entries in [tool.uv.sources] one tag ({shelf_sources.snapshot_tag()}) and git URL "
            f"{shelf_sources.canonical_url()}; run bare `blueprint` to review the remaining migration; "
            "apply performs only ready migration steps, and blocked decisions require resolution first"
        )
        return failing("; ".join(found), remedy)
    return passing(f"{len(shelf)} shelf sources at one tag and one spelling")
