"""Gate ratchets: every `[[ratchet]]` a repo declares holds its recorded number (`blueprint.ratchet`)."""

from __future__ import annotations

from datetime import date

from blueprint import config, ratchet, ratchet_baseline
from blueprint.model import Context, Finding, FixedBy, failing, not_applicable, passing


def ratchets(ctx: Context) -> Finding:
    """Each declared ratchet measures at or below its record in `.config/ratchets.json`; a growth names the ratchet, key, old and new."""
    entries = config.state(ctx.repo)[0].ratchets
    if not entries:
        return not_applicable("no [[ratchet]] declared")
    today = ctx.today or date.today()  # noqa: DTZ011 -- a calendar date in the owner's zone
    if gaps := ratchet_baseline.gaps(entries, today):
        return failing("; ".join(gaps), ratchet_baseline.FIX, FixedBy.OWNER)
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
