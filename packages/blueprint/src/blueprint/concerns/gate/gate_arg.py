"""Gate arg: a parameter its body compares against fixed words carries an `[arg(pattern=...)]` (shelf-zc4m.5)."""

from __future__ import annotations

import re

from blueprint import gate_graph
from blueprint.concerns.gate import gate_unreadable
from blueprint.model import Context, Finding, failing, not_applicable, passing


def _compared(name: str, body: str) -> bool:
    """The body tests parameter `name` against a fixed word: `[ "{{ name }}" = all ]`, `if ... == x`, `case "{{ name }}" in`."""
    ref = rf"\{{\{{\s*{re.escape(name)}\s*\}}\}}"
    return bool(re.search(rf"{ref}[\"']?\s*(?:==|!=|=)\s*\S|\bcase\s+[\"']?{ref}", body))


def arg(ctx: Context) -> Finding:
    """A recipe parameter that its body compares against fixed words has no `[arg]` pattern."""
    if (blind := gate_unreadable.unreadable(ctx, "its recipe parameters")) is not None:
        return blind
    gate = gate_graph.load(ctx)
    if gate is None or not gate.recipes:
        return not_applicable("no gate recipes to read")
    problems = [
        f"{name} parameter {param['name']} is compared against fixed words but has no `[arg]` pattern"
        for name, recipe in sorted(gate.recipes.items())
        for param in recipe.parameters
        if isinstance(param, dict) and param["name"] not in recipe.patterns and _compared(param["name"], recipe.body)
    ]
    if problems:
        return failing(
            "; ".join(problems),
            "add `[arg('<param>', pattern='a|b')]` above the recipe: a value outside the words fails at parse time, before the body runs "
            "(an `[arg]` that names a missing parameter is a just parse error)",
        )
    return passing("every parameter a body compares against fixed words has an `[arg]` pattern")
