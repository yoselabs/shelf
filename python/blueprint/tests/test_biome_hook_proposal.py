from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from blueprint.concerns.node import biome_hook as biome_hook_proposal

from blueprint import hook_config

if TYPE_CHECKING:
    from pathlib import Path


CONFIG = """repos:
- repo: local
  hooks:
  - id: biome
    entry: biome check .
    language: system
    pass_filenames: false
"""


pytestmark = pytest.mark.usefixtures("_blueprint_project")


@pytest.fixture
def _blueprint_project(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text('[project]\nname="app"\ndependencies=["blueprint"]\n')


def test_each_raw_hook_is_repointed_in_an_adopted_config(tmp_path: Path) -> None:
    recipe = hook_config.RECIPE.read_text()
    before = recipe + CONFIG.removeprefix("repos:\n") + CONFIG.removeprefix("repos:\n").replace("id: biome", "id: second")
    path = tmp_path / hook_config.ROOT
    path.write_text(before)
    proposal = biome_hook_proposal.inspect(tmp_path)
    assert proposal.digest
    assert biome_hook_proposal.approve(tmp_path, proposal.digest) == 0
    after = path.read_text()
    assert after.startswith(recipe)
    assert after.count("entry: uv run python -I -m blueprint gate folder-lint --repo .") == 2
    assert after.replace("uv run python -I -m blueprint gate folder-lint --repo .", "biome check .") == before


@pytest.mark.parametrize("entry", ["echo biome", "uv run blueprint gate hook", "uv run blueprint gate folder-lint"])
def test_mentions_and_blueprint_hooks_are_silent(tmp_path: Path, entry: str) -> None:
    (tmp_path / hook_config.ROOT).write_text(CONFIG.replace("biome check .", entry))
    assert not biome_hook_proposal.plan(tmp_path)
    assert not biome_hook_proposal.pending(tmp_path)


@pytest.mark.parametrize("key", ["args: [--write]", "files: src/", "exclude: tests/", "stages: [pre-commit]"])
def test_scoped_hooks_are_reported(tmp_path: Path, key: str) -> None:
    before = CONFIG + f"    {key}\n"
    (tmp_path / hook_config.ROOT).write_text(before)
    proposal = biome_hook_proposal.inspect(tmp_path)
    assert not proposal.digest
    assert "left unchanged" in proposal.warning


def test_node_only_without_a_blueprint_project_is_reported(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").unlink()
    (tmp_path / "package.json").write_text('{"name":"web"}')
    (tmp_path / hook_config.ROOT).write_text(CONFIG)
    proposal = biome_hook_proposal.inspect(tmp_path)
    assert not proposal.digest
    assert "invocation" in proposal.warning


@pytest.mark.parametrize("folder", ["backend", ".config/checks"])
def test_invocation_uses_the_repos_blueprint_project(tmp_path: Path, folder: str) -> None:
    manifest = (tmp_path / "pyproject.toml").read_text()
    (tmp_path / "pyproject.toml").unlink()
    project = tmp_path / folder
    project.mkdir(parents=True)
    (project / "pyproject.toml").write_text(manifest)
    (tmp_path / "package.json").write_text('{"name":"web"}')
    (tmp_path / hook_config.ROOT).write_text(CONFIG)
    proposal = biome_hook_proposal.inspect(tmp_path)
    assert proposal.digest
    assert f"uv run --project {folder} python -I -m blueprint gate folder-lint" in proposal.after.decode()


def test_hook_requires_its_own_approval_and_rejects_changed_bytes(tmp_path: Path) -> None:
    path = tmp_path / hook_config.ROOT
    path.write_text(CONFIG)
    proposal = biome_hook_proposal.inspect(tmp_path)
    assert "build outputs" in proposal.warning
    assert "sample folders" in proposal.warning
    assert "testdata" in proposal.warning
    assert "__snapshots__" in proposal.warning
    assert path.read_text() == CONFIG
    path.write_text(CONFIG + "\n")
    assert biome_hook_proposal.approve(tmp_path, proposal.digest) == 2
    assert path.read_text() == CONFIG + "\n"
    current = biome_hook_proposal.inspect(tmp_path)
    assert biome_hook_proposal.approve(tmp_path, current.digest) == 0
    assert "blueprint gate folder-lint" in path.read_text()


@pytest.mark.parametrize(
    "entry",
    [
        "biome check . && echo done",
        "biome check --write .",
        "biome check --staged",
        "MODE=x biome check .",
        "'biome check .'",
    ],
)
def test_hooks_doing_more_are_reported_without_edits(tmp_path: Path, entry: str) -> None:
    path = tmp_path / hook_config.ROOT
    before = CONFIG.replace("biome check .", entry)
    path.write_text(before)
    proposal = biome_hook_proposal.inspect(tmp_path)
    assert not proposal.digest
    assert "left unchanged" in proposal.warning
    assert path.read_text() == before
