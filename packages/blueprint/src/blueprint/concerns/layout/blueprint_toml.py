"""`layout.blueprint-toml-in-config`: the repo's `blueprint.toml` lives in `.config/`, not at the root (ADR 0035).

The audit reads `.config/blueprint.toml` first, then `docs/blueprint/blueprint.toml`, then the root file, so a repo that has not moved
still audits; this row asks for the move. Only a root file fails: the `docs/blueprint/` place is judged by no row.
"""

from __future__ import annotations

from blueprint.model import Context, Finding, FixedBy, check, failing, passing
from blueprint.profile import ROOT_STATE_FILE, STATE_FILE

_ID = "layout.blueprint-toml-in-config"
_STATEMENT = "the repo's blueprint.toml sits in .config/, not at the repo root (ADR 0035)"


def judge(ctx: Context) -> Finding:
    """Pass when there is no `blueprint.toml` at the root."""
    if not (ctx.repo / ROOT_STATE_FILE).is_file():
        return passing("no blueprint.toml at the root")
    return failing(
        f"{ROOT_STATE_FILE} at the root",
        f"git mv {ROOT_STATE_FILE} {STATE_FILE} (the audit reads the new place first; "
        f"if {STATE_FILE} exists already, merge the two and delete the root one)",
        FixedBy.OWNER,
    )


check(_ID, _STATEMENT, layer="stack")(judge)
