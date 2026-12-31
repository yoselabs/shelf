from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint import config, coverage_lint, ratchet
from blueprint.concerns.gate import gate_input_names, gate_inputs
from blueprint.concerns.layout import structure
from blueprint.model import Context, Finding, FixedBy, failing, not_applicable, passing

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path


def base_measures(env: Mapping[str, str]) -> ratchet.Measurements:
    def measure(tree: Path) -> dict[str, ratchet.Value]:
        ctx = coverage_lint.context(tree, env)
        return {gate_input_names.ROW: gate_inputs.input_orphans(ctx), structure.ROW: structure.measure(ctx)}

    return measure


def ratchets(ctx: Context) -> Finding:
    entries = config.state(ctx.repo)[0].ratchets
    own = gate_inputs.input_ratchet(ctx) | structure.ratchets(ctx)
    if not entries and not own and not (ctx.repo / ratchet.RECORD).is_file():
        return not_applicable("no [[ratchet]] declared")
    found = ratchet.judge(
        ctx.repo,
        entries,
        ratchet.spawn(ctx.repo, ctx.env),
        env=ctx.env,
        own=ratchet.Owned(own, base_measures(ctx.env)),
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
