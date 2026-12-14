"""`layout.blueprint-parts-in-config` (ADR 0035): the rendered justfile parts live in `.config/blueprint/`, not `.blueprint/`."""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from blueprint import render
from blueprint.model import Verdict
from blueprint.runner import run

if TYPE_CHECKING:
    from blueprint.testing import Repo

_ROW = "layout.blueprint-parts-in-config"
_PYPROJECT = (
    '[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n'
    '[tool.ruff]\ncache-dir = ".cache/ruff"\n'
    '[tool.coverage.run]\ndata_file = ".cache/coverage"\n'
)


def _python(repo: Repo) -> None:
    repo.write("pyproject.toml", _PYPROJECT)
    repo.write("uv.lock", "version = 1\n")
    repo.write("src/app/__init__.py", "")
    repo.write("tests/test_app.py", "")


def _row(repo: Repo):
    rows = {r.id: r for r in run(repo.root, concern="layout", env=repo.env, today=date(2026, 12, 1)).rows}
    return rows[_ROW]


def test_a_repo_with_its_parts_in_config_passes(repo: Repo) -> None:
    _python(repo)
    repo.write(".config/blueprint/base.just", "check:\n    true\n")
    repo.write("justfile", "import '.config/blueprint/base.just'\n")
    assert _row(repo).verdict is Verdict.PASSING


def test_a_repo_that_renders_nothing_passes(repo: Repo) -> None:
    _python(repo)
    assert _row(repo).verdict is Verdict.PASSING


def test_a_repo_on_the_old_folder_fails_and_the_remedy_names_the_move_and_the_import_edit(repo: Repo) -> None:
    _python(repo)
    repo.write(".blueprint/base.just", "check:\n    true\n")
    repo.write("justfile", "import '.blueprint/base.just'\n")
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert ".blueprint/base.just" in row.evidence
    assert "git mv .blueprint .config/blueprint" in row.remediation
    assert "import '.config/blueprint/<part>'" in row.remediation
    assert "blueprint gate render" in row.remediation


def test_a_repo_whose_only_leftover_is_the_old_import_line_fails(repo: Repo) -> None:
    _python(repo)
    repo.write(".config/blueprint/base.just", "check:\n    true\n")
    repo.write("justfile", "import '.blueprint/base.just'\n")
    assert _row(repo).verdict is Verdict.FAILING


def test_the_ignored_reports_of_the_old_folder_do_not_fail_the_row(repo: Repo) -> None:
    _python(repo)
    repo.write(".blueprint/reports/README.md", "x")
    assert _row(repo).verdict is Verdict.PASSING


def test_render_moves_a_repo_off_the_old_folder(repo: Repo) -> None:
    _python(repo)
    render.write(repo.root)
    old = repo.root / ".blueprint"
    old.mkdir()
    for part in (repo.root / ".config/blueprint").iterdir():
        text = part.read_text()
        (old / part.name).write_text(text.partition("\n")[2] if part.suffix == ".just" else text)
        part.unlink()
    justfile = repo.root / "justfile"
    justfile.write_text(justfile.read_text().replace(".config/blueprint/", ".blueprint/"))
    assert render.check(repo.root) == 1
    render.write(repo.root)
    assert not list(old.glob("*.just"))
    assert ".blueprint/" not in justfile.read_text()
    assert render.check(repo.root) == 0
    assert _row(repo).verdict is Verdict.PASSING
