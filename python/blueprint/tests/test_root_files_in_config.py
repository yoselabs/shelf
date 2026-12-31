from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

import pytest
from blueprint.model import Verdict
from blueprint.runner import run

if TYPE_CHECKING:
    from blueprint.testing import Repo

_ROW = "layout.root-files-in-config"
_PYPROJECT = (
    '[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n'
    '[tool.ruff]\ncache-dir = ".cache/ruff"\n'
    '[tool.coverage.run]\ndata_file = ".cache/coverage"\n'
)


def _python(repo: Repo, pyproject: str = _PYPROJECT) -> None:
    repo.write("pyproject.toml", pyproject)
    repo.write("uv.lock", "version = 1\n")
    repo.write("src/app/__init__.py", "")
    repo.write("tests/test_app.py", "")


def _row(repo: Repo):
    rows = {r.id: r for r in run(repo.root, concern="layout", env=repo.env, today=date(2026, 12, 1)).rows}
    return rows[_ROW]


def test_a_repo_with_its_config_in_config_and_caches_in_cache_passes(repo: Repo) -> None:
    _python(repo)
    repo.write(".config/gitleaks.toml", "")
    assert _row(repo).verdict is Verdict.PASSING


@pytest.mark.parametrize(
    ("root", "moved"),
    [
        (".gitleaks.toml", ".config/gitleaks.toml"),
        (".hadolint.yaml", ".config/hadolint.yaml"),
        (".yamlfmt.yaml", ".config/yamlfmt.yaml"),
        (".dclintrc", ".config/dclintrc.json"),
        ("typos.toml", ".config/typos.toml"),
    ],
)
def test_a_movable_root_file_fails_and_the_remedy_names_the_git_mv(repo: Repo, root: str, moved: str) -> None:
    _python(repo)
    repo.write(root, "")
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert f"git mv {root} {moved}" in row.remediation
    assert root in row.evidence


def test_every_movable_file_is_named_in_one_row(repo: Repo) -> None:
    _python(repo)
    repo.write(".gitleaks.toml", "")
    repo.write(".hadolint.yaml", "")
    row = _row(repo)
    assert "git mv .gitleaks.toml .config/gitleaks.toml" in row.remediation
    assert "git mv .hadolint.yaml .config/hadolint.yaml" in row.remediation


def test_mise_files_at_the_root_are_named_with_the_exact_move(repo: Repo) -> None:
    _python(repo)
    repo.write("mise.toml", "")
    repo.write("mise.lock", "")
    row = _row(repo)
    assert "git mv mise.toml .config/mise.toml" in row.remediation
    assert "git mv mise.lock .config/mise.lock" in row.remediation


def _two_projects(repo: Repo) -> None:
    _python(repo)
    repo.write("web/package.json", "{}\n")


@pytest.mark.parametrize("name", ["compose.yml", "compose.yaml"])
def test_a_root_image_file_in_a_repo_of_two_projects_fails_with_the_git_mv_and_the_path_edits(repo: Repo, name: str) -> None:
    _two_projects(repo)
    repo.write(name, "")
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert f"git mv {name} deploy/{name}" in row.remediation
    assert "build.context" in row.remediation
    assert "deploy/" in row.evidence or name in row.evidence


def test_a_root_dockerfile_without_a_clear_owner_reports_ambiguity(repo: Repo) -> None:
    _two_projects(repo)
    repo.write("Dockerfile", "FROM scratch\n")
    repo.git("add", "-A")
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert "no clear owner" in row.evidence
    assert "blueprint apply" in row.remediation
    assert "git mv Dockerfile deploy/" not in row.remediation


@pytest.mark.parametrize("name", ["Dockerfile", "deploy/Dockerfile", "deploy/Containerfile"])
def test_a_service_image_away_from_its_owner_is_moved_by_apply(repo: Repo, name: str) -> None:
    _two_projects(repo)
    repo.write(name, "FROM scratch\nCOPY web/package.json /app/\n")
    repo.git("add", "-A")
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert "service web" in row.evidence
    assert "blueprint apply" in row.remediation


def test_a_dockerfile_in_a_project_folder_never_fails(repo: Repo) -> None:
    _two_projects(repo)
    repo.write("web/Dockerfile", "")
    repo.write("deploy/Dockerfile", "")
    repo.write("deploy/compose.yml", "")
    assert _row(repo).verdict is Verdict.PASSING


def test_a_root_dockerfile_of_a_single_project_repo_never_fails(repo: Repo) -> None:
    _python(repo)
    repo.write("Dockerfile", "")
    repo.write("compose.yml", "")
    assert _row(repo).verdict is Verdict.PASSING


def test_a_tool_that_may_not_move_is_never_listed(repo: Repo) -> None:
    _python(repo)
    for name in ("justfile", "package.json", "Dockerfile", "compose.yml"):
        repo.write(name, "{}" if name == "package.json" else "")
    row = _row(repo)
    assert row.verdict is Verdict.PASSING, row.remediation


def test_a_cache_setting_left_at_the_tool_default_fails_with_the_exact_setting(repo: Repo) -> None:
    _python(repo, '[project]\nname = "app"\nversion = "0"\n[tool.ruff]\nline-length = 100\n[tool.pytest.ini_options]\ntimeout = 5\n')
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert 'cache-dir = ".cache/ruff"' in row.remediation
    assert "cache_dir" not in row.remediation
    assert "[tool.coverage.run]" not in row.remediation


def test_a_cache_in_another_config_file_is_not_judged(repo: Repo) -> None:
    _python(repo, '[project]\nname = "app"\nversion = "0"\n[tool.ruff]\nline-length = 100\n')
    repo.write("ruff.toml", "line-length = 100\n")
    repo.write("pytest.ini", "[pytest]\n")
    assert _row(repo).verdict is Verdict.PASSING


def test_a_repo_with_no_pyproject_and_no_movable_file_passes(repo: Repo) -> None:
    repo.write("README.md", "x\n")
    assert _row(repo).verdict in {Verdict.PASSING, Verdict.NOT_APPLICABLE}


def test_a_dated_waiver_passes_the_row(repo: Repo) -> None:
    _python(repo)
    repo.write(".gitleaks.toml", "")
    repo.write(
        ".config/blueprint.toml",
        f'[[tool.blueprint.waivers]]\nid = "{_ROW}"\nreason = "moves with the next acme change"\n'
        f'since = "2026-12-01"\nuntil = "2026-12-31"\n',
    )
    row = _row(repo)
    assert row.verdict is Verdict.PASSING
    assert "waived until 2026-12-31" in row.evidence


def test_the_remedy_says_a_flag_is_needed_in_every_recipe(repo: Repo) -> None:
    _python(repo)
    repo.write(".hadolint.yaml", "")
    assert "flag is needed in every recipe" in _row(repo).remediation


def test_a_root_gate_inputs_file_fails_with_the_exact_move(repo: Repo) -> None:
    _python(repo)
    repo.write("gate-inputs.toml", "")
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert "git mv gate-inputs.toml .config/gate-inputs.toml" in row.remediation


def test_a_yaml_dclintrc_is_converted_to_json_not_renamed_to_a_json_name(repo: Repo) -> None:
    _python(repo)
    repo.write(".dclintrc", "# why\nrules:\n  service-keys-order: 0\n")
    row = _row(repo)
    assert "git mv .dclintrc .config/dclintrc.json" not in row.remediation
    assert "YAML" in row.remediation
    assert ".config/dclintrc.json" in row.remediation
    assert "comments" in row.remediation


def test_a_json_dclintrc_is_still_a_plain_git_mv(repo: Repo) -> None:
    _python(repo)
    repo.write(".dclintrc", '{"rules": {}}\n')
    assert "git mv .dclintrc .config/dclintrc.json" in _row(repo).remediation


def _backend(repo: Repo, ruff: str, coverage: str) -> None:
    repo.write(
        "backend/pyproject.toml",
        f'[project]\nname = "app"\nversion = "0"\n[tool.ruff]\ncache-dir = "{ruff}"\n[tool.coverage.run]\ndata_file = "{coverage}"\n',
    )
    repo.write("backend/uv.lock", "version = 1\n")
    repo.write("backend/src/app/__init__.py", "")


def test_in_backend_a_cache_left_at_the_default_is_told_the_setting_with_dot_dot(repo: Repo) -> None:
    _backend(repo, ".ruff_cache", ".coverage")
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert 'cache-dir = "../.cache/ruff"' in row.remediation
    assert 'data_file = "../.cache/coverage"' in row.remediation


def test_in_backend_caches_under_the_repo_cache_folder_pass(repo: Repo) -> None:
    _backend(repo, "../.cache/ruff", "../.cache/coverage")
    assert _row(repo).verdict is Verdict.PASSING
