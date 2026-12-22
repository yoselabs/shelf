"""`layout.exceptions-confirmed`: every waiver and override records the owner's yes (ADR 0042).

An exception is a disagreement with a row, and the owner's decision, so the config carries `decided_by = "owner"` and
`confirmed_on = <the day they said yes>`. An agent never writes either for them: a waiver an agent wrote on its own would otherwise
audit clean. A declared fact (a `detection` override: a fixture folder, committed build output) is no disagreement: an agent may
write it, a row checks it is true, and it needs no confirmation. A ratchet baseline is the same (`gate.ratchets`). Audit-only: it
judges the
config, and the owner's answer is not something the per-commit gate can wait on.
"""

from __future__ import annotations

from datetime import date

from blueprint.model import Context, Finding, FixedBy, check, failing, passing
from blueprint.profile import DETECTION, load_state

_ID = "layout.exceptions-confirmed"
_STATEMENT = "every waiver and override records the owner's yes: decided_by owner and a confirmed_on date (ADR 0042)"
_FIX = (
    'ask the owner about each one; on their yes record `decided_by = "owner"` and `confirmed_on = <the day they said it>`, '
    "or delete the exception and fix the checkpoint. An agent never writes them for the owner (ADR 0042)"
)


def _lacks(decided_by: str, confirmed_on: date | None, today: date) -> str | None:
    if decided_by != "owner":
        return 'decided_by is not "owner"'
    if confirmed_on is None:
        return "no confirmed_on date"
    if confirmed_on > today:
        return f"confirmed_on {confirmed_on.isoformat()} is in the future"
    return None


def judge(ctx: Context) -> Finding:
    """Passing when every waiver and override is the owner's and dated; else each one named with what is missing."""
    today = ctx.today or date.today()  # noqa: DTZ011 -- a calendar date in the owner's zone
    state = load_state(ctx.repo, today)
    unconfirmed = [
        f"override `{o.id}`{f' ({o.scope})' if o.scope else ''}: {why}"
        for o in state.overrides
        if o.id != DETECTION and (why := _lacks(o.decided_by, o.confirmed_on, today))
    ]
    unconfirmed += [f"waiver `{w.id}`: {why}" for w in state.waivers if w.id and (why := _lacks(w.decided_by, w.confirmed_on, today))]
    if not unconfirmed:
        return passing("every waiver and override is the owner's, with the day they confirmed it (declared facts need none)")
    return failing("; ".join(unconfirmed), _FIX, FixedBy.OWNER)


check(_ID, _STATEMENT, layer="stack", audit_only=True)(judge)
