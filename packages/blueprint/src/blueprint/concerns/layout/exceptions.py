from __future__ import annotations

from blueprint import approvals, grants, owner_yes
from blueprint.model import Context, Finding, FixedBy, check, failing, passing

_ID = "layout.exceptions-confirmed"
_STATEMENT = "every switch that loosens a gate records the owner's yes: decided_by owner and a confirmed_on date (ADR 0042)"
_FIX = f"{approvals.ASK}. Or delete the exception and fix what it excused (ADR 0042)"


def judge(ctx: Context) -> Finding:
    today = ctx.today or approvals.local_today()
    if unsigned := grants.unsigned(ctx.repo, today):
        return failing("; ".join(unsigned), _FIX, FixedBy.OWNER)
    if unheld := owner_yes.in_tree(ctx.repo, ctx.env):
        return failing("; ".join(unheld), owner_yes.ASK, FixedBy.OWNER)
    return passing("every switch that loosens a gate is the owner's, with the day they confirmed it (declared facts need none)")


check(_ID, _STATEMENT, layer="stack", version=3)(judge)
