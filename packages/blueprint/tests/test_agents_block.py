"""The AGENTS.md managed block: `blueprint gate render` writes it between its markers; `render --check` fails on drift (shelf-m9xf.1).

On when AGENTS.md has the markers or the repo has docs/agents/; the text comes from the any-knowledge template, one row per stack doc.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from blueprint import agents_block, render, template

if TYPE_CHECKING:
    from pathlib import Path

BEGIN, END = "<!-- blueprint:begin -->", "<!-- blueprint:end -->"


def _repo(root: Path, agents: str) -> Path:
    (root / "pyproject.toml").write_text('[project]\nname = "x"\nversion = "0"\n')
    (root / "uv.lock").write_text("")
    (root / "AGENTS.md").write_text(agents)
    return root


def _block_lines(root: Path) -> list[str]:
    return [line for line in render.drift(root) if "AGENTS.md" in line]


def test_a_repo_without_markers_or_agent_docs_is_not_judged(tmp_path: Path) -> None:
    root = _repo(tmp_path, "# AGENTS.md\n\nOwn text.\n")
    assert not _block_lines(root)
    render.write(root)
    assert (root / "AGENTS.md").read_text() == "# AGENTS.md\n\nOwn text.\n"


def test_a_stale_block_fails_the_check_naming_agents_md(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = _repo(tmp_path, f"# AGENTS.md\n\nMine.\n\n{BEGIN}\nold rule\n{END}\n\nAfter.\n")
    assert _block_lines(root)
    assert render.check(root) == 1
    assert "AGENTS.md" in capsys.readouterr().err


def test_write_replaces_only_the_block_and_then_the_check_passes(tmp_path: Path) -> None:
    root = _repo(tmp_path, f"# AGENTS.md\n\nMine.\n\n{BEGIN}\nold rule\n{END}\n\nAfter.\n")
    assert "AGENTS.md (managed block)" in render.write(root)
    text = (root / "AGENTS.md").read_text()
    assert text.startswith("# AGENTS.md\n\nMine.\n\n" + BEGIN)
    assert text.endswith(END + "\n\nAfter.\n")
    assert "old rule" not in text
    assert "`just check`" in text
    assert not _block_lines(root)


def test_the_block_lists_the_doc_of_each_detected_stack(tmp_path: Path) -> None:
    root = _repo(tmp_path, f"{BEGIN}\n{END}\n")
    render.write(root)
    assert "| [docs/agents/python.md](docs/agents/python.md) | before writing or changing python code |" in (root / "AGENTS.md").read_text()


def test_agent_docs_without_markers_get_the_block_appended(tmp_path: Path) -> None:
    root = _repo(tmp_path, "# AGENTS.md\n\nMine.\n")
    (root / "docs/agents").mkdir(parents=True)
    assert _block_lines(root) == ["  AGENTS.md: no managed block (blueprint:begin/end markers)"]
    render.write(root)
    text = (root / "AGENTS.md").read_text()
    assert text.startswith("# AGENTS.md\n\nMine.\n\n" + BEGIN)
    assert not _block_lines(root)


def test_missing_templates_fail_the_check_instead_of_passing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _repo(tmp_path, f"{BEGIN}\nanything\n{END}\n")
    monkeypatch.setattr(template, "templates_dir", lambda: None)
    assert render.drift(root) == [f"  {template.UNAVAILABLE}"]


def test_an_oversized_agents_md_is_refused_not_read(tmp_path: Path) -> None:
    (tmp_path / "AGENTS.md").write_text("x" * 1_048_577)
    with pytest.raises(ModuleNotFoundError, match="larger than"):
        agents_block.read_agents(tmp_path)
