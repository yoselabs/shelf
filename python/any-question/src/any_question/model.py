from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import assert_never

YES = "yes"
NO = "no"


class AnyQuestionError(Exception):
    pass


class InvalidAnswerError(AnyQuestionError):
    pass


class AlreadyAskedError(AnyQuestionError):
    pass


class UnknownQuestionError(AnyQuestionError):
    pass


class NotAwaitingError(AnyQuestionError):
    pass


class NotResumableError(AnyQuestionError):
    pass


class Kind(StrEnum):
    TEXT = "text"
    CHOICE = "choice"
    YES_NO = "yes_no"

    def check(self, options: tuple[str, ...], answer: str) -> None:
        match self:
            case Kind.TEXT:
                if not answer.strip():
                    message = "a text answer must not be blank"
                    raise InvalidAnswerError(message)
            case Kind.CHOICE:
                _one_of(answer, options)
            case Kind.YES_NO:
                _one_of(answer, (YES, NO))
            case _:
                assert_never(self)


def _one_of(answer: str, allowed: tuple[str, ...]) -> None:
    if answer not in allowed:
        message = f"{answer!r} is not one of {list(allowed)}"
        raise InvalidAnswerError(message)


class State(StrEnum):
    AWAITING = "awaiting"
    ANSWERED = "answered"
    TIMED_OUT = "timed_out"
    CANCELLED = "cancelled"


class TimeoutAction(StrEnum):
    ESCALATE = "escalate"
    DEFAULT = "default"
    ABANDON = "abandon"


@dataclass(frozen=True)
class OnTimeout:
    action: TimeoutAction
    answer: str | None = None
    reason: str | None = None

    def __post_init__(self) -> None:
        match self.action:
            case TimeoutAction.ESCALATE:
                expected = (False, False)
            case TimeoutAction.DEFAULT:
                expected = (True, False)
            case TimeoutAction.ABANDON:
                expected = (False, True)
            case _:
                assert_never(self.action)
        if (self.answer is not None, self.reason is not None) != expected:
            message = "DEFAULT carries an answer, ABANDON a reason, ESCALATE neither"
            raise ValueError(message)

    @classmethod
    def escalate(cls) -> OnTimeout:
        return cls(TimeoutAction.ESCALATE)

    @classmethod
    def abandon(cls, reason: str) -> OnTimeout:
        return cls(TimeoutAction.ABANDON, reason=reason)

    @classmethod
    def default(cls, answer: str) -> OnTimeout:
        return cls(TimeoutAction.DEFAULT, answer=answer)


@dataclass(frozen=True)
class Question:
    id: str
    subject: str
    topic: str
    to: str
    text: str
    kind: Kind
    options: tuple[str, ...]
    return_to: str
    asked_at: float
    deadline: float
    on_timeout: OnTimeout
    state: State = State.AWAITING
    answer: str | None = None
    closed_by: str | None = None
    closed_at: float | None = None
    resumed_at: float | None = None
    rev: int = 0
