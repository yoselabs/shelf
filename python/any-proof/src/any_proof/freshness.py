from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from any_proof.model import Item, Point
    from any_proof.repo import Repo


def stale_reason(item: Item, point: Point, repo: Repo, tip: str) -> str | None:
    if item.recipe != point.recipe_digest():
        return "the recipe changed since this was made"
    if point.scope:
        if item.scope_tree != repo.tree(tip, point.scope):
            return f"files this point watches changed since {item.commit[:8]}"
        return None
    if item.tree != repo.tree(tip):
        return f"the tree changed since {item.commit[:8]}"
    return None
