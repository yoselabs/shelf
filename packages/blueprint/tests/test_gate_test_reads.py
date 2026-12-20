"""A `reads` glob a test unit declares from the repo root matches nothing below its module folder (shelf-nbmm.197).

a2kay's `backend/pyproject.toml` lists `contract/**`, `frontend/dist/*` and `deploy/Dockerfile`: folders beside `backend/`, so each
matched nothing from `backend/` and a change to them never changed the unit's key. `blueprint gate test` named them only when it ran.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint.model import Verdict
from blueprint.runner import run_audit

if TYPE_CHECKING:
    from blueprint.testing import Repo

ROW = "gate.test-reads-match"
_UNITS = """[project]
name = "app"
version = "0"
requires-python = ">=3.12"

[tool.blueprint.test.units.usecases]
paths = ["tests/usecases"]
reads = ["frontend/dist/*"]

[tool.blueprint.test.units.repo]
paths = ["tests/tools"]
reads = ["tools/**", "contract/**", "frontend/dist/*", "deploy/Dockerfile", "pyproject.toml"]
"""


def _row(repo: Repo) -> tuple[Verdict, str]:
    row = {r.id: r for r in run_audit(repo.root, concern="gate", env=repo.env).rows}[ROW]
    return row.verdict, f"{row.evidence} {row.remediation}"


def _a2kay(repo: Repo, manifest: str = _UNITS) -> None:
    repo.write("backend/pyproject.toml", manifest)
    repo.write("backend/uv.lock", "version = 1\n")
    repo.write("backend/tests/usecases/test_a.py", "def test_a() -> None: ...\n")
    repo.write("backend/tests/tools/test_b.py", "def test_b() -> None: ...\n")
    repo.write("backend/tools/contract.py", "")
    repo.write("contract/schema.json", "{}")
    repo.write("frontend/dist/app.js", "")
    repo.write("deploy/Dockerfile", "FROM scratch\n")
    repo.commit()


def test_each_glob_that_matches_nothing_below_the_module_folder_is_named_with_its_fix(repo: Repo) -> None:
    _a2kay(repo)
    verdict, text = _row(repo)
    assert verdict is Verdict.FAILING
    assert "backend/pyproject.toml unit repo: reads `contract/**` matches no tracked file below backend/" in text
    assert "backend/pyproject.toml unit usecases: reads `frontend/dist/*` matches no tracked file below backend/" in text
    assert "unit repo: `contract/**` -> `../contract/**`" in text
    assert "unit repo: `deploy/Dockerfile` -> `../deploy/Dockerfile`" in text
    assert "`tools/**` matches no" not in text
    assert "`pyproject.toml` matches no" not in text


def test_the_printed_fix_turns_the_row_green(repo: Repo) -> None:
    _a2kay(
        repo,
        _UNITS.replace('"contract/**"', '"../contract/**"')
        .replace('"frontend/dist/*"', '"../frontend/dist/*"')
        .replace('"deploy/Dockerfile"', '"../deploy/Dockerfile"'),
    )
    verdict, text = _row(repo)
    assert verdict is Verdict.PASSING, text


def test_a_glob_that_matches_nothing_anywhere_is_to_be_deleted(repo: Repo) -> None:
    _a2kay(repo, _UNITS.replace('"deploy/Dockerfile"', '"nowhere/*"'))
    _, text = _row(repo)
    assert "unit repo: delete `nowhere/*`" in text


def test_a_glob_that_matches_only_an_untracked_ignored_file_is_dead(repo: Repo) -> None:
    repo.write(".gitignore", "backend/build/\n")
    _a2kay(repo, _UNITS.replace('"deploy/Dockerfile"', '"build/*"'))
    repo.write("backend/build/out.js", "")
    assert "unit repo: reads `build/*` matches no tracked file" in _row(repo)[1]


def test_a_repo_whose_units_declare_no_reads_is_not_concerned(repo: Repo) -> None:
    _a2kay(
        repo,
        _UNITS.replace('reads = ["frontend/dist/*"]\n', "").replace(
            'reads = ["tools/**", "contract/**", "frontend/dist/*", "deploy/Dockerfile", "pyproject.toml"]\n', ""
        ),
    )
    assert _row(repo)[0] is Verdict.NOT_APPLICABLE
