"""`[[module]]` of .config/blueprint.toml: the code folders a repo states as just modules (shelf-zc4m.6)."""

from __future__ import annotations

import posixpath
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from blueprint.config import ModuleEntry

MODULE_STACKS = ("node", "python", "shell")


@dataclass(frozen=True)
class Module:
    """`[[module]]`: a code folder the repo states (shelf-zc4m.6), named by its folder, never by its stack. It owns the code files of
    its language below it (shelf-qoh5.2); a folder holding two languages is declared once per stack."""

    path: str
    stack: str
    frameworks: tuple[str, ...] = ()
    build: str = ""  # a node module's committed build folder, relative to the repo root: `ui::build-check` diffs a rebuild against it


def _outside(build: str) -> bool:
    return build in (".", "") or build.startswith(("/", ".."))


def load_modules(entries: tuple[ModuleEntry, ...], problems: list[str]) -> tuple[Module, ...]:
    modules: list[Module] = []
    for i, raw in enumerate(entries, 1):
        path = posixpath.normpath(raw.path.strip() or ".")
        stack = raw.stack.strip()
        frameworks: object = raw.frameworks if raw.frameworks is not None else list[str]()
        if not raw.path.strip():
            problems.append(f"module {i} needs a path: the folder, relative to the repo root")
        elif path.startswith(("/", "..")):
            problems.append(f"module path {path!r} must be a folder inside the repo")
        elif stack not in MODULE_STACKS:
            problems.append(f"module {path!r} stack {stack!r} must be one of {', '.join(MODULE_STACKS)}")
        elif not isinstance(frameworks, list) or not all(isinstance(f, str) for f in frameworks):
            problems.append(f"module {path!r} frameworks must be a list of names")
        elif raw.build.strip() and (stack != "node" or _outside(posixpath.normpath(raw.build.strip()))):
            problems.append(f"module {path!r} build {raw.build!r} must be a folder inside the repo, on a node module")
        elif raw.name.strip():
            own = posixpath.basename(path)
            problems.append(f"module {path!r} has a name: a module is named by its folder ({own!r}), never by its stack; delete `name`")
        elif any(m.path == path and m.stack == stack for m in modules):
            problems.append(f"module {path!r} is declared twice for stack {stack!r}")
        elif twin := next(
            (
                m.path
                for m in modules
                if m.path not in {path, "."} and path != "." and posixpath.basename(m.path) == posixpath.basename(path)
            ),
            None,
        ):
            own = posixpath.basename(path)
            problems.append(f"modules {twin!r} and {path!r} are both named {own!r}: a module is named by its folder, so rename one folder")
        else:
            modules.append(
                Module(path, stack, tuple(str(f) for f in frameworks), posixpath.normpath(raw.build.strip()) if raw.build.strip() else "")
            )
    return tuple(modules)
