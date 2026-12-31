from __future__ import annotations

import json
import re
import tomllib
from dataclasses import dataclass
from typing import TYPE_CHECKING

from blueprint.errors import BlueprintError
from blueprint.model_walk import as_list, toml_table

if TYPE_CHECKING:
    from collections.abc import Iterator

_TOKEN = re.compile(
    r"""\s+|//[^\n]*|/\*[\s\S]*?\*/|`(?:\\.|[^`\\])*`|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|[A-Za-z_$][\w$-]*|-?\d+(?:\.\d+)?|[^\s]"""
)
_CONFIGS = {
    "knip.json",
    "knip.jsonc",
    ".knip.json",
    ".knip.jsonc",
    "knip.js",
    "knip.cjs",
    "knip.mjs",
    "knip.ts",
    ".dependency-cruiser.js",
    ".dependency-cruiser.cjs",
    ".dependency-cruiser.mjs",
    ".dependency-cruiser.json",
    ".dependency-cruiser.jsonc",
    "typos.toml",
    "_typos.toml",
    ".typos.toml",
    "hadolint.yaml",
    "hadolint.yml",
    ".hadolint.yaml",
    ".hadolint.yml",
    "package.json",
}


def holds(name: str) -> bool:
    return not name.endswith(".dockerignore") and (
        name in _CONFIGS or name == "Dockerfile" or name.startswith("Dockerfile.") or name.endswith(".Dockerfile")
    )


@dataclass(frozen=True)
class _Dynamic:
    expression: str


@dataclass(frozen=True)
class Skipped:
    key: str
    expression: str


class _CodeConfigurationError(BlueprintError, ValueError):
    pass


class _Literal:
    def __init__(self, text: str) -> None:
        self.pieces = [m.group() for m in _TOKEN.finditer(text) if not m.group().isspace() and not m.group().startswith(("//", "/*"))]
        if "module" in self.pieces:
            self.pieces = self.pieces[self.pieces.index("module") :]
        for prefix in (["module", ".", "exports", "="], ["export", "default"]):
            if self.pieces[: len(prefix)] == prefix:
                self.pieces = self.pieces[len(prefix) :]
        self.position = 0

    def take(self) -> str:
        if self.position == len(self.pieces):
            message = "incomplete tool configuration"
            raise ValueError(message)
        piece = self.pieces[self.position]
        self.position += 1
        return piece

    def collection(self, opening: str) -> object:
        closing = "}" if opening == "{" else "]"
        table: dict[str, object] = {}
        items: list[object] = []
        while self.position < len(self.pieces) and self.pieces[self.position] != closing:
            if opening == "{":
                key = self.take()
                key = str(json.loads(key)) if key.startswith('"') else key.strip("'")
                if self.take() != ":":
                    message = "tool configuration contains nonliteral properties"
                    raise _CodeConfigurationError(message)
                if key in table:
                    message = "tool configuration needs unique literal properties"
                    raise ValueError(message)
                table[key] = self.expression()
            else:
                items.append(self.expression())
            if self.position < len(self.pieces) and self.pieces[self.position] != closing and self.take() != ",":
                message = "tool configuration must use literal values"
                raise ValueError(message)
        self.take()
        return table if opening == "{" else items

    def value(self) -> object:
        piece = self.take()
        if piece in {"{", "["}:
            return self.collection(piece)
        if piece.startswith('"') or piece in {"true", "false", "null"} or re.fullmatch(r"-?\d+(?:\.\d+)?", piece):
            return json.loads(piece)
        if piece.startswith("'"):
            return piece[1:-1].replace("\\'", "'").replace("\\\\", "\\")
        return _Dynamic(piece)

    def expression(self) -> object:
        start = self.position
        value = self.value()
        end = self.position
        depth = int(isinstance(value, _Dynamic) and value.expression == "(")
        while self.position < len(self.pieces):
            piece = self.pieces[self.position]
            if not depth and piece in {",", "}", "]"}:
                break
            depth += int(piece in {"(", "[", "{"}) - int(piece in {")", "]", "}"})
            self.take()
        if isinstance(value, _Dynamic) or self.position > end:
            return _Dynamic("".join(self.pieces[start : self.position]))
        return value

    def read(self) -> object:
        result = self.value()
        if isinstance(result, _Dynamic):
            return _Dynamic("".join(self.pieces).removesuffix(";"))
        if self.pieces[self.position :] not in ([], [";"]):
            message = "tool configuration contains nonliteral code"
            raise _CodeConfigurationError(message)
        return result


def _js_config_value(name: str, text: str) -> object:
    try:
        return _Literal(text).read()
    except _CodeConfigurationError:
        if name.endswith((".json", ".jsonc")):
            raise
        return _Dynamic(text)


def _selected(tool: str, key: str, value: object, prefix: str) -> bool:
    if tool == "knip":
        return key.startswith("ignore") or key in {"exclude", "include"} or value is False
    if tool == "dependency-cruiser":
        return prefix == "options" and key in {"exclude", "doNotFollow", "includeOnly"}
    return (
        ("ignore" in key and value is not False)
        or "exclude" in key
        or key in {"extend-words", "extend-identifiers"}
        or (key.startswith("check-") and value is False)
    )


def _setting_children(tool: str, name: str, value: object) -> Iterator[tuple[str, str | _Dynamic]]:
    if isinstance(value, dict):
        yield from _walk_settings(tool, value, name)
    elif isinstance(value, list):
        for index, item in enumerate(as_list(value)):
            if isinstance(item, _Dynamic):
                yield f"{tool}.{name}.@item", item
                continue
            if tool == "knip" and isinstance(item, str) and item.startswith("!"):
                yield f"{tool}.{name}", item
            label = toml_table(item).get("name", str(index)) if isinstance(item, dict) else str(index)
            if isinstance(label, _Dynamic):
                label = str(index)
            yield from _walk_settings(tool, item, f"{name}.{label}")


def _knip_severities(name: str, rules: dict[str, object]) -> Iterator[tuple[str, str | _Dynamic]]:
    for code, severity in rules.items():
        if severity != "error":
            yield f"knip.{name}.{code}", severity if isinstance(severity, _Dynamic) else str(severity)


def _walk_settings(tool: str, data: object, prefix: str = "") -> Iterator[tuple[str, str | _Dynamic]]:
    if not isinstance(data, dict):
        return
    for key, value in toml_table(data).items():
        name = f"{prefix}.{key}" if prefix else key
        if isinstance(value, _Dynamic):
            yield f"{tool}.{name}", value
        elif tool == "knip" and key == "rules" and isinstance(value, dict):
            yield from _knip_severities(name, toml_table(value))
        elif _selected(tool, key, value, prefix):
            for entry, held in _setting_values(f"{tool}.{name}", value):
                if isinstance(held, _Dynamic) or tool != "dependency-cruiser" or not output_only(held):
                    yield entry, held
        elif tool == "dependency-cruiser" and key == "severity" and value != "error":
            yield f"{tool}.{name}", str(value)
        else:
            yield from _setting_children(tool, name, value)


def _setting_values(key: str, value: object) -> Iterator[tuple[str, str | _Dynamic]]:
    if isinstance(value, _Dynamic):
        yield key, value
    elif isinstance(value, dict):
        for name, held in toml_table(value).items():
            yield from _setting_values(f"{key}.{name}", held)
    elif isinstance(value, list):
        for item in as_list(value):
            yield from _setting_values(key, item)
    elif value is not None:
        yield key, str(value)


def output_only(pattern: str) -> bool:
    plain = pattern.replace("(?:", "(")
    cleaned = plain.replace("(^|/)", "").removesuffix("(/|$)").removeprefix("^").removesuffix("$")
    cleaned = cleaned.removesuffix(".*").strip("/").strip("()")
    return all(part in {"node_modules", "dist", "built", "build", "coverage"} for part in cleaned.split("|"))


def sensitive_code(key: str) -> bool:
    tool, *parts = key.split(".")
    if not parts:
        return True
    if parts[-1] == "@item":
        return tool == "knip"
    if parts[-1] in {"options", "severity", "forbidden", "allowed", "required", "pathNot"}:
        return True
    if tool == "knip":
        return "rules" in parts or any(part.startswith("ignore") or part in {"exclude", "include"} for part in parts)
    return "options" in parts and any(part in {"exclude", "doNotFollow", "includeOnly"} for part in parts)


def _hadolint_section(section: str, value: str) -> bool:
    return (
        section in {"ignored", "failure-threshold"}
        or (section.startswith("override.") and section != "override.error")
        or (section == "no-fail" and value.strip() == "true")
    )


def _hadolint_values(section: str, value: str) -> Iterator[tuple[str, str]]:
    if _hadolint_section(section, value):
        for entry in value.strip().strip("[]").split(","):
            if entry.strip():
                yield f"hadolint.{section}", entry.strip().strip("\"'")


def _hadolint(text: str) -> Iterator[tuple[str, str]]:
    section = ""
    for line in text.splitlines():
        stripped = line.partition("#")[0].strip()
        if not stripped:
            continue
        if any(marker in stripped for marker in ("&", "*", "{", "}", "|", ">")):
            message = "Hadolint settings require literal block mappings and lists to judge suppressions"
            raise ValueError(message)
        if ":" in stripped:
            key, _, value = stripped.partition(":")
            key = key.strip("\"'")
            if not line.startswith((" ", "\t")):
                section = key
            elif section.startswith("override"):
                section = f"override.{key}"
            yield from _hadolint_values(section, value)
        elif stripped.startswith("-") and (section == "ignored" or (section.startswith("override.") and section != "override.error")):
            yield f"hadolint.{section}", stripped[1:].strip().strip("\"'")


def _extra_entries(name: str, text: str) -> Iterator[tuple[str, str | _Dynamic]]:
    if name == "package.json":
        data = json.loads(text)
        if isinstance(data, dict):
            yield from _walk_settings("knip", data.get("knip"))
    elif "typos" in name:
        yield from _walk_settings("typos", tomllib.loads(text))
    elif "hadolint" in name:
        yield from _hadolint(text)
    elif "knip" in name or "dependency-cruiser" in name:
        tool = "knip" if "knip" in name else "dependency-cruiser"
        data = _js_config_value(name, text)
        if isinstance(data, _Dynamic):
            yield tool, data
        else:
            yield from _walk_settings(tool, data)
    else:
        for match in re.finditer(r"(?m)^\s*#\s*hadolint\s+(?:global\s+)?ignore\s*=\s*([^\n]+)", text):
            for code in match[1].split(","):
                yield "hadolint.ignore", code.strip()


def entries(name: str, text: str) -> Iterator[tuple[str, str | Skipped]]:
    for key, value in _extra_entries(name, text):
        if isinstance(value, str):
            yield key, value
        elif sensitive_code(key):
            yield key, f"code:{value.expression}"
        else:
            yield key, Skipped(key, value.expression)
