"""`stack.inline-escapes`: a comment that silences a linter is the record's or the owner's, per rule and file (`escape_ledger`).

Sealed, like `layout.exceptions-confirmed`: an override, a waiver or a `[plugins]` switch would be the escape it refuses.
"""

from __future__ import annotations

from blueprint import approvals, escape_ledger
from blueprint.model import Context, Finding, FixedBy, check, failing, passing

_ID = "stack.inline-escapes"
_STATEMENT = "no comment silences a linter beyond the shrink-only record or the owner's [[approval]], per rule and file"
_NEW = (
    f"remove the comment and fix what the linter found. Only the owner can allow one, as an [[approval]] with rule, file, count and "
    f"reason: {approvals.ASK}"
)
_LOCK = f"run `{escape_ledger.LOCK_COMMAND}` and commit {escape_ledger.RECORD} (`git add` a renamed file first)"


def judge(ctx: Context) -> Finding:
    today = ctx.today or approvals.local_today()
    try:
        judged = escape_ledger.judge(ctx.repo, today, ctx.listing())
    except ValueError as exc:
        return failing(str(exc), _LOCK, FixedBy.AGENT)
    if not judged.problems:
        return passing(f"{judged.total} silencers, none above the record or an approval")
    # A first run has no record: the lock is the whole fix when nothing exceeds the base.
    fix = _LOCK if not judged.grown and not (judged.recorded and judged.added) else f"{_NEW}. Then {_LOCK}"
    return failing(escape_ledger.summary(judged.problems), fix, FixedBy.AGENT)


check(_ID, _STATEMENT, layer="stack")(judge)
