from __future__ import annotations

import json
from typing import TYPE_CHECKING

import stream_proc

from blueprint import config, initial_setup, stack_seam
from blueprint.concerns.node import starter
from blueprint.model import without_git_location

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path


HOOKS = """- repo: local
  hooks:
  - id: biome
    name: staged Node files
    entry: pnpm exec biome check --staged --error-on-warnings
    language: system
    pass_filenames: false
    stages: [pre-commit]
"""


def eligible(repo: Path) -> bool:
    manifest = repo / "package.json"
    if not manifest.is_file() or manifest.is_symlink() or any(path.name not in {".git", "package.json"} for path in sorted(repo.iterdir())):
        return False
    data = json.loads(manifest.read_text())
    expected: dict[str, object] = {
        "name": repo.name,
        "version": "1.0.0",
        "description": "",
        "main": "index.js",
        "scripts": {"test": 'echo "Error: no test specified" && exit 1'},
        "keywords": [],
        "author": "",
        "license": "ISC",
    }
    if isinstance(data, dict) and isinstance(data.get("name"), str) and data["name"]:
        expected["name"] = data["name"]
    return data in (expected, {**expected, "type": "commonjs"})


def files(repo: Path) -> dict[str, str]:
    if not eligible(repo):
        return {}
    changes = starter.files(repo, {"package.json": (repo / "package.json").read_text()})
    changes[config.STATE_FILE] = '[[module]]\npath = "."\nstack = "node"\n'
    changes[".codespellrc"] = "[codespell]\ncheck-hidden = true\n"
    changes[".gitignore"] += ".claude/worktrees/\n.worktrees/\n"
    return initial_setup.files(repo, changes, "dependency-cruiser rules in `.dependency-cruiser.cjs`", ".config/checks/.venv")


def disposable_manifest(repo: Path, changed: Mapping[str, str], env: Mapping[str, str]) -> frozenset[str]:
    if changed.get("package.json") != "??" or not eligible(repo):
        return frozenset()
    history = stream_proc.completed(
        ["git", "rev-list", "--all", "--max-count=1"],
        cwd=repo,
        env=without_git_location(env),
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    return frozenset({"package.json"}) if history.returncode == 0 and not history.stdout.strip() else frozenset()


def initial_tools() -> dict[str, str]:
    return dict.fromkeys(stack_seam.LAYOUTS["node"].setup_tools, "the initial Node gate")
