from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint import stack_seam

if TYPE_CHECKING:
    from blueprint.model import Context

_CODE = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".vue")
_STYLES = (".css", ".scss", ".svelte")


def _tooling_notes(ctx: Context, served: frozenset[str]) -> list[str]:
    return [
        f"package.json at {'the repo root' if folder == '.' else f'{folder}/'} is tooling (no runtime dependencies, no framework, "
        "no dev or start script): not a service. Declare it a [[module]] to count it as one"
        for folder in sorted({f for s, f in ctx.profile.stack_folders if s == "node-tooling"} - served)
    ]


stack_seam.LAYOUTS["node"] = stack_seam.Stack("node", profiles=("node",), suffixes=_CODE, sized=_STYLES, notes=_tooling_notes)
