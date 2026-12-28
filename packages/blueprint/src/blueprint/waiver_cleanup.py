from __future__ import annotations

import tomllib
from typing import TYPE_CHECKING

from blueprint import config
from blueprint.errors import BlueprintError
from blueprint.model import Verdict
from blueprint.model_walk import toml_table
from blueprint.toml_spans import Token, lex
from blueprint.waiver_deletion import Deletion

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


def _without_waiver_tables(text: str, eligible: set[int], count: int) -> str | None:
    tokens = lex(text)
    headers = _headers(tokens)
    cuts = []
    index = 0
    for at, (start, name, array) in enumerate(headers):
        if name != ("tool", "blueprint", "waivers") or not array:
            continue
        if index in eligible:
            stop = headers[at + 1][0] if at + 1 < len(headers) else len(tokens) - 1
            last = next(t for t in reversed(tokens[start:stop]) if t.kind != "\n")
            end = text.find("\n", last.end)
            cuts.append((text.rfind("\n", 0, tokens[start].start) + 1, len(text) if end == -1 else end + 1))
        index += 1
    if not cuts or index != count:
        return None
    after = text
    for start, end in reversed(cuts):
        after = after[:start] + after[end:]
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
    if not eligible or (after := _without_waiver_tables(text, eligible, len(entries))) is None:
        return ()
    expected = config.without_waivers(document, eligible)
    try:
        actual = tomllib.loads(after)
    except tomllib.TOMLDecodeError as error:
        message = f"cannot safely delete unused waiver tables from {config.STATE_FILE}"
        raise BlueprintError(message) from error
    if _populated(actual) != _populated(expected):
        return ()
    return (Deletion(config.STATE_FILE, before, after.encode("utf-8"), tuple(entries[i].id for i in sorted(eligible))),)


def write(repo: Path, deletions: Sequence[Deletion]) -> frozenset[str]:
    for deletion in deletions:
        path = repo / deletion.path
        if path.read_bytes() != deletion.before:
            message = f"{deletion.path} changed since unused waivers were planned"
            raise BlueprintError(message)
        path.write_bytes(deletion.after)
    return frozenset(d.path for d in deletions)
