"""A throwaway git repo per test (blueprint.testing.Repo)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from blueprint.testing import Repo

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return Repo.create(tmp_path / "repo", tmp_path / "bin")


@pytest.fixture(autouse=True)
def _mise_trusts_the_test_repos(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The developer's own mise answers `mise trust --show` for a repo under tmp: a test is not a trust decision."""
    monkeypatch.setenv("MISE_TRUSTED_CONFIG_PATHS", str(tmp_path.resolve()))
