from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING

from blueprint import toml_spans
from blueprint.model_walk import as_list, toml_table
from blueprint.stacks.node.tools import biome

if TYPE_CHECKING:
    from collections.abc import Iterator

NAME = biome.NAME
MISE_KEY = "github:biomejs/biome"
MISE_LINE = '"github:biomejs/biome" = {{ version = "{version}", bin = "biome", version_prefix = "@biomejs/biome@" }}'
BASE = "biome.base.json"
VERSION = "2.6.11"
PACKAGE = "@biomejs/biome"
PACKAGES = "package.json"
DEPENDENCIES = ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies")
ROOT_REFERENCE = "//"
_TOOL_PATH_PARTS = 2
FIXABLE = "assist/"
NEVER_FROZEN = frozenset({"format", "parse"})
CHECK = ("ci", "--colors=off", "--reporter=json", "--max-diagnostics=none")
_LINT = "lint/"
_JUDGED = ("format", "parse", "assist/")
INSTALLED = "node_modules"
CONFIGS = biome.FILES
PINS = ("mise.toml", ".mise.toml", ".config/mise.toml", ".config/mise/config.toml")

_TOP = frozenset({"$schema", "extends", "root", "vcs", "plugins", "files", "css", "linter", "formatter", "assist", "overrides"})
_FILES = frozenset({"includes", "ignoreUnknown", "maxSize"})
_ADDING_OPTIONS = frozenset({"noRestrictedImports", "noRestrictedTypes", "noRestrictedGlobals", "noRestrictedElements"})
_LIMITS = {"noExcessiveCognitiveComplexity": "maxAllowedComplexity", "useMaxParams": "max"}
_LINE_WIDTH = "lineWidth"
_OFF = "off"
_WHY = "can switch off or narrow a rule"
_DEFAULT_MAX_SIZE = 1048576


def pinned_tool(key: str) -> bool:
    return key.rsplit(":", 1)[-1].rsplit("/", 1)[-1] == NAME


def _is_error(value: object) -> bool:
    return value == "error" or toml_table(value).get("level") == "error"


def _within(rule: str, options: object, base: object) -> bool:
    if rule in _ADDING_OPTIONS or base is None:
        return True
    limit = _LIMITS.get(rule)
    mine = toml_table(options).get(limit) if limit else None
    theirs = toml_table(base, "options").get(limit) if limit else None
    return set(toml_table(options)) == {limit} and isinstance(mine, int) and isinstance(theirs, int) and mine <= theirs


def _rule(rule: str, value: object, base: object) -> bool:
    if not _is_error(value):
        return False
    table = toml_table(value)
    return not set(table) - {"level", "options"} and ("options" not in table or _within(rule, table["options"], base))


def _rule_table(rules: object, base: dict[str, object], prefix: str) -> Iterator[tuple[str, str]]:
    if not toml_table(rules) and rules != {}:
        yield prefix, _WHY
        return
    for group, held in toml_table(rules).items():
        if group == "recommended":
            yield f"{prefix}.{group}", "is deprecated in the pinned version, and the base already sets it"
        elif group == "preset":
            if held != "recommended":
                yield f"{prefix}.{group}", "drops the recommended rules"
        elif not toml_table(held) and held != {}:
            yield f"{prefix}.{group}", "sets a whole group: name each rule"
        else:
            for name, value in toml_table(held).items():
                if name == "recommended" and value is True:
                    continue
                if not _rule(name, value, toml_table(base, "linter", "rules", group).get(name)):
                    yield f"{prefix}.{group}.{name}", "is not an error at the floor's own strictness"


def _linter(table: object, base: dict[str, object], prefix: str) -> Iterator[tuple[str, str]]:
    for key, value in toml_table(table).items():
        dotted = f"{prefix}linter.{key}"
        if key == "rules":
            yield from _rule_table(value, base, dotted)
        elif key == "domains":
            yield from ((f"{dotted}.{name}", _WHY) for name, level in toml_table(value).items() if level not in {"all", "recommended"})
        elif key != "enabled" or value is not True:
            yield dotted, _WHY


def _formatter(table: object, base: dict[str, object], prefix: str) -> Iterator[tuple[str, str]]:
    ours = toml_table(base, "formatter")
    for key, value in toml_table(table).items():
        dotted = f"{prefix}formatter.{key}"
        if key == _LINE_WIDTH:
            if not isinstance(value, int) or value > int(str(ours[key])):
                yield dotted, f"is above the floor's {ours[key]}"
        elif ours.get(key) != value:
            yield dotted, "changes the format the floor sets"


def _assist(table: object, prefix: str) -> Iterator[tuple[str, str]]:
    for key, value in toml_table(table).items():
        dotted = f"{prefix}assist.{key}"
        if key == "actions":
            yield from _actions(value, dotted)
        elif key != "enabled" or value is not True:
            yield dotted, "switches the assist actions off"


def _actions(value: object, prefix: str) -> Iterator[tuple[str, str]]:
    if table := toml_table(value):
        for key, inner in table.items():
            yield from _actions(inner, f"{prefix}.{key}")
    elif value not in {"on", "recommended", True}:
        yield prefix, "switches an assist action off"


def _section(key: str, value: object, base: dict[str, object], prefix: str) -> Iterator[tuple[str, str]]:
    if key == "linter":
        yield from _linter(value, base, prefix)
    elif key == "formatter":
        yield from _formatter(value, base, prefix)
    elif key == "assist":
        yield from _assist(value, prefix)
    elif key == "files":
        yield from ((f"{prefix}files.{name}", _WHY) for name in toml_table(value) if name not in _FILES)
        size = toml_table(value).get("maxSize", _DEFAULT_MAX_SIZE)
        if not isinstance(size, int) or size < _DEFAULT_MAX_SIZE:
            yield f"{prefix}files.maxSize", "drops files below Biome's default size limit"
    elif key == "css":
        yield from ((f"{prefix}css.{name}", _WHY) for name in toml_table(value) if name != "parser")


def weaknesses(config: dict[str, object], base: dict[str, object]) -> Iterator[tuple[str, str]]:
    for key, value in config.items():
        if key not in _TOP:
            yield key, _WHY
        elif key != "overrides":
            yield from _section(key, value, base, "")


def _switched_off(rules: object) -> tuple[list[str], dict[str, object]]:
    off: list[str] = []
    rest: dict[str, object] = {}
    for group, held in toml_table(rules).items():
        if not (table := toml_table(held)):
            rest[group] = held
            continue
        off += [f"{group}/{name}" for name, value in table.items() if value == _OFF]
        rest[group] = {name: value for name, value in table.items() if value != _OFF}
    return off, rest


def overrides(config: dict[str, object], base: dict[str, object]) -> Iterator[tuple[list[str], list[str], list[tuple[str, str]]]]:
    for entry in as_list(config.get("overrides")):
        table = toml_table(entry)
        includes = [str(p) for p in as_list(table.get("includes"))]
        off, rest = _switched_off(toml_table(table, "linter").get("rules"))
        found: list[tuple[str, str]] = []
        for key, value in table.items():
            if key == "includes":
                continue
            held = {**toml_table(value), "rules": rest} if key == "linter" else value
            if key not in _TOP:
                found.append((f"overrides.{key}", _WHY))
            else:
                found += _section(key, held, base, "overrides.")
        yield includes, off, found


def extends(config: dict[str, object]) -> list[str]:
    found = config.get("extends")
    return [found] if isinstance(found, str) else [str(item) for item in as_list(found)]


def pins(tools: dict[str, object]) -> Iterator[str]:
    for key, spec in tools.items():
        if pinned_tool(key):
            yield str(toml_table(spec).get("version", "")) if toml_table(spec) else str(spec)


def dependencies(manifest: dict[str, object]) -> Iterator[str]:
    for section in DEPENDENCIES:
        found = toml_table(manifest, section).get(PACKAGE)
        if found is not None:
            yield str(found)


def rows(out: str) -> list[tuple[str, str, int, str]]:
    report = json.loads(out[out.index("{") :])
    found: list[tuple[str, str, int, str]] = []
    for entry in as_list(report["diagnostics"]):
        table = toml_table(entry)
        category, path = str(table.get("category", "")), toml_table(table, "location").get("path")
        if not path or not (category.startswith(_LINT) or category.startswith(_JUDGED)):
            message = f"{category}: {table.get('message')}"
            raise ValueError(message)
        line = toml_table(table, "location", "start").get("line", 0)
        found.append((category.removeprefix(_LINT), str(path), int(str(line)), str(table.get("message", ""))))
    return found


def repinned(text: str, found: str) -> str:
    if text.lstrip().startswith("{"):
        return re.sub(rf'("{re.escape(PACKAGE)}"\s*:\s*"){re.escape(found)}(")', rf"\g<1>{VERSION}\g<2>", text)
    spans = toml_spans.Spans(text)
    tokens = [
        token
        for path, values in spans.values.items()
        if (
            len(path) >= _TOOL_PATH_PARTS
            and path[0] == "tools"
            and isinstance(path[1], str)
            and pinned_tool(path[1])
            and path[2:] in {(), ("version",)}
        )
        for token in values
        if token.key() == found
    ]
    for token in sorted(tokens, key=lambda t: -t.start):
        text = f'{text[: token.start]}"{VERSION}"{text[token.end :]}'
    return text


def accepts(version: str) -> bool:
    if version == VERSION:
        return True
    release = re.fullmatch(r"[~^]?(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)", version)
    if release is None:
        return False
    numbers = tuple(int(n) for n in release.groups())
    floor = tuple(int(n) for n in VERSION.split("."))
    return numbers[0] == floor[0] and numbers > floor


def pinned(version: str) -> bool:
    return not version.startswith(("^", "~")) and accepts(version)
