"""The common exception boundary for Blueprint operations."""

from __future__ import annotations


class BlueprintError(Exception):
    """A Blueprint operation cannot complete."""
