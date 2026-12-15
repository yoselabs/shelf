"""The package imports only the standard library and any-printable, never a consumer app."""

from __future__ import annotations

import ast
import sys
from pathlib import Path

import any_agent_session

_CONSUMERS = {"a2kay", "a2web", "a2kit", "a2db", "a2atlassian", "lifesim", "taskloop"}


def test_imports_only_the_standard_library_and_printable_dependency() -> None:
    offenders: list[str] = []
    for source in Path(any_agent_session.__file__).parent.rglob("*.py"):
        for node in ast.walk(ast.parse(source.read_text(encoding="utf-8"))):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                names = [node.module]
            offenders.extend(
                n
                for n in names
                if n.split(".")[0] in _CONSUMERS or n.split(".")[0] not in {*sys.stdlib_module_names, "any_agent_session", "any_printable"}
            )
    assert offenders == []
