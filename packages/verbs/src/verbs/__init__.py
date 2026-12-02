"""verbs: declare each verb once on a FastMCP registry; MCP, CLI and API read that one list.

`import verbs` imports nothing heavy: a name loads its module on first use, so a CLI fast path can import it without fastmcp.
"""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from verbs._api import MAX_QUERY, PROBLEM, ElicitationUnavailableError, document, mount
    from verbs._app import App
    from verbs._declare import Surface, read, write
    from verbs._registry import UndeclaredToolError, UngroupedToolError, require_declared

__all__ = [
    "MAX_QUERY",
    "PROBLEM",
    "App",
    "ElicitationUnavailableError",
    "Surface",
    "UndeclaredToolError",
    "UngroupedToolError",
    "document",
    "mount",
    "read",
    "require_declared",
    "write",
]

_HOME = {
    "App": "_app",
    "Surface": "_declare",
    "read": "_declare",
    "write": "_declare",
    "UndeclaredToolError": "_registry",
    "UngroupedToolError": "_registry",
    "require_declared": "_registry",
    "MAX_QUERY": "_api",
    "PROBLEM": "_api",
    "ElicitationUnavailableError": "_api",
    "document": "_api",
    "mount": "_api",
}


def __getattr__(name: str) -> Any:  # Any: a lazily loaded name is of any kind
    if name in _HOME:
        return getattr(importlib.import_module(f"verbs.{_HOME[name]}"), name)
    msg = f"module 'verbs' has no attribute {name!r}"
    raise AttributeError(msg)
