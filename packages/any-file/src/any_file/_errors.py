"""The package's error base, kept apart so every module can raise it."""

from __future__ import annotations


class AnyFileError(ValueError):
    """A file name or path refused; :attr:`value` is what was given."""

    def __init__(self, message: str, value: str) -> None:
        self.value = value
        super().__init__(message)


class UnsafeNameError(AnyFileError):
    """A name that is empty, ``.``/``..``, or holds a path separator."""


class PathEscapeError(AnyFileError):
    """A reference that resolves outside its root."""
