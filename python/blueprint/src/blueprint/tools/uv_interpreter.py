from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from typing import TYPE_CHECKING

import stream_proc

from blueprint.model_walk import python_folder, toml_table

if TYPE_CHECKING:
    from pathlib import Path

_TIMEOUT = 300.0


@dataclass(frozen=True)
class Interpreter:
    version: str
    path: str


def _declared_version(repo: Path) -> str:
    folder = python_folder(repo) or "."
    for place in dict.fromkeys((folder, ".")):
        pin = repo / place / ".python-version"
        if pin.is_file() and (words := pin.read_text(encoding="utf-8").split()):
            return words[0]
    manifest = repo / folder / "pyproject.toml"
    data = tomllib.loads(manifest.read_text(encoding="utf-8")) if manifest.is_file() else {}
    floor = re.search(r">=\s*(\d+\.\d+)", str(toml_table(data, "project").get("requires-python", "")))
    return floor[1] if floor else ""


def of_the_repo(repo: Path, refused: str) -> Interpreter:
    wanted = _declared_version(repo)
    if not wanted:
        message = f"{refused}, and the repository names no Python version"
        raise ValueError(message)
    found = stream_proc.completed(["uv", "python", "find", wanted], cwd=repo, capture_output=True, text=True, check=False, timeout=_TIMEOUT)
    if found.returncode:
        message = f"{refused}, and uv finds no Python {wanted}"
        raise ValueError(message)
    return Interpreter(f"Python {wanted}", found.stdout.strip())
