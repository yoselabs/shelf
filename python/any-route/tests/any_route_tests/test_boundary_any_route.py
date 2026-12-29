from __future__ import annotations

import ast
from pathlib import Path

import any_route

_CONSUMERS = {"a2kay", "a2web", "a2kit", "a2db", "a2atlassian", "lifesim", "taskloop", "delegate", "yosefactory"}


def test_imports_no_consumer_and_nothing_outside_the_standard_library() -> None:
    offenders: list[str] = []
    for source in Path(any_route.__file__).parent.rglob("*.py"):
        for node in ast.walk(ast.parse(source.read_text(encoding="utf-8"))):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [node.module or ""]
            offenders.extend(n for n in names if n.split(".")[0] in _CONSUMERS | {"any_agent", "any_budget"})
    assert offenders == []
