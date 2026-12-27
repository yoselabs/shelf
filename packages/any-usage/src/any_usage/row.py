from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import TYPE_CHECKING, NoReturn

if TYPE_CHECKING:
    from collections.abc import Mapping

RESERVED = "reserved"

_REQUIRED = ("attempt_id", "at", "license", "model")
_NAMED = ("attempt_id", "license", "model", "state")
_COUNTS = ("input", "cached", "output", "reasoning", "requests")
_AMOUNTS = ("cost_usd", "reserved_usd")
_KEYS = frozenset(
    (
        *_REQUIRED,
        "state",
        "provider",
        "tier",
        "model_id",
        "effort",
        "why",
        "run",
        "node",
        "exhaustion",
        "window",
        "cli_version",
        "disposition",
        "resets_at",
        "seconds",
        *_COUNTS,
        "incomplete",
        *_AMOUNTS,
        "on_credits",
    )
)


def _refuse(message: str) -> NoReturn:
    raise ValueError(message)


def _text(data: Mapping[str, object], key: str, default: str = "") -> str:
    value = data.get(key, default)
    if not isinstance(value, str):
        _refuse(f"{key} must be a string, got {value!r}")
    return value


def _number(data: Mapping[str, object], key: str) -> float | None:
    value = data.get(key)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float):
        _refuse(f"{key} must be a number, got {value!r}")
    return float(value)


def _count(data: Mapping[str, object], key: str) -> int | None:
    value = data.get(key)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        _refuse(f"{key} must be a whole number, got {value!r}")
    return value


def _flag(data: Mapping[str, object], key: str) -> bool | None:
    value = data.get(key)
    if value is not None and not isinstance(value, bool):
        message = f"{key} must be true or false, got {value!r}"
        raise ValueError(message)
    return value


def _amount(data: Mapping[str, object], key: str) -> Decimal | None:
    value = data.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        _refuse(f"{key} must be a decimal string, got {value!r}")
    try:
        return Decimal(value)
    except InvalidOperation:
        message = f"{key} must be a decimal string, got {value!r}"
        raise ValueError(message) from None


@dataclass(frozen=True, slots=True)
class Row:
    attempt_id: str
    at: float
    license: str
    model: str
    state: str = RESERVED
    provider: str = ""
    tier: str = ""
    model_id: str = ""
    effort: str = ""
    why: str = ""
    run: str = ""
    node: str = ""
    exhaustion: str = ""
    window: str = ""
    cli_version: str = ""
    disposition: str = ""
    resets_at: float | None = None
    seconds: float | None = None
    input: int | None = None
    cached: int | None = None
    output: int | None = None
    reasoning: int | None = None
    requests: int | None = None
    incomplete: bool | None = None
    cost_usd: Decimal | None = None
    reserved_usd: Decimal | None = None
    on_credits: bool = False

    def __post_init__(self) -> None:
        for name, text in zip(_NAMED, (self.attempt_id, self.license, self.model, self.state), strict=True):
            if not text:
                message = f"{name} must not be empty"
                raise ValueError(message)
        for name, number in (("at", self.at), ("resets_at", self.resets_at), ("seconds", self.seconds)):
            if number is not None and not math.isfinite(number):
                message = f"{name} must be finite, got {number!r}"
                raise ValueError(message)
        counts = (self.input, self.cached, self.output, self.reasoning, self.requests)
        for name, count in (("seconds", self.seconds), *zip(_COUNTS, counts, strict=True)):
            if count is not None and count < 0:
                message = f"{name} must not be negative, got {count!r}"
                raise ValueError(message)
        for name, amount in zip(_AMOUNTS, (self.cost_usd, self.reserved_usd), strict=True):
            if amount is not None and (not amount.is_finite() or amount < 0):
                message = f"{name} must be a finite amount, not negative, got {amount!r}"
                raise ValueError(message)

    def to_json(self) -> dict[str, str | int | float | bool | None]:
        full: dict[str, str | int | float | bool | None] = {
            "attempt_id": self.attempt_id,
            "at": self.at,
            "license": self.license,
            "model": self.model,
            "state": self.state,
            "provider": self.provider,
            "tier": self.tier,
            "model_id": self.model_id,
            "effort": self.effort,
            "why": self.why,
            "run": self.run,
            "node": self.node,
            "exhaustion": self.exhaustion,
            "window": self.window,
            "cli_version": self.cli_version,
            "disposition": self.disposition,
            "resets_at": self.resets_at,
            "seconds": self.seconds,
            "input": self.input,
            "cached": self.cached,
            "output": self.output,
            "reasoning": self.reasoning,
            "requests": self.requests,
            "incomplete": self.incomplete,
            "cost_usd": None if self.cost_usd is None else str(self.cost_usd),
            "reserved_usd": None if self.reserved_usd is None else str(self.reserved_usd),
            "on_credits": True if self.on_credits else None,
        }
        return {key: value for key, value in full.items() if value is not None and value != ""}

    @classmethod
    def from_json(cls, data: Mapping[str, object]) -> Row:
        unknown = sorted(key for key in data if key not in _KEYS)
        if unknown:
            message = f"unknown keys in a usage row: {', '.join(unknown)}"
            raise ValueError(message)
        at = _number(data, "at")
        missing = [key for key in _REQUIRED if data.get(key) is None]
        if missing or at is None:
            message = f"a usage row needs {', '.join(missing)}"
            raise ValueError(message)
        return cls(
            attempt_id=_text(data, "attempt_id"),
            at=at,
            license=_text(data, "license"),
            model=_text(data, "model"),
            state=_text(data, "state", RESERVED),
            provider=_text(data, "provider"),
            tier=_text(data, "tier"),
            model_id=_text(data, "model_id"),
            effort=_text(data, "effort"),
            why=_text(data, "why"),
            run=_text(data, "run"),
            node=_text(data, "node"),
            exhaustion=_text(data, "exhaustion"),
            window=_text(data, "window"),
            cli_version=_text(data, "cli_version"),
            disposition=_text(data, "disposition"),
            resets_at=_number(data, "resets_at"),
            seconds=_number(data, "seconds"),
            input=_count(data, "input"),
            cached=_count(data, "cached"),
            output=_count(data, "output"),
            reasoning=_count(data, "reasoning"),
            requests=_count(data, "requests"),
            incomplete=_flag(data, "incomplete"),
            cost_usd=_amount(data, "cost_usd"),
            reserved_usd=_amount(data, "reserved_usd"),
            on_credits=bool(_flag(data, "on_credits")),
        )
