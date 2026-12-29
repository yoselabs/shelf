from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from blueprint import agents_block, model, render, template

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.profile import State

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


def test_block_profiles_are_reused_only_within_a_walk_scope(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _repo(tmp_path, "")
    other = tmp_path / "tests"
    other.mkdir()
    _repo(other, "")
    original = agents_block.manifest_profile
    calls: list[Path] = []

    def counted(repo: Path, state: State) -> model.Profile:
        calls.append(repo)
        return original(repo, state)

    monkeypatch.setattr(agents_block, "manifest_profile", counted)
    plain = agents_block.block(root)
    assert plain is not None
    with model.walk_cache():
        assert agents_block.block(root) == plain
        with model.walk_cache():
            assert agents_block.block(root) == plain
        assert agents_block.block(other) == plain
    assert calls == [root, root, other]
    (root / "pyproject.toml").unlink()
    changed = agents_block.block(root)
    assert changed != plain
    with model.walk_cache():
        assert agents_block.block(root) == changed
    assert calls == [root, root, other, root, root]
