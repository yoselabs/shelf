from __future__ import annotations

from blueprint import gate_graph
from blueprint.model import Context, Finding, not_checked, not_set_up


def unreadable(ctx: Context, what: str) -> Finding | None:
    if gate_graph.has_makefile_only(ctx):
        return not_set_up(
            f"not set up because the gate is unreadable: the gate is a Makefile, which blueprint never reads, so {what} cannot be judged",
            "port the gate to a justfile (gate.runner has the steps)",
        )
    gate = gate_graph.load(ctx)
    if gate is not None and gate.unread:
        return not_checked(f"not checked because the gate is unreadable ({gate.unread}), so {what} cannot be judged")
    return None
