"""`python -m verbs.lint <dir>...`: no tool is registered except through `verbs.read` and `verbs.write`.

Bans `<x>.tool(...)`, `@<x>.tool`, `add_tool(...)` and `FunctionTool.from_function(...)`, a bare `tool(...)` call, and any
`<x>.registry` access (the door to the registry: a verb is added with `App.add` or `App.include`), in any file under the
given directories. A raw registration skips the four hints and the run-time check refuses a tool the app did not declare; this
catches it at lint. A line that must do it says why: `# verbs: raw <reason>`.
"""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

_BANNED = {"tool", "add_tool", "from_function"}
#: A line that registers by hand on purpose says so, and why: `# verbs: raw <reason>`. A marker with no reason does not count.
_MARK = re.compile(r"#\s*verbs:\s*raw\s+\S")


def _hit(node: ast.AST) -> bool:
    if isinstance(node, ast.Call):
        node = node.func
    if isinstance(node, ast.Attribute):
        return node.attr in _BANNED or node.attr == "registry"
    return isinstance(node, ast.Name) and node.id == "tool"


def scan(root: Path) -> list[tuple[Path, int]]:
    """Every (file, line) under `root` that registers a tool by hand and does not say why (`# verbs: raw <reason>`)."""
    found: list[tuple[Path, int]] = []
    for path in sorted(root.rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        lines = text.splitlines()
        hits: list[int] = []
        for node in ast.walk(ast.parse(text, filename=str(path))):
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                hits += [d.lineno for d in node.decorator_list if _hit(d)]
            elif (isinstance(node, ast.Call) and _hit(node)) or (isinstance(node, ast.Attribute) and node.attr == "registry"):
                hits.append(node.lineno)
        found += [(path, n) for n in set(hits) if not _MARK.search(lines[n - 1])]
    return sorted(found)


def main(argv: list[str] | None = None) -> int:
    """Exit 1 when any directory holds a raw registration."""
    roots = [Path(a) for a in (sys.argv[1:] if argv is None else argv)]
    hits = [h for root in roots for h in scan(root)]
    for path, line in hits:
        sys.stdout.write(
            f"{path}:{line}: declare with verbs.read or verbs.write and App.add or App.include, or say why: # verbs: raw <reason>\n"
        )
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main())
