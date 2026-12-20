"""A push of only tags runs no code gate: tags carry no new code, and the gate's tag-check step demands the very tag being pushed.

The release tag is cut after its version merged to main, so `just check` (whose tag-check step wants every version on main tagged) can
never pass for the push that creates the tag: a deadlock (2026-12-20: 13 minutes lost). A tag-only push runs instead the one check that
is about the tag: it points at a commit declaring the version its name says. That check is the repo's own `tools/tag_check/tag_check.py
--tags TAG...`; a repo without it has nothing to check, and the push goes through.

The refs come from the lines git gives a pre-push hook, `<local ref> <local sha> <remote ref> <remote sha>`. Hook runners (prek) read
those lines themselves and give the hook none, only the first ref they judged new, as `PRE_COMMIT_LOCAL_BRANCH` and
`PRE_COMMIT_REMOTE_BRANCH` (measured, prek 0.6.1: git lists `refs/heads/` before `refs/tags/`, so a push with any branch names the branch).
No lines and no such variable: the push is not known to be tags only, and the gate runs.
"""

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
_CHECK_WALL = 300.0  # seconds the tag check may take: it reads local refs only


def pushed_tags(lines: str, env: Mapping[str, str]) -> list[str]:
    """The tag names a push carries when EVERY ref it pushes is a tag and none is a deletion; else [] (the code gate runs)."""
    refs = [line.split() for line in lines.splitlines() if line.strip()]
    if not refs:
        local, remote = env.get("PRE_COMMIT_LOCAL_BRANCH", ""), env.get("PRE_COMMIT_REMOTE_BRANCH", "")
        refs = [[local, env.get("PRE_COMMIT_TO_REF", "x"), remote, ""]] if local and remote else []
    if not refs or any(len(ref) < 3 or not ref[0].startswith(_TAGS) or not ref[2].startswith(_TAGS) or ref[1] == _NOTHING for ref in refs):
        return []
    return [ref[0].removeprefix(_TAGS) for ref in refs]


def check_pushed_tags(repo: Path, tags: list[str]) -> int:
    """Exit code of the repo's tag-consistency check for `tags` (0 when the repo has none)."""
    script = repo / _CHECK
    if not script.is_file():
        sys.stderr.write(f"gate: tag-only push ({', '.join(tags)}): no {_CHECK.as_posix()}, nothing to check\n")
        return 0
    sys.stderr.write(f"gate: tag-only push ({', '.join(tags)}): the code gate is not run; checking the tags\n")
    sys.stderr.flush()
    try:
        done = subprocess.run([sys.executable, "-I", str(script), "--repo", str(repo), "--tags", *tags], check=False, timeout=_CHECK_WALL)
    except subprocess.TimeoutExpired:
        sys.stderr.write("gate: the tag check timed out\n")
        return 1
    return done.returncode
