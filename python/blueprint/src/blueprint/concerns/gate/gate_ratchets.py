from __future__ import annotations

from blueprint import config, coverage_lint, ratchet
from blueprint.concerns.layout import structure
from blueprint.model import Context, Finding, FixedBy, failing, not_applicable, passing


def ratchets(ctx: Context) -> Finding:
    entries = config.state(ctx.repo)[0].ratchets
    own = structure.ratchets(ctx)
    if not entries and not own and not (ctx.repo / ratchet.RECORD).is_file():
        return not_applicable("no [[ratchet]] declared")
    found = ratchet.judge(
        ctx.repo,
        entries,
        ratchet.spawn(ctx.repo, ctx.env),
        env=ctx.env,
        own=ratchet.Owned(own, lambda tree: {structure.ROW: structure.measure(coverage_lint.context(tree, ctx.env))}),
    )
    if found.problems:
        return failing(
            "; ".join(found.problems),
            "fix what grew (a ratchet only shrinks), or fix the command; never raise the number in .config/ratchets.json",
            FixedBy.AGENT,
        )
    if unrecorded := [name for name in found.unrecorded if name not in own]:
        return failing(
            f"no record yet for {', '.join(unrecorded)}",
            "run `blueprint gate ratchet --lock`: it writes the current numbers as the baseline",
            FixedBy.AGENT,
        )
    tail = f"; {', '.join(found.lowerable)} can be locked lower with `blueprint gate ratchet --lock`" if found.lowerable else ""
    return passing(f"{len(entries) + len(own)} ratchet(s) at or below their record{tail}")
