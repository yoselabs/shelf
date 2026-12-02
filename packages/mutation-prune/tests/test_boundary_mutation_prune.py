"""The package can be imported without depending on a consumer app, and names none in its paths."""

from __future__ import annotations

import ast
from pathlib import Path

import mutation_prune

_CONSUMERS = {"a2kay", "a2web", "a2kit", "a2db", "a2atlassian", "lifesim", "taskloop", "delegate", "ogy"}
_PACKAGE = Path(mutation_prune.__file__).parent


def test_imports_no_consumer() -> None:
    offenders: list[str] = []
    for source in _PACKAGE.rglob("*.py"):
        for node in ast.walk(ast.parse(source.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                offenders.extend(alias.name for alias in node.names if alias.name.split(".")[0] in _CONSUMERS)
            elif isinstance(node, ast.ImportFrom) and node.module and node.module.split(".")[0] in _CONSUMERS:
                offenders.append(node.module)
    assert offenders == []


def test_no_consumer_path_or_name_is_hardcoded() -> None:
    hardcodes = [
        f"{source.name}: {needle}"
        for source in _PACKAGE.rglob("*.py")
        for needle in ("a2kay", "/app", '"/tmp"')
        if needle in source.read_text(encoding="utf-8")
    ]
    assert hardcodes == []
