"""Which trees `gate.clean-clone` checks: no second pass for being slow; apply's verification checks the working tree once."""

from __future__ import annotations

import itertools
from types import SimpleNamespace
from typing import TYPE_CHECKING

from blueprint.concerns.gate import gate_clone
from blueprint.model import Verdict

from packages.blueprint.tests.gate_support import verdict_of

if TYPE_CHECKING:
    import pytest
    from blueprint.testing import Repo


def _seen(repo: Repo) -> object:
    seen = repo.bin_dir / "passes.log"
    repo.env["SEEN"] = str(seen)
    return seen


def test_an_over_budget_head_clone_does_not_start_a_second_pass(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    ticks = itertools.count(step=1000)  # every clock read is 1000 s later: the gate is over any budget though it is green
    monkeypatch.setattr(gate_clone, "time", SimpleNamespace(monotonic=lambda: float(next(ticks))))
    repo.write("justfile", 'check:\n\techo run >> "$SEEN"\n')
    repo.write(".config/blueprint.toml", "[settings]\nclean-clone-seconds = 60\n")
    repo.commit()
    repo.write("notes.txt", "uncommitted")
    seen = _seen(repo)
    verdict, evidence = verdict_of(repo, "gate.clean-clone", audit=True)
    assert verdict is Verdict.FAILING
    assert "budget 60s" in evidence
    assert seen.read_text().split() == ["run"]  # type: ignore[attr-defined]


def test_apply_verification_checks_the_working_tree_once_and_never_head(repo: Repo) -> None:
    repo.write("justfile", 'check:\n\ttest -f generated.txt && echo working >> "$SEEN" || { echo head >> "$SEEN"; exit 1; }\n')
    repo.write(".config/blueprint.toml", "[settings]\nclean-clone-seconds = 60\n")
    repo.commit()
    repo.write("generated.txt", "what apply wrote")
    seen = _seen(repo)
    repo.env[gate_clone.TREE_ENV] = gate_clone.WORKING_TREE
    verdict, evidence = verdict_of(repo, "gate.clean-clone", audit=True)
    assert seen.read_text().split() == ["working"]  # type: ignore[attr-defined]
    assert verdict is Verdict.PASSING
    assert "working tree snapshot stages:" in evidence


def test_apply_verification_fails_when_the_working_tree_gate_is_red(repo: Repo) -> None:
    repo.write("justfile", "check:\n\tfalse\n")
    repo.commit()
    repo.write("notes.txt", "uncommitted")
    repo.env[gate_clone.TREE_ENV] = gate_clone.WORKING_TREE
    verdict, evidence = verdict_of(repo, "gate.clean-clone", audit=True)
    assert verdict is Verdict.FAILING
    assert "fresh clone" in evidence
