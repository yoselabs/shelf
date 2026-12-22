"""Gate ratchets: every `[[ratchet]]` a repo declares holds its recorded number (`blueprint.ratchet`).

A `baseline = true` ratchet is a declared fact (ADR 0042), not an exception: it is judged like any other, with no owner fields.
"""

from __future__ import annotations

from blueprint import config, ratchet
from blueprint.model import Context, Finding, FixedBy, failing, not_applicable, passing


def ratchets(ctx: Context) -> Finding:
    """Each declared ratchet measures at or below its record in `.config/ratchets.json`; a growth names the ratchet, key, old and new."""
    entries = config.state(ctx.repo)[0].ratchets
    if not entries:
        return not_applicable("no [[ratchet]] declared")
    found = ratchet.judge(ctx.repo, entries, ratchet.spawn(ctx.repo, ctx.env))
    if found.problems:
        return failing(
            "; ".join(found.problems),
            "fix what grew (a ratchet only shrinks), or fix the command; never raise the number in .config/ratchets.json",
            FixedBy.AGENT,
        )
    if found.unrecorded:
        return failing(
            f"no record yet for {', '.join(found.unrecorded)}",
            "run `blueprint gate ratchet --lock`: it writes the current numbers as the baseline",
            FixedBy.AGENT,
        )
    tail = f"; {', '.join(found.lowerable)} can be locked lower with `blueprint gate ratchet --lock`" if found.lowerable else ""
    return passing(f"{len(entries)} ratchet(s) at or below their record{tail}")
