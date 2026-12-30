from __future__ import annotations

from blueprint import gate_graph
from blueprint.fix import Fix
from blueprint.model import Context, Finding, FixedBy, failing, not_applicable, passing


def declare_minimum_version(ctx: Context) -> Fix | None:
    gate = gate_graph.load(ctx)
    if gate is None or gate_graph.MINIMUM_VERSION.search(gate.text):
        return None
    setting = f"set minimum-version := '{gate_graph.MINIMUM_JUST}'\n\n"
    return Fix(edits={gate.path: lambda text: setting + text})


def minimum_version(ctx: Context) -> Finding:
    gate = gate_graph.load(ctx)
    if gate is None:
        return not_applicable("no gate: gate.one-command reports the missing one")
    declared = gate_graph.MINIMUM_VERSION.search(gate.text)
    if declared:
        return passing(f"the justfile declares minimum-version {declared.group(1)}")
    return failing(
        "no `set minimum-version`: an older just fails on modules, `[script]` or `[arg]` with a parse error that names no version",
        f"add `set minimum-version := '{gate_graph.MINIMUM_JUST}'` to the justfile (`blueprint gate render` writes it into base.just)",
        FixedBy.AUTO,
    )
