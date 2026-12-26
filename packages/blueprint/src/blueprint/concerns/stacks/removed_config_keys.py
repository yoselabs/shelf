from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint import config, config_removed
from blueprint.fix import Fix
from blueprint.model import FixedBy, check, failing, not_applicable, passing, toml_table

if TYPE_CHECKING:
    from blueprint.model import Context, Finding


_MANIFEST_TABLE = "tool.blueprint."


def _places(ctx: Context) -> list[tuple[str, dict[str, object], str]]:
    state = next(iter(config.state_files(ctx.repo)), None)
    manifest = config.manifest(ctx.repo).relative_to(ctx.repo).as_posix()
    places = [(state, ctx.toml(state), "")] if state else []
    if (ctx.repo / manifest).is_file():
        places.append((manifest, toml_table(ctx.toml(manifest), "tool", "blueprint"), _MANIFEST_TABLE))
    return places


def _drop_removed_config_keys(ctx: Context) -> Fix | None:
    found = {name: edit for file, data, table in _places(ctx) for name, edit in config_removed.edits(data, file, table).items()}
    return Fix(edits=found) if found else None


@check(
    "stack.removed-config-keys",
    "the repo's blueprint settings hold no key the schema dropped: each is named with what replaced it and `apply` deletes it",
    layer="stack",
    fix=_drop_removed_config_keys,
)
def removed_config_keys(ctx: Context) -> Finding:
    places = _places(ctx)
    if not places:
        return not_applicable("no blueprint.toml and no project manifest")
    for file, _, _ in places:
        ctx.read(file)
    evidence = "; ".join(f"{file}: `{path}` {why}" for file, data, _ in places for path, why in config_removed.held(data).items())
    if evidence:
        return failing(evidence, "run `blueprint apply`: it deletes each key and nothing else of the file", FixedBy.AUTO)
    return passing("the blueprint settings hold no key the schema dropped")
