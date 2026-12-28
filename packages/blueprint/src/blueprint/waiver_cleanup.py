from __future__ import annotations

import tomllib
from typing import TYPE_CHECKING

from blueprint import config
from blueprint.errors import BlueprintError
from blueprint.model import Verdict
from blueprint.model_walk import toml_table
from blueprint.toml_spans import Token, lex
from blueprint.waiver_deletion import Deletion, Table

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

    from blueprint.tally import Row


def _headers(tokens: list[Token]) -> list[tuple[int, tuple[str, ...], bool]]:
    out = []
    depth = 0
    for at, token in enumerate(tokens):
        if token.kind == "[" and depth == 0 and (at == 0 or tokens[at - 1].kind == "\n"):
            end = next(i for i in range(at, len(tokens)) if tokens[i].kind in {"\n", "end"})
            parts = tokens[at:end]
            array = len(parts) > 1 and parts[1].kind == "["
            width = 2 if array else 1
            path = tuple(t.key() for t in parts[width:-width] if t.kind != ".")
            out.append((at, path, array))
        if token.kind in {"[", "{"}:
            depth += 1
        elif token.kind in {"]", "}"}:
            depth -= 1
    return out


def _populated(value: object) -> object:
    if isinstance(value, dict):
        return {k: cleaned for k, v in toml_table(value).items() if (cleaned := _populated(v)) != {}}
    return value


def unused(entry: config.WaiverEntry, rows: Sequence[Row]) -> bool:
    matching = [r for r in rows if r.id == entry.id and (not entry.project or r.project == entry.project)]
    return bool(matching) and all(r.verdict is Verdict.PASSING and not r.excused and not r.blueprint_gap for r in matching)


def _waiver_spans(text: str, count: int) -> tuple[tuple[int, int], ...]:
    tokens = lex(text)
    headers = _headers(tokens)
    cuts = []
    for at, (start, name, array) in enumerate(headers):
        if name != ("tool", "blueprint", "waivers") or not array:
            continue
        stop = headers[at + 1][0] if at + 1 < len(headers) else len(tokens) - 1
        last = next(t for t in reversed(tokens[start:stop]) if t.kind != "\n")
        end = text.find("\n", last.end)
        cuts.append((text.rfind("\n", 0, tokens[start].start) + 1, len(text) if end == -1 else end + 1))
    return tuple(cuts) if len(cuts) == count else ()


def _drop_waiver_spans(text: str, cuts: Sequence[tuple[int, int]]) -> str:
    after = text
    for start, end in reversed(cuts):
        after = after[:start] + after[end:]
    return after


def _waiver_patch(text: str, indices: set[int], spans: Sequence[tuple[int, int]]) -> str:
    after = _drop_waiver_spans(text, [span for index, span in enumerate(spans) if index in indices])
    expected = config.without_waivers(tomllib.loads(text), indices)
    try:
        actual = tomllib.loads(after)
    except tomllib.TOMLDecodeError as error:
        message = f"cannot safely delete unused waiver tables from {config.STATE_FILE}"
        raise BlueprintError(message) from error
    if _populated(actual) != _populated(expected):
        message = f"deleting unused waivers would change other configuration in {config.STATE_FILE}"
        raise BlueprintError(message)
    return after


def plan(repo: Path, rows: Sequence[Row]) -> tuple[Deletion, ...]:
    path = repo / config.STATE_FILE
    if not path.is_file() or path.is_symlink():
        return ()
    before = path.read_bytes()
    text = before.decode("utf-8")
    document = tomllib.loads(text)
    entries = config.parse_state(document)[0].waivers
    eligible = {i for i, entry in enumerate(entries) if unused(entry, rows)}
    spans = _waiver_spans(text, len(entries))
    if not eligible or not spans:
        return ()
    after = _waiver_patch(text, eligible, spans)
    tables = tuple(Table(entries[i].id, entries[i].project, text[spans[i][0] : spans[i][1]]) for i in sorted(eligible))
    return (Deletion(config.STATE_FILE, before, after.encode("utf-8"), tables),)


def _rebase_waivers(deletion: Deletion, text: str) -> str:
    entries = config.parse_state(tomllib.loads(text))[0].waivers
    spans = _waiver_spans(text, len(entries))
    indices: set[int] = set()
    for table in deletion.tables:
        matches = [index for index, entry in enumerate(entries) if (entry.id, entry.project) == table.key]
        if len(matches) != 1 or not spans:
            message = f"planned waiver {table.id!r} project {table.project!r} in {deletion.path} is missing or ambiguous"
            raise BlueprintError(message)
        index = matches[0]
        start, end = spans[index]
        if text[start:end] != table.text:
            message = f"planned waiver {table.id!r} project {table.project!r} in {deletion.path} changed since it was planned"
            raise BlueprintError(message)
        indices.add(index)
    return _waiver_patch(text, indices, spans)


def write(repo: Path, deletions: Sequence[Deletion]) -> frozenset[str]:
    for deletion in deletions:
        path = repo / deletion.path
        current = path.read_bytes().decode("utf-8")
        path.write_bytes(_rebase_waivers(deletion, current).encode("utf-8"))
    return frozenset(d.path for d in deletions)
