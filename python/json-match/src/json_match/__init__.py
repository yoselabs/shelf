from __future__ import annotations

import json
import re
from typing import Final

__all__ = ["MISSING", "OPS", "as_text", "compare", "dig", "matches"]


class _Missing:
    def __repr__(self) -> str:
        return "MISSING"


MISSING: Final = _Missing()

OPS: Final = ("does not contain", "is more than", "starts with", "ends with", "contains", "is not", "is")

_INDEX = re.compile(r"-?\d+")


def dig(value: object, path: str) -> object:
    if not path or value is MISSING:
        return value
    head, _, rest = path.partition(".")
    if head == "*":
        if not isinstance(value, list):
            msg = f"* on a {type(value).__name__}: {value!r}"
            raise TypeError(msg)
        return [dig(item, rest) for item in value]
    return dig(_step(value, head), rest)


def _step(value: object, key: str) -> object:
    if isinstance(value, list) and _INDEX.fullmatch(key):
        index = int(key)
        return value[index] if -len(value) <= index < len(value) else MISSING
    if isinstance(value, dict):
        return value.get(key, MISSING)
    return MISSING


def as_text(value: object) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return ", ".join(as_text(item) for item in value)
    return json.dumps(value)


def compare(actual: object, op: str, expected: str) -> bool:
    if op in {"contains", "does not contain"}:
        found = any(expected in as_text(item) for item in actual) if isinstance(actual, list) else expected in as_text(actual)
        return found == (op == "contains")
    text = as_text(actual)
    if op == "is":
        return text == expected
    if op == "is not":
        return text != expected
    if op == "starts with":
        return text.startswith(expected)
    if op == "ends with":
        return text.endswith(expected)
    if op == "is more than":
        return float(text) > float(expected)
    msg = f"unknown operator {op!r}; expected one of {OPS}"
    raise ValueError(msg)


def matches(expected: object, actual: object) -> bool:
    if isinstance(expected, dict):
        return isinstance(actual, dict) and all(k in actual and matches(v, actual[k]) for k, v in expected.items())
    if isinstance(expected, list):
        if not isinstance(actual, list):
            return False
        if all(isinstance(item, dict) for item in expected):
            return all(any(matches(e, a) for a in actual) for e in expected)
        return sorted(map(json.dumps, expected)) == sorted(map(json.dumps, actual))
    return expected == actual
