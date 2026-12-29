from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping

__all__ = ["check_pushed_tags", "pushed_tags"]

_TAGS = "refs/tags/"
_NOTHING = "0" * 40
_CHECK = Path("tools") / "tag_check" / "tag_check.py"
_CHECK_WALL = 300.0


def pushed_tags(lines: str, env: Mapping[str, str]) -> list[str]:
    refs = [line.split() for line in lines.splitlines() if line.strip()]
    if not refs:
        local, remote = env.get("PRE_COMMIT_LOCAL_BRANCH", ""), env.get("PRE_COMMIT_REMOTE_BRANCH", "")
        refs = [[local, env.get("PRE_COMMIT_TO_REF", "x"), remote, ""]] if local and remote else []
    if not refs or any(len(ref) < 3 or not ref[0].startswith(_TAGS) or not ref[2].startswith(_TAGS) or ref[1] == _NOTHING for ref in refs):
        return []
    return [ref[0].removeprefix(_TAGS) for ref in refs]


def check_pushed_tags(repo: Path, tags: list[str]) -> int:
    scripts = [path for path in (repo / _CHECK, *sorted(repo.glob(f"*/{_CHECK.as_posix()}"))) if path.is_file()]
    if not scripts:
        sys.stderr.write(f"gate: tag-only push ({', '.join(tags)}): no {_CHECK.as_posix()}, nothing to check\n")
        return 0
    if len(scripts) != 1:
        sys.stderr.write(f"gate: ambiguous tag checkers: {', '.join(str(p.relative_to(repo)) for p in scripts)}\n")
        return 1
    script = scripts[0]
    sys.stderr.write(f"gate: tag-only push ({', '.join(tags)}): the code gate is not run; checking the tags\n")
    sys.stderr.flush()
    try:
        done = subprocess.run([sys.executable, "-I", str(script), "--repo", str(repo), "--tags", *tags], check=False, timeout=_CHECK_WALL)
    except subprocess.TimeoutExpired:
        sys.stderr.write("gate: the tag check timed out\n")
        return 1
    return done.returncode
