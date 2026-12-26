from __future__ import annotations


class AnyFileError(ValueError):
    def __init__(self, message: str, value: str) -> None:
        self.value = value
        super().__init__(message)


class UnsafeNameError(AnyFileError):
    pass


class PathEscapeError(AnyFileError):
    pass
