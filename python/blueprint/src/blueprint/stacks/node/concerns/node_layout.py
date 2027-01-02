from __future__ import annotations

import json
from typing import TYPE_CHECKING

from blueprint import stack_seam
from blueprint.profile import load_state
from blueprint.stacks.node.tools import floor_biome, floor_tsc, node_dependencies
from blueprint.tools import container_starters

if TYPE_CHECKING:
    from blueprint.model import Context

_CODE = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".vue")
_STYLES = (".css", ".scss", ".svelte")


def _tooling_service(ctx: Context, path: str) -> bool:
    tooling = {folder for stack, folder in ctx.profile.stack_folders if stack == "node-tooling"}
    declared = {module.path for module in load_state(ctx.repo).modules if module.stack == "node"}
    return path in tooling and path not in declared


def _tooling_notes(ctx: Context, served: frozenset[str]) -> list[str]:
    return [
        f"package.json at {'the repo root' if folder == '.' else f'{folder}/'} is tooling (no runtime dependencies, no framework, "
        "no dev or start script): not a service. Declare it a [[module]] to count it as one"
        for folder in sorted({f for s, f in ctx.profile.stack_folders if s == "node-tooling"} - served)
    ]


def container_probe(url: str) -> list[str]:
    return [
        "node",
        "-e",
        (
            f"fetch({json.dumps(url)}, {{signal: AbortSignal.timeout(3000)}})"
            ".then(r => process.exit(r.ok ? 0 : 1)).catch(() => process.exit(1))"
        ),
    ]


stack_seam.LAYOUTS["node"] = stack_seam.Stack(
    container_manifest="package.json",
    container=container_starters.node_stages,
    container_probe=container_probe,
    id="node",
    profiles=("node",),
    suffixes=_CODE,
    sized=_STYLES,
    skips=_tooling_service,
    notes=_tooling_notes,
    setup_pins={**node_dependencies.pins(), "biome": floor_biome.VERSION, floor_tsc.PACKAGE: "7.1.2"},
    setup_tools=(*node_dependencies.pins(), "just", "biome", floor_tsc.PACKAGE),
)
