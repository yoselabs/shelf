from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint.model import Verdict
from blueprint.runner import run

if TYPE_CHECKING:
    from blueprint.testing import Repo

READS_THE_GATE = [
    "gate.step-inputs",
    "gate.wide-inputs-have-a-reason",
    "gate.runs-blueprint",
    "gate.guards-have-red-tests",
    "gate.checkers-wired",
    "gate.recipe-calls",
]


def test_a_makefile_only_repo_is_not_set_up_because_the_gate_is_unreadable(repo: Repo) -> None:
    repo.write("Makefile", "check:\n\ttrue\n")
    repo.commit()
    rows = {r.id: r for r in run(repo.root, concern="gate", env=repo.env).rows}
    for row in READS_THE_GATE:
        assert rows[row].verdict is Verdict.NOT_SET_UP, row
        assert "not set up because the gate is unreadable" in rows[row].evidence, row


def test_a_repo_with_no_gate_at_all_keeps_its_rows_not_applicable(repo: Repo) -> None:
    rows = {r.id: r for r in run(repo.root, concern="gate", env=repo.env).rows}
    for row in READS_THE_GATE:
        assert rows[row].verdict is not Verdict.NOT_SET_UP or "unreadable" not in rows[row].evidence, row
