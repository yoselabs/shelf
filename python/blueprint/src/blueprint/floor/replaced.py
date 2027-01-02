from __future__ import annotations

import json
import posixpath
import re
import tomllib
from typing import TYPE_CHECKING, override

from blueprint import code_files, floor
from blueprint.floor import judge as floor_judge
from blueprint.model_walk import as_list, toml_table
from blueprint.stacks.node.tools import floor_biome, floor_tsc
from blueprint.toml_spans import Spans
from blueprint.tools import floor_pyrefly, floor_ruff

if TYPE_CHECKING:
    from collections.abc import Sequence
    from datetime import date
    from pathlib import Path

_PASSES = 3
_JSON_TOKEN = re.compile(r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*.*?\*/|[{}\[\],:]|[^\s{}\[\],:"/]+|/', re.DOTALL)
_CODE = re.compile(r"^[A-Z]+[0-9]{3,4}$")
_SELECT = f"{floor_ruff.NAME}.lint.select"
_EXTEND_SELECT = "extend-select"
_PRESET = "shelf-preset"


class _Statements(Spans):
    def __init__(self, text: str) -> None:
        self.found: list[tuple[tuple[str | int, ...], int, int]] = []
        self.headers: list[tuple[tuple[str | int, ...], int]] = []
        self.depth = 0
        super().__init__(text)

    @override
    def note_keys(self, prefix: tuple[str | int, ...]) -> None:
        super().note_keys(prefix)
        if not prefix and self.depth == 0 and self.tokens[self.cursor].kind == "]":
            names, tokens = self.spelled
            self.headers.append((tuple(names), tokens[0].start))

    @override
    def assignment(self, table: tuple[str | int, ...]) -> None:
        start = self.current.start
        path = (*table, *self._peeked())
        self.depth += 1
        super().assignment(table)
        self.depth -= 1
        if self.depth == 0:
            self.found.append((path, start, self.tokens[self.cursor - 1].end))

    def _peeked(self) -> tuple[str, ...]:
        parts = [self.current.key()]
        at = self.cursor + 1
        while self.tokens[at].kind == ".":
            parts.append(self.tokens[at + 1].key())
            at += 2
        return tuple(parts)


def _line_start(text: str, at: int) -> int:
    return text.rfind("\n", 0, at) + 1


def _line_after(text: str, at: int) -> int:
    end = text.find("\n", at)
    return len(text) if end == -1 else end + 1


def _below(path: tuple[str | int, ...], targets: Sequence[str]) -> bool:
    name = ".".join(map(str, path))
    return any(name == t or name.startswith(f"{t}.") for t in targets)


def toml_without(text: str, targets: Sequence[str]) -> str:
    seen = _Statements(text)
    cuts = [(_line_start(text, start), _line_after(text, end)) for path, start, end in seen.found if _below(path, targets)]
    starts = sorted(_line_start(text, at) for _, at in seen.headers)
    for path, at in seen.headers:
        if _below(path, targets):
            begin = _line_start(text, at)
            cuts.append((begin, next((s for s in starts if s > begin), len(text))))
    out: list[str] = []
    kept = 0
    for begin, end in sorted(cuts):
        if end > kept:
            out.append(text[kept : max(begin, kept)])
            kept = end
    result = "".join((*out, text[kept:]))
    tomllib.loads(result)
    return result


class _Members:
    def __init__(self, text: str) -> None:
        self.tokens = [t for t in _JSON_TOKEN.finditer(text) if not t.group().startswith(("//", "/*"))]
        self.cursor = 0
        self.found: list[tuple[str, int, int]] = []
        if self.tokens:
            self.value(())

    def word(self) -> str:
        return self.tokens[self.cursor].group()

    def value(self, path: tuple[str, ...]) -> None:
        opened = self.word()
        self.cursor += 1
        if opened not in "{[":
            return
        closed = "}" if opened == "{" else "]"
        while self.word() != closed:
            if opened == "{":
                first = self.cursor
                inner = (*path, str(json.loads(self.word())))
                self.cursor += 2
                self.value(inner)
                self.found.append((".".join(inner), first, self.cursor))
            else:
                self.value(path)
            if self.word() == ",":
                self.cursor += 1
        self.cursor += 1


def _cut_member(text: str, members: _Members, first: int, after: int) -> str:
    start, end = members.tokens[first].start(), members.tokens[after - 1].end()
    following = members.tokens[after]
    if following.group() == ",":
        end = following.end()
    elif (before := members.tokens[first - 1]).group() == ",":
        start = before.start()
    begin = _line_start(text, start)
    rest = text.find("\n", end)
    tail = text[end : len(text) if rest == -1 else rest]
    if not text[begin:start].strip() and (not tail.strip() or tail.strip().startswith("//")):
        start, end = begin, _line_after(text, end)
    return text[:start] + text[end:]


def json_without(text: str, targets: Sequence[str]) -> str:
    while True:
        members = _Members(text)
        hit = next(((first, after) for name, first, after in members.found if name in targets), None)
        if hit is None:
            return text
        text = _cut_member(text, members, *hit)


def json_with(text: str, target: str, value: object) -> str:
    members = _Members(text)
    for name, first, after in members.found:
        if name == target:
            start = members.tokens[first + 2].start()
            end = members.tokens[after - 1].end()
            return text[:start] + json.dumps(value) + text[end:]
    parent, _, key = target.rpartition(".")
    if not parent:
        opening = members.tokens[0]
    else:
        held = next(((first, after) for name, first, after in members.found if name == parent), None)
        if held is None:
            return json_with(text, parent, {key: value})
        opening = members.tokens[held[0] + 2]
    at = opening.end()
    rest = text[at:]
    comma = "" if members.tokens[members.tokens.index(opening) + 1].group() == "}" else ","
    return text[:at] + f"\n{json.dumps(key)}: {json.dumps(value)}{comma}" + rest


def _added_codes(data: dict[str, object]) -> list[str]:
    floor_lint = toml_table(tomllib.loads(floor.bases()[floor.RUFF_BASE]), "lint")
    known = {*map(str, as_list(floor_lint.get("select"))), *map(str, as_list(floor_lint.get("ignore")))}
    lint = toml_table(data, "lint")
    mine = [str(code) for code in as_list(lint.get("select")) if _CODE.match(str(code)) and str(code) not in known]
    held = [str(code) for code in as_list(lint.get(_EXTEND_SELECT))]
    return [code for code in mine if code not in held]


def _moved_codes(text: str, table: str, codes: list[str], held: list[str]) -> str:
    text = toml_without(text, [f"{table}.{_EXTEND_SELECT}"])
    line = f"{_EXTEND_SELECT} = {json.dumps([*held, *codes])}\n"
    header = f"[{table}]"
    lines = text.splitlines(keepends=True)
    for index, found in enumerate(lines):
        if found.partition("#")[0].strip() == header:
            return "".join([*lines[: index + 1], line, *lines[index + 1 :]])
    return f"{text.rstrip()}\n\n{header}\n{line}"


def _toml_edit(path: str, text: str, keys: list[str]) -> str:
    project = posixpath.basename(path) == floor_pyrefly.MANIFEST
    targets = []
    for key in keys:
        tool, _, rest = key.partition(".")
        if project:
            targets.append(f"tool.{key}")
        elif tool in {floor_ruff.NAME, floor_pyrefly.NAME}:
            targets.append(rest)
    if _SELECT in keys:
        data = tomllib.loads(text)
        ruff = toml_table(data, "tool", floor_ruff.NAME) if project else data
        if codes := _added_codes(ruff):
            held = [str(c) for c in as_list(toml_table(ruff, "lint").get(_EXTEND_SELECT))]
            text = _moved_codes(text, f"tool.{floor_ruff.NAME}.lint" if project else "lint", codes, held)
    return toml_without(text, targets)


def _cut_text(path: str, text: str, keys: list[str]) -> str:
    if path.endswith(".toml"):
        return _toml_edit(path, text, keys)
    targets = [key.partition(".")[2] for key in keys if not key.endswith(".extends")]
    return json_without(text, targets)


def _refused_keys(repo: Path, today: date) -> dict[str, list[str]]:
    found = floor.judged(repo, today)
    out: dict[str, list[str]] = {}
    for file, key in found.refused:
        if key.partition(".")[0] not in {floor_ruff.NAME, floor_pyrefly.NAME, floor_biome.NAME, floor_tsc.NAME}:
            continue
        if key != f"{floor_biome.NAME}.version":
            out.setdefault(file, []).append(key)
    for file in floor_judge.paths(repo):
        if posixpath.basename(file) == floor_pyrefly.MANIFEST and _PRESET in toml_table(floor_judge.toml_file(repo, file) or {}, "tool"):
            out.setdefault(file, []).append(_PRESET)
    return out


def drop(repo: Path, today: date) -> list[str]:
    written: set[str] = set()
    for _ in range(_PASSES):
        changed = False
        for file, keys in _refused_keys(repo, today).items():
            if not code_files.authored([file], repo):
                continue
            target = repo / file
            before = target.read_text(encoding="utf-8")
            after = _cut_text(file, before, keys)
            if after != before:
                target.write_text(after, encoding="utf-8")
                written.add(file)
                changed = True
        if not changed:
            break
    return sorted(written)
