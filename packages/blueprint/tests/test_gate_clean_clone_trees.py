"""Which trees `gate.clean-clone` checks: no second pass for being slow; apply's verification checks the working tree once."""

from __future__ import annotations

import itertools
from pathlib import Path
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


def test_a_failing_steps_log_is_kept_under_the_repos_git_dir_not_in_the_deleted_snapshot(repo: Repo) -> None:
    """shelf-nbmm.190: the log path the verification prints must still exist when the message is read."""
    repo.write(
        "justfile",
        'check:\n\tmkdir -p "$GATE_LOG_ROOT/run" && echo red > "$GATE_LOG_ROOT/run/lint.log"; echo "$GATE_LOG_ROOT" > "$SEEN"; false\n',
    )
    repo.commit()
    seen = _seen(repo)
    repo.env[gate_clone.TREE_ENV] = gate_clone.WORKING_TREE
    verdict, _ = verdict_of(repo, "gate.clean-clone", audit=True)
    assert verdict is Verdict.FAILING
    root = Path(seen.read_text().strip())  # type: ignore[attr-defined]
    assert (repo.root / ".git") in root.parents
    assert (root / "run" / "lint.log").read_text() == "red\n"


def test_the_working_tree_copy_keeps_symlinks_as_symlinks(repo: Repo) -> None:
    # A consumer's package data is a symlink to a folder: the copy dropped it, so the gate was red only in the apply.
    repo.write("data/entries/one.yml", "a: 1\n")
    (repo.root / "src").mkdir()
    (repo.root / "src" / "folder").symlink_to("../data/entries")
    (repo.root / "src" / "file.yml").symlink_to("../data/entries/one.yml")
    repo.write("justfile", "check:\n\ttest -L src/folder && test -f src/folder/one.yml && test -L src/file.yml\n")
    repo.write(".config/blueprint.toml", "[settings]\nclean-clone-seconds = 60\n")
    repo.commit()
    repo.env[gate_clone.TREE_ENV] = gate_clone.WORKING_TREE
    verdict, evidence = verdict_of(repo, "gate.clean-clone", audit=True)
    assert verdict is Verdict.PASSING, evidence
