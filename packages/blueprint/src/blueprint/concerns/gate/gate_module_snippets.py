"""Gate module-snippets: the plugin snippets composed into a module do not collide (shelf-zc4m.7).

Three failures: two snippets of one module define the same recipe, the repo's `<folder>/mod.just` redefines a snippet's recipe (the
snippet is silently replaced, or just refuses the duplicate), a snippet names the frameworks a module declares but a stack it does not
have (it is never composed).
"""

from __future__ import annotations

from blueprint import node_gate, snippets
from blueprint.concerns.gate.gate_module_declared import mod_just_text
from blueprint.model import Context, Finding, failing, not_applicable, passing
from blueprint.profile import load_state


def module_snippets(ctx: Context) -> Finding:
    """Every declared module's snippets are disjoint from each other, from its mod.just, and fit its stacks."""
    modules = [m for m in load_state(ctx.repo).modules if m.path != "."]
    if not modules or not snippets.asked(snippets.PLUGIN_DIR, load_state(ctx.repo).plugins):
        return not_applicable("no declared module or no plugin snippet")
    composed = 0
    for module in modules:
        name = node_gate.module_name(module.path)
        chosen = snippets.applicable(ctx.repo, module)
        composed += len(chosen)
        if wrong := snippets.mismatched(ctx.repo, module):
            s = wrong[0]
            return failing(
                f"snippet {s.name!r} of plugin {s.plugin!r} is for stack {s.stack!r}, but module {name!r} is {module.stack!r}"
                f" and declares {', '.join(s.frameworks)}: it is never composed",
                f"declare the module with stack {s.stack!r}, or take {', '.join(s.frameworks)} out of its frameworks",
            )
        owners: dict[str, str] = {}
        for s in chosen:
            for recipe in snippets.recipes(snippets.body(s)):
                if recipe in owners and owners[recipe] != s.name:
                    return failing(
                        f"module {name!r}: snippets {owners[recipe]!r} and {s.name!r} both define recipe {recipe!r}",
                        "rename the recipe in one plugin snippet, or switch one plugin off in [plugins]",
                    )
                owners[recipe] = s.name
        mine = set(snippets.recipes(mod_just_text(ctx.repo, module.path)))
        if clash := sorted(mine & set(owners)):
            return failing(
                f"{node_gate.module_justfile(module.path)} redefines {', '.join(clash)}, which the {owners[clash[0]]!r} snippet defines",
                f"rename the recipe in {node_gate.module_justfile(module.path)}: a snippet recipe is the plugin's, a custom one is yours",
            )
    return passing(f"{composed} snippet(s) composed into {len(modules)} module(s), none colliding")
