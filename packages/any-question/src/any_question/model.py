"""The vocabulary: a question, its closed kinds and states, the timeout action, and what this package refuses."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import assert_never

YES = "yes"
NO = "no"


class AnyQuestionError(Exception):
    """Root of the failures this package raises itself."""


class InvalidAnswerError(AnyQuestionError):
    """An answer the question's kind does not accept; the question is unchanged."""


class AlreadyAskedError(AnyQuestionError):
    """The subject already has a question awaiting an answer; nothing was written."""


class UnknownQuestionError(AnyQuestionError):
    """No question has this id."""


class NotAwaitingError(AnyQuestionError):
    """The question is already closed (answered, timed out or cancelled), so it cannot be closed again."""


class NotResumableError(AnyQuestionError):
    """The question is still awaiting, or its resume was already recorded."""


class Kind(StrEnum):
    """The shape of the answer. TEXT: any non-blank text. CHOICE: one of the options. YES_NO: `yes` or `no`."""

    TEXT = "text"
    CHOICE = "choice"
    YES_NO = "yes_no"

    def check(self, options: tuple[str, ...], answer: str) -> None:
        """Raise `InvalidAnswerError` unless `answer` is one this kind accepts."""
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
    """AWAITING: open. ANSWERED: a person answered. TIMED_OUT: the sweeper closed it at its deadline. CANCELLED: withdrawn."""

    AWAITING = "awaiting"
    ANSWERED = "answered"
    TIMED_OUT = "timed_out"
    CANCELLED = "cancelled"


class TimeoutAction(StrEnum):
    """What the asker registered for the deadline. The consumer carries out ESCALATE and ABANDON; DEFAULT also stores the answer."""

    ESCALATE = "escalate"
    DEFAULT = "default"
    ABANDON = "abandon"


@dataclass(frozen=True)
class OnTimeout:
    """The action registered with a question. Build it with `escalate()`, `abandon(reason)` or `default(answer)`.

    DEFAULT carries the answer, ABANDON carries why it is given up, ESCALATE carries neither.
    """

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
    """One question as stored. Times are seconds on the injected clock. `answer` is the person's, or the DEFAULT timeout's."""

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
