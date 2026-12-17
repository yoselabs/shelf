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

Each tool reads its own exclusions (`hidden_ruff`, `hidden_pyrefly`, `hidden_biome`, `hidden_tsconfig`); this module asks them, then judges
what they found against the allow file.
"""

from __future__ import annotations

from fnmatch import fnmatchcase
from typing import TYPE_CHECKING

from blueprint import hidden_biome, hidden_pyrefly, hidden_ruff, hidden_tsconfig
from blueprint.exemption import lapsed, reason_of
from blueprint.hidden_common import Hider, as_table, grep, reaches, read_toml
from blueprint.model import python_folder
from blueprint.profile import load_state

if TYPE_CHECKING:
    from datetime import date
    from pathlib import Path

__all__ = ["ALLOW_FILE", "Hider", "allowed", "found", "problems", "reaches", "summary"]

ALLOW_FILE = ".config/hidden-files/allow.toml"  # the consumer's own record, relative to the repo
_PY_HEADER = f"^[[:space:]]*#[[:space:]]*({hidden_ruff.HEADER}|{hidden_pyrefly.HEADER})"
_TS_HEADER = f"^[[:space:]]*(//|/\\*)[[:space:]]*({hidden_tsconfig.HEADER}|{hidden_biome.HEADER})"
_MORE = 8  # problems the row names before "and N more"


def _python(repo: Path) -> list[Hider]:
    folder = python_folder(repo)
    if folder is None:
        return []
    tool = as_table(read_toml(repo / folder / "pyproject.toml").get("tool"))
    out = [*hidden_ruff.hiders(repo, folder, tool), *hidden_pyrefly.hiders(repo, folder, tool)]
    return out + [Hider("file header ignores every error", p) for p in grep(repo, _PY_HEADER, ".", (".py",))]


def _node(repo: Path, folder: str) -> list[Hider]:
    out = [*hidden_biome.hiders(repo, folder), *hidden_tsconfig.hiders(repo, folder)]
    return out + [Hider("file header ignores every error", p) for p in grep(repo, _TS_HEADER, folder, (".ts", ".tsx", ".js", ".mjs"))]


def found(repo: Path) -> list[Hider]:
    """Everything that hides a file from the repo's lint and type gates, in a stable order."""
    folders = sorted({m.path for m in load_state(repo).modules if m.stack == "node"})
    seen: set[tuple[str, str]] = set()
    out: list[Hider] = []
    for hider in [*_python(repo), *(h for folder in folders for h in _node(repo, folder))]:
        if (hider.kind, hider.subject) not in seen:
            seen.add((hider.kind, hider.subject))
            out.append(hider)
    return out


def allowed(key: str, subject: str) -> bool:
    return key == subject or fnmatchcase(subject, key)


def problems(repo: Path, today: date) -> list[str]:
    """The lines to print: hiders with no reason, entries with no reason, entries matching nothing hidden, and entries that ran out."""
    try:
        allow = as_table(read_toml(repo / ALLOW_FILE).get("allow"))
        hiders = found(repo)
    except ValueError as exc:
        return [f"{exc}; fix the file, the audit cannot judge what is hidden"]
    out = [
        f"{h.subject}: {h.kind}; write its reason in {ALLOW_FILE}, or remove the ignore"
        for h in hiders
        if not any(allowed(key, h.subject) for key in allow)
    ]
    for key, entry in sorted(allow.items()):
        reason = reason_of(entry)
        if not reason.strip():
            out.append(f"{ALLOW_FILE}: {key} has no reason; every entry needs a one-line reason")
        elif not any(allowed(key, h.subject) for h in hiders):
            out.append(f"{ALLOW_FILE}: {key} no longer hides anything; delete its entry ({reason})")
        elif (late := lapsed(entry, today)) is not None:
            out.append(f"{ALLOW_FILE}: {key} {late}; close the gap, or extend `until` with the reason it still stands")
    return out


def summary(lines: list[str]) -> str:
    """The first problems, then how many more."""
    shown = "; ".join(lines[:_MORE])
    return shown + (f"; and {len(lines) - _MORE} more" if len(lines) > _MORE else "")
