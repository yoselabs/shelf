"""BdTaskStore: the task-spec TaskStore port over the bd verbs, run through the shared contract and its own cases."""

from __future__ import annotations

import pytest
from task_spec import Task, Trust
from task_spec.testing import task_store_contract

from beads_client import Bd, BdError
from beads_client.runner import BdRun
from beads_client.task_store import BdTaskStore
from beads_client.testing import FakeBdRunner


def _store(fake: FakeBdRunner | None = None) -> tuple[BdTaskStore, FakeBdRunner]:
    fake = fake or FakeBdRunner()
    return BdTaskStore(Bd("tester", exe="bd", run=fake, sleep=lambda _s: None)), fake


def test_the_bd_task_store_passes_the_task_store_contract() -> None:
    task_store_contract(lambda: _store()[0])


def test_every_modeled_field_round_trips() -> None:
    store, _ = _store()
    task = Task(
        id="t-1",
        title="Title",
        why="Because.\n\nTwo paragraphs.",
        touches=("a/b.py", "c/d.py (new)"),
        acceptance=("`just check` exits 0", "grep -c x f prints 0"),
        decisions=('D1: use X. Owner: "go" (Denis, 2026-11-05)',),
        open_questions=("Y or Z?",),
        trust=Trust.OWNED,
        status="in_progress",
    )
    store.save(task)
    assert store.get("t-1") == task


def test_a_task_without_trust_metadata_reads_as_proposed_and_an_unknown_value_is_malformed() -> None:
    store, fake = _store()
    fake.seed("t-1", title="Plain")
    assert store.get("t-1") == Task(id="t-1", title="Plain", trust=Trust.PROPOSED)
    fake.beads["t-1"]["metadata"] = {"trust": "trusted-ish"}
    with pytest.raises(BdError) as caught:
        store.get("t-1")
    assert caught.value.kind == "malformed"


def test_sections_the_model_does_not_own_survive_a_replace() -> None:
    store, fake = _store()
    fake.seed("t-1", title="Old", description="Preamble line.\n\n## Why\nold\n\n## Evidence\nmeasured 3 runs\n")
    store.save(Task(id="t-1", title="New", why="new"))
    body = str(fake.beads["t-1"]["description"])
    assert "Preamble line." in body
    assert "## Evidence\nmeasured 3 runs" in body
    assert "old" not in body
    assert store.get("t-1") == Task(id="t-1", title="New", why="new")


def test_all_lists_closed_tasks_too() -> None:
    store, fake = _store()
    fake.seed("t-1", title="Done", status="closed")
    assert [t.id for t in store.all()] == ["t-1"]


def test_a_bd_failure_raises_and_is_never_read_as_absence() -> None:
    store = BdTaskStore(Bd("tester", exe="bd", run=lambda _a, _c: BdRun(1, "", "dolt exploded"), sleep=lambda _s: None))
    with pytest.raises(BdError):
        store.get("t-1")
    with pytest.raises(BdError):
        list(store.all())


_TWO = ("two\nlines",)
_SPANNING = [
    Task(id="t-1", title="T", touches=_TWO),
    Task(id="t-1", title="T", acceptance=_TWO),
    Task(id="t-1", title="T", decisions=_TWO),
    Task(id="t-1", title="T", open_questions=_TWO),
]


@pytest.mark.parametrize("task", _SPANNING, ids=["touches", "acceptance", "decisions", "open_questions"])
def test_a_list_item_spanning_lines_is_refused_before_anything_is_written(task: Task) -> None:
    store, fake = _store()
    with pytest.raises(ValueError, match="one line"):
        store.save(task)
    assert [c[3] for c in fake.calls] == ["show"]


def test_a_why_with_a_section_heading_is_refused() -> None:
    store, _ = _store()
    with pytest.raises(ValueError, match="heading"):
        store.save(Task(id="t-1", title="T", why="fine\n## Decisions\nsmuggled"))
