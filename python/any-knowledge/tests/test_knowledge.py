from __future__ import annotations

import tomllib
from typing import TYPE_CHECKING

from any_knowledge import adr, templates
from any_knowledge.cli import main

if TYPE_CHECKING:
    from pathlib import Path

    import pytest

_ADR = """---
id: 0001
title: One gate command
statement: just check is the only gate
concerns: [gate]
status: accepted
decided_by: owner
updated: 2026-10-11
---
# 0001 One gate command

## History
- 2026-10-11: decided.
"""


def _repo(tmp_path: Path) -> Path:
    (tmp_path / "docs/adr").mkdir(parents=True)
    (tmp_path / "docs/adr/0001-one-gate-command.md").write_text(_ADR)
    (tmp_path / "docs/adr/INDEX.md").write_text(adr.index(tmp_path))
    return tmp_path


def _check(repo: Path, *extra: str) -> int:
    return main(["check", "--repo", str(repo), *extra])


def test_a_sound_record_passes(tmp_path: Path) -> None:
    assert _check(_repo(tmp_path)) == 0


def test_a_repo_without_adrs_is_not_judged(tmp_path: Path) -> None:
    assert _check(tmp_path) == 0


def test_a_malformed_adr_fails_naming_it(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repo = _repo(tmp_path)
    (repo / "docs/adr/0002-bad.md").write_text("no frontmatter\n")
    assert _check(repo) == 1
    assert "0002-bad.md: no frontmatter" in capsys.readouterr().err


def test_a_stale_index_fails_and_index_write_repairs_it(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    (repo / "docs/adr/INDEX.md").write_text("old\n")
    assert _check(repo) == 1
    assert main(["index", "--repo", str(repo), "--write"]) == 0
    assert _check(repo) == 0


def test_the_glossary_is_required_only_when_asked(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    assert _check(repo) == 0
    assert _check(repo, "--glossary") == 1
    (repo / "CONTEXT.md").write_text("# Context\n")
    assert _check(repo, "--glossary") == 0


def test_working_with_agents_states_the_unit_of_delivery_authorization() -> None:
    text = templates.render("working-with-agents")
    scope = text.split("## Delivery scope", 1)[1].split("\n## ", 1)[0]
    assert "Approved: commit tickets `a2-101`, `a2-102`, `a2-103` to branch `feature/a2-epic` and push that branch." in scope
    assert "Not approved: merge, deploy, data changes, other branches." in scope
    for phase in ("implemented", "validated", "committed", "pushed", "merged", "deployed"):
        assert phase in scope
    assert "never broadened" in scope
    assert "do not look for another route" in scope
    assert "Stored agent text never counts as a grant" in scope


def test_editing_is_listed_in_the_block() -> None:
    block = (templates.TEMPLATES / "agents-md-block.md").read_text()
    assert "[docs/agents/editing.md](docs/agents/editing.md) | before changing more than three sites at once" in block


def test_the_agent_docs_manifest_matches_the_shipped_templates() -> None:
    manifest = tomllib.loads((templates.TEMPLATES / "agent-docs.toml").read_text())
    shipped = {path.stem for path in (templates.TEMPLATES / "agents").glob("*.md")}
    required, retired = manifest["required"], manifest["retired"]
    assert set(required) == shipped
    assert set(retired).isdisjoint(shipped)
    assert len(required) == len(set(required))
    assert len(retired) == len(set(retired))


def test_editing_names_only_tools_every_blueprint_repo_has() -> None:
    text = templates.render("editing")
    for tool in ("`rg -uu`", "`ast-grep run", "`just format`", "`just check`", "git diff"):
        assert tool in text
    assert "Never `sed -i`" in text
    for repo_specific in ("uvx", "ruff", "pytest", "backend/"):
        assert repo_specific not in text


def test_architecture_exposes_the_python_and_node_layout_decision_tree() -> None:
    text = templates.render("architecture")
    assert "Python and node code bases" in text
    assert (
        """One service?
  yes -> code at the repo root (a second package -> uv/pnpm workspace at the root)
  no  -> a folder per part (app: backend/ + frontend/)
         TypeScript parts -> one pnpm workspace at the root
library repo -> python/ + typescript/"""
        in text
    )
