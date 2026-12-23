"""Python in the layout row: the package under `src/<pkg>/`, tests in `tests/` beside `src/` (ADR 0043).

A uv workspace root is no service: its members are libraries, which the row leaves alone.
"""

from __future__ import annotations

from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from blueprint import stack_seam
from blueprint.concerns.python.folder_imports import folder_imports
from blueprint.model import toml_table

if TYPE_CHECKING:
    from blueprint.model import Context

_BESIDE = frozenset({"tests", "test", "docs", "scripts"})


def _python_layout(service: stack_seam.Service) -> list[str]:
    """Problems with a python service's layout; `service.files` are relative to it."""
    problems: list[str] = []
    packages = sorted({PurePosixPath(f).parts[0] for f in service.files if f.endswith("/__init__.py") and f.count("/") == 1})
    problems += [
        f"package {service.at(pkg)}/ sits beside pyproject.toml, not under {service.at('src')}/" for pkg in packages if pkg not in _BESIDE
    ]
    for f in service.files:
        parts = PurePosixPath(f).parts
        if len(parts) > 3 and parts[0] == "src" and (set(parts[2:-1]) & {"tests", "test"} or parts[-1].startswith("test_")):
            where = service.at("/".join(parts[:-1]))
            problems.append(f"tests inside the shipped package: {where}/ (put them in {service.at('tests')}/)")
            break
    return problems


def _uv_workspace_root(ctx: Context, path: str) -> bool:
    """A uv workspace root: the members carry the code, the root only the lock."""
    pyproject = "pyproject.toml" if path == "." else f"{path}/pyproject.toml"
    return "workspace" in toml_table(ctx.toml(pyproject), "tool", "uv")


stack_seam.LAYOUTS["python"] = stack_seam.Stack(
    "python",
    profiles=("python-uv", "python"),
    suffixes=(".py",),
    layout=_python_layout,
    standard="`src/<pkg>/` with `tests/` beside `src/`",
    skips=_uv_workspace_root,
    imports=folder_imports,
)
