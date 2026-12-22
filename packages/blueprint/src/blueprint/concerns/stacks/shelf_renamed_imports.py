"""`stack.shelf-renamed-imports`: code that still imports a module a renamed shelf package moved (shelf-nbmm.196).

Two rows share one survey (`blueprint.import_survey`):

- `stack.shelf-renamed-imports`: the sites `import_moves` can move exactly; `blueprint apply` moves them in the same apply as the pin.
- `stack.shelf-renamed-imports-by-hand`: the sites it cannot (a submodule, a string); an agent edits each, and the pin move waits.
"""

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
    """The survey, once per run; the text of why it could not be made (a manifest that does not parse) when it could not."""
    key = "renamed-imports"
    if key not in ctx.memo:
        reads.everything()  # the survey greps the tree itself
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
    """Each import of a module a renamed shelf package moved names the new module: the module name changes, nothing else of the file."""
    found = edits(ctx)
    return Fix(edits=found) if found else None


@check(
    AUTO_ROW,
    "no code imports a module a renamed shelf package moved: each import of the old module names the new one",
    layer="stack",
    fix=_move_renamed_imports,
)
def moved_imports(ctx: Context) -> Finding:
    """Every import of exactly the old module moves to the new one (`apply` does it); the rest is the by-hand row."""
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
    """Name each site `apply` cannot move exactly, with the step; the shelf pin move refuses until none is left."""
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
    """File -> the rewrite of its mechanical sites, for `apply`'s row fix."""
    found = _remembered(ctx)
    return {
        f.file: (lambda text, old=f.old, new=f.new: import_moves.rewrite(text, import_moves.find(text, old, new)))
        for f in ([] if isinstance(found, str) else found)
        if any(s.mechanical for s in f.sites)
    }
