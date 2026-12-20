"""A throwaway git repo per test (blueprint.testing.Repo)."""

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
    """A patch of `upgrade_steps.run_process` that outlives its test fails that test, not a distant one that calls the real function.

    The usual cause: two undo scopes (a fixture's own `MonkeyPatch.context()` and the test's `monkeypatch`) patching one attribute,
    undone in the wrong order, so the earlier scope restores the stub the later one had saved.

    Asked for by `_mise_trusts_the_test_repos` ahead of `monkeypatch`: set up before it, so checked after the test's patches are undone.
    """
    before = upgrade_steps.run_process
    yield
    after = upgrade_steps.run_process
    if after is not before:
        upgrade_steps.run_process = before  # the next tests see the real one: one failure names the culprit
        pytest.fail(f"{request.node.nodeid} left upgrade_steps.run_process patched ({after!r}, was {before!r}): undone out of order")


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return Repo.create(tmp_path / "repo", tmp_path / "bin")


@pytest.fixture(autouse=True)
def _mise_trusts_the_test_repos(_run_process_is_guarded: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The developer's own mise answers `mise trust --show` for a repo under tmp: a test is not a trust decision."""
    monkeypatch.setenv("MISE_TRUSTED_CONFIG_PATHS", str(tmp_path.resolve()))
