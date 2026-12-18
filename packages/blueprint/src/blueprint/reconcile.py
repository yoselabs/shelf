"""Legacy rendered parts a plan reconciles itself: delete the part, then render it (shelf-nbmm.141).

A part with no header and no known former body cannot be told from an edit, so a plain render refuses it. The owner's digest can
approve the one fix there is: remove it and render. Git must hold the file at HEAD, unchanged: that copy is the way back to any
custom recipe in it. A part git does not hold stays blocked, with the step to take.
"""

from __future__ import annotations

import difflib
import subprocess
from typing import TYPE_CHECKING

from blueprint import agents_docs, render

if TYPE_CHECKING:
    from pathlib import Path

_SHOWN_LINES = 40  # a legacy base is hundreds of lines; the plan names the file and shows its start


def _git_names(repo: Path, *argv: str) -> set[str]:
    done = subprocess.run(["git", "-C", str(repo), *argv], capture_output=True, text=True, check=False, timeout=30)
    return set(done.stdout.splitlines()) if done.returncode == 0 else set()


def _recoverable(repo: Path, names: list[str]) -> list[str]:
    """The `names` git tracks and has no uncommitted change in."""
    tracked = _git_names(repo, "ls-files", "--", *names)
    dirty = {line[3:] for line in _git_names(repo, "status", "--porcelain", "--untracked-files=no", "--", *names)}
    return [name for name in names if name in tracked and name not in dirty]


def candidates(repo: Path) -> dict[str, str]:
    """Each legacy part this plan may reconcile, with the diff from what is there to what renders."""
    try:
        legacy = [*render.legacy_parts(repo), *agents_docs.legacy_docs(repo)]
        rendered = {**render.parts(repo), **agents_docs.rendered(repo)[0]} if legacy else {}
    except ModuleNotFoundError:
        return {}
    found: dict[str, str] = {}
    for name in _recoverable(repo, legacy) if legacy else []:
        # lossy-ok: display: the plan only shows this text; apply deletes the file, git HEAD keeps the bytes
        old = (repo / name).read_text(encoding="utf-8", errors="replace").splitlines()
        lines = list(difflib.unified_diff(old, rendered.get(name, "").splitlines(), f"a/{name}", f"b/{name}", lineterm=""))
        hidden = len(lines) - _SHOWN_LINES
        found[name] = "\n".join(lines[:_SHOWN_LINES] + ([f"... {hidden} more line(s)"] if hidden > 0 else []))
    return found


def remove(repo: Path, names: list[str]) -> list[str]:
    """Delete the legacy parts the plan named, so the render that follows writes them fresh; the names removed."""
    for name in names:
        (repo / name).unlink()
    return names
