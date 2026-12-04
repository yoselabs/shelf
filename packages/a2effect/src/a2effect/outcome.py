"""A typed refusal carried as a value: a step returns ``T | Refused[E]`` instead of raising ``E``.

The same :class:`~a2effect.errors.AppError` classes (kind, code, hint, exit code, retryable) are
used; ``Refused`` only changes how one crosses a call: a use case returns it, the caller ``match``es
on it, and ``Refused.raise_it()`` turns it back into the raise for a boundary that wants one.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Generic, NoReturn, TypeVar

from a2effect.errors import AppError

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from a2effect.envelope import ErrorEnvelope


T = TypeVar("T")
E = TypeVar("E", bound=AppError)


@dataclass(frozen=True, slots=True)
class Refused(Generic[E]):
    """The call was refused: ``error`` says why. Immutable; compare and ``match`` it like any value."""

    error: E

    @property
    def code(self) -> str:
        return self.error.code

    @property
    def retryable(self) -> bool:
        return self.error.retryable

    @property
    def hint(self) -> str | None:
        return self.error.hint

    @property
    def exit_code(self) -> int:
        """The error's ``cli_exit_code``, else 1."""
        return self.error.cli_exit_code or 1

    def envelope(self) -> ErrorEnvelope:
        return self.error.to_envelope()

    def raise_it(self) -> NoReturn:
        raise self.error


Outcome = T | Refused[E]


def exit_code(outcome: object) -> int:
    """0 for a result, the refusal's exit code for a :class:`Refused`."""
    return outcome.exit_code if isinstance(outcome, Refused) else 0


def refusal_of(call: Callable[[], T], *errors: type[E]) -> T | Refused[E]:
    """Run ``call``; an ``errors`` instance it raises comes back as ``Refused``, anything else propagates."""
    try:
        return call()
    except errors as error:
        return Refused(error)


async def refusal_of_async(awaitable: Awaitable[T], *errors: type[E]) -> T | Refused[E]:
    """Await ``awaitable``; an ``errors`` instance it raises comes back as ``Refused``, anything else propagates."""
    try:
        return await awaitable
    except errors as error:
        return Refused(error)
