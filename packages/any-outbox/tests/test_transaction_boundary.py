"""The check that an action runs outside every write transaction: runtime wrappers and a source scan."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from any_outbox import Observed
from any_outbox.testing import assert_no_write_lock, assert_outside_transaction, calls_inside_transactions

if TYPE_CHECKING:
    from pathlib import Path

    from sqlite_store import Store

    from any_outbox import Outbox


def test_the_action_and_the_probe_run_with_no_write_lock_held(outbox: Outbox, store: Store, path: Path) -> None:
    def act() -> None:
        with outbox.db.read() as con:
            assert_outside_transaction(con)
        assert_no_write_lock(store, path)

    with outbox.action("k", "push", "me", None):
        act()
    entry = outbox.record("dead", "push", "gone", None)

    def world(_entry: object) -> Observed:
        act()
        return Observed.ABSENT

    assert outbox.reconcile(entry, "me", world) is not None


def test_the_lock_check_fails_while_a_write_transaction_is_open(outbox: Outbox, store: Store, path: Path) -> None:
    with outbox.db.write(), pytest.raises(AssertionError, match="write lock"):
        assert_no_write_lock(store, path)


def test_the_transaction_check_fails_on_the_connection_in_one(outbox: Outbox) -> None:
    with outbox.db.write() as con, pytest.raises(AssertionError, match="open transaction"):
        assert_outside_transaction(con)


_BAD = """
def land(store, git):
    with store.begin_immediate(con):
        mark(con)
        git.push(ref)
    git.fetch()
    async with db.transaction(con):
        await tracker.close(task)
"""


def test_the_source_scan_names_an_action_inside_a_transaction_block() -> None:
    assert calls_inside_transactions(_BAD, {"push", "close", "fetch"}) == [5, 9]


def test_the_source_scan_passes_an_intent_then_action_then_result_shape() -> None:
    good = "def land(outbox, git):\n    with outbox.action(k, 'push', me, p) as call:\n        git.push(ref)\n"
    assert calls_inside_transactions(good, {"push"}) == []
