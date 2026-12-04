"""`[[module]]` of .config/blueprint.toml: the code folders a repo states as just modules (shelf-zc4m.6)."""

from __future__ import annotations

import posixpath
from dataclasses import dataclass

from blueprint.model import as_tables

MODULE_STACKS = ("node", "python")


@dataclass(frozen=True)
class Module:
    """`[[module]]`: a code folder the repo states as a just module (shelf-zc4m.6), named by its folder, never by its stack."""

    path: str
    stack: str
    frameworks: tuple[str, ...] = ()


def load_modules(data: dict[str, object], problems: list[str]) -> tuple[Module, ...]:
    modules: list[Module] = []
    for raw in as_tables(data.get("module")):
        path = posixpath.normpath(str(raw.get("path", "")).strip() or ".")
        stack = str(raw.get("stack", "")).strip()
        frameworks = raw.get("frameworks", [])
        if not str(raw.get("path", "")).strip():
            problems.append(f"module {dict(raw)!r} needs a path: the folder, relative to the repo root")
        elif path.startswith(("/", "..")):
            problems.append(f"module path {path!r} must be a folder inside the repo")
        elif stack not in MODULE_STACKS:
            problems.append(f"module {path!r} stack {stack!r} must be one of {', '.join(MODULE_STACKS)}")
        elif not isinstance(frameworks, list) or not all(isinstance(f, str) for f in frameworks):
            problems.append(f"module {path!r} frameworks must be a list of names")
        elif "name" in raw:
            own = posixpath.basename(path)
            problems.append(f"module {path!r} has a name: a module is named by its folder ({own!r}), never by its stack; delete `name`")
        elif any(m.path == path for m in modules):
            problems.append(f"module {path!r} is declared twice")
        elif twin := next(
            (m.path for m in modules if path != "." and m.path != "." and posixpath.basename(m.path) == posixpath.basename(path)), None
        ):
            own = posixpath.basename(path)
            problems.append(f"modules {twin!r} and {path!r} are both named {own!r}: a module is named by its folder, so rename one folder")
        else:
            modules.append(Module(path, stack, tuple(frameworks)))
    return tuple(modules)
