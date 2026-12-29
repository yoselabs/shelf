from __future__ import annotations

import re
from typing import TYPE_CHECKING

from blueprint.model_walk import as_list, toml_table

if TYPE_CHECKING:
    from collections.abc import Iterator

NAME = "tsc"
BASE = "tsconfig.base.json"
SOURCE = "tsc.base.json"
PREFIX = "tsconfig"
SOURCES = (".ts", ".tsx", ".mts", ".cts")
PACKAGE = "typescript"
MISE_KEY = "npm:typescript"
MISE_LINE = '"npm:typescript" = "{version}"'
SUFFIX = ".json"
_ON = (
    "strict",
    "noImplicitAny",
    "strictNullChecks",
    "strictFunctionTypes",
    "strictBindCallApply",
    "strictPropertyInitialization",
    "strictBuiltinIteratorReturn",
    "noImplicitThis",
    "useUnknownInCatchVariables",
    "alwaysStrict",
    "noUncheckedIndexedAccess",
    "exactOptionalPropertyTypes",
)
_OFF = ("noCheck",)
CHECK = ("--noEmit", "--pretty", "false")
NEVER_FROZEN = frozenset({"TS1003", "TS1005", "TS1109", "TS1128", "config"})
_ROW = re.compile(r"^(?P<path>\S.*?)\((?P<line>\d+),\d+\): error (?P<code>TS\d+): (?P<message>.*)$", re.MULTILINE)
_LOOSE = re.compile(r"^error TS\d+: .*$", re.MULTILINE)


def judged(name: str) -> bool:
    return name.startswith(PREFIX) and name.endswith(SUFFIX)


def holds_no_code(config: dict[str, object]) -> bool:
    return not toml_table(config, "compilerOptions") and config.get("files") == [] and "include" not in config and "extends" not in config


def extends(config: dict[str, object]) -> list[str]:
    found = config.get("extends")
    return [found] if isinstance(found, str) else [str(item) for item in as_list(found)]


def weaknesses(config: dict[str, object]) -> Iterator[tuple[str, str]]:
    options = toml_table(config, "compilerOptions")
    for flag in _ON:
        if flag in options and options[flag] is not True:
            yield f"compilerOptions.{flag}", "is below the floor's strictness"
    for flag in _OFF:
        if options.get(flag):
            yield f"compilerOptions.{flag}", "switches the type check off"


def rows(out: str) -> list[tuple[str, str, int, str]]:
    if loose := _LOOSE.findall(out):
        raise ValueError(loose[0])
    return [
        ("config" if judged(m["path"].rsplit("/", 1)[-1]) else m["code"], m["path"], int(m["line"]), f"{m['code']} {m['message']}")
        for m in _ROW.finditer(out)
    ]
