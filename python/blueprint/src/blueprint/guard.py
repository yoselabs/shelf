from __future__ import annotations

import subprocess
import sys
import tomllib
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint.model import without_git_location
from blueprint.model_walk import python_folder

if TYPE_CHECKING:
    from collections.abc import Mapping

SHELF_MARKER = "shelf"
COULD_NOT_CHECK = 2
_GIT_TIMEOUT = 60


def _say(text: str) -> None:
    sys.stderr.write(text + "\n")


def _git(env: Mapping[str, str], *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], env=env, capture_output=True, text=True, check=False, timeout=_GIT_TIMEOUT)


def _pyproject_path(env: Mapping[str, str]) -> str:
    top = _git(env, "rev-parse", "--show-toplevel")
    location = top.stdout.rstrip("\n")
    folder = python_folder(Path(location)) if top.returncode == 0 and location else None
    return "pyproject.toml" if folder in {None, "."} else f"{folder}/pyproject.toml"


def _staged_pyproject(env: Mapping[str, str]) -> str | None:
    result = _git(env, "show", f":{_pyproject_path(env)}")
    return result.stdout if result.returncode == 0 else None


def _committed_pyproject(env: Mapping[str, str]) -> str | None:
    if _git(env, "rev-parse", "HEAD").returncode != 0:
        return None
    result = _git(env, "show", f"HEAD:{_pyproject_path(env)}")
    return result.stdout if result.returncode == 0 else None


def _is_local_shelf_source(src: object) -> bool:
    if not isinstance(src, dict):
        return False
    is_local = "path" in src or src.get("editable") is True
    references_shelf = SHELF_MARKER in str(src.get("path", "")) or SHELF_MARKER in str(src.get("git", ""))
    return is_local and references_shelf


def check(*, committed: bool, env: Mapping[str, str]) -> int:
    environment = without_git_location(env)
    if "GIT_INDEX_FILE" in env:
        environment["GIT_INDEX_FILE"] = env["GIT_INDEX_FILE"]
    try:
        return _verdict(committed=committed, env=environment)
    except subprocess.TimeoutExpired:
        _say(f"✖ cannot check for a local shelf source: git did not answer within {_GIT_TIMEOUT}s.")
        _say("  This is NOT a pass — the guard could not run at all.")
        return COULD_NOT_CHECK


def _verdict(*, committed: bool, env: Mapping[str, str]) -> int:
    if _git(env, "rev-parse", "--git-dir").returncode != 0:
        _say("✖ cannot check for a local shelf source: not a git repository.")
        _say("  This is NOT a pass — the guard could not run at all.")
        return COULD_NOT_CHECK

    content = _committed_pyproject(env) if committed else _staged_pyproject(env)
    if content is None:
        return 0

    try:
        parsed = tomllib.loads(content)
    except tomllib.TOMLDecodeError as exc:
        where = "HEAD's" if committed else "the staged"
        _say(f"✖ cannot check for a local shelf source: {where} pyproject.toml is not valid TOML ({exc}).")
        _say("  This is NOT a pass — the guard could not run at all.")
        return COULD_NOT_CHECK

    sources = parsed.get("tool", {}).get("uv", {}).get("sources", {})
    offenders = [name for name, src in sources.items() if _is_local_shelf_source(src)]
    if not offenders:
        return 0

    where = "HEAD carries" if committed else "refusing to commit"
    _say(f"✖ {where} a LOCAL shelf source (uncommitted co-dev only):")
    for name in offenders:
        _say(f"    [tool.uv.sources] {name}  →  path/editable")
    if committed:
        _say("  A committed local source ties this repo to one filesystem.")
        _say("  Repoint to a git+tag pin and commit the fix.")
    else:
        _say("  Revert these to a git+tag pin before committing.")
    _say("  See the shelf's docs/consuming-the-shelf.md. (This guard is not overridable by design.)")
    return 1
