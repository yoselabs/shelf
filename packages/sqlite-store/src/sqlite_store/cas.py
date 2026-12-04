"""Compare-and-swap updates within a caller-owned transaction."""

from __future__ import annotations

from typing import TYPE_CHECKING, TypeAlias

if TYPE_CHECKING:
    import sqlite3
    from collections.abc import Sequence

SqlValue: TypeAlias = str | int | float | bytes | None


def _identifier(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def cas_update(
    con: sqlite3.Connection,
    table: str,
    key_col: str | Sequence[str],
    key: SqlValue | Sequence[SqlValue],
    rev: int,
    *,
    revisioned: frozenset[str],
    where: str | None = None,
    where_args: Sequence[SqlValue] = (),
    **cols: SqlValue,
) -> bool:
    """Advance rev once if it matches, refusing revision/key changes.

    `key_col`/`key` are one column and value, or equal-length sequences for a composite key.
    `where` is an extra SQL condition with `?` placeholders bound to `where_args` (a phase,
    a token, an `IS NULL` guard); it is the caller's own SQL, ANDed with the key and revision.
    Returns False when no row matches key, revision and condition (a conflict).
    """
    key_cols = (key_col,) if isinstance(key_col, str) else tuple(key_col)
    key_values = tuple(key) if isinstance(key, (tuple, list)) else (key,)
    if table not in revisioned or "rev" in cols or any(column in cols for column in key_cols):
        message = "unrevisioned table or update of revision/key column"
        raise ValueError(message)
    if not key_cols or len(key_cols) != len(key_values):
        message = "key columns and key values must be equal-length and non-empty"
        raise ValueError(message)
    if not con.in_transaction:
        message = "CAS requires a caller-owned transaction"
        raise ValueError(message)
    assignments = [f"{_identifier(column)}=?" for column in cols]
    assignments.append('"rev"="rev"+1')
    conditions = [f"{_identifier(column)}=?" for column in key_cols]
    conditions.append("rev=?")
    if where:
        conditions.append(f"({where})")
    statement = f"UPDATE {_identifier(table)} SET {', '.join(assignments)} WHERE {' AND '.join(conditions)}"
    return con.execute(statement, (*cols.values(), *key_values, rev, *where_args)).rowcount == 1
