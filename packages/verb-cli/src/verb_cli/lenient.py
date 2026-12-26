from __future__ import annotations

import json
import types
import typing
from collections import deque
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from verb_cli import specs as vc

if TYPE_CHECKING:
    import argparse
    from collections.abc import Callable, Iterable

_TRUE = frozenset({"true", "yes", "on", "1"})
_FALSE = frozenset({"false", "no", "off", "0"})


@dataclass(frozen=True)
class Lenient:
    first: str | tuple[str, ...] | None = None
    literal: tuple[str, ...] = field(default=())
    refuse: Callable[[vc.FlagSpec, str], Exception | None] | None = None


def rewrite(words: list[str], specs: list[vc.FlagSpec], lenient: Lenient) -> list[str]:
    return forgive(words, specs, first=lenient.first, literal=lenient.literal)


def _members(base: object) -> tuple[object, ...]:
    return typing.get_args(base) if isinstance(base, types.UnionType) or typing.get_origin(base) is typing.Union else (base,)


def takes_words(spec: vc.FlagSpec, literal: Iterable[str] = ()) -> bool:
    if spec.dest in set(literal):
        return False
    return any(typing.get_origin(m) is list and typing.get_args(m) == (str,) for m in _members(spec.base))


def _is_switch(spec: vc.FlagSpec) -> bool:
    return spec.base is bool and not spec.needs_json


def _switch(spec: vc.FlagSpec, value: str, word: str) -> str:
    spelled = value.strip().lower()
    if spelled in _TRUE:
        return spec.flag
    if spelled in _FALSE:
        return "--no-" + spec.flag.removeprefix("--")
    return word


def _flag(spec: vc.FlagSpec, value: str | None, literal: Iterable[str]) -> list[str]:
    if value is None:
        return [spec.flag]
    if takes_words(spec, literal) and "," in value and not value.lstrip().startswith(("[", '"', "{")):
        parts = [part.strip() for part in value.split(",") if part.strip()]
        return [f"{spec.flag}={part}" for part in parts] if spec.repeat is not None else [f"{spec.flag}={json.dumps(parts)}"]
    return [f"{spec.flag}={value}"]


def _first_of(first: str | tuple[str, ...] | None, by_flag: dict[str, vc.FlagSpec]) -> vc.FlagSpec | None:
    for flag in (first,) if isinstance(first, str) else (first or ()):
        if flag in by_flag:
            return by_flag[flag]
    return None


def forgive(
    words: list[str], specs: list[vc.FlagSpec], *, first: str | tuple[str, ...] | None = None, literal: Iterable[str] = ()
) -> list[str]:
    named = [s for s in specs if not s.positional]
    by_flag = {s.flag: s for s in named}
    by_name = {s.flag.removeprefix("--").replace("-", "_"): s for s in named}
    out: list[str] = []
    bare: list[str] = []
    seen: set[str] = set()
    rest = deque(words)
    while rest:
        word = rest.popleft()
        if word.startswith("-"):
            head, eq, value = word.partition("=")
            spec = by_flag.get(head)
            if spec is None:
                negated = by_flag.get("--" + head.removeprefix("--no-")) if head.startswith("--no-") else None
                seen.update({negated.flag} if negated is not None else ())
                out.append(word)
            elif _is_switch(spec):
                seen.add(spec.flag)
                out.append(_switch(spec, value, word) if eq else word)
            else:
                seen.add(spec.flag)
                if not eq and rest and rest[0].startswith("-") and (rest[0].partition("=")[0] in by_flag or rest[0] == "--"):
                    out.append(spec.flag)
                else:
                    out.extend(_flag(spec, value if eq else (rest.popleft() if rest else None), literal))
            continue
        name, eq, value = word.partition("=")
        spec = by_name.get(name.replace("-", "_")) if eq else None
        if spec is None:
            bare.append(word)
        elif _is_switch(spec):
            seen.add(spec.flag)
            out.append(_switch(spec, value, spec.flag))
        else:
            seen.add(spec.flag)
            out.extend(_flag(spec, value, literal))
    target = _first_of(first, by_flag)
    if target is not None and any(s.required and s is not target for s in named):
        target = None
    if len(bare) == 1 and target is not None and target.flag not in seen:
        return [*out, *_flag(target, bare[0], literal)]
    return [*out, *bare]


def _is_text(text: str, members: tuple[object, ...]) -> bool:
    try:
        decoded = json.loads(text)
    except json.JSONDecodeError:
        return True
    if isinstance(decoded, (list, dict)):
        return False
    return type(decoded) not in set(members)


def lenient_kwargs_of(ns: argparse.Namespace, specs: list[vc.FlagSpec], lenient: Lenient | None = None) -> dict[str, object]:
    for spec in specs:
        value = getattr(ns, spec.dest, None)
        if not (spec.needs_json and isinstance(value, str)):
            continue
        if str in _members(spec.base) and _is_text(value, _members(spec.base)):
            setattr(ns, spec.dest, json.dumps(value))
        elif lenient is not None and lenient.refuse is not None and not _is_json(value):
            refusal = lenient.refuse(spec, value)
            if refusal is not None:
                raise refusal
    return vc.kwargs_of(ns, specs)


def _is_json(text: str) -> bool:
    try:
        json.loads(text)
    except json.JSONDecodeError:
        return False
    return True
