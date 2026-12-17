"""shelf-pv71: `lint-paths` must cover every tracked .py, or a new folder goes unlinted."""

from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint.model import Verdict
from blueprint.runner import Row, run

if TYPE_CHECKING:
    from blueprint.testing import Repo

ROW = "gate.lint-paths-cover-python"


def _row(repo: Repo) -> Row:
    return {r.id: r for r in run(repo.root, concern="gate", env=repo.env).rows}[ROW]


def _setup(repo: Repo, paths: str) -> None:
    repo.write("pyproject.toml", f'[project]\nname = "x"\n[tool.blueprint.gate]\nlint-paths = {paths}\n')
    repo.write("packages/a/m.py", "x = 1\n")
    repo.write("tools/t.py", "x = 1\n")
    repo.write("conftest.py", "x = 1\n")
    repo.commit()


def test_no_lint_paths_means_the_repo_root_and_is_not_applicable(repo: Repo) -> None:
    repo.write("pyproject.toml", '[project]\nname = "x"\n')
    repo.write("newdir/m.py", "x = 1\n")
    repo.commit()
    assert _row(repo).verdict is Verdict.NOT_APPLICABLE


def test_paths_covering_every_tracked_py_pass(repo: Repo) -> None:
    _setup(repo, '["packages", "tools", "conftest.py"]')
    assert _row(repo).verdict is Verdict.PASSING


def test_a_tracked_py_outside_the_paths_fails_and_names_it(repo: Repo) -> None:
    _setup(repo, '["packages", "conftest.py"]')
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert "tools" in row.evidence
    assert "lint-paths" in row.remediation


def test_dot_covers_everything(repo: Repo) -> None:
    _setup(repo, '["."]')
    assert _row(repo).verdict is Verdict.PASSING


def test_a_folder_prefix_is_not_a_sibling_name(repo: Repo) -> None:
    _setup(repo, '["pack", "tools", "conftest.py"]')  # `pack` is not `packages`
    assert _row(repo).verdict is Verdict.FAILING


def test_a_file_ruff_excludes_is_not_unlinted(repo: Repo) -> None:
    repo.write(
        "pyproject.toml",
        '[project]\nname = "x"\n[tool.ruff]\nextend-exclude = ["tools/gen"]\n[tool.blueprint.gate]\nlint-paths = ["packages"]\n',
    )
    repo.write("packages/a/m.py", "x = 1\n")
    repo.write("tools/gen/t.py", "x = 1\n")
    repo.commit()
    assert _row(repo).verdict is Verdict.PASSING


def test_dot_slash_and_trailing_slash_spellings_cover_like_the_plain_ones(repo: Repo) -> None:
    _setup(repo, '["./packages", "tools/", "./conftest.py"]')
    assert _row(repo).verdict is Verdict.PASSING


# --- shelf-meqv: with the Python stack in backend/ the recipe runs ruff there, so entries are backend-relative ------------------


def _backend(repo: Repo, paths: str) -> None:
    repo.write("backend/pyproject.toml", f'[project]\nname = "x"\n[tool.blueprint.gate]\nlint-paths = {paths}\n')
    repo.write("backend/uv.lock", "version = 1\n")
    repo.write("backend/src/a/m.py", "x = 1\n")
    repo.write("backend/tests/t.py", "x = 1\n")
    repo.write(".a2kay/jobs/j.py", "x = 1\n")
    repo.write("frontend/package.json", "{}")
    repo.commit()


def test_in_backend_an_entry_names_a_folder_below_backend(repo: Repo) -> None:
    _backend(repo, '["src", "tests", "../.a2kay/jobs"]')
    assert _row(repo).verdict is Verdict.PASSING


def test_in_backend_dot_covers_backend_only_not_the_repo(repo: Repo) -> None:
    _backend(repo, '["."]')
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert ".a2kay/jobs" in row.evidence


def test_in_backend_a_missing_entry_is_named_as_the_entry_to_write(repo: Repo) -> None:
    _backend(repo, '["src", "../.a2kay/jobs"]')
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert "backend/tests" in row.evidence
    assert "'tests'" in row.remediation


def _backend_excluding_frontend(repo: Repo, paths: str) -> None:
    repo.write(
        "backend/pyproject.toml",
        f'[project]\nname = "x"\n[tool.ruff]\nextend-exclude = ["../frontend"]\n[tool.blueprint.gate]\nlint-paths = {paths}\n',
    )
    repo.write("backend/uv.lock", "version = 1\n")
    repo.write("backend/src/m.py", "x = 1\n")
    repo.write("frontend/build_stamp.py", "x = 1\n")
    repo.commit()


def test_in_backend_an_exclude_is_read_from_the_stack_folder(repo: Repo) -> None:
    """shelf-nbmm.83: `../frontend` in backend/'s ruff exclude hides `frontend/`, so the row owes no lint-paths entry for it."""
    _backend_excluding_frontend(repo, '["."]')
    row = _row(repo)
    assert row.verdict is Verdict.PASSING, row.evidence


def test_a_file_both_listed_and_excluded_leaves_the_decision_to_hidden_files(repo: Repo) -> None:
    """The circle: listed in lint-paths and excluded by ruff passes here; `stack.hidden-files` is the one row asking for the reason."""
    _backend_excluding_frontend(repo, '[".", "../frontend"]')
    row = _row(repo)
    assert row.verdict is Verdict.PASSING, row.evidence
