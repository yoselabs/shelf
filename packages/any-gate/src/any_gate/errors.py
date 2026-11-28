"""The root of every exception any-gate raises: one `except GateError` catches what the package refuses."""

from __future__ import annotations

__all__ = ["GateError"]


class GateError(Exception):
    """Base of any-gate's exceptions."""
