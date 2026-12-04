"""The table an application includes in its own schema."""

from __future__ import annotations

from any_question.model import Kind, State, TimeoutAction


def _values(enum: type[Kind | State | TimeoutAction]) -> str:
    return ",".join(f"'{each.value}'" for each in enum)


def questions_ddl(table: str) -> str:
    """CREATE TABLE and a unique index for `table`; list the table in the Schema's `revisioned`.

    The index allows one AWAITING question per subject, so a branch that suspends twice is refused, not duplicated.
    """
    if not table.isidentifier():
        message = f"question table name {table!r} is not an identifier"
        raise ValueError(message)
    return (
        f"CREATE TABLE {table} (id TEXT PRIMARY KEY, subject TEXT NOT NULL, topic TEXT NOT NULL, asked_to TEXT NOT NULL, "
        f"text TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ({_values(Kind)})), "
        "options TEXT NOT NULL CHECK(json_valid(options)), return_to TEXT NOT NULL, "
        "asked_at REAL NOT NULL, deadline REAL NOT NULL CHECK(deadline>asked_at), "
        f"timeout_action TEXT NOT NULL CHECK(timeout_action IN ({_values(TimeoutAction)})), timeout_answer TEXT, timeout_reason TEXT, "
        f"state TEXT NOT NULL CHECK(state IN ({_values(State)})), answer TEXT, closed_by TEXT, closed_at REAL, resumed_at REAL, "
        "rev INTEGER NOT NULL DEFAULT 0 CHECK(rev>=0)); "
        f"CREATE UNIQUE INDEX {table}_one_awaiting ON {table}(subject) WHERE state='{State.AWAITING.value}';"
    )
