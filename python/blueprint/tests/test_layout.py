from __future__ import annotations

import json
from datetime import date
from typing import TYPE_CHECKING

import pytest
from blueprint.model import Verdict
from blueprint.profile import detect, load_state
from blueprint.runner import run

if TYPE_CHECKING:
    from blueprint.testing import Repo

_ROW = "layout.stacks-in-own-folders"
_TS = json.dumps({"name": "web", "scripts": {"test": "vitest run"}, "devDependencies": {"vitest": "1", "typescript": "5"}})
_TOOL = json.dumps({"name": "css", "scripts": {"build": "tailwindcss -o out.css"}, "devDependencies": {"tailwindcss": "4"}})


def _python(repo: Repo, folder: str = "") -> None:
    repo.write(f"{folder}pyproject.toml", '[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n')
    repo.write(f"{folder}uv.lock", "version = 1\n")
    repo.write(f"{folder}src/app/__init__.py", "")
    repo.write(f"{folder}tests/test_app.py", "")


def _node(repo: Repo, folder: str, package: str = _TS) -> None:
    prefix = "" if folder == "." else f"{folder}/"
    repo.write(f"{prefix}package.json", package)
    repo.write(f"{prefix}package-lock.json", "{}")


def _row(repo: Repo):
    rows = {r.id: r for r in run(repo.root, concern="layout", env=repo.env, today=date(2026, 12, 1)).rows}
    return rows[_ROW]


def test_one_code_base_at_the_root_passes(repo: Repo) -> None:
    _python(repo)
    assert _row(repo).verdict is Verdict.PASSING


def test_one_code_base_in_backend_fails_and_says_to_move_it_to_the_root(repo: Repo) -> None:
    _python(repo, "backend/")
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert "one code base (python-uv) in backend/" in row.evidence
    assert "repo root" in row.remediation


def test_a_tooling_only_package_json_is_no_stack(repo: Repo) -> None:
    _python(repo, "backend/")
    _node(repo, "frontend")
    repo.write("package.json", json.dumps({"name": "repo", "devDependencies": {"prettier": "3"}, "scripts": {"format": "prettier ."}}))
    row = _row(repo)
    assert row.verdict is Verdict.PASSING, row.evidence


def test_a_package_json_with_a_dev_script_is_a_stack(repo: Repo) -> None:
    _python(repo, "backend/")
    repo.write("package.json", json.dumps({"name": "web", "devDependencies": {"vite": "6"}, "scripts": {"dev": "vite"}}))
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert "node at the repo root" in row.evidence


def test_a_node_tool_beside_the_one_code_base_passes(repo: Repo) -> None:
    _python(repo)
    _node(repo, ".", _TOOL)
    row = _row(repo)
    assert row.verdict is Verdict.PASSING, row.evidence


def test_backend_and_frontend_folders_pass(repo: Repo) -> None:
    _python(repo, "backend/")
    _node(repo, "frontend")
    assert _row(repo).verdict is Verdict.PASSING


def test_python_at_the_root_with_a_ui_folder_fails_and_names_both_moves(repo: Repo) -> None:
    _python(repo)
    _node(repo, "ui")
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert "git mv ui frontend" in row.remediation
    assert "git mv pyproject.toml uv.lock src tests backend/" in row.remediation
    assert "python-uv at the repo root" in row.evidence
    assert "node in ui/" in row.evidence


def test_python_at_the_root_with_frontend_fails_naming_only_the_python_move(repo: Repo) -> None:
    _python(repo)
    _node(repo, "frontend")
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert "git mv pyproject.toml uv.lock src tests backend/" in row.remediation
    assert row.remediation.count("git mv") == 1


def test_two_code_bases_at_the_root_fail(repo: Repo) -> None:
    _python(repo)
    _node(repo, ".")
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert "frontend/" in row.remediation
    assert "git mv package.json package-lock.json frontend/" in row.remediation


def test_a_node_app_nested_two_folders_down_or_hidden_is_no_code_base_of_this_repo(repo: Repo) -> None:
    _python(repo)
    _node(repo, "labs/juice-shop")
    _node(repo, ".opencode")
    row = _row(repo)
    assert row.verdict is Verdict.PASSING, row.evidence


def test_a_repo_with_no_code_base_has_no_layout_to_judge(repo: Repo) -> None:
    repo.write("README.md", "docs only\n")
    assert _row(repo).verdict is Verdict.NOT_APPLICABLE


def test_a_dated_waiver_passes_the_row(repo: Repo) -> None:
    _python(repo)
    _node(repo, "ui")
    repo.write(
        ".config/blueprint.toml",
        f'[[tool.blueprint.waivers]]\nid = "{_ROW}"\nreason = "moves with the acme split"\nsince = "2026-12-01"\nuntil = "2026-12-31"\n',
    )
    row = _row(repo)
    assert row.verdict is Verdict.PASSING
    assert "waived until 2026-12-31" in row.evidence


def test_a_second_node_project_beside_frontend_is_a_second_code_base_the_row_judges(repo: Repo) -> None:
    _python(repo, "backend/")
    _node(repo, "frontend")
    _node(repo, "admin")
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert "admin/" in row.evidence


def test_a_node_project_deeper_than_one_folder_is_still_ignored(repo: Repo) -> None:
    _python(repo, "backend/")
    _node(repo, "frontend")
    _node(repo, "skill/x/ui")
    assert _row(repo).verdict is Verdict.PASSING


def test_a_second_node_package_beside_the_root_node_app_is_one_stack_not_two(repo: Repo) -> None:
    _node(repo, ".")
    _node(repo, "e2e")
    row = _row(repo)
    assert row.verdict is Verdict.PASSING, row.evidence


_SHARED = '[[shared]]\npath = "demo"\nreason = "fixtures two modules read; moving it needs both sides in one change"\n'


@pytest.mark.parametrize(
    ("python_workspace", "node_workspace", "kind"),
    [(True, True, "library"), (True, False, "application"), (False, True, "application")],
)
def test_kind_judges_every_code_base(repo: Repo, kind: str, *, python_workspace: bool, node_workspace: bool) -> None:
    _python(repo, "python/")
    if python_workspace:
        repo.write("python/pyproject.toml", '[tool.uv.workspace]\nmembers = ["*"]\n')
    _node(repo, "typescript", json.dumps({"name": "libs", "devDependencies": {"typescript": "5"}}))
    if node_workspace:
        repo.write("typescript/pnpm-workspace.yaml", "packages:\n  - '*'\n")
    assert detect(repo.root, load_state(repo.root)).kind == kind
    if kind == "library":
        assert _row(repo).verdict is Verdict.PASSING


@pytest.mark.parametrize(
    ("manifest", "workspace", "kind"),
    [
        ({}, "packages:\n  - 'lib/*'\n", "library"),
        ({}, "packages: ['lib/*']\n", "library"),
        ({"bin": "cli.js"}, "packages:\n  - 'lib/*'\n", "application"),
        ({}, "allowBuilds:\n  esbuild: true\n", "application"),
    ],
)
def test_pnpm_detection_requires_members_and_no_binary(repo: Repo, manifest: dict[str, object], workspace: str, kind: str) -> None:
    _node(repo, ".", json.dumps({"name": "lib", **manifest}))
    repo.write("pnpm-workspace.yaml", workspace)
    assert detect(repo.root, load_state(repo.root)).kind == kind


def test_library_remedies_name_language_folders(repo: Repo) -> None:
    _python(repo)
    repo.write("pyproject.toml", '[tool.uv.workspace]\nmembers = ["packages/*"]\n')
    _node(repo, "ui", json.dumps({"name": "libs", "workspaces": ["*"]}))
    repo.write("packages/one/pyproject.toml", '[project]\nname="one"\nversion="0"\n')
    row = _row(repo)
    assert "git mv ui typescript" in row.remediation
    assert "pyproject.toml uv.lock packages/one" in row.remediation
    assert "python/" in row.remediation


def test_root_node_workspace_remedy_moves_the_workspace_manifest_and_members(repo: Repo) -> None:
    _node(repo, ".", json.dumps({"name": "libs", "devDependencies": {"typescript": "5"}}))
    repo.write("pnpm-workspace.yaml", "packages:\n  - 'packages/*'\n")
    repo.write("packages/one/package.json", '{"name":"one"}')
    _python(repo, "python/")
    repo.write("python/pyproject.toml", '[tool.uv.workspace]\nmembers=["*"]\n')
    row = _row(repo)
    assert "pnpm-workspace.yaml" in row.remediation
    assert "packages/one" in row.remediation
    assert "typescript/" in row.remediation


@pytest.mark.parametrize("manifest", ["service.csproj", "go.mod", "Cargo.toml"])
def test_a_workspace_beside_another_language_app_is_not_a_library(repo: Repo, manifest: str) -> None:
    _python(repo)
    repo.write("pyproject.toml", '[tool.uv.workspace]\nmembers=["packages/*"]\n')
    repo.write(f"service/{manifest}", "")
    assert detect(repo.root, load_state(repo.root)).kind == "application"


def _two_at_the_root_with_demo(repo: Repo, config: str = "") -> None:
    _python(repo)
    _node(repo, ".")
    repo.write("demo/sample.py", "x = 1\n")
    repo.write("demo/sample.ts", "export const x = 1\n")
    if config:
        repo.write(".config/blueprint.toml", config)


def test_an_undeclared_shared_folder_is_still_asked_to_move(repo: Repo) -> None:
    _two_at_the_root_with_demo(repo)
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert "demo" in row.remediation


def test_a_declared_shared_folder_is_not_asked_to_move(repo: Repo) -> None:
    _two_at_the_root_with_demo(repo, _SHARED)
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert "demo" not in row.remediation


def test_a_shared_folder_without_a_reason_is_a_problem(repo: Repo) -> None:
    from blueprint.profile import load_state  # noqa: PLC0415

    _two_at_the_root_with_demo(repo, '[[shared]]\npath = "demo"\n')
    assert any("shared" in p and "reason" in p for p in load_state(repo.root, date(2026, 12, 1)).problems)
