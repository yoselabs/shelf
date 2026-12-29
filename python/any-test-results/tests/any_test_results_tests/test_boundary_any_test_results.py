from __future__ import annotations

import ast
from pathlib import Path

import any_test_results

_CONSUMERS = {"a2web", "a2kay", "a2kit", "yosefactory", "taskloop"}


def test_imports_no_consumer() -> None:
    pkg_dir = Path(any_test_results.__file__).parent
    offenders: list[str] = []
    for py in pkg_dir.rglob("*.py"):
        tree = ast.parse(py.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                offenders += [f"{py.name}: import {a.name}" for a in node.names if a.name.split(".")[0] in _CONSUMERS]
            elif isinstance(node, ast.ImportFrom) and node.module and node.module.split(".")[0] in _CONSUMERS:
                offenders.append(f"{py.name}: from {node.module}")
    assert offenders == [], f"any_test_results must not import a consumer: {offenders}"
