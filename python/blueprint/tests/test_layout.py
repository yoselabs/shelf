from __future__ import annotations

import json
from datetime import date
from typing import TYPE_CHECKING

import pytest
from blueprint.model import Verdict
from blueprint.profile import detect, load_state
from blueprint.runner import run
from blueprint.stacks.node.testing import node_workspace

if TYPE_CHECKING:
    from blueprint.testing import Repo

_ROW = "layout.stacks-in-own-folders"
_TS = json.dumps({"name": "web", "devDependencies": {"vitest": "1", "typescript": "5"}})


def test_layout_ownership_keeps_nested_and_manifestless_node_parts(repo: Repo) -> None:
    node_workspace(repo)
    repo.write("pnpm-lock.yaml", "lockfileVersion: '9.0'\n")
    assert _row(repo).verdict is Verdict.PASSING
    repo.write("shipped/main.js", "export {};\n")
    repo.declare_module("shipped")
    assert _row(repo).verdict is Verdict.PASSING


def _python(repo: Repo, folder: str = ".") -> None:
    repo.write(f"{folder}/pyproject.toml", '[project]\nname="app"\nversion="0"\n')
    repo.write(f"{folder}/uv.lock", "version = 1\n")
    repo.write(f"{folder}/src/app/__init__.py", "")


def _node(repo: Repo, folder: str, package: str = _TS) -> None:
    repo.write(f"{folder}/package.json", package)
    repo.write(f"{folder}/pnpm-lock.yaml", "")
    repo.declare_module(folder)
    repo.write(f"{folder}/src/app.ts", "export const ready = true\n")


def _row(repo: Repo):
    return next(r for r in run(repo.root, concern="layout", env=repo.env, today=date(2026, 12, 1)).rows if r.id == _ROW)


@pytest.mark.parametrize(("python", "node"), [(".", "."), ("backend", "frontend"), ("python", "typescript"), ("api", "web"), (".", "ui")])
def test_manifest_roots_pass_independent_of_folder_names(repo: Repo, python: str, node: str) -> None:
    _python(repo, python)
    _node(repo, node)
    assert _row(repo).verdict is Verdict.PASSING


def test_a_standalone_python_root_in_a_folder_is_covered(repo: Repo) -> None:
    _python(repo, "backend")
    assert _row(repo).verdict is Verdict.PASSING


@pytest.mark.parametrize("folder", ["services/api", "services/deep/api"])
def test_an_undetected_single_python_root_fails_with_a_gate_explanation(repo: Repo, folder: str) -> None:
    _python(repo, folder)
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert folder in row.evidence
    assert "gate" in row.remediation


@pytest.mark.parametrize(
    ("language", "manifest", "workspace"),
    [
        ("python", "pyproject.toml", '[tool.uv.workspace]\nmembers=["packages/*"]\n'),
        ("node", "package.json", '{"workspaces":["packages/*"]}'),
    ],
)
def test_unlisted_packages_fail_with_the_workspace_fix(repo: Repo, language: str, manifest: str, workspace: str) -> None:
    repo.write(manifest, workspace)
    repo.write(f"packages/listed/{manifest}", "{}" if language == "node" else "")
    repo.write(f"services/missed/{manifest}", "{}" if language == "node" else "")
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert "services/missed" in row.evidence
    assert "workspace" in row.remediation
    assert ("members" if language == "python" else "packages") in row.remediation


def test_packages_that_the_gate_infers_as_a_workspace_need_a_declaration(repo: Repo) -> None:
    _python(repo)
    _python(repo, "packages/worker")
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert "workspace" in row.remediation


@pytest.mark.parametrize("folder", [".", "packages/member"])
def test_workspace_test_paths_outside_the_adapters_plan_fail(repo: Repo, folder: str) -> None:
    _python(repo)
    repo.write("pyproject.toml", '[tool.uv.workspace]\nmembers=["packages/*"]\n')
    _python(repo, "packages/member")
    repo.write(f"{folder}/checks/test_contract.py", "def test_contract():\n    assert False\n")
    with (repo.root / folder / "pyproject.toml").open("a") as manifest:
        manifest.write('[tool.pytest.ini_options]\ntestpaths=["checks"]\n')
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert "checks" in row.evidence
    assert "test" in row.remediation


def test_workspace_members_with_the_same_folder_name_fail_until_the_adapter_can_distinguish_them(repo: Repo) -> None:
    _python(repo)
    repo.write("pyproject.toml", '[tool.uv.workspace]\nmembers=["packages/*/*"]\n')
    _python(repo, "packages/first/api")
    _python(repo, "packages/second/api")
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert "member" in row.evidence
    assert "gate" in row.remediation


@pytest.mark.parametrize("file", ["src/app.py", "backend/app.py", "frontend/app.ts", "deep/service/app.py", "loose.ts"])
def test_code_outside_any_manifest_root_fails(repo: Repo, file: str) -> None:
    repo.write(file, "")
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert file in row.evidence
    assert "manifest" in row.remediation


@pytest.mark.parametrize("folder", ["scripts", "tools", "tests", "examples", "docs", "deploy", "generated", "dist", "tests/fixtures/app"])
def test_support_and_generated_code_are_left_alone(repo: Repo, folder: str) -> None:
    _python(repo, "api")
    repo.write(f"{folder}/helper.py", "")
    assert _row(repo).verdict is Verdict.PASSING


def test_declared_modules_are_left_alone(repo: Repo) -> None:
    _python(repo, "api")
    repo.write("shared/helper.py", "")
    repo.declare_module("shared", stack="python")
    assert _row(repo).verdict is Verdict.PASSING


def test_declared_module_build_outputs_are_left_alone(repo: Repo) -> None:
    _python(repo, "api")
    _node(repo, "ui")
    repo.write("api/src/static/assets/app.js", "")
    config = repo.root / ".config/blueprint.toml"
    config.write_text(config.read_text() + 'build = "api/src/static"\n')
    assert _row(repo).verdict is Verdict.PASSING


@pytest.mark.parametrize("second", ["admin", "skill/x/ui", "e2e"])
def test_standalone_node_roots_each_get_their_own_gate_plan(repo: Repo, second: str) -> None:
    _node(repo, ".")
    _node(repo, second)
    assert _row(repo).verdict is Verdict.PASSING


@pytest.mark.parametrize("second", ["admin", "skill/x/ui", "e2e"])
def test_a_second_node_root_without_a_lockfile_fails(repo: Repo, second: str) -> None:
    _node(repo, ".")
    _node(repo, second)
    (repo.root / second / "pnpm-lock.yaml").unlink()
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert second in row.evidence
    assert "lockfile" in row.remediation


def test_a_node_workspace_and_listed_members_are_one_root(repo: Repo) -> None:
    _node(repo, ".")
    repo.write("pnpm-workspace.yaml", "packages: ['packages/*']\n")
    repo.write("packages/member/package.json", "{}")
    assert _row(repo).verdict is Verdict.PASSING


def test_a_repo_without_code_has_no_layout_to_judge(repo: Repo) -> None:
    repo.write("README.md", "docs only\n")
    assert _row(repo).verdict is Verdict.NOT_APPLICABLE


@pytest.mark.parametrize("manifest", ["go.mod", "Cargo.toml"])
def test_roots_without_a_rendered_language_gate_fail_at_any_depth(repo: Repo, manifest: str) -> None:
    _python(repo)
    repo.write(f"services/deep/extra/{manifest}", "")
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert "services/deep/extra" in row.evidence
    assert "gate" in row.remediation


@pytest.mark.parametrize("manifest", ["service.csproj", "go.mod", "Cargo.toml"])
def test_a_workspace_beside_another_language_app_is_not_a_library(repo: Repo, manifest: str) -> None:
    _python(repo)
    repo.write("pyproject.toml", '[tool.uv.workspace]\nmembers=["packages/*"]\n')
    repo.write(f"service/{manifest}", "")
    assert detect(repo.root, load_state(repo.root)).kind == "application"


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


def test_a_shared_folder_without_a_reason_is_a_problem(repo: Repo) -> None:
    _python(repo)
    repo.write(".config/blueprint.toml", '[[shared]]\npath = "demo"\n')
    assert any("shared" in p and "reason" in p for p in load_state(repo.root, date(2026, 12, 1)).problems)


def test_javascript_assets_inside_a_python_root_are_owned(repo: Repo) -> None:
    _python(repo)
    repo.write("src/app/static/dashboard.js", "export const ready = true\n")
    assert _row(repo).verdict is Verdict.PASSING


@pytest.mark.parametrize("ui", [False, True])
def test_tooling_manifests_need_no_node_gate(repo: Repo, *, ui: bool) -> None:
    repo.write("package.json", '{"devDependencies":{"prettier":"1"}}')
    if ui:
        _node(repo, "ui")
        repo.write("ui/src/app.ts", "export const ready = true\n")
    assert _row(repo).verdict is Verdict.PASSING


def test_python_tool_configuration_adds_no_gate(repo: Repo) -> None:
    repo.write("config/pyproject.toml", "[tool.ruff]\nline-length=100\n")
    assert _row(repo).verdict is Verdict.PASSING
