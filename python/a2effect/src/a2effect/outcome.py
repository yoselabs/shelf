from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, NoReturn, TypeVar

from a2effect.errors import AppError

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from a2effect.envelope import ErrorEnvelope


T = TypeVar("T")
E = TypeVar("E", bound=AppError)


@dataclass(frozen=True, slots=True)
class Refused[E: AppError]:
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
        return self.error.cli_exit_code or 1

    def envelope(self) -> ErrorEnvelope:
        return self.error.to_envelope()

    def raise_it(self) -> NoReturn:
        raise self.error


Outcome = T | Refused[E]


def exit_code(outcome: object) -> int:
    return outcome.exit_code if isinstance(outcome, Refused) else 0


def refusal_of[T, E: AppError](call: Callable[[], T], *errors: type[E]) -> T | Refused[E]:
    try:
        return call()
    except errors as error:
        return Refused(error)


async def refusal_of_async[T, E: AppError](awaitable: Awaitable[T], *errors: type[E]) -> T | Refused[E]:
    try:
        return await awaitable
    except errors as error:
        return Refused(error)
