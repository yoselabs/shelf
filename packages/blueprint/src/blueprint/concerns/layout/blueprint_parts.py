"""`layout.blueprint-parts-in-config`: the blueprint's rendered justfile parts live in `.config/blueprint/`, not `.blueprint/` (ADR 0035).

The engine renders only the new folder and reads the old one second, so a repo on an older pin keeps working until it moves.
"""

from __future__ import annotations

import re

from blueprint import gate_graph, parts_folder
from blueprint.model import Context, Finding, FixedBy, check, failing, passing

_ID = "layout.blueprint-parts-in-config"
_STATEMENT = "the blueprint's rendered parts and the justfile imports of them are in .config/blueprint/, not .blueprint/ (ADR 0035)"
_LEGACY_IMPORT = re.compile(rf"(?m)^import\??\s+['\"]{re.escape(parts_folder.LEGACY)}/")


def judge(ctx: Context) -> Finding:
    """Pass when no rendered part is left in `.blueprint/` and no justfile imports one from there."""
    legacy = ctx.path(parts_folder.LEGACY)
    parts: list[str] = []
    if legacy.is_dir():
        parts = sorted(p.name for pattern in ("*.just", parts_folder.STEP_INPUTS) for p in legacy.glob(pattern))
    imports = [name for name in gate_graph.JUSTFILES if (text := ctx.read(name)) is not None and _LEGACY_IMPORT.search(text)]
    if not parts and not imports:
        return passing(f"the rendered parts are in {parts_folder.FOLDER}/ (or the repo renders none)")
    evidence = [f"{parts_folder.LEGACY}/{name}" for name in parts] + [f"{name} imports from {parts_folder.LEGACY}/" for name in imports]
    remedy = (
        f"`uv run blueprint gate render` moves the parts and rewrites the import lines. By hand: `git mv {parts_folder.LEGACY} "
        f"{parts_folder.FOLDER}` (create .config/ first), then in the justfile change each `import '{parts_folder.LEGACY}/<part>'` "
        f"to `import '{parts_folder.FOLDER}/<part>'`, and `uv run blueprint gate render --check` must pass"
    )
    return failing(", ".join(evidence), remedy, FixedBy.OWNER)


check(_ID, _STATEMENT, layer="stack")(judge)
