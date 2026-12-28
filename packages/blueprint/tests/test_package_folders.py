from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from blueprint.model import Verdict
from blueprint.runner import run

if TYPE_CHECKING:
    from blueprint.tally import Row
    from blueprint.testing import Repo

_ROW = "stack.python.package-folders"
_PROJECT = '[project]\nname = "x"\nrequires-python = ">=3.12"\n'


def _row(repo: Repo) -> Row:
    repo.commit()
    return next(r for r in run(repo.root, concern="stack", env=repo.env).rows if r.id == _ROW)


def _project(repo: Repo, *files: str, folder: str = "", extra: str = "") -> None:
    repo.write(f"{folder}pyproject.toml", _PROJECT + extra)
    repo.write(f"{folder}uv.lock", "")
    for name in files:
        repo.write(f"{folder}{name}", "")


@pytest.mark.long
def test_a_package_whose_every_folder_has_init_passes(repo: Repo) -> None:
    _project(repo, "src/app/__init__.py", "src/app/a/__init__.py", "src/app/a/m.py", "src/app/data/seed.json", "tests/unit/test_a.py")
    assert _row(repo).verdict is Verdict.PASSING


@pytest.mark.long
@pytest.mark.parametrize(
    ("files", "bare"),
    [
        (("src/app/__init__.py", "src/app/samples/s.py"), "src/app/samples"),
        (("src/app/__init__.py", "src/app/a/b/__init__.py"), "src/app/a"),
        (("src/app/__init__.py", "src/app/a/__init__.pyi", "src/app/a/m.py"), "src/app/a"),
        (("src/app/__init__.py", "src/app/.hidden/m.py"), "src/app/.hidden"),
        (("src/app/m.py",), "src/app"),
        (("app/__init__.py", "app/a/m.py"), "app/a"),
    ],
)
def test_a_bare_folder_under_a_root_package_fails_and_names_it(repo: Repo, files: tuple[str, ...], bare: str) -> None:
    _project(repo, *files)
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert bare in row.evidence
    assert f"{bare}/__init__.py" in row.remediation
    assert f"blueprint exception add override {_ROW}" in row.remediation


@pytest.mark.long
def test_an_untracked_folder_is_judged_and_an_ignored_one_is_not(repo: Repo) -> None:
    _project(repo, "src/app/__init__.py")
    repo.write(".gitignore", "src/app/gen/\n")
    repo.commit()
    repo.write("src/app/gen/g.py", "")
    assert next(r for r in run(repo.root, concern="stack", env=repo.env).rows if r.id == _ROW).verdict is Verdict.PASSING
    repo.write("src/app/new/n.py", "")
    row = next(r for r in run(repo.root, concern="stack", env=repo.env).rows if r.id == _ROW)
    assert "src/app/new" in row.evidence


def test_a_uv_workspace_member_is_judged(repo: Repo) -> None:
    repo.write("pyproject.toml", _PROJECT + '[tool.uv.workspace]\nmembers = ["packages/*"]\n')
    repo.write("uv.lock", "")
    _project(repo, "src/lib/__init__.py", "src/lib/recipes/r.py", folder="packages/lib/")
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert "packages/lib/src/lib/recipes" in row.evidence


@pytest.mark.long
@pytest.mark.parametrize("key", ['root_package = "extra"', 'root_packages = ["extra"]'])
def test_an_import_linter_root_package_is_judged(repo: Repo, key: str) -> None:
    _project(repo, "extra/a/m.py", extra=f"[tool.importlinter]\n{key}\n")
    assert "extra" in _row(repo).evidence


@pytest.mark.parametrize(
    ("folder", "sample"),
    [
        ("tests/fixtures/tool/", True),
        ("evals/case/fixtures/tool/", True),
        ("evals/case/", False),
        ("testdata/tool/", False),
        ("fixtures/tool/", False),
    ],
)
def test_a_project_is_judged_unless_it_is_sample_data(repo: Repo, folder: str, *, sample: bool) -> None:
    _project(repo, "src/app/__init__.py")
    _project(repo, "src/lib/m.py", folder=folder)
    row = _row(repo)
    if sample:
        assert row.verdict is Verdict.PASSING
        return
    assert row.verdict is Verdict.FAILING
    assert f"{folder}src/lib" in row.evidence


def test_a_scoped_override_excuses_one_folder_only(repo: Repo) -> None:
    _project(repo, "src/app/__init__.py", "src/app/samples/s.py", "src/app/other/o.py")
    repo.write(
        ".config/blueprint.toml",
        f'[[override]]\nid = "{_ROW}"\nscope = "src/app/samples"\nreason = "sample jobs"\ndecided_by = "owner"\n'
        "confirmed_on = 2026-01-01\nexpires = 2030-01-01\n",
    )
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert "src/app/other" in row.evidence
    assert "src/app/samples" not in row.evidence.split("excused")[0]


def test_a_workspace_member_folder_named_like_its_root_package_is_not_judged_as_a_package(repo: Repo) -> None:
    _project(repo, extra='[tool.uv.workspace]\nmembers = ["*"]\n[tool.importlinter]\nroot_packages = ["base"]\n')
    _project(repo, "src/base/__init__.py", "tests/test_a.py", folder="base/")
    assert _row(repo).verdict is Verdict.PASSING
