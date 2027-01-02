from __future__ import annotations

import posixpath
import re
import tomllib
from functools import partial
from typing import TYPE_CHECKING

from blueprint import code_files, floor, parts_folder
from blueprint.config_at import read_jsonc
from blueprint.model_walk import toml_table
from blueprint.stacks.node.floor import javascript
from blueprint.stacks.node.tools import floor_biome, floor_tsc
from blueprint.tools import floor_pyrefly, floor_ruff

if TYPE_CHECKING:
    from collections.abc import Callable
    from datetime import date
    from pathlib import Path

_TOKEN = re.compile(r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*.*?\*/|[{}\[\]:]', re.DOTALL)
_KEY = '"extends"'
_PASSES = 3


def _table_header(line: str) -> str:
    return line.partition("#")[0].strip()


def _with_toml_line(text: str, table: str, line: str) -> str:
    lines = text.splitlines(keepends=True)
    for index, found in enumerate(lines):
        if _table_header(found) == f"[{table}]":
            return "".join([*lines[: index + 1], line, *lines[index + 1 :]])
    block = f"[{table}]\n{line}"
    for index, found in enumerate(lines):
        if _table_header(found).lstrip("[").startswith(f"{table}."):
            return "".join([*lines[:index], block, "\n", *lines[index:]])
    return f"{text.rstrip()}\n\n{block}" if text.strip() else block


def _extend_toml(tool: str, key: str, base: str, path: str, text: str) -> str:
    folder = posixpath.dirname(path) or "."
    line = f'{key} = "{posixpath.relpath(f"{parts_folder.FOLDER}/{base}", folder)}"\n'
    if posixpath.basename(path) != floor_pyrefly.MANIFEST:
        return line + text
    out = _with_toml_line(text, f"tool.{tool}", line)
    try:
        written = key in toml_table(tomllib.loads(out), "tool", tool)
    except tomllib.TOMLDecodeError:
        return text
    return out if written else text


def _value_at(tokens: list[re.Match[str]]) -> int | None:
    depth = 0
    for index, token in enumerate(tokens):
        word = token.group()
        if word in "{[":
            depth += 1
        elif word in "}]":
            depth -= 1
        elif depth == 1 and word == _KEY and tokens[index + 1].group() == ":":
            return index + 2
    return None


def _into_array(text: str, start: int, quoted: str) -> str:
    rest = text[start:]
    space = rest[: len(rest) - len(rest.lstrip())]
    if rest.lstrip().startswith("]"):
        return f"{text[:start]}{quoted}{rest.lstrip()}"
    between = f",{space}" if "\n" in space else ", "
    return f"{text[:start]}{space}{quoted}{between}{rest.lstrip()}"


def _new_key(text: str, start: int, value: str) -> str:
    rest = text[start:]
    if rest.lstrip().startswith("}"):
        return f"{text[:start]}\n  {_KEY}: {value}\n{rest.lstrip()}"
    return f"{text[:start]}\n  {_KEY}: {value},{rest}"


def _extend_json(path: str, text: str, *, base: str, listed: bool) -> str:
    quoted = f'"{javascript.base_from(path, base)}"'
    tokens = [t for t in _TOKEN.finditer(text) if not t.group().startswith(("//", "/*"))]
    if not tokens:
        return text
    at = _value_at(tokens)
    if at is None:
        return _new_key(text, tokens[0].end(), f"[{quoted}]" if listed else quoted)
    token = tokens[at]
    if token.group() == "[":
        return _into_array(text, token.end(), quoted)
    return f"{text[: token.start()]}[{quoted}, {token.group()}]{text[token.end() :]}"


_EDITS: dict[str, Callable[[str, str], str]] = {
    floor_ruff.NAME: partial(_extend_toml, floor_ruff.NAME, "extend", floor_ruff.BASE),
    floor_pyrefly.NAME: partial(_extend_toml, floor_pyrefly.NAME, "extends", floor_pyrefly.BASE),
    floor_biome.NAME: partial(_extend_json, base=javascript.BIOME_BASE, listed=True),
    floor_tsc.NAME: partial(_extend_json, base=javascript.TSC_BASE, listed=False),
}


def _extended(repo: Path, tool: str, path: str) -> str | None:
    if not code_files.authored([path], repo):
        return None
    target = repo / path
    before = target.read_text(encoding="utf-8")
    after = _EDITS[tool](path, before)
    if after == before:
        return None
    target.write_text(after, encoding="utf-8")
    if tool in {floor_biome.NAME, floor_tsc.NAME} and not read_jsonc(target).get("extends"):
        target.write_text(before, encoding="utf-8")
        return None
    return path


def pending(repo: Path, today: date) -> list[tuple[str, str]]:
    if code_files.listed(repo, code_files.PYTHON) is None:
        return []
    return list(dict.fromkeys(floor.judged(repo, today).unreached))


def write(repo: Path, today: date) -> list[str]:
    written: list[str] = []
    for _ in range(_PASSES):
        found = [p for tool, p in pending(repo, today) if (repo / p).is_file() and _extended(repo, tool, p)]
        if not found:
            break
        written += found
    return sorted(set(written))
