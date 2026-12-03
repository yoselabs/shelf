"""Gate arg: a parameter its body compares against fixed words carries an `[arg(pattern=...)]` (shelf-zc4m.5)."""

from __future__ import annotations

import re

from blueprint import gate_graph
from blueprint.concerns.gate import gate_unreadable
from blueprint.model import Context, Finding, failing, not_applicable, passing


def _compared(name: str, body: str) -> bool:
    """The body tests `name` against a fixed word: `[ "{{ name }}" = all ]`, `[[ all == {{ name }} ]]`, `=~`, `case "{{ name }}" in`."""
    ref = rf"\{{\{{\s*{re.escape(name)}\s*\}}\}}"
    op = r"(?:==|!=|=~|=)"
    return bool(re.search(rf"{ref}[\"']?\s*{op}\s*\S|{op}\s*[\"']?{ref}|\bcase\s+[\"']?{ref}", body))


def _documented_enum(name: str, doc: str) -> bool:
    """The recipe's comment lists the parameter's words: `scope=changed|all`, `scope: changed|all`, `scope (changed|all)`."""
    return bool(re.search(rf"\b{re.escape(name)}\b\s*[=:(]\s*\w[\w-]*(?:\|\w[\w-]*)+", doc))


def arg(ctx: Context) -> Finding:
    """A recipe parameter that its body compares against fixed words has no `[arg]` pattern."""
    if (blind := gate_unreadable.unreadable(ctx, "its recipe parameters")) is not None:
        return blind
    gate = gate_graph.load(ctx)
    if gate is None or not gate.recipes:
        return not_applicable("no gate recipes to read")
    problems = []
    for name, recipe in sorted(gate.recipes.items()):
        for param in recipe.parameters:
            if param.name in recipe.patterns:
                continue
            if _compared(param.name, recipe.body):
                problems.append(f"{name} parameter {param.name} is compared against fixed words but has no `[arg]` pattern")
            elif _documented_enum(param.name, recipe.doc):
                problems.append(f"{name} parameter {param.name} is documented as a set of words but has no `[arg]` pattern")
    if problems:
        return failing(
            "; ".join(problems),
            "add `[arg('<param>', pattern='a|b')]` above the recipe: a value outside the words fails at parse time, before the body runs "
            "(an `[arg]` that names a missing parameter is a just parse error)",
        )
    return passing("every parameter a body compares against fixed words has an `[arg]` pattern")
