"""Legacy rendered parts a plan reconciles itself: delete the part, then render it (shelf-nbmm.141).

A part with no header and no known former body cannot be told from an edit, so a plain render refuses it. The owner's digest can
approve the one fix there is: remove it and render. Git must hold the file at HEAD, unchanged: that copy is the way back to any
custom recipe in it. A part git does not hold stays blocked, with the step to take.
"""

from __future__ import annotations

import difflib
import re
import subprocess
from typing import TYPE_CHECKING

from blueprint import agents_docs, gate_graph, parts_folder, render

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


def _justfile_name(repo: Path) -> str | None:
    return next((name for name in gate_graph.JUSTFILES if (repo / name).is_file()), None)


def _dropped(repo: Path, names: list[str]) -> list[str]:
    """The `.just` parts among `names` that no render writes back: a repo import of one would dangle once the part is deleted."""
    try:
        rendered = render.parts(repo)
    except ModuleNotFoundError:
        return []
    kept = {name.replace(f"{parts_folder.LEGACY}/", f"{parts_folder.FOLDER}/", 1) for name in rendered} | set(rendered)
    return [name for name in names if name.endswith(".just") and name not in kept]


def _import_edit(repo: Path, names: list[str]) -> tuple[str, str, str] | None:
    """The repo justfile, its text, and that text without the `import` lines of the parts no render writes back."""
    justfile = _justfile_name(repo)
    if justfile is None:
        return None
    old = (repo / justfile).read_text(encoding="utf-8")
    new = old
    for name in _dropped(repo, names):
        new = re.sub(rf"(?m)^import\??\s+(['\"]){re.escape(name)}\1[ \t]*\n?", "", new)
    return (justfile, old, new) if new != old else None


def _import_diff(repo: Path, names: list[str]) -> str:
    edit = _import_edit(repo, names)
    if edit is None:
        return ""
    justfile, old, new = edit
    return "\n".join(difflib.unified_diff(old.splitlines(), new.splitlines(), f"a/{justfile}", f"b/{justfile}", lineterm=""))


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
        if imports := _import_diff(repo, [name]):  # the repo's own justfile must stop importing a part that is gone
            found[name] += "\n" + imports
    return found


def remove(repo: Path, names: list[str]) -> list[str]:
    """Delete the legacy parts the plan named, so the render that follows writes them fresh, and drop the repo justfile's import of any
    that is not rendered back; the names removed."""
    edit = _import_edit(repo, names)
    for name in names:
        (repo / name).unlink()
    if edit is not None:
        (repo / edit[0]).write_text(edit[2], encoding="utf-8")
    return names
