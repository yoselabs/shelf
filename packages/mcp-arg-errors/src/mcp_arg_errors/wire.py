"""Moved to `verbs` (shelf-siac); this module re-exports it until the apps adopt `verbs` and this package is deprecated."""

from __future__ import annotations

from verbs._wire import DETAILS_CHARS, ErrorWire, TypedError, envelope_text

__all__ = ["DETAILS_CHARS", "ErrorWire", "TypedError", "envelope_text"]
