from __future__ import annotations

import re
from fnmatch import fnmatchcase
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from blueprint.config_at import as_table, files_under, grep, reaches, read_toml
from blueprint.exemption import Shape
from blueprint.model_walk import python_folder
from blueprint.profile import load_state
from blueprint.tools import At, Hider, Tool, serving

if TYPE_CHECKING:
    from datetime import date
    from pathlib import Path

__all__ = ["ALLOW_FILE", "Hider", "allowed", "found", "problems", "reaches", "summary", "unreasoned"]

ALLOW_FILE = ".config/hidden-files/allow.toml"
_MORE = 8
_PYTHON_CODE = (".py", ".pyi", ".pyw", ".ipynb")


def _header_of(tools: list[Tool]) -> str:
    return "|".join(t.header for t in tools)


def _python(repo: Path) -> list[Hider]:
    folder = python_folder(repo)
    if folder is None:
        return []
    tool = as_table(read_toml(repo / folder / "pyproject.toml").get("tool"))
    out = [h for t in serving("python") for h in t.hidden(At(repo, folder, tool))]
    return out + [
        Hider("file header ignores every error", p)
        for p in grep(repo, f"^[[:space:]]*#[[:space:]]*({_header_of(serving('python'))})", ".", (".py",))
    ]


def _node(repo: Path, folder: str) -> list[Hider]:
    at = At(repo, folder, {})
    out = [h for t in serving("node") for h in t.hidden(at)]
    pattern = f"^[[:space:]]*(//|/\\*)[[:space:]]*({_header_of(serving('node'))})"
    return out + [Hider("file header ignores every error", p) for p in grep(repo, pattern, folder, (".ts", ".tsx", ".js", ".mjs"))]


_LOCK = re.compile(r"(?:[-.]lock\.(?:json|ya?ml|toml)|\.lockb?)$")
_TOOL_CONFIG = re.compile(r"(?:biome|knip|package|tsconfig[\w.-]*)\.jsonc?$|\.config\.")


def _not_code(subject: str) -> bool:
    name = PurePosixPath(subject).name
    return name.startswith(".") or _LOCK.search(name) is not None or _TOOL_CONFIG.search(name) is not None


def _worth_listing(hider: Hider, files: set[str]) -> bool:
    if hider.subject in files:
        return not _not_code(hider.subject)
    return any(reaches(hider.subject, f) for f in files)


def found(repo: Path) -> list[Hider]:
    files = set(files_under(repo, ".", ("",)))
    python = {f for f in files if f.endswith(_PYTHON_CODE)}
    folders = sorted({m.path for m in load_state(repo).modules if m.stack == "node"})
    seen: set[tuple[str, str]] = set()
    out: list[Hider] = []
    hiders = [(h, python) for h in _python(repo)] + [(h, files) for folder in folders for h in _node(repo, folder)]
    for hider, code in hiders:
        if (hider.kind, hider.subject) not in seen and _worth_listing(hider, code):
            seen.add((hider.kind, hider.subject))
            out.append(hider)
    return out


def allowed(key: str, subject: str) -> bool:
    return key == subject or fnmatchcase(subject, key)


def unreasoned(repo: Path) -> list[Hider]:
    allow = as_table(read_toml(repo / ALLOW_FILE).get("allow"))
    return _with_no_reason(found(repo), allow)


def _with_no_reason(hiders: list[Hider], allow: dict[str, object]) -> list[Hider]:
    return [h for h in hiders if not any(allowed(key, h.subject) for key in allow)]


def problems(repo: Path, today: date) -> list[str]:
    return judged(repo, today)[0]


def judged(repo: Path, today: date) -> tuple[list[str], int]:
    try:
        allow = as_table(read_toml(repo / ALLOW_FILE).get("allow"))
        hiders = found(repo)
    except ValueError as exc:
        return [f"{exc}; fix the file, the audit cannot judge what is hidden"], 0
    missing = _with_no_reason(hiders, allow)
    out = [f"{h.subject}: {h.kind}; write its reason in {ALLOW_FILE}, or remove the ignore" for h in missing]
    for key, entry in sorted(allow.items()):
        record = Shape.ALLOW.parse(entry, subject=key)
        reason = record.reason
        if not reason.strip():
            out.append(f"{ALLOW_FILE}: {key} has no reason; every entry needs a one-line reason")
        elif not any(allowed(key, h.subject) for h in hiders):
            out.append(f"{ALLOW_FILE}: {key} no longer hides anything; delete its entry ({reason})")
        elif (late := record.lapsed(today)) is not None:
            out.append(f"{ALLOW_FILE}: {key} {late}; close the gap, or extend `until` with the reason it still stands")
    return out, len(hiders)


def summary(lines: list[str]) -> str:
    shown = "; ".join(lines[:_MORE])
    return shown + (f"; and {len(lines) - _MORE} more" if len(lines) > _MORE else "")
