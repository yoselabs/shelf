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
    value: T


@dataclass(frozen=True, slots=True)
class MissingAnswer:
    pass


@dataclass(frozen=True, slots=True)
class InvalidAnswer:
    kind: Literal["json", "schema"]
    reason: str
    rule: str | None = None


class RuleBrokenError(AnyAgentError, ValueError):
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
    if not isinstance(value, dict) or set(value) != set(keys):
        msg = "answer must be an object with exactly these keys: " + ", ".join(keys)
        raise ValueError(msg)
    return tuple(value[key] for key in keys)


def repair_prompt(answer: InvalidAnswer | MissingAnswer) -> str:
    broke = "it was empty" if isinstance(answer, MissingAnswer) else f"{answer.rule or answer.kind}: {answer.reason}"
    return (
        f"Your previous answer broke this rule: {broke}\n"
        "Return a corrected answer in this same session, following the original task and answer contract.\n"
    )
