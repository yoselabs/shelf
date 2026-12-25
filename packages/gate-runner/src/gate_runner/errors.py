from __future__ import annotations

__all__ = ["GateError", "StoppedError"]


class GateError(Exception):
    pass


class StoppedError(GateError):
    pass
