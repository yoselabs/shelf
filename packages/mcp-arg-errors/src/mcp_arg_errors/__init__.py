"""Moved to `verbs` (shelf-siac); this package re-exports it until the apps adopt `verbs` and it is deprecated."""

from __future__ import annotations

from verbs._arg_errors import STALE_TOOL_LIST_HINT, ArgumentErrorMiddleware, ArgumentFault, argument_fault
from verbs._wire import DETAILS_CHARS, ErrorWire, TypedError, envelope_text

__all__ = [
    "DETAILS_CHARS",
    "STALE_TOOL_LIST_HINT",
    "ArgumentErrorMiddleware",
    "ArgumentFault",
    "ErrorWire",
    "TypedError",
    "argument_fault",
    "envelope_text",
]
