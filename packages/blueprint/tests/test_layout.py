"""`layout.stacks-in-own-folders` (ADR 0034): two code bases means backend/ and frontend/, never one of them at the root."""

from __future__ import annotations

import json
from datetime import date
from typing import TYPE_CHECKING

from blueprint.model import Verdict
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
    """Owner 2026-12-18 (shelf-nbmm.112): one stack means the root is the service; `backend/` alone is a folder for nothing."""
    _python(repo, "backend/")
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert "one code base (python-uv) in backend/" in row.evidence
    assert "repo root" in row.remediation


def test_a_tooling_only_package_json_is_no_stack(repo: Repo) -> None:
    """devDependencies only, no dev or start script, no framework: a tool at the root beside backend/ and frontend/."""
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
    """shelf-nbmm.66: stack_roots kept the first node root, so `admin/` beside `frontend/` was never seen."""
    _python(repo, "backend/")
    _node(repo, "frontend")
    _node(repo, "admin")
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert "admin/" in row.evidence


def test_a_node_project_deeper_than_one_folder_is_still_ignored(repo: Repo) -> None:
    """ADR 0034 (owner, 2026-12-16): a project two folders down is a lab or a vendored app, no code base."""
    _python(repo, "backend/")
    _node(repo, "frontend")
    _node(repo, "skill/x/ui")
    assert _row(repo).verdict is Verdict.PASSING


def test_a_second_node_package_beside_the_root_node_app_is_one_stack_not_two(repo: Repo) -> None:
    """Corpus 0.44.0: a root app plus an `e2e/` or archived node folder is one stack; nothing to split off."""
    _node(repo, ".")
    _node(repo, "e2e")
    row = _row(repo)
    assert row.verdict is Verdict.PASSING, row.evidence


_SHARED = '[[shared]]\npath = "demo"\nreason = "fixtures two modules read; moving it needs both sides in one change"\n'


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
    """shelf-nbmm.86: `[[shared]]` names a folder two modules read; the layout row leaves it where it is."""
    _two_at_the_root_with_demo(repo, _SHARED)
    row = _row(repo)
    assert row.verdict is Verdict.FAILING  # two code bases at the root still fail
    assert "demo" not in row.remediation


def test_a_shared_folder_without_a_reason_is_a_problem(repo: Repo) -> None:
    from blueprint.profile import load_state  # noqa: PLC0415

    _two_at_the_root_with_demo(repo, '[[shared]]\npath = "demo"\n')
    assert any("shared" in p and "reason" in p for p in load_state(repo.root, date(2026, 12, 1)).problems)
