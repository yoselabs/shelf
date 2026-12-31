from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from blueprint.testing import Repo
from python.blueprint.tests.observed_cycle import cycle

from blueprint import upgrade_steps

__all__ = ["cycle"]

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
    repo = Repo.create(tmp_path / "repo", tmp_path / "bin")
    repo.env.update(PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", PYTEST_PLUGINS="pytest_cov,xdist.plugin")
    return repo


@pytest.fixture(autouse=True)
def _test_repos_have_isolated_tool_environments(_run_process_is_guarded: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PYTHONPATH", raising=False)
    monkeypatch.setenv("MISE_TRUSTED_CONFIG_PATHS", str(tmp_path.resolve()))


@pytest.fixture(scope="session")
def prepared_node(tmp_path_factory: pytest.TempPathFactory) -> Repo:
    where = tmp_path_factory.getbasetemp() / "converged-node"
    if where.exists():
        return Repo(where / "repo", where / "bin")
    where.mkdir()
    repo = Repo.create(where / "repo", where / "bin")
    repo.write("pyproject.toml", '[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n')
    repo.write("uv.lock", "version = 1\n")
    repo.write(".config/mise.toml", "[tools]\n")
    repo.write("ui/package.json", '{"name": "ui"}')
    repo.declare_module("ui")
    repo.write("ui/biome.jsonc", '{\n  "files": {\n    "includes": ["src/**"]\n  }\n}\n')
    repo.write("ui/pnpm-lock.yaml", "lockfileVersion: '9.0'\n")
    for path in ("src/a.ts", "dev/server.mjs", "tests/a_checks.mjs", "tests/b_checks.mjs"):
        repo.write(f"ui/{path}", "export {}\n")
    repo.fake_tool(repo.bin_dir / "pnpm", "")
    repo.commit()
    return repo
