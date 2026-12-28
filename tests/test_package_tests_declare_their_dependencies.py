from __future__ import annotations

import re
import sys
import tomllib
from functools import cache
from importlib.metadata import packages_distributions
from pathlib import Path
from typing import TYPE_CHECKING

from gate_runner_python.graph import member_paths

from tests.python_imports import imported_modules

if TYPE_CHECKING:
    from collections.abc import Mapping

ROOT = Path(__file__).resolve().parent.parent

BASELINE = ("pytest", "pytest-asyncio", "hypothesis")


def _norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _name(requirement: str) -> str:
    return _norm(re.split(r"[\[<>=!~; ]", requirement.strip(), maxsplit=1)[0])


def _groups(pyproject: Path) -> dict[str, set[str]]:
    data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    project = data.get("project", {})
    found = {"dependencies": {_name(r) for r in project.get("dependencies", [])}}
    found["extras"] = {_name(r) for reqs in project.get("optional-dependencies", {}).values() for r in reqs}
    for group, reqs in data.get("dependency-groups", {}).items():
        found[f"group:{group}"] = {_name(r) for r in reqs if isinstance(r, str)}
    return found


def _declared(pyproject: Path) -> set[str]:
    data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    groups = _groups(pyproject)
    declared = groups["dependencies"] | groups.get("group:dev", set())
    own = _norm(data.get("project", {}).get("name", ""))
    for requirement in data.get("dependency-groups", {}).get("dev", []):
        if isinstance(requirement, str) and _name(requirement) == own and "[" in requirement:
            for extra in requirement.split("[", 1)[1].split("]", 1)[0].split(","):
                declared |= {_name(r) for r in data.get("project", {}).get("optional-dependencies", {}).get(extra.strip(), [])}
    return declared


def _workspace_modules(repo: Path) -> set[str]:
    return {
        entry.stem
        for directory in member_paths(repo).values()
        for src in [repo / directory / "src"]
        for entry in src.iterdir()
        if entry.is_dir() or entry.suffix == ".py"
    }


def _with_tests(repo: Path) -> list[Path]:
    return [
        package for package in (repo / directory for directory in member_paths(repo).values()) if any((package / "tests").rglob("*.py"))
    ]


@cache
def _installed_modules() -> Mapping[str, list[str]]:
    return packages_distributions()


def undeclared_imports(repo: Path) -> list[str]:
    distributions = _installed_modules()
    workspace = _workspace_modules(repo)
    found: set[str] = set()
    for package in _with_tests(repo):
        tests = package / "tests"
        declared = _declared(package / "pyproject.toml")
        imported: set[str] = set()
        for source in sorted(tests.rglob("*.py")):
            imported.update(imported_modules(source))
        for module in imported - sys.stdlib_module_names - workspace - {"tests", "conftest"}:
            if (tests / module).exists() or (tests / f"{module}.py").exists():
                continue
            owners = {_norm(d) for d in distributions.get(module, [])}
            if owners and not owners & declared:
                found.add(f"{package.name} tests import {module} ({'/'.join(sorted(owners))}) without declaring it")
    return sorted(found)


def missing_baseline(repo: Path) -> list[str]:
    found: list[str] = []
    for package in _with_tests(repo):
        dev = _groups(package / "pyproject.toml").get("group:dev", set())
        found.extend(f"{package.name} dev group lacks {need}" for need in BASELINE if need not in dev)
    return found


def test_every_third_party_import_in_a_packages_tests_is_declared_by_that_package() -> None:
    assert undeclared_imports(ROOT) == [], (
        "declare it in the package's own pyproject.toml (the `dev` dependency group for test-only libraries)"
    )


def test_every_packages_dev_group_carries_what_the_root_pytest_configuration_needs() -> None:
    assert missing_baseline(ROOT) == [], (
        f"each package's `dev` group lists {', '.join(BASELINE)}: the root conftest and settings load for every suite"
    )


def test_the_check_sees_a_missing_declaration_and_a_missing_baseline(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text('[tool.uv.workspace]\nmembers = ["packages/*"]\n')
    pkg = tmp_path / "packages" / "demo"
    (pkg / "tests").mkdir(parents=True)
    (pkg / "src" / "demo").mkdir(parents=True)
    (pkg / "tests" / "test_x.py").write_text("import hypothesis\nimport pytest\n", encoding="utf-8")
    (pkg / "pyproject.toml").write_text(
        '[project]\nname = "demo"\nversion = "0"\n[dependency-groups]\ndev = ["pytest>=8"]\n', encoding="utf-8"
    )
    assert undeclared_imports(tmp_path) == ["demo tests import hypothesis (hypothesis) without declaring it"]
    assert missing_baseline(tmp_path) == ["demo dev group lacks pytest-asyncio", "demo dev group lacks hypothesis"]


def test_a_folder_a_deleted_package_left_behind_is_not_judged(tmp_path: Path) -> None:
    cache = tmp_path / "packages" / "gone" / "tests" / "__pycache__"
    cache.mkdir(parents=True)
    (cache / "test_x.cpython-312.pyc").write_bytes(b"")
    assert undeclared_imports(tmp_path) == []
    assert missing_baseline(tmp_path) == []
