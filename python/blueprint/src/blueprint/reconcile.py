from __future__ import annotations

import difflib
import re
import subprocess
from typing import TYPE_CHECKING

from blueprint import agents_docs, gate_graph, hook_config, parts_folder, render
from blueprint.model import Context
from blueprint.profile import detect, load_state

if TYPE_CHECKING:
    from pathlib import Path

_SHOWN_LINES = 40


def _git_names(repo: Path, *argv: str) -> set[str]:
    done = subprocess.run(["git", "-C", str(repo), *argv], capture_output=True, text=True, check=False, timeout=30)
    return set(done.stdout.splitlines()) if done.returncode == 0 else set()


def _recoverable(repo: Path, names: list[str]) -> list[str]:
    tracked = _git_names(repo, "ls-files", "--", *names)
    dirty = {line[3:] for line in _git_names(repo, "status", "--porcelain", "--untracked-files=no", "--", *names)}
    return [name for name in names if name in tracked and name not in dirty]


def _justfile_name(repo: Path) -> str | None:
    return next((name for name in gate_graph.JUSTFILES if (repo / name).is_file()), None)


def _dropped(repo: Path, names: list[str]) -> list[str]:
    rendered = render.parts(repo)
    kept = {name.replace(f"{parts_folder.LEGACY}/", f"{parts_folder.FOLDER}/", 1) for name in rendered} | set(rendered)
    return [name for name in names if name.endswith(".just") and name not in kept]


def _import_edit(repo: Path, names: list[str]) -> tuple[str, str, str] | None:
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
    legacy = [*render.legacy_parts(repo), *agents_docs.legacy_docs(repo), *_unused_recipes(repo)]
    rendered = {**render.parts(repo), **agents_docs.rendered(repo)[0]} if legacy else {}
    found: dict[str, str] = {}
    for name in _recoverable(repo, legacy) if legacy else []:
        # lossy-ok: display
        old = (repo / name).read_text(encoding="utf-8", errors="replace").splitlines()
        lines = list(difflib.unified_diff(old, rendered.get(name, "").splitlines(), f"a/{name}", f"b/{name}", lineterm=""))
        hidden = len(lines) - _SHOWN_LINES
        found[name] = "\n".join(lines[:_SHOWN_LINES] + ([f"... {hidden} more line(s)"] if hidden > 0 else []))
        if imports := _import_diff(repo, [name]):
            found[name] += "\n" + imports
    return found


def _unused_recipes(repo: Path) -> list[str]:
    name = "tools/check_dockerfile_pins.py"
    path = repo / name
    if not path.is_file():
        return []
    ctx = Context(repo=repo, profile=detect(repo, load_state(repo)))
    gate = gate_graph.load(ctx)
    commands = (gate.text if gate is not None else "") + (hook_config.read(ctx) or "")
    return [] if name in commands else [name]


def remove(repo: Path, names: list[str]) -> list[str]:
    edit = _import_edit(repo, names)
    for name in names:
        (repo / name).unlink()
    if edit is not None:
        (repo / edit[0]).write_text(edit[2], encoding="utf-8")
    return names
