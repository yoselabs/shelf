"""Guard: refuse a LOCAL shelf source, as a commit hook and as a gate.

The shelf is consumed by git+tag so a consumer builds anywhere. A local
``{ path = ... }`` / ``editable = true`` source is legitimate ONLY as an
*uncommitted* co-development override; committing it ties the repo to one
filesystem and breaks every other checkout.

It flags a ``[tool.uv.sources]`` entry that is local (``path`` or
``editable = true``) AND references the shelf (``"shelf"`` in its ``path`` or
``git`` value). Unrelated local sibling-path deps are left alone.

**Two modes, deliberately reading different things.**

``--staged`` (default) reads the index — what *is about to* be committed. This is
the pre-commit hook's question, and it catches the mistake before it lands.

``--committed`` reads ``HEAD`` — what *has* been committed. This is ``just
guard``'s question. It exists because a hook is per-clone and can be silently
disabled by anything that claims ``core.hooksPath``, so the hook is fast
feedback and the gate is the enforcement.

Note what neither mode reads: the **working tree**. An uncommitted local override
is exactly the supported co-development workflow (``docs/consuming-the-shelf.md``
§1), so failing on it would break the thing the docs tell you to do.

Run as `blueprint gate guard` (the hook and `just guard` both call it).

Exit codes: ``0`` clean · ``1`` offenders found · ``2`` could not check (not a
git repository). A check that cannot run is never reported as a pass.
"""

from __future__ import annotations

import subprocess
import sys
import tomllib
from pathlib import Path

from blueprint.model_walk import python_folder

SHELF_MARKER = "shelf"
COULD_NOT_CHECK = 2
_GIT_TIMEOUT = 60


def _say(text: str) -> None:
    sys.stderr.write(text + "\n")


def _git(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], capture_output=True, text=True, check=False, timeout=_GIT_TIMEOUT)


def _pyproject_path() -> str:
    """The Python stack's `pyproject.toml` as a path from the git top level: `pyproject.toml`, or `backend/pyproject.toml` (ADR 0034)."""
    top = _git("rev-parse", "--show-toplevel")
    location = top.stdout.rstrip("\n")  # only git's own newline goes: a folder name may end in whitespace
    folder = python_folder(Path(location)) if top.returncode == 0 and location else None
    return "pyproject.toml" if folder in {None, "."} else f"{folder}/pyproject.toml"


def _staged_pyproject() -> str | None:
    """The pyproject.toml content as it would be committed (staged), or None."""
    result = _git("show", f":{_pyproject_path()}")
    return result.stdout if result.returncode == 0 else None


def _committed_pyproject() -> str | None:
    """The pyproject.toml content at HEAD, or None if there is nothing to read.

    None covers two legitimately-clean cases: a repo with no commits yet, and a HEAD carrying no pyproject.toml. Neither is an offense.
    """
    if _git("rev-parse", "HEAD").returncode != 0:
        return None
    result = _git("show", f"HEAD:{_pyproject_path()}")
    return result.stdout if result.returncode == 0 else None


def _is_local_shelf_source(src: object) -> bool:
    if not isinstance(src, dict):
        return False
    is_local = "path" in src or src.get("editable") is True
    references_shelf = SHELF_MARKER in str(src.get("path", "")) or SHELF_MARKER in str(src.get("git", ""))
    return is_local and references_shelf


def check(*, committed: bool) -> int:
    """The exit code of `blueprint gate guard`: 0 clean, 1 offenders, 2 could not check."""
    try:
        return _verdict(committed=committed)
    except subprocess.TimeoutExpired:
        _say(f"✖ cannot check for a local shelf source: git did not answer within {_GIT_TIMEOUT}s.")
        _say("  This is NOT a pass — the guard could not run at all.")
        return COULD_NOT_CHECK


def _verdict(*, committed: bool) -> int:
    if _git("rev-parse", "--git-dir").returncode != 0:
        _say("✖ cannot check for a local shelf source: not a git repository.")
        _say("  This is NOT a pass — the guard could not run at all.")
        return COULD_NOT_CHECK

    content = _committed_pyproject() if committed else _staged_pyproject()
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
