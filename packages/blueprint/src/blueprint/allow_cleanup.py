from __future__ import annotations

import tomllib
from typing import TYPE_CHECKING

from blueprint import hidden_files
from blueprint.config_at import as_table
from blueprint.errors import BlueprintError
from blueprint.toml_spans import Token, lex
from blueprint.waiver_deletion import Deletion, Table

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path


def _allow_statements(tokens: list[Token]) -> list[list[Token]]:
    statements: list[list[Token]] = []
    current: list[Token] = []
    depth = 0
    for token in tokens:
        if token.kind in {"\n", "end"} and not depth:
            if current:
                statements.append(current)
            current = []
            continue
        current.append(token)
        if token.kind in {"[", "{"}:
            depth += 1
        elif token.kind in {"]", "}"}:
            depth -= 1
    return statements


def _allow_cuts(text: str, keys: frozenset[str]) -> dict[str, list[tuple[int, int]]]:
    table: tuple[str, ...] = ()
    cuts: dict[str, list[tuple[int, int]]] = {}
    for statement in _allow_statements(lex(text)):
        if statement[0].kind == "[":
            table = tuple(t.key() for t in statement[1:-1] if t.kind != ".")
            path = table
        else:
            equal = next(i for i, token in enumerate(statement) if token.kind == "=")
            path = table + tuple(t.key() for t in statement[:equal] if t.kind != ".")
        if len(path) <= 1 or path[0] != "allow" or path[1] not in keys:
            continue
        start = text.rfind("\n", 0, statement[0].start) + 1
        stop = statement[-1].end
        newline = text.find("\n", stop)
        end = len(text) if newline == -1 else newline + 1
        if not text[stop:end].strip():
            stop = end
        cuts.setdefault(path[1], []).append((start, stop))
    return cuts


def _without_allow_entries(text: str, keys: frozenset[str]) -> str:
    cuts = _allow_cuts(text, keys)
    after = text
    for start, end in sorted((span for spans in cuts.values() for span in spans), reverse=True):
        after = after[:start] + after[end:]
    expected = tomllib.loads(text)
    allow = as_table(expected.get("allow"))
    for key in keys:
        allow.pop(key, None)
    if tomllib.loads(after) != expected:
        message = f"deleting redundant entries would change other configuration in {hidden_files.ALLOW_FILE}"
        raise BlueprintError(message)
    return after


def plan(repo: Path) -> tuple[Deletion, ...]:
    path = repo / hidden_files.ALLOW_FILE
    if not path.is_file() or path.is_symlink():
        return ()
    observed = hidden_files.scan(repo)
    keys = observed.redundant | observed.unused
    if observed.error or not keys:
        return ()
    before = path.read_bytes()
    text = before.decode("utf-8")
    cuts = _allow_cuts(text, keys)
    tables = tuple(Table(key, "", "".join(text[start:end] for start, end in cuts[key])) for key in sorted(keys))
    return (
        Deletion(hidden_files.ALLOW_FILE, before, _without_allow_entries(text, keys).encode("utf-8"), tables, "hidden-files allow entry"),
    )


def write(repo: Path, deletions: Sequence[Deletion]) -> frozenset[str]:
    if not deletions:
        return frozenset()
    observed = hidden_files.scan(repo)
    if observed.error:
        raise BlueprintError(observed.error)
    for deletion in deletions:
        path = repo / deletion.path
        text = path.read_bytes().decode("utf-8")
        keys = frozenset(deletion.ids)
        if not keys <= observed.redundant | observed.unused:
            message = f"planned allow entries in {deletion.path} now hide files; plan again before deleting them"
            raise BlueprintError(message)
        cuts = _allow_cuts(text, keys)
        for table in deletion.tables:
            if "".join(text[start:end] for start, end in cuts.get(table.id, [])) != table.text:
                message = f"planned allow entry {table.id!r} in {deletion.path} changed since it was planned"
                raise BlueprintError(message)
        path.write_bytes(_without_allow_entries(text, keys).encode("utf-8"))
    return frozenset(d.path for d in deletions)
