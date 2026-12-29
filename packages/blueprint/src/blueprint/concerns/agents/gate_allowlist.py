from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint.concerns.agents.allowlist import allowlist_finding, gate_rules, render_allowlist
from blueprint.model import check

if TYPE_CHECKING:
    from blueprint.fix import Fix
    from blueprint.model import Context, Finding


def _render_gate_allowlist(ctx: Context) -> Fix | None:
    return render_allowlist(ctx, gate_rules(ctx))


@check(
    "agents.gate-allowlist",
    "agent settings allow the exact gate and stack-specific test calls computed from the tool manifest",
    layer="agent",
    fix=_render_gate_allowlist,
)
def gate_allowlist(ctx: Context) -> Finding:
    return allowlist_finding(ctx, gate_rules(ctx))
