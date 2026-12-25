"""The hidden-files audit: every ignore that keeps a file out of the lint and type gates, each needing a written reason.

A gate is only as wide as the files it reads. A `project-excludes` glob that is too wide, a `# pyrefly: ignore-errors` or `# ruff: noqa`
header, a folder `project-includes` never names, a Biome `!folder`, a tsconfig `exclude`: each makes a file the gate passes without looking
at it (shelf beads j4qq and 66d2: the type gate skipped 312 production files, unseen). A test cannot see that.

This replaced the `blind-spots` gate step, which found them by planting a defect in a temp copy of every tracked `*.py` and running
pyrefly and ruff over the copy: ~26 s a run, rerun on any `*.py` change, for a list that moves a few times a year. This one reads the
config and one `git grep` for the headers (well under a second), and runs only in the `/blueprint` audit (row `stack.hidden-files`,
audit-only), never in `just check`. Not a twin for node either: no canary, only the config and the headers.

What it lists (the subject is what the allow file's key is matched against):
- ruff `exclude`, `extend-exclude`, `lint.exclude`, `format.exclude`: the glob; `per-file-ignores` of `ALL` (one rule is routine): the glob
- a bare `# ruff: noqa` or a `# pyrefly: ignore-errors` header: the file
- pyrefly `project-excludes`: the glob; tracked `*.py` files no `project-includes` entry reaches: `<folder>/*`, or the file at the top
- Biome `files.includes` negations (`!path`), v1 `ignore` lists; tracked files no positive `includes` entry reaches
- tsconfig `exclude`; tracked `*.ts`/`*.tsx` no `include` entry reaches; `// @ts-nocheck` and `biome-ignore-all` headers

`.config/hidden-files/allow.toml` is the justification record, each key a path, a glob or an fnmatch pattern with its reason (and optionally
`until`):

    [allow]
    "packages/a/bench/run_*.py" = "optional engines, never installed in the shared venv"

An entry with no reason, one that ran out, or one matching nothing hidden fails too, so the list never outlives the need.

Never listed: an exclusion of a python tool that reaches no Python file (documents are not code), a lock file, a tool's own config
(`biome.jsonc`, `knip.jsonc`, a dotfile config, `tsconfig*.json`) and an exclusion that
matches no tracked file (`node_modules`, a git-ignored `.dev`): none is code a gate should read. `blueprint apply` fixes the two shapes
that are real holes (`hidden_files_fix`).

Each tool reads its own exclusions (`blueprint.tools`, its `hidden`); this module asks them, then judges what they found
against the allow file.
"""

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

ALLOW_FILE = ".config/hidden-files/allow.toml"  # the consumer's own record, relative to the repo
_MORE = 8  # problems the row names before "and N more"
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


# A lock file or a tool's own config is no code a gate should read: never listed (D2c).
_LOCK = re.compile(r"(?:[-.]lock\.(?:json|ya?ml|toml)|\.lockb?)$")
_TOOL_CONFIG = re.compile(r"(?:biome|knip|package|tsconfig[\w.-]*)\.jsonc?$|\.config\.")


def _not_code(subject: str) -> bool:
    """A subject naming one file that is a lock file, a dotfile config or a tool's config."""
    name = PurePosixPath(subject).name
    return name.startswith(".") or _LOCK.search(name) is not None or _TOOL_CONFIG.search(name) is not None


def _worth_listing(hider: Hider, files: set[str]) -> bool:
    """False for an exclusion that matches no tracked file (`node_modules`, a git-ignored `.dev`) and for a lock file or tool config."""
    if hider.subject in files:
        return not _not_code(hider.subject)
    return any(reaches(hider.subject, f) for f in files)


def found(repo: Path) -> list[Hider]:
    """Everything that hides a file from the repo's lint and type gates, in a stable order.

    Only what hides a tracked (or would-be tracked) code file: an exclusion matching none, a lock file and a tool's config are left out.
    """
    files = set(files_under(repo, ".", ("",)))
    # What the interpreter would load: a python tool's exclusion of documents or config hides no code.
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
    """The hiders no allow entry names: what the row asks a reason for."""
    allow = as_table(read_toml(repo / ALLOW_FILE).get("allow"))
    return [h for h in found(repo) if not any(allowed(key, h.subject) for key in allow)]


def problems(repo: Path, today: date) -> list[str]:
    """The lines to print: hiders with no reason, entries with no reason, entries matching nothing hidden, and entries that ran out."""
    try:
        allow = as_table(read_toml(repo / ALLOW_FILE).get("allow"))
        hiders = found(repo)
    except ValueError as exc:
        return [f"{exc}; fix the file, the audit cannot judge what is hidden"]
    out = [f"{h.subject}: {h.kind}; write its reason in {ALLOW_FILE}, or remove the ignore" for h in unreasoned(repo)]
    for key, entry in sorted(allow.items()):
        record = Shape.ALLOW.parse(entry, subject=key)
        reason = record.reason
        if not reason.strip():
            out.append(f"{ALLOW_FILE}: {key} has no reason; every entry needs a one-line reason")
        elif not any(allowed(key, h.subject) for h in hiders):
            out.append(f"{ALLOW_FILE}: {key} no longer hides anything; delete its entry ({reason})")
        elif (late := record.lapsed(today)) is not None:
            out.append(f"{ALLOW_FILE}: {key} {late}; close the gap, or extend `until` with the reason it still stands")
    return out


def summary(lines: list[str]) -> str:
    """The first problems, then how many more."""
    shown = "; ".join(lines[:_MORE])
    return shown + (f"; and {len(lines) - _MORE} more" if len(lines) > _MORE else "")
