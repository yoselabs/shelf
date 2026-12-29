from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

_BANNED = {"tool", "add_tool", "from_function"}
_MARK = re.compile(r"#\s*verbs:\s*raw(?![\w-])")


def _hit(node: ast.AST) -> bool:
    if isinstance(node, ast.Call):
        node = node.func
    if isinstance(node, ast.Attribute):
        return node.attr in _BANNED or node.attr == "registry"
    return isinstance(node, ast.Name) and node.id == "tool"


def scan(root: Path) -> list[tuple[Path, int]]:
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
    roots = [Path(a) for a in (sys.argv[1:] if argv is None else argv)]
    hits = [h for root in roots for h in scan(root)]
    for path, line in hits:
        sys.stdout.write(
            f"{path}:{line}: declare with verbs.read or verbs.write and App.add or App.include, or mark the line: # verbs: raw\n"
        )
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main())
