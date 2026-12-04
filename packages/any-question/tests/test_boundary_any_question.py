"""The package imports no consumer app and nothing beyond sqlite-store and any-clock."""

from __future__ import annotations

import ast
import sys
from pathlib import Path

import any_question

_CONSUMERS = {"a2kay", "a2web", "a2kit", "ogy", "taskloop", "yosefactory"}


def _imports(source: Path) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse(source.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            found.add(node.module.split(".")[0])
    return found


def test_imports_no_consumer_and_only_the_declared_packages() -> None:
    allowed = set(sys.stdlib_module_names) | {"any_question", "sqlite_store", "any_clock"}
    offenders: list[str] = []
    for source in Path(any_question.__file__).parent.rglob("*.py"):
        offenders += [f"{source.name}: {n}" for n in _imports(source) if n in _CONSUMERS or n not in allowed]
    assert offenders == []
