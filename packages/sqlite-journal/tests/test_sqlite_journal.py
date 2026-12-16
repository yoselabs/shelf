"""The SQLite journal keeps any-pipeline's contract, survives a reopen, and a stale fence writes nothing."""

from __future__ import annotations

from typing import TYPE_CHECKING

import any_fence
import pytest
from any_pipeline import Entry, check_journal, fingerprint

from sqlite_journal import SqliteJournal

if TYPE_CHECKING:
    from pathlib import Path


async def test_keeps_the_journal_contract(tmp_path: Path) -> None:
    async def make() -> SqliteJournal:
        return SqliteJournal(tmp_path / "journal.sqlite")

    await check_journal(make)


async def test_entries_survive_a_reopen(tmp_path: Path) -> None:
    path = tmp_path / "journal.sqlite"
    entry = Entry("run-1", fingerprint("plan", "1", {"task": "a"}), "done", 1.5)
    await SqliteJournal(path).append(entry, guard=lambda: None)
    assert await SqliteJournal(path).read("run-1") == (entry,)


async def test_a_fenced_writer_writes_nothing(tmp_path: Path) -> None:
    path = tmp_path / "journal.sqlite"
    fence = any_fence.connect(str(path))
    old = fence.take("run-1", "worker-a")
    fence.take("run-1", "worker-b")  # a later take: the old claim is stale
    journal = SqliteJournal(path)
    entry = Entry("run-1", fingerprint("plan", "1", 1), "late", 0.0)
    with pytest.raises(any_fence.FencedError):
        await journal.append(entry, guard=lambda: fence.check(old))
    assert await journal.read("run-1") == ()
