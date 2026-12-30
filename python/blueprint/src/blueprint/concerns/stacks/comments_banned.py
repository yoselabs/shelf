from __future__ import annotations

from blueprint import approvals, comment_ban, comment_frozen, comment_sources
from blueprint.model import Context, Finding, FixedBy, check, failing, passing

_ID = "stack.comments-banned"
_STATEMENT = "no comment or docstring in Python, JavaScript, TypeScript or shell unless a program reads it"
_FIX = (
    "run `blueprint gate comments --fix`. Make the code self-explanatory; if you wanted a comment because it is convoluted, rewrite or "
    "rethink it. Only the owner can keep one: "
    f"`blueprint exception add approval ban:<rule> --file <file> --count <n> --reason <why>`; {approvals.ASK}"
)


def judge(ctx: Context) -> Finding:
    listed = ctx.listing()
    if listed is None:
        return ctx.not_a_repository()
    names = sorted({*listed.modes, *listed.untracked})
    try:
        hits = comment_ban.scan(ctx.repo, comment_sources.code(ctx.repo, names), records_published=True)
        today = ctx.today or approvals.local_today()
        found = comment_frozen.unfrozen(ctx.repo, comment_ban.over(ctx.repo, hits, today), today)
    except (ValueError, OSError) as exc:
        return failing(str(exc), _FIX, FixedBy.AGENT)
    if not found:
        return passing("no comment or docstring beyond what a program reads or the owner approved")
    shown = "; ".join(f"{h.path}:{h.line} {h.rule}" for h in comment_ban.blocking_first(found)[:3])
    return failing(f"{len(found)} found: {shown}", _FIX, FixedBy.AGENT)


check(_ID, _STATEMENT, layer="stack")(judge)
