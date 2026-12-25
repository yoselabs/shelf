"""`stack.inline-escapes`: a silencer comment, or a construct that excuses code (`constructs`), is the record's or the owner's.

Sealed, like `layout.exceptions-confirmed`: an override, a waiver or a `[plugins]` switch would be the escape it refuses.
"""

from __future__ import annotations

from blueprint import approvals, escape_ledger
from blueprint.model import Context, Finding, FixedBy, check, failing, passing

_ID = "stack.inline-escapes"
_STATEMENT = "no silencer comment and no excuse construct beyond the shrink-only records or the owner's [[approval]], per rule and file"
_NEW = (
    f"remove the comment or construct and fix what it excused: a broad except, a cast, an Any, a skip or a patch of your own code means "
    f"the code or the test needs changing. Only the owner can allow one, as an [[approval]] with rule, file, count and "
    f"reason: {approvals.ASK}"
)
_LOCK = (
    f"run `{escape_ledger.LOCK_COMMAND}` and commit {escape_ledger.RECORD} and {escape_ledger.CONSTRUCTS} (`git add` a renamed file first)"
)


def judge(ctx: Context) -> Finding:
    today = ctx.today or approvals.local_today()
    totals: list[str] = []
    problems: list[str] = []
    needs_fix = False
    history = escape_ledger.History(ctx.repo)
    try:
        for ledger, what in ((escape_ledger.SILENCERS, "silencers"), (escape_ledger.CONSTRUCT_LEDGER, "counted constructs")):
            judged = escape_ledger.judge(ctx.repo, today, ctx.listing(), ledger, history=history)
            totals.append(f"{judged.total} {what}")
            problems += judged.problems
            # A first run has no record: the lock is the whole fix when nothing exceeds the base.
            needs_fix = needs_fix or bool(judged.grown or (judged.recorded and judged.added))
    except ValueError as exc:
        return failing(str(exc), _LOCK, FixedBy.AGENT)
    if not problems:
        return passing(f"{', '.join(totals)}, none above the record or an approval")
    return failing(escape_ledger.summary(tuple(problems)), f"{_NEW}. Then {_LOCK}" if needs_fix else _LOCK, FixedBy.AGENT)


check(_ID, _STATEMENT, layer="stack")(judge)
