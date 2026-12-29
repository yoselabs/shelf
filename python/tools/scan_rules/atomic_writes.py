from __future__ import annotations

import ast
from typing import TYPE_CHECKING

from any_arch import Rule

if TYPE_CHECKING:
    from collections.abc import Iterator

    from any_arch import Hit, Source

_OWNERS = {"atomic-io", "process-lock", "sqlite-store", "sqlite-sidecar"}


def _swaps(source: Source) -> Iterator[Hit]:
    if source.package in _OWNERS:
        return
    for node in ast.walk(source.tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        mkstemp = (isinstance(func, ast.Attribute) and func.attr == "mkstemp") or (isinstance(func, ast.Name) and func.id == "mkstemp")
        replace = isinstance(func, ast.Attribute) and func.attr == "replace" and isinstance(func.value, ast.Name) and func.value.id == "os"
        if mkstemp or replace:
            yield source.package, node.lineno


ATOMIC_WRITES = Rule(
    "atomic-writes",
    "use atomic-io (atomic_write_bytes/text/json) instead of mkstemp or os.replace",
    _swaps,
    {},
)
