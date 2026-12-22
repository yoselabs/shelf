"""`stack.removed-config-keys`: the repo's blueprint.toml holds no key the schema dropped (shelf-nbmm.206)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint import config, config_removed
from blueprint.fix import Fix
from blueprint.model import FixedBy, check, failing, not_applicable, passing

if TYPE_CHECKING:
    from blueprint.model import Context, Finding


def _drop_removed_config_keys(ctx: Context) -> Fix | None:
    """The config keys the schema dropped are deleted from blueprint.toml (shelf-nbmm.206)."""
    name = next(iter(config.state_files(ctx.repo)), None)
    found = config_removed.edits(ctx.toml(name) if name else {}, name)
    return Fix(edits=found) if found else None


@check(
    "stack.removed-config-keys",
    "the repo's blueprint.toml holds no key the schema dropped: each is named with what replaced it and `apply` deletes it",
    layer="stack",
    fix=_drop_removed_config_keys,
)
def removed_config_keys(ctx: Context) -> Finding:
    """Name each dropped key the repo still holds, with its replacement; `blueprint apply` deletes them."""
    name = next(iter(config.state_files(ctx.repo)), None)
    if name is None:
        return not_applicable("no blueprint.toml")
    ctx.read(name)
    keys = config_removed.held(ctx.toml(name))
    if keys:
        evidence = "; ".join(f"{name}: `{path}` {why}" for path, why in keys.items())
        return failing(evidence, "run `blueprint apply`: it deletes each key and nothing else of the file", FixedBy.AUTO)
    return passing("blueprint.toml holds no key the schema dropped")
