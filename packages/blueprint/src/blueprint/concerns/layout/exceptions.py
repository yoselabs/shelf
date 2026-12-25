"""`layout.exceptions-confirmed`: every switch that loosens a gate records the owner's yes (ADR 0042, `blueprint.grants`).

An exception is a disagreement with a row, and the owner's decision, so the record carries `decided_by = "owner"` and
`confirmed_on = <the day they said yes>`. An agent never writes either for them. A declared fact (a `detection` override: a fixture
folder, committed build output) is no disagreement: an agent may write it, a row checks it is true, and it needs no confirmation. A
ratchet baseline is the same (`gate.ratchets`).

Per commit and sealed: no override, waiver or `[plugins]` switch reaches it, or an agent would grant itself the way past it.
"""

from __future__ import annotations

from blueprint import approvals, grants
from blueprint.model import Context, Finding, FixedBy, check, failing, passing

_ID = "layout.exceptions-confirmed"
_STATEMENT = "every switch that loosens a gate records the owner's yes: decided_by owner and a confirmed_on date (ADR 0042)"
_FIX = f"{approvals.ASK}. Or delete the exception and fix what it excused (ADR 0042)"


def judge(ctx: Context) -> Finding:
    """Passing when every such switch is the owner's and dated; else each one named with what is missing."""
    today = ctx.today or approvals.local_today()
    if unsigned := grants.unsigned(ctx.repo, today):
        return failing("; ".join(unsigned), _FIX, FixedBy.OWNER)
    return passing("every switch that loosens a gate is the owner's, with the day they confirmed it (declared facts need none)")


check(_ID, _STATEMENT, layer="stack", version=2)(judge)
