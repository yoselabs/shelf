from __future__ import annotations

import subprocess
import sys
from typing import TYPE_CHECKING

import pytest
from python.blueprint.tests.apply_plan_support import fake_the_cli_tools

if TYPE_CHECKING:
    from blueprint.testing import Repo


@pytest.mark.parametrize("stack", ["node", "python"])
def test_plan_text_is_identical_across_hash_seeds(repo: Repo, monkeypatch: pytest.MonkeyPatch, stack: str) -> None:
    fake_the_cli_tools(repo, monkeypatch)
    repo.declare_module(".", stack)
    if stack == "node":
        repo.write("package.json", '{"name":"app","scripts":{"test":"vitest run --coverage"}}')
        repo.write("pnpm-lock.yaml", "lockfileVersion: '9.0'\n")
        repo.write("vitest.config.ts", "export default { test: { coverage: {} } };\n")
        repo.write(".config/rule-floor.json", "{}\n")
        for name in ("alpha", "bravo", "charlie", "delta", "echo"):
            repo.write(f"src/{name}.ts", "export const value = process.env.VALUE;\n")
    else:
        repo.write(
            "pyproject.toml",
            '[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n'
            '[tool.ruff.lint]\nselect = ["F"]\n[tool.pyrefly.errors]\nexplicit-any = "ignore"\n',
        )
        repo.write("uv.lock", "version = 1\n")
        for name in ("alpha", "bravo", "charlie", "delta", "echo"):
            repo.write(f"src/{name}.py", "# Read the value\nimport os\nvalue = os.environ['VALUE']\n")
    outputs = []
    for seed in ("1", "2"):
        done = subprocess.run(
            [sys.executable, "-m", "blueprint", "--repo", str(repo.root)],
            cwd=repo.root,
            env={**repo.env, "PYTHONHASHSEED": seed},
            capture_output=True,
            text=True,
            check=False,
            timeout=120,
        )
        assert done.returncode in {0, 1}, done.stderr
        assert "Plan:" in done.stdout
        assert "would write:" in done.stdout
        assert "Digest:" in done.stdout
        if stack == "node":
            assert "node-env-outside-settings: src/" in done.stdout
            assert "node-coverage-all-sources: src/" in done.stdout
        else:
            assert "stack.python-uv.ruff-rules-kept" in done.stdout, done.stdout
            assert "stack.python-uv.pyrefly-errors" in done.stdout, done.stdout
        outputs.append(done.stdout)
    assert outputs[0] == outputs[1]
