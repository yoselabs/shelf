"""Strict answer decoding, independent of execution outcome or workflow acceptance."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from any_agent.errors import AnyAgentError

if TYPE_CHECKING:
    from collections.abc import Callable


@dataclass(frozen=True, slots=True)
class DecodedAnswer[T]:
    """One answer accepted by the caller's typed decoder."""

    value: T


@dataclass(frozen=True, slots=True)
class MissingAnswer:
    """No nonwhitespace answer was returned."""


@dataclass(frozen=True, slots=True)
class InvalidAnswer:
    """Malformed JSON or a caller-declared schema validation failure; `rule` names the caller's rule if the decoder raised `RuleBrokenError`."""

    kind: Literal["json", "schema"]
    reason: str
    rule: str | None = None


class RuleBrokenError(AnyAgentError, ValueError):
    """A decoder's rejection that names the rule broken (the caller's closed vocabulary, as text) and why; `decode_answer` keeps both."""

    def __init__(self, rule: str, explanation: str) -> None:
        super().__init__(explanation)
        self.rule, self.explanation = rule, explanation


type Answer[T] = DecodedAnswer[T] | MissingAnswer | InvalidAnswer


def _pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            msg = f"duplicate object key: {key}"
            raise ValueError(msg)
        result[key] = value
    return result


def _finite(text: str) -> float:
    value = float(text)
    if not math.isfinite(value):
        msg = "nonfinite JSON number"
        raise ValueError(msg)
    return value


def decode_answer[T](text: str, decode: Callable[[object], T]) -> Answer[T]:
    """Decode one complete strict JSON answer; ValueError from decode is schema rejection.

    No extraction, repair or execution occurs. Unexpected decoder faults propagate.
    A valid answer does not imply execution or workflow success.
    """
    if not text.strip():
        return MissingAnswer()
    try:
        value: object = json.loads(text, object_pairs_hook=_pairs, parse_float=_finite, parse_constant=_finite)
    except (ValueError, RecursionError) as exc:
        return InvalidAnswer(kind="json", reason=str(exc)[:300])
    try:
        return DecodedAnswer(decode(value))
    except RuleBrokenError as exc:
        return InvalidAnswer(kind="schema", reason=exc.explanation[:300], rule=exc.rule)
    except ValueError as exc:
        return InvalidAnswer(kind="schema", reason=str(exc)[:300])


def exact_keys(value: object, keys: tuple[str, ...]) -> tuple[object, ...]:
    """The values of `keys`, in order, when `value` is an object with exactly those keys; else ValueError (a decoder's schema rejection)."""
    if not isinstance(value, dict) or set(value) != set(keys):
        msg = "answer must be an object with exactly these keys: " + ", ".join(keys)
        raise ValueError(msg)
    return tuple(value[key] for key in keys)


def repair_prompt(answer: InvalidAnswer | MissingAnswer) -> str:
    """The message that asks the same session for a corrected answer (resume the session with this as the prompt): what the previous
    answer broke, then the instruction. Retaining the work already done and the deadline is the caller's to add."""
    broke = "it was empty" if isinstance(answer, MissingAnswer) else f"{answer.rule or answer.kind}: {answer.reason}"
    return (
        f"Your previous answer broke this rule: {broke}\n"
        "Return a corrected answer in this same session, following the original task and answer contract.\n"
    )
