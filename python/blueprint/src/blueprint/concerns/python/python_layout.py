from __future__ import annotations

import configparser
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from blueprint import sample_data, stack_seam
from blueprint.concerns.python.folder_imports import folder_imports
from blueprint.exception_help import override_command
from blueprint.model import FixedBy, check, failing, not_applicable, passing, toml_table
from blueprint.projects import fixture_roots
from blueprint.tools import container_starters, importlinter

if TYPE_CHECKING:
    from blueprint.model import Context, Finding, Profile

_BESIDE = frozenset({"tests", "test", "docs", "scripts"})


def _python_layout(service: stack_seam.Service) -> list[str]:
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
    pyproject = "pyproject.toml" if path == "." else f"{path}/pyproject.toml"
    return "workspace" in toml_table(ctx.toml(pyproject), "tool", "uv")


def container_probe(url: str) -> list[str]:
    return ["python", "-c", f"import urllib.request; urllib.request.urlopen({url!r}, timeout=3).close()"]


stack_seam.LAYOUTS["python"] = stack_seam.Stack(
    container_manifest="pyproject.toml",
    container=container_starters.python_stages,
    container_probe=container_probe,
    id="python",
    profiles=("python-uv", "python"),
    suffixes=(".py",),
    layout=_python_layout,
    standard="`src/<pkg>/` with `tests/` beside `src/`",
    skips=_uv_workspace_root,
    imports=folder_imports,
    setup_venv=".venv",
    setup_pins={"uv": "0.13.13"},
    setup_tools=("uv",),
)


_ID = "stack.python.package-folders"
_SHOWN = 6


def _on_python(profile: Profile) -> bool:
    return bool({"python", "python-uv"} & set(profile.stacks))


_ON_PYTHON = "a python stack is detected"


def _project_packages(project: PurePosixPath, folders: set[PurePosixPath], packages: set[PurePosixPath]) -> set[PurePosixPath]:
    found: set[PurePosixPath] = set()
    for folder in folders:
        parts = folder.parts[len(project.parts) :] if folder.is_relative_to(project) else ()
        if len(parts) > 1 and parts[0] == "src":
            found.add(project / "src" / parts[1])
        elif parts and parts[0] != "src" and parts[0] not in _BESIDE and project / parts[0] in packages:
            found.add(project / parts[0])
    return found


def _linter_roots(ctx: Context, project: PurePosixPath, folders: set[PurePosixPath]) -> set[PurePosixPath]:
    config = importlinter.read_config(ctx.read, ctx.toml, "" if project == PurePosixPath() else f"{project}/")
    names = config.roots if config else set[str]()
    return {base.joinpath(*name.split(".")) for name in names for base in (project, project / "src")} & folders


def bare_folders(ctx: Context) -> tuple[set[PurePosixPath], list[str], list[str]]:
    listing = ctx.listing()
    sample_roots = fixture_roots(ctx.repo)
    files = [
        PurePosixPath(f)
        for f in (listing.visible if listing else ())
        if (ctx.repo / f).is_file() and sample_data.position(f, sample_roots) is None
    ]
    sources = [f for f in files if f.suffix == ".py"]
    folders = {folder for f in sources for folder in f.parents if folder.parts}
    packages = {f.parent for f in sources if f.name == "__init__.py"}
    projects = {f.parent for f in files if f.name in {"pyproject.toml", importlinter.FILE}}
    roots: set[PurePosixPath] = set()
    unreadable: list[str] = []
    for project in sorted(projects):
        roots |= _project_packages(project, folders, packages)
        try:
            roots |= _linter_roots(ctx, project, folders) - projects
        except configparser.Error as error:
            unreadable.append(f"{project}: {' '.join(str(error).split())}")
    bare = sorted(str(f) for f in folders - packages if any(f.is_relative_to(r) for r in roots))
    return roots, bare, unreadable


@check(
    _ID,
    "every folder of a root package that holds Python has an `__init__.py`: import-linter and coverage skip a folder without one",
    applies=_on_python,
    applies_when=_ON_PYTHON,
    layer="stack",
)
def package_folders(ctx: Context) -> Finding:
    roots, bare, unreadable = bare_folders(ctx)
    if unreadable:
        return failing(f"an import-linter config cannot be read, so its root packages are unknown: {'; '.join(unreadable)}", "repair it")
    if not roots:
        return not_applicable("no root package: no `src/<name>/`, package beside a pyproject.toml, or import-linter root holds Python")
    open_ = [f for f in bare if ctx.excused(_ID, f) is None]
    if not open_:
        excused = f", {len(bare)} excused by override" if bare else ""
        return passing(f"every folder of {len(roots)} root packages is a package{excused}")
    more = f" and {len(open_) - _SHOWN} more" if len(open_) > _SHOWN else ""
    return failing(
        f"{len(open_)} folders under a root package have no `__init__.py`, so import-linter and coverage do not read them: "
        f"{', '.join(open_[:_SHOWN])}{more}",
        "add an empty file: "
        + ", ".join(f"{f}/__init__.py" for f in open_)
        + "\nA folder that must stay bare is an exception of blueprint's own, one per folder, with the owner's yes, in "
        + ".config/blueprint.toml; run:\n"
        + override_command(_ID, open_[0], "<why this folder is no package>", ctx.expiry_hint(), ""),
        FixedBy.AGENT,
    )
