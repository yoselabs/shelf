"""A repo that declares a dev session (`.config/dev.toml`) gets the `dev` recipe and one line in the AGENTS block; any other, neither."""

from __future__ import annotations

import shutil
import subprocess
from typing import TYPE_CHECKING

import pytest
from blueprint import agents_block, render, template
from blueprint.runner import run

from packages.blueprint.tests.agents_docs_support import agent_repo

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.testing import Repo

_PART = ".config/blueprint/dev.just"
_SPEC = '[[service]]\nname = "api"\ncommand = ["server", "--fd", "{fd}"]\nready = "/healthz"\n'
_LINE = "Run the app: `just dev up`"


def test_a_repo_with_a_dev_spec_renders_the_dev_recipe_in_its_own_part(repo: Repo) -> None:
    repo.write(".config/dev.toml", _SPEC)
    part = render.parts(repo.root)[_PART]
    assert "\ndev *args='up':\n    uv run --frozen python -I -m any_dev \"$@\"\n" in part


def test_the_recipe_runs_in_the_python_folder_without_a_doubled_project_flag(repo: Repo) -> None:
    repo.write("backend/pyproject.toml", '[project]\nname = "backend"\nversion = "0"\n')
    repo.write(".config/dev.toml", _SPEC)
    part = render.parts(repo.root)[_PART]
    assert '    uv run --project backend --frozen python -I -m any_dev "$@"\n' in part
    assert part.count("--project") == 1


def test_a_repo_without_a_dev_spec_renders_no_dev_part(repo: Repo) -> None:
    assert _PART not in render.parts(repo.root)


def test_the_part_is_written_imported_and_current_and_the_second_render_writes_nothing(repo: Repo) -> None:
    repo.write(".config/dev.toml", _SPEC)
    assert _PART in render.write(repo.root)
    assert f"import '{_PART}'" in (repo.root / "justfile").read_text()
    assert render.write(repo.root) == []
    assert render.drift(repo.root) == []


def test_removing_the_spec_removes_the_part(repo: Repo) -> None:
    repo.write(".config/dev.toml", _SPEC)
    render.write(repo.root)
    (repo.root / ".config/dev.toml").unlink()
    assert f"{_PART} (removed)" in render.write(repo.root)
    assert not (repo.root / _PART).exists()


@pytest.mark.skipif(shutil.which("just") is None, reason="just is not installed")
def test_the_rendered_recipe_parses_and_defaults_to_up(repo: Repo) -> None:
    repo.write(".config/dev.toml", _SPEC)
    render.write(repo.root)
    done = subprocess.run(["just", "--dry-run", "dev"], cwd=repo.root, capture_output=True, text=True, check=False, timeout=60)
    assert done.returncode == 0, done.stderr
    assert "any_dev" in done.stderr


@pytest.mark.skipif(shutil.which("just") is None, reason="just is not installed")
def test_the_rendered_part_passes_the_gate_rows_that_judge_recipes(repo: Repo) -> None:
    repo.write(".config/dev.toml", _SPEC)
    render.write(repo.root)
    repo.commit()
    rows = {r.id: r for r in run(repo.root, concern="gate", env=repo.env).rows}
    for row_id in ("gate.just-fmt", "gate.just-quoting", "gate.just-comment-paths"):
        assert rows[row_id].verdict.is_bad is False, (row_id, rows[row_id].evidence)


def test_a_repos_own_dev_recipe_is_a_shadow_the_gate_names(repo: Repo) -> None:
    repo.write(".config/dev.toml", _SPEC)
    render.write(repo.root)
    (repo.root / "justfile").write_text((repo.root / "justfile").read_text() + "\ndev:\n    echo own\n")
    repo.commit()
    row = next(r for r in run(repo.root, concern="gate", env=repo.env).rows if r.id == "gate.recipe-shadowing")
    assert row.verdict.is_bad
    assert "dev" in row.evidence


def _agent_repo(root: Path) -> Path:
    root.mkdir()
    return agent_repo(root)


def test_the_agents_block_carries_the_run_the_app_line_only_with_a_dev_spec(tmp_path: Path) -> None:
    plain = _agent_repo(tmp_path / "plain")
    with_spec = _agent_repo(tmp_path / "with")
    (with_spec / ".config/dev.toml").write_text(_SPEC)
    without = agents_block.block(plain)
    with_line = agents_block.block(with_spec)
    assert without is not None
    assert with_line is not None
    assert _LINE not in without
    assert "{{" not in without
    today = template.require_templates(["agents-md-block.md"]) / "agents-md-block.md"
    assert without == today.read_text().replace("{{dev_line}}\n", "").replace("{{stack_rows}}", "").strip()
    wanted = f"{_LINE} (prints the urls; `just dev stop` when done). Never start a server another way, never pass a port.\n"
    assert wanted in with_line
    assert with_line.replace(wanted, "") == without


def test_the_block_with_the_line_is_current_after_a_render(tmp_path: Path) -> None:
    root = _agent_repo(tmp_path / "r")
    (root / ".config/dev.toml").write_text(_SPEC)
    render.write(root)
    assert _LINE in (root / "AGENTS.md").read_text()
    assert render.drift(root) == []
    assert render.write(root) == []
