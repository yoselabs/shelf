from __future__ import annotations

import re
import tomllib
from typing import TYPE_CHECKING

from blueprint.model_walk import as_list, toml_table
from blueprint.names import canonical_name
from blueprint.stacks.node.tools import node_commands
from blueprint.tools import uv

if TYPE_CHECKING:
    from pathlib import Path

FOLDER = ".config/checks"
FOLDERS = (FOLDER, "checks")
LABEL = "the blueprint pin project"


def owns(repo: Path, folder: str) -> bool:
    path = repo / folder / "pyproject.toml"
    if folder not in FOLDERS or not path.is_file():
        return False
    data = tomllib.loads(path.read_text())
    groups = toml_table(data, "dependency-groups")
    requirements = [*as_list(toml_table(data, "project").get("dependencies")), *(v for deps in groups.values() for v in as_list(deps))]
    return any(canonical_name(re.split(r"[\[<>=!~; @]", str(dep), maxsplit=1)[0]) == "blueprint" for dep in requirements)


def existing(repo: Path) -> str | None:
    return next((folder for folder in FOLDERS if owns(repo, folder)), None)


def plan(repo: Path, stacks: tuple[str, ...]) -> list[str]:
    if node_commands.LANGUAGE in stacks and not {"python-uv", "python"} & set(stacks) and not existing(repo):
        return [f"{LABEL} ({FOLDER}/{uv.PROJECT})"]
    return []


def text(url: str, tag: str) -> str:
    sources = "".join(
        f'{name} = {{ git = "{url}", subdirectory = "python/{name}", tag = "{tag}" }}\n' for name in ("blueprint", "gate-runner")
    )
    return (
        '[project]\nname = "repo-checks"\nversion = "0"\nrequires-python = ">=3.12"\n\n'
        '[dependency-groups]\ndev = ["blueprint", "gate-runner"]\n\n'
        "[tool.uv]\npackage = false\n\n[tool.uv.sources]\n" + sources
    )


def manifests(repo: Path) -> list[Path]:
    path = repo / FOLDER / "pyproject.toml"
    return [path] if path.is_file() else []


def targets(repo: Path, steps: list[str]) -> list[str]:
    if not any(step.startswith(LABEL) for step in steps):
        return []
    name = f"{FOLDER}/pyproject.toml"
    if (repo / name).exists():
        message = f"cannot create pin project: {name} already exists"
        raise ValueError(message)
    return [name]


def write(repo: Path, steps: list[str], url: str, tag: str) -> list[str]:
    names = targets(repo, steps)
    for name in names:
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text(url, tag), encoding="utf-8")
    return names
