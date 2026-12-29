from __future__ import annotations

from pathlib import Path

import pytest
from gate_runner_python import workspace
from gate_runner_python.graph import member_paths

from tests.python_imports import imported_modules

ROOT = Path(__file__).resolve().parent.parent


def _module_owners(repo: Path) -> dict[str, str]:
    owners: dict[str, str] = {}
    for src in (repo / directory / "src" for directory in member_paths(repo).values()):
        for entry in src.iterdir():
            if entry.is_dir() or entry.suffix == ".py":
                owners[entry.stem] = src.parent.name
    return owners


def undeclared(repo: Path) -> list[str]:
    graph, _plugins = workspace(repo)
    owners = _module_owners(repo)
    members = member_paths(repo)
    found: set[str] = set()
    for package, declared in graph.items():
        for folder in ("src", "tests"):
            for source in sorted((repo / members[package] / folder).rglob("*.py")):
                for name in imported_modules(source):
                    owner = owners.get(name)
                    if owner and owner != package and owner not in declared:
                        found.add(f"{package} ({folder}) imports {owner} without declaring it")
    return sorted(found)


def test_every_workspace_import_is_a_declared_dependency() -> None:
    assert undeclared(ROOT) == [], (
        "declare the dependency (dependencies, or a dependency group for tests) in the importing package's pyproject.toml"
    )


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    (tmp_path / "pyproject.toml").write_text('[tool.uv.workspace]\nmembers = ["packages/*"]\n')
    for name, deps in (("base", ""), ("top", '"base>=0"')):
        package = tmp_path / "packages" / name
        (package / "src" / name).mkdir(parents=True)
        (package / "src" / name / "__init__.py").write_text("")
        (package / "tests").mkdir()
        (package / "pyproject.toml").write_text(f'[project]\nname = "{name}"\ndependencies = [{deps}]\n')
    return tmp_path


@pytest.mark.parametrize(
    "source",
    [
        "import top\n",
        "if True: import top\n",
        "def f():\n    from top import value\n",
        "class C:\n    async def f(self):\n        import top\n",
        "try: pass\nexcept Exception:\n    import top\n",
        "match 1:\n    case 1:\n        import top\n",
    ],
)
def test_an_undeclared_import_in_tests_is_reported(repo: Path, source: str) -> None:
    (repo / "packages/base/tests/test_x.py").write_text(source)
    assert undeclared(repo) == ["base (tests) imports top without declaring it"]


def test_a_declared_import_and_a_stdlib_import_pass(repo: Path) -> None:
    (repo / "packages/top/src/top/__init__.py").write_text("import base\nimport os\n")
    assert undeclared(repo) == []
