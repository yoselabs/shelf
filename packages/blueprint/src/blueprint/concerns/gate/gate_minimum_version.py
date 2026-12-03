"""Gate minimum-version: the just text declares the oldest just it runs on (shelf-zc4m.3)."""

from __future__ import annotations

from blueprint import gate_graph
from blueprint.model import Context, Finding, FixedBy, failing, not_applicable, passing


def minimum_version(ctx: Context) -> Finding:
    """`set minimum-version` is declared in the justfile or a part it imports, so an older just says which version it needs."""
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
