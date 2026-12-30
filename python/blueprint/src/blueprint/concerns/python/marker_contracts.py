from __future__ import annotations

import os
import re
import shutil
import sys
import tempfile
import tomllib
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING

import stream_proc

from blueprint.concerns.python import python_layout
from blueprint.model import Context
from blueprint.profile import detect, load_state
from blueprint.tools import importlinter

if TYPE_CHECKING:
    from collections.abc import Mapping
    from datetime import date

_TIMEOUT = 1800.0
_CONFIGS = ("pyproject.toml", "setup.cfg", importlinter.FILE)
_BROKEN = re.compile(r"^(.+?) BROKEN\b", re.MULTILINE)
_RAN = re.compile(r"^Contracts: \d+ kept", re.MULTILINE)
_LINT = "from importlinter.cli import lint_imports_command as run; run()"


def _interpreter(repo: Path, folder: PurePosixPath) -> str:
    for above in (folder, *folder.parents):
        scripts = repo / above / ".venv" / "bin"
        if (scripts / "lint-imports").is_file():
            return str(scripts / "python")
    return sys.executable


def _broken(python: str, project: Path, env: Mapping[str, str]) -> tuple[set[str], str]:
    path = os.pathsep.join((str(project / "src"), str(project)))
    plain = {key: value for key, value in env.items() if key != "FORCE_COLOR"}
    done = stream_proc.completed(
        [python, "-c", _LINT, "--no-cache"],
        cwd=project,
        env={**plain, "PYTHONPATH": path, "NO_COLOR": "1", "COLUMNS": "1000"},
        capture_output=True,
        text=True,
        check=False,
        timeout=_TIMEOUT,
    )
    if _RAN.search(done.stdout):
        return set(_BROKEN.findall(done.stdout)), ""
    said = (done.stdout + done.stderr).strip().splitlines()
    return set(), said[-1] if said else f"exit {done.returncode}"


def _configured(copy: Path, folder: PurePosixPath) -> bool:
    def read(name: str) -> str | None:
        path = copy / name
        return path.read_text(encoding="utf-8") if path.is_file() else None

    def toml(name: str) -> dict[str, object]:
        return tomllib.loads(read(name) or "")

    prefix = "" if str(folder) == "." else f"{folder}/"
    found = importlinter.read_config(read, toml, prefix)
    return bool(found and found.contracts)


def _exposed(python: str, project: Path, env: Mapping[str, str], added: list[Path], new: set[str]) -> dict[str, list[Path]]:
    exposed: dict[str, list[Path]] = {name: [] for name in new}
    for marker in added:
        marker.unlink()
        still, error = _broken(python, project, env)
        marker.touch()
        for name in new - still if not error else ():
            exposed[name].append(marker)
    return {name: found or added for name, found in exposed.items()}


def marker_breaks(repo: Path, today: date, env: Mapping[str, str]) -> list[str]:
    context = Context(repo=repo, profile=detect(repo, load_state(repo, today)), env=dict(env))
    bare = python_layout.bare_folders(context)[1]
    listing = context.listing()
    if not bare or listing is None:
        return []
    with tempfile.TemporaryDirectory(prefix="blueprint-markers-") as tmp:
        copy = Path(tmp).resolve()
        _copied(repo, listing.visible, copy)
        projects = sorted({PurePosixPath(f).parent for f in listing.visible if PurePosixPath(f).name in _CONFIGS})
        return [line for folder in projects for line in _folder_breaks(repo, copy, folder, bare, env)]


def _copied(repo: Path, files: tuple[str, ...] | list[str], copy: Path) -> None:
    for rel in files:
        if (repo / rel).is_file() and (rel.endswith(".py") or PurePosixPath(rel).name in _CONFIGS):
            (copy / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(repo / rel, copy / rel)


def _unchecked(folder: PurePosixPath, error: str) -> str:
    return f"adopt: import contracts in {folder} were not checked against the new package markers: {error}"


def _folder_breaks(repo: Path, copy: Path, folder: PurePosixPath, bare: list[str], env: Mapping[str, str]) -> list[str]:
    markers = [copy / f / "__init__.py" for f in bare if PurePosixPath(f).is_relative_to(folder)]
    if not markers or not _configured(copy, folder):
        return []
    python = _interpreter(repo, folder)
    project = copy / folder
    before, error = _broken(python, project, env)
    if error:
        return [_unchecked(folder, error)]
    for marker in markers:
        marker.touch()
    after, error = _broken(python, project, env)
    if error:
        return [_unchecked(folder, error)]
    said = []
    for name, found in sorted(_exposed(python, project, env, markers, after - before).items()):
        files = ", ".join(marker.relative_to(copy).as_posix() for marker in found)
        said.append(f"adopt: adding {files} newly breaks import contract `{name}`; fix the import it exposes")
    for marker in markers:
        marker.unlink(missing_ok=True)
    return said
