from __future__ import annotations

import json

import pytest

from any_pipeline import Entry, Fingerprint, MemoryJournal, begin, check_journal, fingerprint, next_visit, settle, standing, to_record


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
        await journal.append(Entry("r", fingerprint("s", "1", 1), "v", 0.0), guard=refuse)
    assert await journal.read("r") == ()


def test_attempts_two_and_three_of_one_stage_do_not_share_a_fingerprint() -> None:
    attempts = [fingerprint("plan", "1", {"task": "a"}, visit=n) for n in (1, 2, 3)]
    assert len(set(attempts)) == 3


async def test_a_retry_owed_after_a_settled_first_attempt_is_not_skipped() -> None:
    journal = MemoryJournal()
    first = fingerprint("plan", "1", {"task": "a"}, visit=1)
    await begin(journal, "r", first, guard=_allow)
    await settle(journal, "r", first, "failed", guard=_allow)
    entries = await journal.read("r")
    second = fingerprint("plan", "1", {"task": "a"}, visit=next_visit(entries, first))
    assert second.visit == 2
    await begin(journal, "r", second, guard=_allow)
    standing_now = standing(await journal.read("r"), first)
    assert (standing_now.state, standing_now.visit) == ("unknown", 2)


async def test_intent_then_settle_reads_done_and_a_lone_intent_reads_unknown() -> None:
    journal = MemoryJournal()
    fp = fingerprint("plan", "1", 1)
    assert standing(await journal.read("r"), fp).state == "absent"
    await begin(journal, "r", fp, guard=_allow)
    assert standing(await journal.read("r"), fp).state == "unknown"
    await settle(journal, "r", fp, "ok", guard=_allow)
    assert standing(await journal.read("r"), fp).state == "done"


async def test_entries_carry_an_increasing_sequence_that_a_jsonl_line_can_hold() -> None:
    journal = MemoryJournal()
    fp = fingerprint("plan", "1", 1)
    await begin(journal, "r", fp, guard=_allow)
    await settle(journal, "r", fp, "ok", guard=_allow)
    entries = await journal.read("r")
    assert [e.seq for e in entries] == sorted(e.seq for e in entries)
    assert entries[0].seq < entries[1].seq
    lines = [json.dumps(to_record(e), sort_keys=True) for e in entries]
    assert json.loads(lines[1])["seq"] == entries[1].seq
    assert json.loads(lines[0])["state"] == "intent"


def test_a_pre_visit_entry_still_builds_and_means_visit_one() -> None:
    entry = Entry("r", Fingerprint("plan", "1", "abc"), "v", 0.0)
    assert (entry.fingerprint.visit, entry.state) == (1, "done")


def _allow() -> None:
    return None
