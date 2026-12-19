"""`layout.blueprint-toml-in-config`: the repo's `blueprint.toml` lives in `.config/` (ADR 0035).

The audit reads `.config/blueprint.toml` first, then `docs/blueprint/blueprint.toml`, then the root file, so a repo that has not moved
still audits; this row asks for either legacy file to move. The pin enforces the row (ADR 0018).
"""

from __future__ import annotations

from blueprint.config import STATE_FILE, config_escapes_repo, state_paths
from blueprint.model import Context, Finding, FixedBy, check, failing, passing

_ID = "layout.blueprint-toml-in-config"
_STATEMENT = "the repo's blueprint.toml sits in .config/, not at the root or in docs/blueprint/ (ADR 0035)"


def judge(ctx: Context) -> Finding:
    """Pass when no legacy state file is present; name the exact move for each older place."""
    if config_escapes_repo(ctx.repo):
        return failing(
            ".config is a symlink resolving outside the repo: init refuses to keep state there",
            "make .config a folder inside the repo",
            FixedBy.OWNER,
        )
    paths = state_paths(ctx.repo)
    invalid = [name for name in paths if (ctx.repo / name).is_symlink() or not (ctx.repo / name).is_file()]
    if invalid:
        return failing(
            "; ".join(f"{name} is not a regular state file (symlinks are refused)" for name in invalid),
            f"replace invalid state paths with one regular state file in {STATE_FILE}",
            FixedBy.OWNER,
        )
    legacy = [name for name in paths if name != STATE_FILE]
    if not legacy:
        return passing("no blueprint.toml outside .config/")
    return failing(
        "; ".join(f"{name} outside .config/" for name in legacy),
        "; ".join(f"git mv {name} {STATE_FILE}" for name in legacy)
        + " (blueprint apply --approve moves one valid legacy file; conflicting files must be merged into one first)",
        FixedBy.OWNER,
    )


check(_ID, _STATEMENT, layer="stack")(judge)
