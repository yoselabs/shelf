"""Config keys the schema dropped (`config_removed.toml`): which a repo still holds, and the edit that deletes each (shelf-nbmm.206)."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint.toml_spans import PatchError, string_end

if TYPE_CHECKING:
    from collections.abc import Callable

TABLE = Path(__file__).resolve().parent / "config_removed.toml"
_HEADER = re.compile(r"(?m)^[ \t]*\[(?P<name>[^\[\]]+)\][ \t]*(?:#.*)?$")
_ANY_HEADER = re.compile(r"(?m)^[ \t]*\[")


def removed() -> dict[str, str]:
    """Dotted key path -> what replaced it."""
    return {str(k): str(v) for k, v in tomllib.loads(TABLE.read_text(encoding="utf-8"))["removed"].items()}


def held(data: dict[str, object]) -> dict[str, str]:
    """The removed keys the parsed blueprint.toml still holds, each with what replaced it."""
    found: dict[str, str] = {}
    for path, why in removed().items():
        table, _, key = path.rpartition(".")
        scope = data
        for part in filter(None, table.split(".")):
            scope = scope.get(part, {}) if isinstance(scope, dict) else {}
        if isinstance(scope, dict) and key in scope:
            found[path] = why
    return found


def _value_end(text: str, start: int) -> int:
    """The end of the value that starts at `start`: a quoted string, a bracketed list, or the rest of the line."""
    if text[start] in "\"'":
        return string_end(text, start)
    if text[start] != "[":
        return text.find("\n", start) if "\n" in text[start:] else len(text)
    depth, cursor = 0, start
    while cursor < len(text):
        if text[cursor] in "\"'":
            cursor = string_end(text, cursor)
            continue
        depth += {"[": 1, "]": -1}.get(text[cursor], 0)
        cursor += 1
        if depth == 0:
            return cursor
    message = "unterminated array"
    raise PatchError(message)


def _without(text: str, path: str) -> str:
    table, _, key = path.rpartition(".")
    section_start, section_end = 0, len(text)
    if table:
        header = next((m for m in _HEADER.finditer(text) if m["name"].strip() == table), None)
        if header is None:
            return text
        section_start = header.end()
        following = _ANY_HEADER.search(text, section_start)
        section_end = following.start() if following else len(text)
    assignment = re.compile(rf"(?m)^[ \t]*{re.escape(key)}[ \t]*=[ \t]*")
    found = assignment.search(text, section_start, section_end)
    if found is None:
        return text
    end = _value_end(text, found.end())
    line_end = text.find("\n", end)
    stop = len(text) if line_end == -1 else line_end + 1
    return text[: found.start()] + text[stop:]


def edits(data: dict[str, object], name: str | None) -> dict[str, Callable[[str], str]]:
    """blueprint.toml `name` -> the rewrite that deletes every removed key it holds; each deletion must leave the file valid TOML."""
    keys = held(data)
    if name is None or not keys:
        return {}

    def edit(text: str) -> str:
        for path in keys:
            text = _without(text, path)
        tomllib.loads(text)
        return text

    return {name: edit}
