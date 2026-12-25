from __future__ import annotations

import posixpath
from typing import TYPE_CHECKING

from blueprint import import_moves, import_survey, reads
from blueprint.fix import Fix
from blueprint.model import FixedBy, check, failing, not_applicable, not_checked, passing

if TYPE_CHECKING:
    from collections.abc import Callable

    from blueprint.model import Context, Finding

AUTO_ROW = "stack.shelf-renamed-imports"
HAND_ROW = "stack.shelf-renamed-imports-by-hand"


def _remembered(ctx: Context) -> list[import_survey.Found] | str:
    key = "renamed-imports"
    if key not in ctx.memo:
        reads.everything()
        listing = ctx.listing()
        manifests = [p for p in (listing.visible if listing else ()) if posixpath.basename(p) == "pyproject.toml"]
        try:
            ctx.memo[key] = import_survey.survey(ctx.repo, manifests)
        except ValueError as error:
            ctx.memo[key] = str(error)
    found = ctx.memo[key]
    if isinstance(found, str):
        return found
    return found if isinstance(found, list) else []


def _move_renamed_imports(ctx: Context) -> Fix | None:
    found = edits(ctx)
    return Fix(edits=found) if found else None


@check(
    AUTO_ROW,
    "no code imports a module a renamed shelf package moved: each import of the old module names the new one",
    layer="stack",
    fix=_move_renamed_imports,
)
def moved_imports(ctx: Context) -> Finding:
    found = _remembered(ctx)
    if isinstance(found, str):
        return not_checked(found)
    if lines := import_survey.moves(found):
        return failing(
            "; ".join(lines),
            "run `blueprint apply`: it changes the module name of each import and nothing else of the file",
            FixedBy.AUTO,
        )
    return passing("no import names a module a renamed shelf package moved") if found else not_applicable("no code names a moved module")


@check(
    HAND_ROW,
    "no code names a moved module in a way only an agent can edit (a submodule, a string); the pin move waits for each",
    layer="stack",
)
def moved_imports_by_hand(ctx: Context) -> Finding:
    found = _remembered(ctx)
    if isinstance(found, str):
        return not_checked(found)
    if lines := import_survey.by_hand(found):
        return failing(
            "; ".join(lines),
            "edit each site to the new module (see shelf_sources.toml [renamed_imports]), then run bare `blueprint` again",
        )
    return passing("no site needs a hand edit") if found else not_applicable("no code names a moved module")


def edits(ctx: Context) -> dict[str, Callable[[str], str]]:
    found = _remembered(ctx)
    return {
        f.file: (lambda text, old=f.old, new=f.new: import_moves.rewrite(text, import_moves.find(text, old, new)))
        for f in ([] if isinstance(found, str) else found)
        if any(s.mechanical for s in f.sites)
    }
