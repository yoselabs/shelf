"""Proofs that an application's actions run outside every write transaction: wrap them in a test, or scan the source."""

from __future__ import annotations

import ast
import sqlite3
from typing import TYPE_CHECKING

from sqlite_sidecar import is_busy

if TYPE_CHECKING:
    from collections.abc import Collection
    from pathlib import Path

    from sqlite_store import Store

_TRANSACTION_OPENERS = frozenset({"transaction", "begin_immediate", "write", "begin"})


def assert_outside_transaction(con: sqlite3.Connection) -> None:
    """Call from inside a fake action or world callback: fails when `con` is in a transaction."""
    if con.in_transaction:
        message = "the action ran inside an open transaction on its own connection"
        raise AssertionError(message)


def assert_no_write_lock(store: Store, path: Path) -> None:
    """Call from inside a fake action or world callback: fails when ANY connection holds the database's write lock.

    A second writer tries `BEGIN IMMEDIATE` with a one-millisecond wait; being refused means a transaction is open elsewhere.
    """
    con = store.open_rw(path, busy_ms=1)
    if con is None:
        message = f"{path} is unavailable"
        raise AssertionError(message)
    try:
        with store.begin_immediate(con):
            pass
    except sqlite3.OperationalError as error:
        if is_busy(error):
            message = "the action ran while another connection held the write lock"
            raise AssertionError(message) from error
        raise
    finally:
        con.close()


def _opens_transaction(node: ast.With | ast.AsyncWith) -> bool:
    for item in node.items:
        call = item.context_expr
        if isinstance(call, ast.Call):
            name = call.func.attr if isinstance(call.func, ast.Attribute) else call.func.id if isinstance(call.func, ast.Name) else ""
            if name in _TRANSACTION_OPENERS:
                return True
    return False


def calls_inside_transactions(source: str, actions: Collection[str]) -> list[int]:
    """Line numbers of calls to a function or method named in `actions` inside a `with transaction(...)` block.

    A source-level arch check: pass each module's text and the names of its external actions (git, tracker, process); expect `[]`.
    The openers recognised are `transaction`, `begin_immediate`, `write` and `begin`, called plain or as a method.
    """
    lines: list[int] = []
    for block in ast.walk(ast.parse(source)):
        if isinstance(block, ast.With | ast.AsyncWith) and _opens_transaction(block):
            for statement in block.body:
                for node in ast.walk(statement):
                    if isinstance(node, ast.Call):
                        func = node.func
                        name = func.attr if isinstance(func, ast.Attribute) else func.id if isinstance(func, ast.Name) else ""
                        if name in actions:
                            lines.append(node.lineno)
    return sorted(set(lines))
