from __future__ import annotations


class AnyLLMError(Exception):
    def __init__(self, message: str, *, retryable: bool = False, hint: str | None = None) -> None:
        super().__init__(message)
        self.retryable = retryable
        self.hint = hint


__all__ = ["AnyLLMError"]
