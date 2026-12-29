from __future__ import annotations

import subprocess
import sys
import tomllib
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from blueprint.model import Verdict
from blueprint.runner import run_audit

from blueprint import gate_py, gate_test, render

if TYPE_CHECKING:
    from blueprint.testing import Repo


@pytest.mark.parametrize(
    "folders", [("api", "worker"), (".", "services/worker"), (".", "a"), (".", "root"), ("services/api", "services/worker")]
)
def test_each_python_root_has_its_own_gate_steps_and_inputs(repo: Repo, folders: tuple[str, str]) -> None:
    for folder in folders:
        repo.write(f"{folder}/pyproject.toml", '[project]\nname="service"\nversion="0"\n')
        repo.write(f"{folder}/uv.lock", "version = 1\n")
        repo.write(f"{folder}/src/service.py", "value = 1\n")
    parts = render.parts(repo.root)
    base = parts[".config/blueprint/base.just"]
    assert '"python-2-test"' in base
    assert "--test-step python-2-test" in base
    assert "--static-step python-2-typecheck" in base
    second = parts[".config/blueprint/python-2.just"]
    assert f"[working-directory('{folders[1]}')]" in second
    assert "python-2-test *args:" in second
    assert "uv run blueprint gate test" in second
    inputs = tomllib.loads(parts[".config/blueprint/step-inputs.toml"])
    assert f"{folders[1]}/*" in inputs["python-2-test"]
    assert gate_py.code(repo.root / folders[1], "python") == ["src/service.py"]
    first_receipt = gate_test.project_receipts(repo.root / folders[0], None)
    second_receipt = gate_test.project_receipts(repo.root / folders[1], None)
    assert first_receipt is not None
    assert second_receipt is not None
    assert first_receipt.resolve() != second_receipt.resolve()
    row = next(r for r in run_audit(repo.root, concern="layout").rows if r.id == "layout.stacks-in-own-folders")
    assert row.verdict is Verdict.PASSING


def test_python_steps_keep_declared_code_outside_roots_owned_by_the_first_root(repo: Repo) -> None:
    for folder in ("api", "worker"):
        repo.write(f"{folder}/pyproject.toml", "")
        repo.write(f"{folder}/uv.lock", "")
    repo.declare_module("shared", stack="python")
    repo.write("shared/helper.py", "")
    assert gate_py.code(repo.root / "api", "python") == ["../shared/helper.py"]
    assert gate_py.code(repo.root / "worker", "python") == []


@pytest.mark.parametrize(("folder", "recipe"), [("api", "arch"), ("worker", "python-2-arch")])
def test_each_python_root_keeps_its_import_contract_step(repo: Repo, folder: str, recipe: str) -> None:
    for service in ("api", "worker"):
        repo.write(f"{service}/pyproject.toml", "[tool.importlinter]\n" if service == folder else "")
        repo.write(f"{service}/uv.lock", "")
        repo.write(f"{service}/src/app.py", "value=1\n")
    parts = render.parts(repo.root)
    assert f'"{recipe}"' in parts[".config/blueprint/base.just"]


@pytest.mark.parametrize("test_folder", ["tests", "checks"])
def test_a_second_python_roots_failing_test_fails_the_rendered_step(repo: Repo, test_folder: str) -> None:
    for folder in ("api", "worker"):
        repo.write(
            f"{folder}/pyproject.toml",
            f'[project]\nname="{folder}"\nversion="0"\n[tool.pytest.ini_options]\n'
            f'addopts="-p no:cacheprovider"\ntestpaths=["{test_folder}"]\n',
        )
        repo.write(f"{folder}/uv.lock", "version = 1\n")
        repo.write(f"{folder}/tests/test_service.py", "def test_service():\n    assert True\n")
        repo.write(f"{folder}/{test_folder}/test_contract.py", f"def test_contract():\n    assert {folder == 'api'}\n")
        (repo.root / folder / ".venv").symlink_to(Path(sys.executable).parent.parent, target_is_directory=True)
    render.write(repo.root)
    env = {
        **repo.env,
        "UV_NO_SYNC": "1",
        "UV_FROZEN": "1",
        "GATE_LEASE_ROOT": str(repo.root / ".leases"),
        "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
    }
    passed = subprocess.run(["just", "test"], cwd=repo.root, env=env, capture_output=True, text=True, check=False, timeout=60)
    assert passed.returncode == 0, passed.stdout + passed.stderr
    failed = subprocess.run(["just", "python-2-test"], cwd=repo.root, env=env, capture_output=True, text=True, check=False, timeout=60)
    assert failed.returncode != 0, failed.stdout + failed.stderr
    assert "test_contract" in failed.stdout + failed.stderr
    assert "AssertionError" in failed.stdout + failed.stderr


@pytest.mark.parametrize("service", [False, True])
def test_python_tool_configuration_does_not_create_a_gate(repo: Repo, *, service: bool) -> None:
    repo.write("pyproject.toml", "[tool.ruff]\nline-length=100\n")
    if service:
        repo.write("api/pyproject.toml", '[project]\nname="api"\nversion="0"\n')
        repo.write("api/uv.lock", "version=1\n")
        repo.write("api/src/app.py", "value=1\n")
    parts = render.parts(repo.root)
    assert ".config/blueprint/python-2.just" not in parts
    if service:
        assert "working-directory('api')" in parts[".config/blueprint/python.just"]
    else:
        assert ".config/blueprint/python.just" not in parts
