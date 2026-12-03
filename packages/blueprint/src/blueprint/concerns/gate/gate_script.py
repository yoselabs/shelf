"""Gate script: a recipe body runs as `[script]` through the one strict interpreter, not as a hand-written shebang (shelf-zc4m.4)."""

from __future__ import annotations

from blueprint import gate_graph
from blueprint.concerns.gate import gate_unreadable
from blueprint.model import Context, Finding, failing, not_applicable, passing


def _runs_shell(script: object) -> bool:
    """A `[script]` recipe that runs a shell: bare (just's default `sh -eu`), or naming bash, sh, dash or ksh."""
    return script is None or (isinstance(script, dict) and script.get("command") in {"bash", "sh", "dash", "ksh"})


def script(ctx: Context) -> Finding:
    """No shell shebang recipe that `[script]` could replace; no `[script('bash')]` where the setting that carries pipefail is missing."""
    if (blind := gate_unreadable.unreadable(ctx, "its recipe forms")) is not None:
        return blind
    gate = gate_graph.load(ctx)
    if gate is None or not gate.recipes:
        return not_applicable("no gate recipes to read")
    problems: list[str] = []
    for name, recipe in sorted(gate.recipes.items()):
        # A module has settings of its own: the setting that counts is the one in the module's text, not the root's.
        module = name.rpartition("::")[0]
        declared = bool(gate_graph.SCRIPT_INTERPRETER_DECLARED.search(gate.modules.get(module, gate.text) if module else gate.text))
        if recipe.is_shebang and gate_graph.SHELL_SHEBANG.match(recipe.body.lstrip().split("\n", 1)[0]):
            problems.append(f"{name} is a shell shebang recipe: `[script]` under the script-interpreter setting does the same")
        elif not declared and _runs_shell(recipe.script):
            where = f"module {module}" if module else "the justfile"
            form = "`[script]`" if recipe.script is None else "`[script('bash')]`"
            problems.append(f"{name} is {form} with no `set script-interpreter` in {where}: it runs without pipefail")
    if problems:
        return failing(
            "; ".join(problems),
            f"mark the recipe a bare `[script]` and drop its shebang and `set -euo pipefail`; declare `{gate_graph.SCRIPT_INTERPRETER}` "
            "once (`blueprint gate render` writes it into base.just)",
        )
    return passing("no shell shebang recipe, and every `[script('bash')]` has the interpreter setting")
