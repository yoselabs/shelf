from __future__ import annotations


def require(ok: bool, message: str) -> None:  # noqa: FBT001
    if not ok:
        raise AssertionError(message)
