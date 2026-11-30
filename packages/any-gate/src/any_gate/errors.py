"""The root of every exception any-gate raises: one `except GateError` catches what the package refuses."""

from __future__ import annotations

__all__ = ["GateError", "StoppedError"]


class GateError(Exception):
    """Base of any-gate's exceptions."""


class StoppedError(GateError):
    """The gate was stopped while a step waited for a slot: the step never started."""
