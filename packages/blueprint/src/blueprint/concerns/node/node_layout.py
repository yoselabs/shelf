"""Node in the layout row: its code suffixes, and no placement rule (ADR 0043).

`src/` is Python's layout only. Node's own layout is still to be defined with the owner, so a node service is judged on the folder
and file numbers alone. A manifest that only runs build tools (`node-tooling`) is no service: the row says so once.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint import stack_seam

if TYPE_CHECKING:
    from blueprint.model import Context

_CODE = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".vue")
_STYLES = (".css", ".scss", ".svelte")


def _tooling_notes(ctx: Context, served: frozenset[str]) -> list[str]:
    """One notice per folder whose package.json is tooling and that no node service covers."""
    return [
        f"package.json at {'the repo root' if folder == '.' else f'{folder}/'} is tooling (no runtime dependencies, no framework, "
        "no dev or start script): not a service. Declare it a [[module]] to count it as one"
        for folder in sorted({f for s, f in ctx.profile.stack_folders if s == "node-tooling"} - served)
    ]


stack_seam.LAYOUTS["node"] = stack_seam.Stack("node", profiles=("node",), suffixes=_CODE, sized=_STYLES, notes=_tooling_notes)
