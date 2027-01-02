from __future__ import annotations

import posixpath
import re
import subprocess
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from blueprint import gate_py, sample_data, stack_descriptions
from blueprint.config_at import GIT_TIMEOUT, as_table, files_under, grep, norm, reaches, read_toml
from blueprint.exemption import Shape
from blueprint.model_walk import python_folder, walk
from blueprint.profile import load_state
from blueprint.projects import fixture_roots
from blueprint.stacks.node import node_build_outputs, typescript_programs
from blueprint.stacks.node.tools.typescript_config import SUFFIXES
from blueprint.tools import At, Hider, Tool, serving
from blueprint.tools import pyrefly as pyrefly_tool
from blueprint.tools import ruff as ruff_tool

if TYPE_CHECKING:
    from datetime import date
    from pathlib import Path

__all__ = ["ALLOW_FILE", "Hider", "allowed", "found", "problems", "reaches", "summary", "unreasoned"]

ALLOW_FILE = ".config/hidden-files/allow.toml"
_MORE = 8
_PYTHON_CODE = (".py", ".pyi", ".pyw", ".ipynb")
_NODE_CODE = (".ts", ".tsx", ".js", ".mjs")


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
    return out + [Hider("file header ignores every error", p) for p in grep(repo, pattern, folder, _NODE_CODE)]


_LOCK = re.compile(r"(?:[-.]lock\.(?:json|ya?ml|toml)|\.lockb?)$")
_TOOL_CONFIG = re.compile(r"(?:biome|components|knip|package|tsconfig[\w.-]*)\.jsonc?$|\.config\.")


def _not_code(subject: str) -> bool:
    name = PurePosixPath(subject).name
    return name.startswith(".") or _LOCK.search(name) is not None or _TOOL_CONFIG.search(name) is not None


def _worth_listing(hider: Hider, files: set[str]) -> bool:
    if hider.subject in files:
        return not _not_code(hider.subject)
    return any(reaches(hider.subject, f) for f in files)


def _proved_outputs(repo: Path) -> tuple[str, ...]:
    return tuple(norm(p) for p in (*node_build_outputs.proved(repo), *(p for g in gate_py.generated(repo) for p in g.outputs)))


def _under_output(subject: str, outputs: tuple[str, ...]) -> bool:
    path = norm(subject)
    return any(path == output or path.startswith(f"{output}/") for output in outputs)


def _tracker_owned(subject: str) -> bool:
    return ".beads" in PurePosixPath(posixpath.normpath(subject)).parts


def redundant(repo: Path) -> frozenset[str]:
    allow = as_table(read_toml(repo / ALLOW_FILE).get("allow"))
    if not allow:
        return frozenset()
    outputs = _proved_outputs(repo)
    roots = fixture_roots(repo)
    files = files_under(repo, ".", ("",))
    out = set()
    for key in allow:
        covered = [f for f in files if reaches(key, f) or allowed(key, f)]
        derived = _under_output(key, outputs) or (
            bool(covered) and all(_under_output(f, outputs) or sample_data.position(f, roots) is not None for f in covered)
        )
        if _tracker_owned(key) or derived or (covered == [key] and _not_code(key)):
            out.add(key)
    return frozenset(out)


def found(repo: Path) -> list[Hider]:
    outputs = _proved_outputs(repo)
    roots = fixture_roots(repo)
    files = {f for f in files_under(repo, ".", ("",)) if not _under_output(f, outputs) and sample_data.position(f, roots) is None}
    python = {f for f in files if f.endswith(_PYTHON_CODE)}
    folders = [part.folder for part in stack_descriptions.parts(repo, "node")]
    seen: set[tuple[str, str]] = set()
    out: list[Hider] = []
    try:
        typed = typescript_programs.checked(repo)
        suffixes_by_folder = {folder: typescript_programs.source_suffixes(repo, folder) for folder in folders}
    except (ValueError, OSError):
        typed = set[str]()
        suffixes_by_folder = dict.fromkeys(folders, SUFFIXES)
    hiders = [(h, python, SUFFIXES) for h in _python(repo)] + [
        (h, files, suffixes_by_folder[folder] if h.kind.startswith("tsconfig") else SUFFIXES)
        for folder in folders
        for h in _node(repo, folder)
    ]
    for hider, code, suffixes in hiders:
        if _tracker_owned(hider.subject):
            continue
        if hider.kind.startswith("tsconfig"):
            sources = {path for path in code if path.endswith(suffixes) and reaches(hider.subject, path)}
            if sources and sources.issubset(typed):
                continue
        if (hider.kind, hider.subject) not in seen and _worth_listing(hider, code):
            seen.add((hider.kind, hider.subject))
            out.append(hider)
    return out


@dataclass(frozen=True)
class _HiddenScan:
    hiders: tuple[Hider, ...]
    redundant: frozenset[str]
    unused: frozenset[str]
    error: str


def _hidden_listing_trusted(repo: Path) -> bool:
    state = load_state(repo)
    if state.problems or any(not (repo / m.path).is_dir() for m in state.modules):
        return False
    configs = (*ruff_tool.CONFIG_FILES, pyrefly_tool.FILE)
    if python_folder(repo) is None and (walk(repo, gate_py.manifest(repo).name, 2) or any((repo / name).is_file() for name in configs)):
        return False
    commands = (
        ("ls-files", "-z", "--cached", "--others", "--exclude-standard"),
        ("grep", "-z", "-l", "--untracked", "-E", "^$", "--", *(f"*{s}" for s in (_PYTHON_CODE[0], *_NODE_CODE))),
    )
    return all(
        subprocess.run(["git", *args], cwd=repo, capture_output=True, check=False, timeout=GIT_TIMEOUT).returncode
        in ({0, 1} if args[0] == "grep" else {0})
        for args in commands
    )


def _allow_scan(repo: Path, allow: dict[str, object], hiders: tuple[Hider, ...]) -> _HiddenScan:
    if not allow or not _hidden_listing_trusted(repo):
        return _HiddenScan(hiders, frozenset(), frozenset(), "")
    unused = frozenset(key for key in allow if not any(allowed(key, h.subject) for h in hiders))
    return _HiddenScan(hiders, redundant(repo), unused, "")


def scan(repo: Path) -> _HiddenScan:
    try:
        allow = as_table(read_toml(repo / ALLOW_FILE).get("allow"))
        hiders = tuple(found(repo))
        return _allow_scan(repo, allow, hiders)
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        return _HiddenScan((), frozenset(), frozenset(), f"{exc}; fix the scan, the audit cannot judge what is hidden")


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
    observed = scan(repo)
    if observed.error:
        return [observed.error], 0
    try:
        allow = as_table(read_toml(repo / ALLOW_FILE).get("allow"))
    except ValueError as exc:
        return [f"{exc}; fix the file, the audit cannot judge what is hidden"], 0
    hiders = list(observed.hiders)
    missing = _with_no_reason(hiders, allow)
    out = [f"{h.subject}: {h.kind}; use `blueprint exception add allow <path> --reason <why>`, or remove the ignore" for h in missing]
    for key, entry in sorted(allow.items()):
        if key in observed.redundant:
            continue
        record = Shape.ALLOW.parse(entry, subject=key)
        reason = record.reason
        if not reason.strip():
            out.append(
                f"{ALLOW_FILE}: {key} has no reason; replace it with `blueprint exception no <id>` and `blueprint exception add allow`"
            )
        elif not any(allowed(key, h.subject) for h in hiders):
            action = "blueprint apply deletes its entry" if key in observed.unused else "blueprint exception no <id> removes its entry"
            out.append(f"{ALLOW_FILE}: {key} no longer hides anything; {action} ({reason})")
        elif (late := record.lapsed(today)) is not None:
            out.append(
                f"{ALLOW_FILE}: {key} {late}; close the gap, or replace it with "
                "`blueprint exception no <id>` and `blueprint exception add allow --until <date> --reason <why>`"
            )
    return out, len(hiders)


def summary(lines: list[str]) -> str:
    shown = "; ".join(lines[:_MORE])
    return shown + (f"; and {len(lines) - _MORE} more" if len(lines) > _MORE else "")
