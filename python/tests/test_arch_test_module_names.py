from __future__ import annotations

import tomllib
from collections import defaultdict
from pathlib import Path

import pytest
from gate_runner_python.graph import member_paths

from tools.scan_rules import arch_tests


@pytest.mark.parametrize(
    ("files", "module"),
    [
        (
            ["tests/__init__.py", "tests/conftest.py", "tool/tests/__init__.py", "tool/tests/conftest.py", "tool/src/tool/__init__.py"],
            "tests.conftest",
        ),
        (
            [
                "first/tests/__init__.py",
                "first/tests/conftest.py",
                "first/src/first/__init__.py",
                "second/tests/__init__.py",
                "second/tests/conftest.py",
                "second/src/second/__init__.py",
            ],
            "tests.conftest",
        ),
        (["tests/__init__.py", "tests/conftest.py", "tool/tests/conftest.py", "tool/src/tool/__init__.py"], ""),
        (["first/tests/__init__.py", "first/tests/conftest.py", "second/tests/__init__.py", "second/tests/conftest.py"], ""),
        (
            [
                "tests/__init__.py",
                "tests/conftest.py",
                "tool-name/tests/__init__.py",
                "tool-name/tests/conftest.py",
                "tool-name/src/tool_name/__init__.py",
            ],
            "",
        ),
        (
            ["tests/__init__.py", "tests/test_same.py", "tool/tests/__init__.py", "tool/tests/test_same.py", "tool/src/tool/__init__.py"],
            "tests.test_same",
        ),
        (
            [
                "tests/__init__.py",
                "tests/nested/__init__.py",
                "tests/nested/conftest.py",
                "tool/tests/__init__.py",
                "tool/tests/nested/__init__.py",
                "tool/tests/nested/conftest.py",
                "tool/src/tool/__init__.py",
            ],
            "tests.nested.conftest",
        ),
        (["tool.name/tests/conftest.py", "tool_name/tests/conftest.py"], "tool_name.tests.conftest"),
        (["tool/__init__.py", "tool/tests/__init__.py", "tool/tests/conftest.py", "tests/__init__.py", "tests/conftest.py"], ""),
        (
            ["tests/__init__.py", "tests/same_test.py", "tool/tests/__init__.py", "tool/tests/same_test.py", "tool/src/tool/__init__.py"],
            "tests.same_test",
        ),
    ],
)
def test_module_collisions_follow_packages_and_namespace_paths(tmp_path: Path, files: list[str], module: str) -> None:
    root = tmp_path / "python"
    for name in files:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    paths = [root, root / "..", root / "any-document-store/tests", *sorted(root.glob("*/src"))]
    problems = _module_collisions(root, sorted(root.rglob("*.py")), paths)
    assert any(f"{module}:" in problem for problem in problems) if module else not problems


type _Imports = dict[tuple[str, ...], tuple[list[Path], Path | None]]
type _Entries = dict[Path, frozenset[str]]


def _directory_entries(directory: Path, entries: _Entries) -> frozenset[str]:
    if directory not in entries:
        entries[directory] = frozenset(p.name for p in directory.iterdir()) if directory.is_dir() else frozenset()
    return entries[directory]


def _imported_path(parts: tuple[str, ...], search: list[Path], imports: _Imports, entries: _Entries) -> Path | None:
    found: Path | None = None
    for index, part in enumerate(parts):
        prefix = parts[: index + 1]
        if prefix in imports:
            search, found = imports[prefix]
            if not search and index < len(parts) - 1:
                return None
            continue
        namespaces: list[Path] = []
        for directory in search:
            children = _directory_entries(directory, entries)
            if part not in children and f"{part}.py" not in children:
                continue
            package = directory / part
            if (package / "__init__.py").is_file():
                search = [package]
                found = package / "__init__.py"
                break
            if (module := directory / f"{part}.py").is_file():
                search = []
                found = module
                break
            if package.is_dir():
                namespaces.append(package)
        else:
            search = namespaces
            found = None
        imports[prefix] = search, found
        if not search and index < len(parts) - 1:
            return None
    return found


def _module_name(root: Path, path: Path, search: list[Path], imports: _Imports, entries: _Entries) -> str:
    package = path.parent
    while (package / "__init__.py").is_file() and package.name.isidentifier():
        package = package.parent
    packaged = package != path.parent
    for candidate in (package, *package.parents):
        parts = path.relative_to(candidate).with_suffix("").parts
        if _imported_path(tuple(".".join(parts).split(".")), search, imports, entries) == path:
            return ".".join(parts)
    anchor = package if packaged else root
    return ".".join(part.replace(".", "_") for part in path.relative_to(anchor).with_suffix("").parts)


def _module_collisions(root: Path, files: list[Path], search: list[Path]) -> list[str]:
    names: dict[str, list[str]] = defaultdict(list)
    imports: _Imports = {}
    entries: _Entries = {}
    for path in files:
        if path.name == "conftest.py" or path.match("test_*.py") or path.match("*_test.py"):
            names[_module_name(root, path, search, imports, entries)].append(path.relative_to(root).as_posix())
    return [f"{name}: {', '.join(paths)}" for name, paths in sorted(names.items()) if len(paths) > 1]


def scan(root: Path) -> list[str]:
    members = member_paths(root).values()
    directories = [root / "tests", *(root / directory / "tests" for directory in members)]
    files = sorted(path for directory in directories for path in directory.rglob("*.py"))
    settings = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["pytest"]["ini_options"]
    search = [*(root / path for path in settings["pythonpath"]), *(root / directory / "src" for directory in members)]
    problems = _module_collisions(root, files, search)
    names: dict[str, list[str]] = defaultdict(list)
    for path in files:
        if path.match("test_*.py") and not (path.parent / "__init__.py").is_file():
            names[path.name].append(path.relative_to(root).as_posix())
    problems += [f"rename duplicate unpackaged test file {name}: {paths}" for name, paths in sorted(names.items()) if len(paths) > 1]
    return problems


def test_arch_scan_rejects_a_shared_conftest(tmp_path: Path) -> None:
    root = tmp_path / "python"
    for name in [
        "tests/__init__.py",
        "tests/test_arch_test_module_names.py",
        "tool/tests/__init__.py",
        "tool/tests/conftest.py",
        "tool/src/tool/__init__.py",
        "tool/pyproject.toml",
    ]:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    (root / "pyproject.toml").write_text(
        '[tool.uv.workspace]\nmembers = ["tool"]\n[tool.pytest.ini_options]\npythonpath = [".", "..", "any-document-store/tests"]\n'
    )
    stem = "test_arch_test_module_names"
    assert arch_tests.module_problems(root, stem) == []
    (root / "tests/conftest.py").touch()
    assert arch_tests.module_problems(root, stem) == [f"{stem}.py: tests.conftest: tests/conftest.py, tool/tests/conftest.py"]
