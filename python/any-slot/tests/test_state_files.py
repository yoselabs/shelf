from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from any_slot.errors import StateDamagedError
from any_slot.evidence import Evidence
from any_slot.store import Store, Verdict

if TYPE_CHECKING:
    from pathlib import Path


def test_a_missing_file_reads_as_empty_and_a_damaged_one_is_refused(tmp_path: Path) -> None:
    store = Store(tmp_path)
    assert store.retired() == []
    (tmp_path / "breaker.json").write_text("not json", encoding="utf-8")
    with pytest.raises(StateDamagedError):
        store.retired()
    with pytest.raises(StateDamagedError):
        store.add_retired(5.0)


def test_finished_tickets_accumulate(tmp_path: Path) -> None:
    store = Store(tmp_path)
    store.add_finished("T-2")
    store.add_finished("T-1")
    assert store.finished() == frozenset({"T-1", "T-2"})


def test_a_verdict_is_kept_per_commit(tmp_path: Path) -> None:
    store = Store(tmp_path)
    assert store.verdict("abc") is None
    store.add_verdict("abc", Verdict(1.0, ok=False, step="ready", output="boom"))
    assert store.verdict("abc") == Verdict(1.0, ok=False, step="ready", output="boom")
    assert store.verdict("def") is None


def test_evidence_keeps_types_and_refuses_a_damaged_file(tmp_path: Path) -> None:
    evidence = Evidence(tmp_path)
    assert evidence.read("slot-1") == {}
    evidence.update("slot-1", owner="run-1", suspect=True, at=2.5)
    assert evidence.read("slot-1") == {"owner": "run-1", "suspect": True, "at": pytest.approx(2.5)}
    (tmp_path / "slot-1.evidence").write_text("[1, 2]", encoding="utf-8")
    with pytest.raises(StateDamagedError):
        evidence.read("slot-1")
    evidence.clear("slot-1")
    assert evidence.read("slot-1") == {}


def test_a_damaged_verdict_and_finished_list_are_refused(tmp_path: Path) -> None:
    store = Store(tmp_path)
    (tmp_path / "finished.json").write_text("{", encoding="utf-8")
    (tmp_path / "probe").mkdir()
    (tmp_path / "probe" / "abc.json").write_text('{"at": "x"}', encoding="utf-8")
    with pytest.raises(StateDamagedError):
        store.finished()
    with pytest.raises(StateDamagedError):
        store.verdict("abc")
