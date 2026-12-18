"""The two-codebase layout (backend/ + frontend/, images, workflows) renders, resolves in just, and passes every just row (shelf-sxo1).

a repo using it fails these rows today for one reason: its `.config/blueprint/*.just` were rendered by blueprint 0.27 (flat `ui-*`, shebang
recipes, no `set minimum-version`). This fixture is what a fresh `blueprint gate render` writes for that layout; if it passes, every
finding on such a consumer that comes from an old render is the consumer's to re-render, not the row's to fix.
"""

from __future__ import annotations

import shutil
import subprocess
from typing import TYPE_CHECKING

import pytest
from blueprint import render
from blueprint.model import Verdict
from blueprint.runner import run_audit

if TYPE_CHECKING:
    from blueprint.testing import Repo

needs_just = pytest.mark.skipif(shutil.which("just") is None, reason="just is not installed")
ROWS = (
    "gate.just-minimum-version",
    "gate.just-quoting",
    "gate.just-comment-paths",
    "gate.just-script",
    "gate.just-arg",
    "gate.just-fmt",
    "gate.module-declared",
    "gate.module-snippets",
    "gate.recipe-shadowing",
)


def _two_codebase(repo: Repo) -> None:
    repo.write("backend/pyproject.toml", '[project]\nname = "a"\nversion = "0"\nrequires-python = ">=3.12"\n')
    repo.write("backend/uv.lock", "version = 1\n")
    repo.write("frontend/package.json", '{"name":"web","scripts":{"test":"vitest run"},"devDependencies":{"vitest":"1"}}')
    repo.write("frontend/pnpm-lock.yaml", "")
    repo.write("frontend/tsconfig.json", "{}")
    repo.declare_module("backend", stack="python")
    repo.declare_module("frontend", stack="node")
    repo.write("justfile", "import '.config/blueprint/base.just'\n")
    repo.write("backend/mod.just", "import '../.config/blueprint/modules/backend.just'\n")
    repo.write("frontend/mod.just", "import '../.config/blueprint/modules/frontend.just'\n")
    repo.write("deploy/Dockerfile", "FROM python:3.12-slim@sha256:" + "a" * 64 + "\n")
    repo.write("deploy/compose.yml", "services:\n  db:\n    image: postgres:17\n")
    repo.write(".github/workflows/ci.yml", "name: ci\non: push\njobs: {}\n")
    render.write(repo.root)


@needs_just
def test_the_two_codebase_layout_resolves_in_just_and_its_check_dry_runs(repo: Repo) -> None:
    _two_codebase(repo)
    listed = subprocess.run(["just", "--list", "--list-submodules"], cwd=repo.root, capture_output=True, text=True, check=False)
    assert listed.returncode == 0, listed.stderr
    assert "frontend" in listed.stdout
    dry = subprocess.run(["just", "--dry-run", "check"], cwd=repo.root, capture_output=True, text=True, check=False)
    assert dry.returncode == 0, dry.stderr


@needs_just
def test_a_fresh_render_of_the_two_codebase_layout_passes_every_just_row(repo: Repo) -> None:
    _two_codebase(repo)
    rows = {r.id: r for r in run_audit(repo.root, concern="gate", env=repo.env).rows}
    failing = {
        row: f"{rows[row].verdict.value}: {rows[row].evidence}" for row in ROWS if row in rows and rows[row].verdict is Verdict.FAILING
    }
    assert not failing, failing
