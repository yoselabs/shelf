from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from enum import StrEnum
from functools import partial
from typing import TYPE_CHECKING, Generic, TypeVar

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

_DEFAULT_LOGGER = logging.getLogger("llm_wobble")

_RAW_EXCERPT_MAX = 200

T = TypeVar("T")
T_co = TypeVar("T_co", covariant=True)


class WobbleTolerance(StrEnum):
    STRICT = "strict"
    DERIVE = "derive"
    DEFAULT = "default"
    OPTIONAL = "optional"
    SKIP = "skip"


@dataclass(slots=True, frozen=True)
class WobblePolicy:
    tolerance: WobbleTolerance
    default: object = None
    derive: Callable[[dict[str, object]], object] | None = None


class LlmWobbleError(Exception):
    pass


class WobbleSkip(LlmWobbleError):  # noqa: N818
    pass


class ParseError(LlmWobbleError):
    pass


@dataclass(frozen=True, slots=True)
class Wobbled(Generic[T_co]):
    value: T_co
    recovered_fields: tuple[str, ...]


def unwrap(w: Wobbled[T]) -> T:
    return w.value


def recovered_fields(w: Wobbled[object]) -> tuple[str, ...]:
    return w.recovered_fields


def _strip_fences(text: str) -> str:
    stripped = text.strip()
    if not stripped.startswith("```"):
        return stripped
    body = stripped.removeprefix("```").removeprefix("json")
    if "```" in body:
        body = body.split("```", 1)[0]
    return body.strip()


_ESCAPE_SEQUENCES = ("\\n", "\\t", "\\r", '\\"')
_MIN_ESCAPES = 2


def is_double_escaped(text: str) -> bool:
    if "\n" in text:
        return False
    return sum(text.count(seq) for seq in _ESCAPE_SEQUENCES) >= _MIN_ESCAPES


_FENCED_BLOCK_RE = re.compile(r"```[a-zA-Z0-9_-]*[ \t]*\n(?P<body>.*?)\n[ \t]*```", re.DOTALL)


def strip_fenced_json(text: str) -> str:

    def _replace(match: re.Match[str]) -> str:
        body = match.group("body").strip()
        return "" if body[:1] in ("[", "{") else match.group(0)

    return _FENCED_BLOCK_RE.sub(_replace, text).strip()


def strip_all_fenced_blocks(text: str) -> str:
    return _FENCED_BLOCK_RE.sub("", text).strip()


def _first_json_object(text: str) -> str | None:
    start = text.find("{")
    if start == -1:
        return None
    depth = 0
    in_str = False
    esc = False
    for idx in range(start, len(text)):
        ch = text[idx]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start : idx + 1]
    return None


def emit_wobble(
    *,
    boundary: str,
    field: str,
    tolerance: WobbleTolerance,
    model: str,
    raw_excerpt: str,
    logger: logging.Logger | None = None,
) -> None:
    (logger or _DEFAULT_LOGGER).warning(
        "llm_wobble",
        extra={
            "fields": {
                "boundary": boundary,
                "field": field,
                "tolerance": tolerance.value,
                "model": model,
                "raw": raw_excerpt[:_RAW_EXCERPT_MAX] if raw_excerpt else "",
            }
        },
    )


def _apply_field(
    parsed: dict[str, object],
    field: str,
    policy: WobblePolicy,
    *,
    boundary: str,
    model: str,
    raw_excerpt: str,
    logger: logging.Logger | None,
) -> tuple[object, bool]:
    present = field in parsed and parsed[field] is not None
    if present:
        return parsed[field], False

    if policy.tolerance is WobbleTolerance.STRICT:
        raise KeyError(field)
    if policy.tolerance is WobbleTolerance.DERIVE:
        if policy.derive is None:
            raise KeyError(field)
        value = policy.derive(parsed)
        emit_wobble(boundary=boundary, field=field, tolerance=policy.tolerance, model=model, raw_excerpt=raw_excerpt, logger=logger)
        return value, True
    if policy.tolerance is WobbleTolerance.OPTIONAL:
        return policy.default, False
    if policy.tolerance is WobbleTolerance.DEFAULT:
        emit_wobble(boundary=boundary, field=field, tolerance=policy.tolerance, model=model, raw_excerpt=raw_excerpt, logger=logger)
        return policy.default, True
    if policy.tolerance is WobbleTolerance.SKIP:
        emit_wobble(boundary=boundary, field=field, tolerance=policy.tolerance, model=model, raw_excerpt=raw_excerpt, logger=logger)
        raise WobbleSkip(field)
    msg = f"unknown wobble tolerance: {policy.tolerance}"
    raise RuntimeError(msg)


def parse_with_policy(
    raw: str,
    *,
    policies: Mapping[str, WobblePolicy],
    into: Callable[[dict[str, object]], T],
    boundary: str,
    model: str,
    logger: logging.Logger | None = None,
) -> Wobbled[T]:
    stripped = _strip_fences(raw)
    try:
        parsed = json.loads(stripped)
    except ValueError as exc:
        obj = _first_json_object(stripped)
        if obj is None:
            msg = f"{boundary}: invalid JSON: {exc}"
            raise ParseError(msg) from exc
        try:
            parsed = json.loads(obj)
        except ValueError as exc2:
            msg = f"{boundary}: invalid JSON: {exc2}"
            raise ParseError(msg) from exc2
        emit_wobble(boundary=boundary, field="_envelope", tolerance=WobbleTolerance.DERIVE, model=model, raw_excerpt=raw, logger=logger)
    if not isinstance(parsed, dict):
        msg = f"{boundary}: expected JSON object, got {type(parsed).__name__}"
        raise ParseError(msg)

    resolved: dict[str, object] = {}
    recovered: list[str] = []
    for field, policy in policies.items():
        try:
            value, was_recovered = _apply_field(parsed, field, policy, boundary=boundary, model=model, raw_excerpt=raw, logger=logger)
        except KeyError as exc:
            msg = f"{boundary}: missing required field: {exc}"
            raise ParseError(msg) from exc
        resolved[field] = value
        if was_recovered:
            recovered.append(field)

    for k, v in parsed.items():
        resolved.setdefault(k, v)

    value_out = into(resolved)
    return Wobbled(value=value_out, recovered_fields=tuple(recovered))


def parse_list_with_policy(
    raw: str,
    *,
    item: Callable[[dict[str, object]], T | None],
    boundary: str,
    model: str,
    logger: logging.Logger | None = None,
) -> Wobbled[list[T]]:
    payload = _strip_fences(raw)
    try:
        parsed = json.loads(payload)
    except ValueError as exc:
        msg = f"{boundary}: invalid JSON: {exc}"
        raise ParseError(msg) from exc
    if not isinstance(parsed, list):
        msg = f"{boundary}: expected JSON array, got {type(parsed).__name__}"
        raise ParseError(msg)

    out: list[T] = []
    dropped: list[str] = []
    for idx, entry in enumerate(parsed):
        if not isinstance(entry, dict):
            dropped.append(str(idx))
            continue
        entry_dict = {str(k): v for k, v in entry.items()}
        result = item(entry_dict)
        if result is None:
            dropped.append(str(idx))
            continue
        out.append(result)
    if dropped:
        emit_wobble(
            boundary=boundary,
            field=f"items[{','.join(dropped)}]",
            tolerance=WobbleTolerance.DEFAULT,
            model=model,
            raw_excerpt=raw,
            logger=logger,
        )
    return Wobbled(value=out, recovered_fields=tuple(dropped))


@dataclass(frozen=True, slots=True)
class BoundFunnel:
    parse_with_policy: Callable[..., Wobbled[object]]
    parse_list_with_policy: Callable[..., Wobbled[object]]
    emit_wobble: Callable[..., None]


def bind(logger: logging.Logger) -> BoundFunnel:
    return BoundFunnel(
        parse_with_policy=partial(parse_with_policy, logger=logger),
        parse_list_with_policy=partial(parse_list_with_policy, logger=logger),
        emit_wobble=partial(emit_wobble, logger=logger),
    )


__all__ = (
    "BoundFunnel",
    "LlmWobbleError",
    "ParseError",
    "WobblePolicy",
    "WobbleSkip",
    "WobbleTolerance",
    "Wobbled",
    "bind",
    "emit_wobble",
    "is_double_escaped",
    "parse_list_with_policy",
    "parse_with_policy",
    "recovered_fields",
    "strip_all_fenced_blocks",
    "strip_fenced_json",
    "unwrap",
)
