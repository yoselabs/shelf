"""One assertion helper shared by the testing_* modules."""

from __future__ import annotations


def require(ok: bool, message: str) -> None:  # noqa: FBT001 - a one-line guard, not an API
    if not ok:
        raise AssertionError(message)
