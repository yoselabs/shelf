from __future__ import annotations

import re
from pathlib import Path

import duckdb

_LOCK_CONFLICT_SIGNATURE = "Conflicting lock is held"

_INDEX_TARGET = re.compile(r"\bON\b\s+[^(]*\(", re.IGNORECASE)

_STRING_LITERAL = re.compile(r"'(?:[^']|'')*'")


def connect(path: Path | str) -> duckdb.DuckDBPyConnection:
    target = str(path)
    if target == ":memory:":
        return duckdb.connect(target)
    target = str(Path(path))
    Path(target).parent.mkdir(parents=True, exist_ok=True)
    conn = duckdb.connect(target)
    conn.execute("CHECKPOINT")
    return conn


def is_lock_conflict(exc: BaseException) -> bool:
    return isinstance(exc, duckdb.IOException) and _LOCK_CONFLICT_SIGNATURE in str(exc)


_INDEX_DRIFT_SIGNATURE = "Failed to delete all rows from index"


def is_index_drift(exc: BaseException) -> bool:
    return isinstance(exc, duckdb.Error) and _INDEX_DRIFT_SIGNATURE in str(exc)


def rename_column(conn: duckdb.DuckDBPyConnection, *, table: str, old: str, new: str) -> bool:
    columns = {row[1] for row in conn.execute(f"PRAGMA table_info({_quote(table)})").fetchall()}
    if old not in columns:
        return False
    if new in columns:
        msg = f"cannot rename {table}.{old} to {new}: {table}.{new} already exists"
        raise ValueError(msg)

    definitions = [
        _rewrite_index_columns(sql, old=old, new=new)
        for (sql,) in conn.execute(
            "SELECT sql FROM duckdb_indexes() WHERE table_name = ? ORDER BY index_name",
            [table],
        ).fetchall()
    ]
    for (index_name,) in conn.execute("SELECT index_name FROM duckdb_indexes() WHERE table_name = ?", [table]).fetchall():
        conn.execute(f"DROP INDEX {_quote(index_name)}")
    conn.execute(f"ALTER TABLE {_quote(table)} RENAME COLUMN {_quote(old)} TO {_quote(new)}")
    for definition in definitions:
        conn.execute(definition)
    return True


def _quote(identifier: str) -> str:
    escaped = identifier.replace('"', '""')
    return f'"{escaped}"'


def _rewrite_index_columns(sql: str, *, old: str, new: str) -> str:
    match = _INDEX_TARGET.search(sql)
    if match is None:
        return sql
    start = match.end()
    end = _closing_paren(sql, start)
    if end is None:
        return sql
    pattern = re.compile(rf"(?<![\w.]){re.escape(old)}(?![\w])")
    return sql[:start] + _sub_outside_strings(sql[start:end], pattern, new) + sql[end:]


def _sub_outside_strings(text: str, pattern: re.Pattern[str], new: str) -> str:
    pieces: list[str] = []
    position = 0
    for literal in _STRING_LITERAL.finditer(text):
        pieces.append(pattern.sub(new, text[position : literal.start()]))
        pieces.append(literal.group())
        position = literal.end()
    pieces.append(pattern.sub(new, text[position:]))
    return "".join(pieces)


def _closing_paren(sql: str, start: int) -> int | None:
    depth = 1
    index = start
    while index < len(sql):
        literal = _STRING_LITERAL.match(sql, index)
        if literal is not None:
            index = literal.end()
            continue
        depth += {"(": 1, ")": -1}.get(sql[index], 0)
        if depth == 0:
            return index
        index += 1
    return None


__all__ = ["connect", "is_index_drift", "is_lock_conflict", "rename_column"]
