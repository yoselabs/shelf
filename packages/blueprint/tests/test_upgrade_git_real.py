"""The upgrade's clean-against-HEAD check, against a real git index (no mocked subprocess)."""

from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

import pytest
from blueprint import upgrade
from blueprint.migration_snapshot import PrepareError

if TYPE_CHECKING:
    from pathlib import Path


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


@pytest.mark.parametrize("flag", ["--assume-unchanged", "--skip-worktree"])
def test_a_real_hidden_index_flag_refuses_the_upgrade(tmp_path: Path, flag: str) -> None:
    _git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "pyproject.toml").write_text("[project]\nname = 'x'\n")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "init")
    upgrade._upgrade_git_clean(tmp_path, ["pyproject.toml"], {})
    _git(tmp_path, "update-index", flag, "pyproject.toml")
    with pytest.raises(PrepareError, match="assume-unchanged or skip-worktree"):
        upgrade._upgrade_git_clean(tmp_path, ["pyproject.toml"], {})
