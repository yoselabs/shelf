"""The fix of row `stack.node.coverage`: a node project whose tests are a script with no coverage tool gets c8 around the script."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from blueprint.concerns.agents import settings_json
from blueprint.fix import Fix

if TYPE_CHECKING:
    from blueprint.model import Context

ROW = "stack.node.coverage"
_C8_FLAGS = "c8 --check-coverage --lines 80"
_C8_ADD = ["pnpm", "add", "-D", "-E", "c8"]


def c8_for_a_test_script(ctx: Context) -> Fix | None:
    """A node project whose tests are a script with no coverage tool: c8 wraps the script and enforces a floor."""
    manifest = ctx.repo / "package.json"
    if not manifest.is_file():
        return None
    data = json.loads(manifest.read_text(encoding="utf-8"))
    script = (data.get("scripts") or {}).get("test", "")
    deps = {**(data.get("dependencies") or {}), **(data.get("devDependencies") or {})}
    if not script or "vitest" in deps or "--check-coverage" in script:
        return None

    def wrap(text: str) -> str:
        loaded = json.loads(text)
        loaded.setdefault("scripts", {})["test"] = f"{_C8_FLAGS} {script}"
        return json.dumps(loaded, indent=settings_json.json_indent(text), ensure_ascii=False) + ("\n" if text.endswith("\n") else "")

    return Fix(commands=[] if "c8" in deps else [_C8_ADD], edits={"package.json": wrap})
