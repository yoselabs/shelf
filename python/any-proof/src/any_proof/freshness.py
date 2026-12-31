from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from any_proof.model import Item, Point
    from any_proof.repo import Repo


def stale_reason(item: Item, point: Point, repo: Repo, tip: str) -> str | None:
    if item.recipe != point.recipe_digest():
        return "the recipe changed since this was made"
    if item.tree == repo.tree(tip):
        return None
    if point.scope and item.scope_tree == repo.tree(tip, point.scope):
        return None
    return f"files this point depends on changed since {item.commit[:8]}" if point.scope else f"the tree changed since {item.commit[:8]}"
