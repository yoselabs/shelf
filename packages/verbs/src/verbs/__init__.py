"""verbs: declare each verb once on a FastMCP registry; MCP, CLI and API read that one list.

`import verbs` imports nothing heavy: a name loads its module on first use, so a CLI fast path can import it without fastmcp.
"""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from verbs._api import MAX_QUERY, PROBLEM, ElicitationUnavailableError, document, mount
    from verbs._app import App, UnboundVerbError
    from verbs._arg_errors import ArgumentErrorMiddleware, ArgumentFault
    from verbs._cli import CliHooks
    from verbs._declare import Surface, group_of, is_read, read, write
    from verbs._feedback import post_feedback_logs
    from verbs._middleware import ErrorMiddleware, UnknownToolMiddleware
    from verbs._outcome import Outcome
    from verbs._registry import (
        DeclarationError,
        DuplicateToolError,
        ForeignToolError,
        UndeclaredToolError,
        UngroupedToolError,
        UnknownSurfaceError,
        require_declared,
    )
    from verbs._reply import Reply
    from verbs._schema import lean
    from verbs._shape import drop_params
    from verbs._surface import Only, shared, surface
    from verbs._wire import ErrorWire

__all__ = [
    "MAX_QUERY",
    "PROBLEM",
    "App",
    "ArgumentErrorMiddleware",
    "ArgumentFault",
    "CliHooks",
    "DeclarationError",
    "DuplicateToolError",
    "ElicitationUnavailableError",
    "ErrorMiddleware",
    "ErrorWire",
    "ForeignToolError",
    "Only",
    "Outcome",
    "Reply",
    "Surface",
    "UnboundVerbError",
    "UndeclaredToolError",
    "UngroupedToolError",
    "UnknownSurfaceError",
    "UnknownToolMiddleware",
    "document",
    "drop_params",
    "group_of",
    "is_read",
    "lean",
    "mount",
    "post_feedback_logs",
    "read",
    "require_declared",
    "shared",
    "surface",
    "write",
]

_HOME = {
    "App": "_app",
    "Surface": "_declare",
    "is_read": "_declare",
    "group_of": "_declare",
    "read": "_declare",
    "write": "_declare",
    "UndeclaredToolError": "_registry",
    "UngroupedToolError": "_registry",
    "DuplicateToolError": "_registry",
    "UnknownSurfaceError": "_registry",
    "UnboundVerbError": "_app",
    "DeclarationError": "_registry",
    "ForeignToolError": "_registry",
    "CliHooks": "_cli",
    "Reply": "_reply",
    "Outcome": "_outcome",
    "Only": "_surface",
    "shared": "_surface",
    "surface": "_surface",
    "ArgumentErrorMiddleware": "_arg_errors",
    "ArgumentFault": "_arg_errors",
    "ErrorMiddleware": "_middleware",
    "UnknownToolMiddleware": "_middleware",
    "post_feedback_logs": "_feedback",
    "lean": "_schema",
    "drop_params": "_shape",
    "ErrorWire": "_wire",
    "require_declared": "_registry",
    "MAX_QUERY": "_api",
    "PROBLEM": "_api",
    "ElicitationUnavailableError": "_api",
    "document": "_api",
    "mount": "_api",
}


def __getattr__(name: str) -> object:  # a lazily loaded name is of any kind
    if name in _HOME:
        return getattr(importlib.import_module(f"verbs.{_HOME[name]}"), name)
    msg = f"module 'verbs' has no attribute {name!r}"
    raise AttributeError(msg)
