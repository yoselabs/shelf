from __future__ import annotations

import ast
import os
import re
from functools import cache
from itertools import chain
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from any_arch import Rule, plant
from any_arch.source import sources
from gate_runner_python.graph import member_paths, repository

if TYPE_CHECKING:
    from collections.abc import Iterator

    from any_arch import Hit, Source

_ROOT = Path(__file__).resolve().parent.parent

_PRUNE = frozenset(
    {
        "node_modules",
        "__pycache__",
        "docs",
        "catalog",
        "ledger",
        "openspec",
    }
)
_READ = frozenset({".py", ".md", ".toml", ".yaml", ".yml", ".json", ".feature", ".cfg", ".txt", ".sh", ".just"})
_ROOTS = ("tests", "tools")
_REPO_ROOTS = ("skills", "use-cases", "evals")
_ROOT_FILES = ["pyproject.toml", "README.md", "justfile", "conftest.py"]
_SKIP_NAMES = frozenset({"CHANGELOG.md", "uv.lock"})
_ARCH_FILES = ("tests/test_arch_", "tests/arch_")
_SKIP_RELS = frozenset({"use-cases/README.md"})
_WORD = re.compile(r"\w+")


@cache
def _corpus(root: Path) -> dict[str, tuple[str, frozenset[str]]]:
    found: dict[str, tuple[str, frozenset[str]]] = {}
    repo = repository(root)
    fragments = {root / directory / "changes" for directory in member_paths(root).values()}
    walks = [(str(base), [], [f for f in _ROOT_FILES if (base / f).is_file()]) for base in {root, repo}]
    roots = {*(root / top for top in (*member_paths(root).values(), *_ROOTS)), *(repo / top for top in _REPO_ROOTS)}
    walks = chain(walks, (entry for top in sorted(roots) for entry in os.walk(top)))
    for folder, dirs, files in walks:
        dirs[:] = [
            d
            for d in dirs
            if d not in _PRUNE and Path(folder, d) not in fragments and not d.startswith(".") and not d.endswith(".egg-info")
        ]
        for name in files:
            path = Path(folder, name)
            if (
                name in _SKIP_NAMES
                or path.relative_to(repo).as_posix() in _SKIP_RELS
                or name == Path(__file__).name
                or (path.suffix not in _READ and name != "justfile")
            ):
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            found[os.path.relpath(path, root)] = (text, frozenset(_WORD.findall(text)))
    return found


def _exports(tree: ast.Module) -> list[ast.Constant]:
    for node in tree.body:
        value = node.value if isinstance(node, ast.Assign | ast.AnnAssign) else None
        names = [t.id for t in node.targets if isinstance(t, ast.Name)] if isinstance(node, ast.Assign) else []
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names = [node.target.id]
        if "__all__" in names and isinstance(value, ast.List | ast.Tuple):
            return [e for e in value.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)]
    return []


def _uses(root: Path, package: str, module: str, name: str) -> bool:
    own = f"{member_paths(root)[package]}/"
    for rel, (text, tokens) in _corpus(root).items():
        if rel.startswith(own):
            if rel == f"{own}pyproject.toml":
                if re.search(rf"\b{module}[\w.]*:{name}\b", text) or (name.startswith("pytest_") and "entry-points.pytest11" in text):
                    return True
                continue
            if not (rel.startswith(f"{own}src/") and rel.endswith("/__main__.py")):
                continue
        if rel.startswith(_ARCH_FILES):
            if re.search(rf"from {module}(?:\.\w+)* import (?:\([^)]*|[^\n]*)\b{name}\b", text):
                return True
            continue
        if name in tokens and (module in tokens or package in text):
            return True
    return False


def _dead(root: Path, source: Source) -> Iterator[tuple[str, str, int]]:
    match = re.fullmatch(r"(.+)/src/([^/]+)/__init__\.py", source.rel)
    if match is None:
        return
    package, module = source.package, match[2]
    for element in _exports(source.tree):
        name = str(element.value)
        if not name.startswith("__") and not _uses(root, package, module, name):
            yield package, name, element.lineno


def _unused(root: Path) -> Rule:
    def find(source: Source) -> Iterator[Hit]:
        for package, _name, line in _dead(root, source):
            yield package, line

    return Rule(
        "dead-public-api",
        "a name in `__all__` that nothing outside its package uses (a report: consumers outside this repo are invisible)",
        find,
        {},
    )


def report(root: Path = _ROOT) -> str:
    dead: dict[str, list[str]] = {}
    for source in sources(root, ("{member}/src/*/__init__.py",)):
        for package, name, _line in _dead(root, source):
            dead.setdefault(package, []).append(name)
    return "\n".join(f"{package} ({len(names)}): {', '.join(names)}" for package, names in sorted(dead.items()))


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    if rel.startswith("packages/"):
        (root / "pyproject.toml").write_text('[tool.uv.workspace]\nmembers = ["packages/*"]\n')
        member = rel.split("/")[1]
        manifest = root / "packages" / member / "pyproject.toml"
        if not manifest.exists():
            manifest.write_text(f'[project]\nname="{member}"\n')


_INIT_PATH = "packages/a/src/a/__init__.py"
_INIT = '__all__ = [\n    "dead",\n    "entry",\n    "kept",\n    "main_only",\n    "off_in_readme",\n]\n'


def test_a_planted_name_nothing_outside_the_package_uses_is_a_hit(tmp_path: Path) -> None:
    _write(tmp_path, "packages/b/src/b/m.py", "from a import kept\n")
    _write(tmp_path, "packages/a/tests/test_a.py", "from a import dead\n")
    _write(tmp_path, "packages/a/README.md", "`off_in_readme` and `dead` are documented here\n")
    _write(tmp_path, "packages/a/pyproject.toml", '[project.scripts]\na = "a.cli:entry"\n')
    _write(tmp_path, "packages/a/src/a/__main__.py", "from a import main_only\n")
    assert plant(_unused(tmp_path), tmp_path, _INIT, path=_INIT_PATH) == {"a": [2, 6]}


@pytest.mark.parametrize(("directory", "expected"), [("changes", {"a": [2, 3, 4, 5, 6]}), ("src/b/changes", {})])
def test_release_fragments_do_not_keep_public_names_alive_but_installed_markdown_does(
    tmp_path: Path, directory: str, expected: dict[str, list[int]]
) -> None:
    _write(tmp_path, "packages/a/README.md", "")
    _write(tmp_path, f"packages/b/{directory}/notes.md", "dead entry kept main_only off_in_readme\n")
    notes = f"packages/b/{directory}/notes.md"
    assert (notes in _corpus(tmp_path)) is (directory == "src/b/changes")
    assert plant(_unused(tmp_path), tmp_path, _INIT, path=_INIT_PATH) == expected


def test_a_use_in_a_use_case_file_or_another_packages_tests_counts(tmp_path: Path) -> None:
    _write(tmp_path, "use-cases/x--a.toml", 'software = "a"\nneeds = "dead and off_in_readme"\n')
    _write(tmp_path, "packages/b/tests/test_b.py", "import a\na.entry\na.kept\na.main_only\n")
    assert plant(_unused(tmp_path), tmp_path, _INIT, path=_INIT_PATH) == {}


def test_a_nested_workspace_still_reads_the_repositorys_use_cases(tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()
    workspace = tmp_path / "python"
    _write(workspace, "pyproject.toml", '[tool.uv.workspace]\nmembers = ["*"]\n')
    _write(tmp_path, "use-cases/x--a.toml", 'software = "a"\nneeds = "dead entry kept main_only off_in_readme"\n')
    assert plant(_unused(workspace), workspace, _INIT, path="a/src/a/__init__.py") == {}


def test_an_arch_test_uses_a_name_only_by_importing_it_and_the_use_case_index_is_no_consumer(tmp_path: Path) -> None:
    _write(tmp_path, "tests/test_arch_x.py", "from a import (\n    kept,\n    entry,\n)\n# dead and off_in_readme are named in a row\n")
    _write(tmp_path, "use-cases/README.md", "a: dead, off_in_readme, main_only\n")
    assert plant(_unused(tmp_path), tmp_path, _INIT, path=_INIT_PATH) == {"a": [2, 5, 6]}


@pytest.mark.parametrize(("name", "expected"), [("__version__", {}), ("_private", {"a": [1]})])
def test_a_dunder_is_not_a_public_name(tmp_path: Path, name: str, expected: dict[str, list[int]]) -> None:
    assert plant(_unused(tmp_path), tmp_path, f'__all__ = ["{name}"]\n', path=_INIT_PATH) == expected


def test_the_report_lists_each_package_with_its_dead_names(tmp_path: Path) -> None:
    _write(tmp_path, _INIT_PATH, _INIT)
    _write(tmp_path, "packages/b/src/b/m.py", "from a import kept, entry, main_only\n")
    assert report(tmp_path) == "a (2): dead, off_in_readme"


if __name__ == "__main__":
    print(report())
