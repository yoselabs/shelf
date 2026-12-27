from __future__ import annotations

import sqlite3
from typing import TYPE_CHECKING

import any_fence
import pytest
from any_pipeline import Entry, Fingerprint, begin, check_journal, fingerprint, standing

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
    fence.take("run-1", "worker-b")
    journal = SqliteJournal(path)
    entry = Entry("run-1", fingerprint("plan", "1", 1), "late", 0.0)
    with pytest.raises(any_fence.FencedError):
        await journal.append(entry, guard=lambda: fence.check(old))
    assert await journal.read("run-1") == ()


async def test_an_intent_with_no_settlement_reads_unknown_after_a_reopen(tmp_path: Path) -> None:
    path = tmp_path / "journal.sqlite"
    fp = fingerprint("plan", "1", {"task": "a"})
    await begin(SqliteJournal(path), "run-1", fp, guard=lambda: None)
    entries = await SqliteJournal(path).read("run-1")
    assert standing(entries, fp).state == "unknown"
    assert entries[0].seq >= 1


async def test_a_journal_written_before_visits_opens_and_reads_as_visit_one_done(tmp_path: Path) -> None:
    path = tmp_path / "journal.sqlite"
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE journal (id INTEGER PRIMARY KEY AUTOINCREMENT, run TEXT NOT NULL, stage TEXT NOT NULL, "
        "version TEXT NOT NULL, input TEXT NOT NULL, value TEXT NOT NULL, at REAL NOT NULL)"
    )
    conn.execute("INSERT INTO journal (run, stage, version, input, value, at) VALUES ('r', 'plan', '1', 'abc', 'v', 2.0)")
    conn.commit()
    conn.close()
    journal = SqliteJournal(path)
    (entry,) = await journal.read("r")
    assert entry == Entry("r", Fingerprint("plan", "1", "abc"), "v", 2.0)
    assert (entry.fingerprint.visit, entry.state) == (1, "done")
    await begin(journal, "r", fingerprint("plan", "1", "x", visit=2), guard=lambda: None)
    assert len(await journal.read("r")) == 2
