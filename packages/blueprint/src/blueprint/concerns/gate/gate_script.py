"""Gate script: a recipe body runs as `[script]` through the one strict interpreter, not as a hand-written shebang (shelf-zc4m.4)."""

from __future__ import annotations

from blueprint import gate_graph
from blueprint.concerns.gate import gate_unreadable
from blueprint.model import Context, Finding, failing, not_applicable, passing


def script(ctx: Context) -> Finding:
    """No bash shebang recipe that `[script]` could replace; no `[script('bash')]` where the setting that carries pipefail is missing."""
    if (blind := gate_unreadable.unreadable(ctx, "its recipe forms")) is not None:
        return blind
    gate = gate_graph.load(ctx)
    if gate is None or not gate.recipes:
        return not_applicable("no gate recipes to read")
    declared = bool(gate_graph.SCRIPT_INTERPRETER_DECLARED.search(gate.text))
    problems: list[str] = []
    for name, recipe in sorted(gate.recipes.items()):
        if recipe.is_shebang and "bash" in recipe.body.lstrip().split("\n", 1)[0]:
            problems.append(f"{name} is a bash shebang recipe: `[script]` under the script-interpreter setting does the same")
        elif isinstance(recipe.script, dict) and not declared:
            problems.append(f"{name} is `[script('bash')]` with no `set script-interpreter` in the justfile: pipefail is off")
    if problems:
        return failing(
            "; ".join(problems),
            f"mark the recipe a bare `[script]` and drop its shebang and `set -euo pipefail`; declare `{gate_graph.SCRIPT_INTERPRETER}` "
            "once (`blueprint gate render` writes it into base.just)",
        )
    return passing("no bash shebang recipe, and every `[script('bash')]` has the interpreter setting")
