"""Gate code-owned: every code file belongs to a `[[module]]`, hidden folders included (shelf-qoh5.2).

The list is `blueprint.code_files`, the same one the linters read.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint import code_files
from blueprint.model import Finding, failing, not_applicable, passing
from blueprint.profile import load_state

if TYPE_CHECKING:
    from blueprint.model import Context

_SHOWN = 10


def code_owned(ctx: Context) -> Finding:
    """A code file in no module, and no owner's exception, fails: unowned code is code nobody said how to judge."""
    found = code_files.code_files(ctx.repo, ctx.listing())
    if found is None:
        return ctx.not_a_repository()
    if not found:
        return not_applicable("no code file")
    modules = tuple((m.path, m.stack) for m in load_state(ctx.repo, ctx.today).modules)
    loose = [f for f in found if not code_files.owned(f, modules)]
    excepted = code_files.exceptions(ctx.repo, ctx.today)
    loose = [f for f in loose if not (excepted(f.path) and ctx.excused(code_files.ROW, f.path))]
    if not loose:
        return passing(f"{len(found)} code file(s), each in a module")
    shown = ", ".join(f.path for f in loose[:_SHOWN]) + (f" and {len(loose) - _SHOWN} more" if len(loose) > _SHOWN else "")
    unread = [f.path for f in loose if f.language == code_files.UNKNOWN]
    note = f" No linter reads the interpreter of {', '.join(unread[:_SHOWN])}: rewrite it in a language blueprint lints." if unread else ""
    return failing(
        f"{len(loose)} of {len(found)} code file(s) in no [[module]]: {shown}",
        "declare in .config/blueprint.toml a [[module]] (path, stack; no project file needed): "
        f'stack = "{code_files.PYTHON}", "{code_files.NODE}" or "{code_files.SHELL}" '
        f'above each, or delete the file; an exception is the owner\'s alone: [[override]] id = "{code_files.ROW}" with a scope, a '
        f"reason and an expiry.{note}",
    )
