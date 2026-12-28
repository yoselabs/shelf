from __future__ import annotations

import tomllib
from typing import TYPE_CHECKING

import pytest
from blueprint import floor, preset
from blueprint.testing import run_cli

if TYPE_CHECKING:
    import subprocess
    from pathlib import Path

    from blueprint.testing import Repo

_CONSUMER = """[project]
name = "c"
version = "0.1.0"

[tool.ruff]
extend = ".config/blueprint/ruff.base.toml"

[tool.pyrefly]
extends = ".config/blueprint/pyrefly.base.toml"

[tool.shelf-size]
function = 80
"""


def _write(repo: Repo, pyproject: str = _CONSUMER) -> Path:
    for name, text in floor.rendered().items():
        repo.write(name, text)
    repo.write("pyproject.toml", pyproject)
    repo.write("a.py", "")
    return repo.root


def _lock(root: Path, **versions: str) -> None:
    packages = "".join(f'[[package]]\nname = "{name}"\nversion = "{version}"\n\n' for name, version in versions.items())
    (root / "uv.lock").write_text(f"version = 1\n\n{packages}")


def _run(repo: Path, tmp_path: Path, *, versions: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    shelf = tmp_path / "shelf"
    shelf.mkdir(exist_ok=True)
    (shelf / "pyproject.toml").write_text("[tool.shelf-size]\nfunction = 80\n")
    _lock(shelf, **(versions or {}))
    reference = tmp_path / "reference.toml"
    reference.write_text(preset.render(preset.snapshot(shelf)))
    return run_cli(["gate", "preset", "--repo", str(repo), "--reference", str(reference)])


def test_a_consumer_on_the_floor_passes(repo: Repo, tmp_path: Path) -> None:
    result = _run(_write(repo), tmp_path)
    assert result.returncode == 0, result.stderr


def test_a_repo_with_no_python_has_nothing_to_judge(repo: Repo, tmp_path: Path) -> None:
    repo.write("a.sh", "true\n")
    assert _run(repo.root, tmp_path).returncode == 0


def test_no_reference_is_not_a_pass(repo: Repo, tmp_path: Path) -> None:
    result = run_cli(["gate", "preset", "--repo", str(_write(repo)), "--reference", str(tmp_path / "nowhere")])
    assert result.returncode == 2
    assert "CANNOT VERIFY" in result.stderr


def test_unreadable_config_is_not_a_pass(repo: Repo, tmp_path: Path) -> None:
    result = _run(_write(repo, "[tool.ruff.lint\nselect = ["), tmp_path)
    assert result.returncode == 2
    assert "CANNOT VERIFY" in result.stderr


def test_a_consumer_on_another_ruff_fails_and_names_both_versions(repo: Repo, tmp_path: Path) -> None:
    root = _write(repo)
    _lock(root, ruff="0.17.0", pyrefly="0.40.0")
    result = _run(root, tmp_path, versions={"ruff": "0.15.20", "pyrefly": "0.40.0"})
    assert result.returncode == 1
    assert "ruff 0.17.0" in result.stderr
    assert "0.15.20" in result.stderr


def test_other_size_caps_fail(repo: Repo, tmp_path: Path) -> None:
    result = _run(_write(repo, _CONSUMER.replace("function = 80", "function = 90")), tmp_path)
    assert result.returncode == 1
    assert "shelf-size" in result.stderr


def test_a_snapshot_round_trips_through_its_text(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text("[tool.shelf-size]\nfunction = 80\n")
    snap = preset.snapshot(tmp_path)
    assert tomllib.loads(preset.render(snap)) == snap


def test_the_packaged_preset_carries_no_rule_list() -> None:
    assert set(tomllib.loads(preset.REFERENCE.read_text())) == {"linters", "shelf-size"}


@pytest.mark.parametrize(("folder", "members"), [("", "packages/"), ("python/", "")])
def test_shelf_preset_reads_the_language_workspace(repo: Repo, folder: str, members: str) -> None:
    repo.write(f"{folder}pyproject.toml", "[tool.shelf-size]\nfunction=80\n")
    repo.write(f"{folder}{members}blueprint/src/blueprint/preset.toml", "")
    _lock(repo.root / folder, ruff="0.15.20")
    assert preset.is_shelf(repo.root)
    assert preset.is_shelf(repo.root / folder)
    assert preset.snapshot(repo.root) == {"linters": {"ruff": "0.15.20"}, "shelf-size": {"function": 80}}
