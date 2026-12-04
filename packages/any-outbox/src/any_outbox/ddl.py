"""The table an application includes in its own schema."""

from __future__ import annotations

from typing import TYPE_CHECKING

from any_outbox.model import State

if TYPE_CHECKING:
    from collections.abc import Iterable


def outbox_ddl(table: str, kinds: Iterable[str] = ()) -> str:
    """One CREATE TABLE statement for `table`; list the table in the Schema's `revisioned`.

    `kinds` (the values of the application's own StrEnum) become a CHECK so a misspelt kind cannot be written; empty allows any.
    """
    if not table.isidentifier():
        message = f"outbox table name {table!r} is not an identifier"
        raise ValueError(message)
    states = ",".join(f"'{each.value}'" for each in State)
    kind_check = ""
    allowed = tuple(kinds)
    if any("'" in each for each in allowed):
        message = "an outbox kind must not contain a quote"
        raise ValueError(message)
    if allowed:
        kind_check = f" CHECK(kind IN ({','.join(f"'{each}'" for each in allowed)}))"
    return (
        f"CREATE TABLE {table} (key TEXT PRIMARY KEY, kind TEXT NOT NULL{kind_check}, "
        f"state TEXT NOT NULL CHECK(state IN ({states})), owner TEXT NOT NULL, "
        "payload TEXT NOT NULL CHECK(json_valid(payload)), result TEXT CHECK(result IS NULL OR json_valid(result)), "
        "rev INTEGER NOT NULL DEFAULT 0 CHECK(rev>=0));"
    )
