from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from typing import TYPE_CHECKING, SupportsIndex, SupportsInt, cast

if TYPE_CHECKING:
    from collections.abc import Mapping

PLACEHOLDER_RE = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_]*)(?::(\d+))?\}")


class PatternError(ValueError):
    pass


@dataclass(frozen=True)
class Placeholder:
    name: str
    width: int | None


def parse(pattern: str) -> list[Placeholder]:
    found: list[Placeholder] = []
    for match in PLACEHOLDER_RE.finditer(pattern):
        name, width = match.group(1), match.group(2)
        found.append(Placeholder(name=name, width=int(width) if width else None))
    return found


def placeholders(pattern: str) -> list[str]:
    return [p.name for p in parse(pattern)]


def resolve(pattern: str, args: Mapping[str, object]) -> str:

    def _sub(match: re.Match[str]) -> str:
        name, width = match.group(1), match.group(2)
        if name not in args:
            msg = f"missing placeholder: {name}"
            raise PatternError(msg)
        value = args[name]
        if width:
            try:
                int_value = int(cast("SupportsInt | SupportsIndex | str | bytes", value))
            except (TypeError, ValueError) as exc:
                msg = f"placeholder {name!r} expects integer (width={width}), got {value!r}"
                raise PatternError(msg) from exc
            return format(int_value, f"0{width}d")
        return str(value)

    return PLACEHOLDER_RE.sub(_sub, pattern)


@lru_cache(maxsize=512)
def _to_regex(pattern: str) -> re.Pattern[str]:
    parts: list[str] = []
    last = 0
    for match in PLACEHOLDER_RE.finditer(pattern):
        parts.append(re.escape(pattern[last : match.start()]))
        name, width = match.group(1), match.group(2)
        if width:
            parts.append(rf"(?P<{name}>\d{{{int(width)},}})")
        elif name.endswith("_path"):
            parts.append(rf"(?P<{name}>.+?)")
        else:
            parts.append(rf"(?P<{name}>[^/]+?)")
        last = match.end()
    parts.append(re.escape(pattern[last:]))
    return re.compile("^" + "".join(parts) + "$", re.IGNORECASE)


def reverse_match(pattern: str, path: str) -> dict[str, str] | None:
    compiled = _to_regex(pattern)
    match = compiled.match(path)
    if not match:
        return None
    return match.groupdict()


def pattern_specificity(pattern: str) -> int:
    return len(PLACEHOLDER_RE.sub("", pattern))


__all__ = [
    "PLACEHOLDER_RE",
    "PatternError",
    "Placeholder",
    "parse",
    "pattern_specificity",
    "placeholders",
    "resolve",
    "reverse_match",
]
