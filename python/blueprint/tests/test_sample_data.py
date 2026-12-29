from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

import pytest
from blueprint.floor.judge import fixtures
from blueprint.model import Verdict
from blueprint.projects import discover
from blueprint.runner import run

from blueprint import code_files, hidden_files, sample_data, sample_imports

if TYPE_CHECKING:
    from blueprint.testing import Repo


@pytest.mark.parametrize(
    ("rel", "roots", "expected"),
    [
        ("evals/fixtures/evals/fixtures/x", (".", "evals/fixtures"), "evals/fixtures"),
        ("evals/fixtures/evals/fixtures/x", ("evals/fixtures", "."), "evals/fixtures/evals/fixtures"),
        ("app/tests/fixtures/x", (".", "app"), "app/tests/fixtures"),
        ("evals/a/fixtures/x", ("evals/a", "."), "evals/a/fixtures"),
        ("tests/fixtures/x", (".",), "tests/fixtures"),
        ("/tests/fixtures/x", (".",), None),
        ("/tests/fixtures/x", ("/",), "/tests/fixtures"),
        ("//tests/fixtures/x", ("/",), None),
        ("//tests/fixtures/x", ("//",), "//tests/fixtures"),
        ("./app//tests/fixtures/x/", ("./app//",), "app/tests/fixtures"),
        ("./evals//a/fixtures/", ("./",), "evals/a/fixtures"),
        ("app/../tests/fixtures/x", ("app/../",), "app/../tests/fixtures"),
        ("app/../tests/fixtures/x", (".",), None),
        ("../evals/a/../fixtures/x", ("../",), "../evals/a/../fixtures"),
        ("app/tests/fixtures/x", ("./app/", "app", "app//"), "app/tests/fixtures"),
        ("tests/fixtures", ("",), "tests/fixtures"),
        ("tests/fixtures/x", (), None),
    ],
)
def test_sample_positions_preserve_root_order_and_path_spelling(rel: str, roots: tuple[str, ...], expected: str | None) -> None:
    assert sample_data.position(rel, roots) == expected


@pytest.mark.parametrize(
    ("path", "sample"),
    [
        ("tests/fixtures/sample.py", True),
        ("evals/a/b/fixtures/sample.py", True),
        ("src/x/fixtures/sample.py", False),
        ("tests/unit/fixtures/sample.py", False),
        ("src/testdata/sample.py", True),
        ("src/__snapshots__/sample.py", True),
    ],
)
def test_sample_data_is_identified_by_position(path: str, *, sample: bool) -> None:
    assert code_files.is_fixture(path) is sample


def test_workspace_members_have_their_own_sample_positions(repo: Repo) -> None:
    repo.write("pyproject.toml", '[tool.uv.workspace]\nmembers = ["packages/*"]\n')
    repo.write("packages/app/pyproject.toml", '[project]\nname = "app"\nversion = "0"\n')
    paths = ["packages/app/tests/fixtures/x.py", "packages/app/evals/a/fixtures/x.py", "src/x/fixtures/x.py"]
    for path in paths:
        repo.write(path, "")
    assert code_files.laid_out(paths, repo.root) == [paths[-1]]


def test_sample_manifests_do_not_create_projects_but_source_fixtures_do(repo: Repo) -> None:
    for folder in ("", "fixtures/", "tests/fixtures/", "evals/fixtures/"):
        repo.write(f"{folder}pyproject.toml", '[project]\nname = "app"\nversion = "0"\n')
    assert {p.folder for p in discover(repo.root)} == {".", "fixtures"}


@pytest.mark.parametrize(
    "statement",
    [
        "import tests.fixtures.sample\n",
        "try:\n    pass\nexcept ValueError, TypeError:\n    import tests.fixtures.sample\n",
        "from tests.fixtures import (sample as example,)\n",
        "from .fixtures.sample import value\n",
        'import importlib\nimportlib.import_module("tests.fixtures.sample")\n',
    ],
)
def test_importing_sample_code_fails(repo: Repo, statement: str) -> None:
    repo.write("pyproject.toml", '[project]\nname = "app"\nversion = "0"\n')
    repo.write("tests/test_app.py", statement)
    repo.write("tests/fixtures/sample.py", "value = 1\n")
    row = next(r for r in run(repo.root, concern="layout", env=repo.env).rows if r.id == "layout.sample-data")
    assert row.verdict is Verdict.FAILING
    assert "tests/test_app.py" in row.evidence
    assert "tests/fixtures" in row.evidence


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("tests.fixtures.sample", ["tests/fixtures/sample.py"]),
        ("fixtures.sample", ["tests/fixtures/sample.py"]),
        (".fixtures.sample", ["tests/fixtures/sample.py"]),
        ("..tests.fixtures.sample", ["tests/fixtures/sample.py"]),
        ("tests.fixtures", ["tests/fixtures", "tests/fixtures/__init__.py"]),
        ("tests/fixtures/sample", ["tests/fixtures/sample.py"]),
        ("tests..fixtures.sample", ["tests/fixtures/sample.py"]),
        ("pathlib", []),
    ],
)
def test_import_filter_preserves_matching_targets_and_order(name: str, expected: list[str]) -> None:
    targets = {"tests/fixtures/sample.py", "tests/fixtures", "tests/fixtures/__init__.py"}
    found = sample_imports.references("tests/test_app.py", f'__import__("{name}")\n', (".",), sample_imports.module_suffixes(targets))
    assert [(target, line) for target, line in found if target in targets] == [(target, 1) for target in expected]


def test_unrelated_imports_do_not_expand_targets(monkeypatch: pytest.MonkeyPatch) -> None:
    def unexpected(name: str, rel: str, bases: tuple[str, ...]) -> None:
        pytest.fail(f"expanded unrelated import {name} in {rel} against {bases}")

    monkeypatch.setattr(sample_imports, "_sample_python_targets", unexpected)
    suffixes = sample_imports.module_suffixes({"tests/fixtures/sample.py"})
    assert list(sample_imports.references("app.py", "import pathlib\n", (".",), suffixes)) == []


@pytest.mark.parametrize("name", ["conftest.py", "__init__.py"])
def test_a_sample_folder_cannot_be_collected_or_imported(repo: Repo, name: str) -> None:
    repo.write("pyproject.toml", '[project]\nname = "app"\nversion = "0"\n')
    repo.write(f"tests/fixtures/{name}", "")
    row = next(r for r in run(repo.root, concern="layout", env=repo.env).rows if r.id == "layout.sample-data")
    assert row.verdict is Verdict.FAILING
    assert f"tests/fixtures/{name}" in row.evidence


def test_a_sample_repo_can_be_run_by_path_and_keep_its_packages(repo: Repo) -> None:
    repo.write("pyproject.toml", '[project]\nname = "app"\nversion = "0"\n')
    repo.write("evals/a/fixtures/sample/src/app/__init__.py", "")
    repo.write("evals/a/fixtures/sample/tests/conftest.py", "")
    repo.write("evals/run.py", 'import subprocess\nsubprocess.run(["python", "evals/a/fixtures/sample/main.py"], check=True)\n')
    row = next(r for r in run(repo.root, concern="layout", env=repo.env).rows if r.id == "layout.sample-data")
    assert row.verdict is Verdict.PASSING


def test_sample_only_exclusions_need_no_allow_entry_and_old_entries_are_redundant(repo: Repo) -> None:
    repo.write("pyproject.toml", '[project]\nname = "app"\nversion = "0"\n[tool.ruff]\nextend-exclude = ["evals/*"]\n')
    repo.write("evals/a/fixtures/sample.py", "")
    assert hidden_files.found(repo.root) == []
    repo.write(hidden_files.ALLOW_FILE, '[allow]\n"evals/*" = "sample data"\n')
    assert hidden_files.redundant(repo.root) == frozenset({"evals/*"})
    repo.write("evals/run.py", "")
    assert hidden_files.redundant(repo.root) == frozenset()
    assert any(h.subject == "evals/*" for h in hidden_files.found(repo.root))


@pytest.mark.parametrize(
    "statement",
    [
        'import { value } from "./fixtures/sample.js";\n',
        'export { value } from "./fixtures/sample.js";\n',
        'const sample = require("./fixtures/sample.js");\n',
        'const sample = import("./fixtures/sample.js");\n',
    ],
)
def test_node_imports_cannot_cross_into_sample_data(repo: Repo, statement: str) -> None:
    repo.write("frontend/package.json", '{"name":"app"}\n')
    repo.write("frontend/tests/test_app.ts", statement)
    repo.write("frontend/tests/fixtures/sample.ts", "export const value = 1;\n")
    row = next(r for r in run(repo.root, concern="layout", env=repo.env).rows if r.id == "layout.sample-data")
    assert row.verdict is Verdict.FAILING
    assert "frontend/tests/fixtures/sample.ts" in row.evidence


def test_reading_data_and_importing_a_helper_named_fixtures_is_allowed(repo: Repo) -> None:
    repo.write("package.json", '{"name":"app"}\n')
    repo.write("tests/fixtures/value.json", "{}\n")
    repo.write("tests/support/fixtures.mjs", "export const value = \"import data from '../fixtures/value.json'\";\n")
    repo.write(
        "tests/test_app.mjs",
        'import { value } from "./support/fixtures.mjs";\n'
        'const data = new URL("./fixtures/value.json", import.meta.url);\n'
        '// import data from "./fixtures/value.json";\n',
    )
    row = next(r for r in run(repo.root, concern="layout", env=repo.env).rows if r.id == "layout.sample-data")
    assert row.verdict is Verdict.PASSING


def test_sample_configs_need_no_detection_exception_but_source_fixtures_are_code(repo: Repo) -> None:
    repo.write("pyproject.toml", '[project]\nname = "app"\nversion = "0"\n')
    for folder in ("tests/fixtures", "evals/a/fixtures", "src/x/fixtures", "skills/_fixtures"):
        repo.write(f"{folder}/pyproject.toml", "[tool.ruff]\nline-length = 80\n")
    assert fixtures(repo.root, date(2026, 12, 28)) == ("evals/a/fixtures", "tests/fixtures")


def test_a_project_without_evals_needs_no_new_folder(repo: Repo) -> None:
    repo.write("pyproject.toml", '[project]\nname = "app"\nversion = "0"\n')
    repo.write("src/app.py", "value = 1\n")
    row = next(r for r in run(repo.root, concern="layout", env=repo.env).rows if r.id == "layout.sample-data")
    assert row.verdict is Verdict.PASSING
    assert not (repo.root / "evals").exists()


def test_a_folder_without_a_manifest_does_not_create_a_sample_position(repo: Repo) -> None:
    repo.write("backend/pyproject.toml", '[project]\nname = "app"\nversion = "0"\n')
    paths = ["backend/tests/fixtures/x.py", "scratch/tests/fixtures/x.py", "tests/fixtures/x.py"]
    assert code_files.laid_out(paths, repo.root) == paths[1:]
