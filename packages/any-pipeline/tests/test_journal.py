"""The journal protocol: the reference adapter keeps the contract, and a fingerprint changes with each of its parts."""

from __future__ import annotations

import pytest

from any_pipeline import Entry, MemoryJournal, check_journal, fingerprint


async def test_memory_journal_keeps_the_contract() -> None:
    async def make() -> MemoryJournal:
        return MemoryJournal()

    await check_journal(make)


def test_a_fingerprint_changes_with_stage_version_and_input() -> None:
    base = fingerprint("plan", "1", {"task": "a"})
    assert base == fingerprint("plan", "1", {"task": "a"})
    assert base != fingerprint("code", "1", {"task": "a"})
    assert base != fingerprint("plan", "2", {"task": "a"})
    assert base != fingerprint("plan", "1", {"task": "b"})


async def test_a_raising_check_blocks_the_write_and_propagates() -> None:
    journal = MemoryJournal()

    def refuse() -> None:
        message = "stale"
        raise RuntimeError(message)

    with pytest.raises(RuntimeError, match="stale"):
        await journal.append(Entry("r", fingerprint("s", "1", 1), "v", 0.0), check=refuse)
    assert await journal.read("r") == ()
