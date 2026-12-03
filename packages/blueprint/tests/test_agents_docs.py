"""docs/agents/ is blueprint's: `blueprint gate render` writes every file the AGENTS.md block links, `render --check` fails on drift.

Placeholders come from `[agents]` in .config/blueprint.toml; a hand-written copy is never overwritten (shelf-m9xf.2).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint import agents_docs, render

if TYPE_CHECKING:
    from pathlib import Path

BEGIN, END = "<!-- blueprint:begin -->", "<!-- blueprint:end -->"
VALUES = """[agents]
scenario_dir = "tests/features/"
unit_dir = "tests/"
architecture_dir = "tests/"
layer_config = "[tool.importlinter] in pyproject.toml"
hot_files = "uv.lock"
core = "src/core"
"""


def _repo(root: Path, *, values: str = VALUES) -> Path:
    (root / "AGENTS.md").write_text(f"# AGENTS.md\n\n{BEGIN}\n{END}\n")
    (root / ".config").mkdir()
    (root / ".config/blueprint.toml").write_text(values)
    return root


def _lines(root: Path) -> list[str]:
    return [line for line in render.drift(root) if "docs/agents/" in line]


def test_render_writes_every_linked_doc_with_its_values_and_then_the_check_passes(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    changed = render.write(root)
    assert "docs/agents/gate.md" in changed
    testing = (root / "docs/agents/testing.md").read_text()
    assert testing.startswith(agents_docs.HEADER)
    assert "tests/features/" in testing
    assert "{{" not in testing
    assert not _lines(root)


def test_a_stale_rendered_doc_fails_the_check_and_render_fixes_it(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    render.write(root)
    gate = root / "docs/agents/gate.md"
    gate.write_text(gate.read_text() + "edited\n")
    assert _lines(root) == ["  docs/agents/gate.md: differs from what the blueprint renders (never edit it)"]
    render.write(root)
    assert not _lines(root)


def test_a_missing_value_names_the_key_and_the_file_is_not_written(tmp_path: Path) -> None:
    root = _repo(tmp_path, values=VALUES.replace('core = "src/core"\n', ""))
    render.write(root)
    assert not (root / "docs/agents/health.md").exists()
    assert "  docs/agents/health.md: set `core` under [agents] in .config/blueprint.toml" in _lines(root)


def test_a_hand_written_copy_is_never_overwritten_and_the_check_names_it(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    (root / "docs/agents").mkdir(parents=True)
    (root / "docs/agents/gate.md").write_text("# The gate\n\nour own rule\n")
    render.write(root)
    assert (root / "docs/agents/gate.md").read_text() == "# The gate\n\nour own rule\n"
    assert f"  docs/agents/gate.md: {agents_docs.HAND_WRITTEN}" in _lines(root)


def test_a_rendered_doc_the_block_no_longer_links_is_removed(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    render.write(root)
    (root / "docs/agents/old.md").write_text(agents_docs.HEADER + "gone\n")
    assert "  docs/agents/old.md: no longer rendered" in _lines(root)
    assert "docs/agents/old.md (removed)" in render.write(root)
    assert not (root / "docs/agents/old.md").exists()


def test_an_old_copy_equal_to_its_template_is_adopted(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    render.write(root)
    editing = root / "docs/agents/editing.md"
    editing.write_text(editing.read_text().removeprefix(agents_docs.HEADER))
    assert render.write(root) == ["docs/agents/editing.md"]
    assert editing.read_text().startswith(agents_docs.HEADER)


def test_writing_for_agents_is_rendered_in_every_repo_and_listed_in_the_block(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    render.write(root)
    assert (root / "docs/agents/writing-for-agents.md").is_file()
    assert (
        "[docs/agents/writing-for-agents.md](docs/agents/writing-for-agents.md) | before writing text an agent reads"
        in (root / "AGENTS.md").read_text()
    )
