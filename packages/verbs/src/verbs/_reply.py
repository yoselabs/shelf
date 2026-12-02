"""A reply that carries an exit code beside its value, for the verbs whose answer is also a verdict."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Generic, TypeVar

T = TypeVar("T")


@dataclass(frozen=True, slots=True)
class Reply(Generic[T]):
    """`value` is the answer; `exit_code` is the CLI's exit after printing it, else `exit_for`, else 0 (MCP and API send `value` alone)."""

    value: T
    exit_code: int | None = None


def unwrap(value: Any) -> Any:  # Any: any verb's value
    """The value a surface without exit codes sends: a `Reply`'s own, else the value."""
    return value.value if isinstance(value, Reply) else value
