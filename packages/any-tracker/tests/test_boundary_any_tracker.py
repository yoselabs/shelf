"""The protocol and the plan import nothing but the standard library; the bd adapter adds beads-client; no consumer is imported."""

from __future__ import annotations

import ast
import sys
from pathlib import Path

import any_tracker

_CONSUMERS = {"a2kay", "a2web", "a2kit", "ogy", "taskloop"}


def _imports(source: Path) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse(source.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            found.add(node.module.split(".")[0])
    return found


def test_imports_no_consumer_and_only_the_adapter_reaches_a_client() -> None:
    allowed = set(sys.stdlib_module_names) | {"any_tracker", "content_digest"}
    offenders: list[str] = []
    for source in Path(any_tracker.__file__).parent.rglob("*.py"):
        extra = {"beads_client"} if source.name == "beads.py" else set()
        offenders += [f"{source.name}: {n}" for n in _imports(source) if n in _CONSUMERS or n not in allowed | extra]
    assert offenders == []
