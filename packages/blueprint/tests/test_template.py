"""Copied templates carry a version marker; a row reports files behind them; additions below the marker survive (shelf-ycd)."""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

import pytest
from blueprint import template
from blueprint.__main__ import main
from blueprint.model import Verdict
from blueprint.runner import run

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.testing import Repo

_ROW = "agents.templates-current"


@pytest.fixture
def gate_template(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "templates"
    (folder / "agents").mkdir(parents=True)
    path = folder / "agents" / "gate.md"
    path.write_text("# Gate\n\nrun just check\n", encoding="utf-8")
    monkeypatch.setattr(template, "templates_dir", lambda: folder)
    return path


def _row(repo: Repo):
    return {r.id: r for r in run(repo.root, concern="agents", env=repo.env, today=date(2026, 12, 1)).rows}[_ROW]


def test_a_stamped_copy_is_current_and_keeps_additions_across_a_template_update(gate_template: Path) -> None:
    text = template.stamp("gate", gate_template.read_text(encoding="utf-8"))
    assert text.splitlines()[0].startswith("<!-- shelf-template: gate ")
    assert template.status(text, gate_template) == "current"
    mine = text + "\nOur own rule: never on Friday.\n"
    gate_template.write_text("# Gate\n\nrun just check, then push\n", encoding="utf-8")
    assert template.status(mine, gate_template) == "behind"
    updated = template.update(mine, gate_template, "gate")
    assert "then push" in updated
    assert "Our own rule: never on Friday." in updated
    assert template.status(updated, gate_template) == "current"


def test_an_edit_above_the_marker_is_reported_and_not_overwritten_by_update(gate_template: Path) -> None:
    edited = template.stamp("gate", gate_template.read_text(encoding="utf-8")).replace("run just check", "run just check-all")
    assert template.status(edited, gate_template) == "edited"
    gate_template.write_text("# Gate\n\nnew\n", encoding="utf-8")
    assert template.update(edited, gate_template, "gate") == edited


def test_an_unmarked_copy_is_adopted_with_its_old_text_kept_below_the_marker(gate_template: Path) -> None:
    old = "# Gate\n\nour own gate text\n"
    assert template.status(old, gate_template) == "unmarked"
    adopted = template.update(old, gate_template, "gate")
    assert template.status(adopted, gate_template) == "current"
    assert "our own gate text" in adopted.split(template.ADDITIONS, 1)[1]


def test_the_diff_shows_what_the_template_changed(gate_template: Path) -> None:
    mine = template.stamp("gate", gate_template.read_text(encoding="utf-8"))
    gate_template.write_text("# Gate\n\nrun just check, then push\n", encoding="utf-8")
    assert "+run just check, then push" in template.diff(mine, gate_template, "docs/agents/gate.md")


def test_the_row_fails_a_file_behind_its_template_and_passes_once_updated(repo: Repo, gate_template: Path) -> None:
    repo.write("docs/agents/gate.md", template.stamp("gate", gate_template.read_text(encoding="utf-8")))
    assert _row(repo).verdict is Verdict.PASSING
    gate_template.write_text("# Gate\n\nchanged\n", encoding="utf-8")
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert "docs/agents/gate.md" in row.evidence
    assert "blueprint template --update" in row.remediation


def test_the_row_is_not_applicable_without_agent_docs_and_not_checked_without_templates(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(template, "templates_dir", lambda: None)
    assert _row(repo).verdict is Verdict.NOT_APPLICABLE
    repo.write("docs/agents/gate.md", "# Gate\n")
    assert _row(repo).verdict is Verdict.NOT_CHECKED


def test_the_template_command_lists_diffs_and_updates(repo: Repo, gate_template: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repo.write("docs/agents/gate.md", template.stamp("gate", gate_template.read_text(encoding="utf-8")) + "\nmine\n")
    gate_template.write_text("# Gate\n\nchanged\n", encoding="utf-8")
    assert main(["template", "--repo", str(repo.root)]) == 1
    assert "docs/agents/gate.md: behind" in capsys.readouterr().out
    assert main(["template", "--repo", str(repo.root), "--diff"]) == 1
    assert "+changed" in capsys.readouterr().out
    assert main(["template", "--repo", str(repo.root), "--update"]) == 0
    capsys.readouterr()
    text = (repo.root / "docs/agents/gate.md").read_text(encoding="utf-8")
    assert "changed" in text
    assert "mine" in text
    assert main(["template", "--repo", str(repo.root)]) == 0
