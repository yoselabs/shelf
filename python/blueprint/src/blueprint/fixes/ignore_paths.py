from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint.fix import Fix

if TYPE_CHECKING:
    from blueprint.model import Context


def _append(text: str, paths: tuple[str, ...]) -> str:
    return text + ("\n" if text and not text.endswith("\n") else "") + "".join(f"{path}\n" for path in paths)


def _ignore(ctx: Context, paths: tuple[str, ...]) -> Fix:
    if ctx.read(".gitignore") is None:
        return Fix(creates={".gitignore": _append("", paths)})
    return Fix(edits={".gitignore": lambda text: _append(text, paths)})


def worktrees(ctx: Context) -> Fix:
    return _ignore(ctx, (".claude/worktrees/", ".worktrees/"))


def backlog_lock(ctx: Context) -> Fix:
    return _ignore(ctx, (".beads.gate.lock*",))
