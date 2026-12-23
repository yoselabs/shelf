"""`stack.python-uv.acyclic-siblings`: every python service package is named by an import-linter `acyclic_siblings` contract."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from blueprint.model import Verdict
from blueprint.runner import run

if TYPE_CHECKING:
    from blueprint.testing import Repo

_ROW = "stack.python-uv.acyclic-siblings"
_PROJECT = '[project]\nname = "x"\nrequires-python = ">=3.12"\n'
_OTHER = '[tool.importlinter]\nroot_package = "app"\n[[tool.importlinter.contracts]]\nname = "l"\ntype = "forbidden"\n'


def _contract(*ancestors: str, kind: str = "acyclic_siblings") -> str:
    listed = ", ".join(f'"{a}"' for a in ancestors)
    return f'{_OTHER}[[tool.importlinter.contracts]]\nname = "c"\ntype = "{kind}"\nancestors = [{listed}]\n'


def _row(repo: Repo, pyproject: str, *packages: str, folder: str = ""):
    repo.write(f"{folder}pyproject.toml", _PROJECT + pyproject)
    repo.write(f"{folder}uv.lock", "")
    for package in packages:
        repo.write(f"{folder}src/{package}/__init__.py", "")
    repo.commit()
    return next(r for r in run(repo.root, concern="stack", env=repo.env).rows if r.id == _ROW)


@pytest.mark.parametrize("ancestors", [("app",), ("app", "tools"), ("*",)])
def test_a_contract_naming_the_service_package_passes(repo: Repo, ancestors: tuple[str, ...]) -> None:
    assert _row(repo, _contract(*ancestors), "app").verdict is Verdict.PASSING


def test_no_contract_fails_and_prints_the_one_to_add(repo: Repo) -> None:
    row = _row(repo, _OTHER, "app")
    assert row.verdict is Verdict.FAILING
    assert '[[tool.importlinter.contracts]]\nname = "no import cycles between siblings"\ntype = "acyclic_siblings"\n' in row.remediation
    assert 'ancestors = ["app"]' in row.remediation


@pytest.mark.parametrize("ancestors", [("other",), ("app.core",), ("app_migrations",), ("ap",)])
def test_a_contract_over_another_package_fails(repo: Repo, ancestors: tuple[str, ...]) -> None:
    row = _row(repo, _contract(*ancestors), "app")
    assert row.verdict is Verdict.FAILING
    assert "app" in row.evidence


def test_each_package_of_a_service_needs_cover_and_only_the_missing_one_is_named(repo: Repo) -> None:
    row = _row(repo, _contract("app"), "app", "app_migrations")
    assert row.verdict is Verdict.FAILING
    assert row.evidence == "no `acyclic_siblings` contract in pyproject.toml covers app_migrations"
    assert 'ancestors = ["app_migrations"]' in row.remediation


def test_a_service_in_a_subfolder_is_judged_by_its_own_pyproject(repo: Repo) -> None:
    row = _row(repo, _OTHER, "app", folder="backend/")
    assert row.verdict is Verdict.FAILING
    assert "backend/pyproject.toml" in row.evidence


def test_the_ini_form_of_the_contract_is_read(repo: Repo) -> None:
    repo.write(
        ".importlinter", "[importlinter]\nroot_package = app\n[importlinter:contract:c]\ntype = acyclic_siblings\nancestors =\n    app\n"
    )
    assert _row(repo, "", "app").verdict is Verdict.PASSING


def test_no_import_linter_config_is_the_architecture_rows_finding(repo: Repo) -> None:
    assert _row(repo, "", "app").verdict is Verdict.NOT_APPLICABLE


def test_a_uv_workspace_root_has_no_service_package(repo: Repo) -> None:
    workspace = '[tool.uv.workspace]\nmembers = ["packages/*"]\n' + _OTHER
    repo.write("packages/lib/pyproject.toml", _PROJECT)
    repo.write("packages/lib/src/lib/__init__.py", "")
    assert _row(repo, workspace).verdict is Verdict.NOT_APPLICABLE
