from __future__ import annotations

import functools
import operator
import types
import typing
from pathlib import Path
from typing import TYPE_CHECKING, cast

from verb_cli.commands import Subparsers, add_command, add_group
from verb_cli.lenient import Lenient
from verb_cli.specs import (
    MANY,
    POSITIONAL,
    FlagJsonError,
    FlagSpec,
    VerbCliError,
    choice_flags_of,
    flags_of,
    help_text,
    kwargs_of,
    to_argparse,
)
from verb_cli.verbs import GroupedCli, Invocation, VerbCli

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

_KINDS: dict[str, type] = {"int": int, "float": float, "path": Path, "bool": bool, "str": str}
_KIND_OF: dict[object, str] = {t: k for k, t in _KINDS.items()}


def spec_to_json(spec: FlagSpec) -> dict[str, object]:
    members = (
        typing.get_args(spec.base)
        if isinstance(spec.base, types.UnionType) or typing.get_origin(spec.base) is typing.Union
        else (spec.base,)
    )
    return {
        "dest": spec.dest,
        "flag": spec.flag,
        "kind": "json" if spec.needs_json else _KIND_OF.get(spec.base, "str"),
        "text": spec.needs_json and str in members,
        "words": any(typing.get_origin(m) is list and typing.get_args(m) == (str,) for m in members),
        "required": spec.required,
        "default": spec.default,
        "help": spec.help,
        "positional": spec.positional,
        "variadic": spec.variadic,
        "choices": list(spec.choices) if spec.choices is not None else None,
        "repeat": _KIND_OF.get(spec.repeat) if spec.repeat is not None else None,
        "many": spec.many,
    }


def spec_from_json(row: Mapping[str, object]) -> FlagSpec:
    kind = str(row["kind"])
    repeat = _KINDS[str(row["repeat"])] if row.get("repeat") else None
    raw_choices = row.get("choices")
    choices = tuple(cast("Iterable[object]", raw_choices)) if raw_choices is not None else None
    base: object
    if choices is not None:
        base = typing.Literal[choices]  # pyrefly: ignore[not-a-type]
    elif repeat is not None:
        base = list[repeat]
    elif kind == "json":
        parts: list[object] = [str] if row.get("text") else []
        parts += [list[str]] if row.get("words") else []
        base = functools.reduce(operator.or_, parts) if parts else object
    else:
        base = _KINDS[kind]
    return FlagSpec(
        dest=str(row["dest"]),
        flag=str(row["flag"]),
        base=base,
        needs_json=kind == "json",
        required=bool(row["required"]),
        default=row["default"],
        help=cast("str | None", row["help"]),
        positional=bool(row.get("positional", False)),
        variadic=bool(row.get("variadic", False)),
        choices=choices,
        repeat=repeat,
        many=bool(row.get("many", False)),
    )


__all__ = [
    "MANY",
    "POSITIONAL",
    "FlagJsonError",
    "FlagSpec",
    "GroupedCli",
    "Invocation",
    "Lenient",
    "Subparsers",
    "VerbCli",
    "VerbCliError",
    "add_command",
    "add_group",
    "choice_flags_of",
    "flags_of",
    "help_text",
    "kwargs_of",
    "spec_from_json",
    "spec_to_json",
    "to_argparse",
]
