from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from blueprint import upgrade_steps
from blueprint.testing import Repo

if TYPE_CHECKING:
    from collections.abc import Generator
    from pathlib import Path


@pytest.fixture
def _run_process_is_guarded(request: pytest.FixtureRequest) -> Generator[None]:
    before = upgrade_steps.run_process
    yield
    after = upgrade_steps.run_process
    if after is not before:
        upgrade_steps.run_process = before
        pytest.fail(f"{request.node.nodeid} left upgrade_steps.run_process patched ({after!r}, was {before!r}): undone out of order")


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return Repo.create(tmp_path / "repo", tmp_path / "bin")


@pytest.fixture(autouse=True)
def _mise_trusts_the_test_repos(_run_process_is_guarded: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MISE_TRUSTED_CONFIG_PATHS", str(tmp_path.resolve()))
