from __future__ import annotations

import json
from datetime import date
from typing import TYPE_CHECKING

from blueprint.model import Verdict
from blueprint.runner import run
from blueprint.stacks.node.testing import node_workspace

if TYPE_CHECKING:
    from blueprint.testing import Repo

_ROW = "layout.service-structure"
_TS = json.dumps({"name": "web", "scripts": {"test": "vitest run"}, "devDependencies": {"vitest": "1", "typescript": "5"}})


def test_nested_manifest_part_is_a_service_without_declarations(repo: Repo) -> None:
    node_workspace(repo)
    row, _ = _result(repo)
    assert row.verdict is Verdict.PASSING
    assert "frontend/e2e (node)" in row.evidence
    repo.declare_module("frontend")
    repo.declare_module("frontend/e2e")
    assert _result(repo)[0].evidence == row.evidence


def _python(repo: Repo, folder: str = "", package: str = "src/app") -> None:
    repo.write(f"{folder}pyproject.toml", '[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n')
    repo.write(f"{folder}uv.lock", "version = 1\n")
    repo.write(f"{folder}{package}/__init__.py", "")
    repo.write(f"{folder}tests/test_app.py", "")


def _node(repo: Repo, folder: str = "") -> None:
    repo.write(f"{folder}package.json", _TS)
    repo.write(f"{folder}package-lock.json", "{}")
    repo.write(f"{folder}tsconfig.json", "{}")
    repo.write(f"{folder}src/main.ts", "export const x = 1\n")


def _result(repo: Repo):
    result = run(repo.root, concern="layout", env=repo.env, today=date(2026, 12, 18))
    return {r.id: r for r in result.rows}[_ROW], result.notices


def test_a_python_service_with_src_and_tests_beside_it_passes(repo: Repo) -> None:
    _python(repo)
    row, _ = _result(repo)
    assert row.verdict is Verdict.PASSING, row.evidence


def test_a_python_package_beside_pyproject_without_src_fails_by_name(repo: Repo) -> None:
    _python(repo, package="app")
    row, _ = _result(repo)
    assert row.verdict is Verdict.FAILING
    assert "app/" in row.evidence
    assert "src/" in row.remediation


def test_tests_inside_the_shipped_package_fail(repo: Repo) -> None:
    _python(repo)
    repo.write("src/app/tests/test_inner.py", "")
    row, _ = _result(repo)
    assert row.verdict is Verdict.FAILING
    assert "src/app/tests" in row.evidence


def test_a_folder_of_26_code_files_fails_and_25_passes(repo: Repo) -> None:
    _python(repo)
    for i in range(24):
        repo.write(f"src/app/m{i}.py", "")
    row, _ = _result(repo)
    assert row.verdict is Verdict.PASSING, row.evidence
    repo.write("src/app/m24.py", "")
    row, _ = _result(repo)
    assert row.verdict is Verdict.FAILING
    assert "src/app/ holds 26 files" in row.evidence


def test_an_unparseable_file_explains_the_missing_grouping_advice(repo: Repo) -> None:
    _python(repo)
    for i in range(25):
        repo.write(f"src/app/m{i}.py", "broken = [" if i == 0 else "")
    row, notices = _result(repo)
    assert row.verdict is Verdict.FAILING
    assert any("src/app/m0.py" in n and "import" in n and "parse" in n for n in notices)


def test_a_file_over_500_lines_warns_and_over_800_fails(repo: Repo) -> None:
    _python(repo)
    repo.write("src/app/long.py", "x = 1\n" * 678)
    row, notices = _result(repo)
    assert row.verdict is Verdict.PASSING, row.evidence
    assert any("src/app/long.py" in n and "678" in n for n in notices)
    repo.write("src/app/long.py", "x = 1\n" * 801)
    row, _ = _result(repo)
    assert row.verdict is Verdict.FAILING
    assert "src/app/long.py" in row.evidence


def test_a_node_service_has_no_src_rule_src_is_pythons_layout(repo: Repo) -> None:
    _node(repo)
    repo.write("main.ts", "export const y = 2\n")
    repo.write("app.test.ts", "export {}\n")
    row, _ = _result(repo)
    assert row.verdict is Verdict.PASSING, row.evidence


def test_each_service_is_judged_at_its_own_path(repo: Repo) -> None:
    _python(repo, "backend/")
    _node(repo, "frontend/")
    for i in range(26):
        repo.write(f"frontend/src/c{i}.ts", "")
    row, _ = _result(repo)
    assert row.verdict is Verdict.FAILING
    assert "frontend/src/ holds 27 files" in row.evidence
    assert "backend" not in row.evidence


def test_a_declared_module_is_judged_where_it_is_declared(repo: Repo) -> None:
    _python(repo, "svc/", package="app")
    repo.write(".config/blueprint.toml", '[[module]]\npath = "svc"\nstack = "python"\n')
    row, _ = _result(repo)
    assert row.verdict is Verdict.FAILING
    assert "svc/app/" in row.evidence


def test_a_uv_workspace_root_is_not_a_service_its_members_are_libraries(repo: Repo) -> None:
    repo.write("pyproject.toml", '[project]\nname = "ws"\nversion = "0"\n[tool.uv.workspace]\nmembers = ["packages/*"]\n')
    repo.write("uv.lock", "version = 1\n")
    repo.write("packages/lib/pyproject.toml", '[project]\nname = "lib"\nversion = "0"\n')
    for i in range(30):
        repo.write(f"packages/lib/lib/m{i}.py", "")
    row, _ = _result(repo)
    assert row.verdict is Verdict.NOT_APPLICABLE, row.evidence


def test_a_tooling_manifest_is_named_once_and_never_judged_as_a_service(repo: Repo) -> None:
    _python(repo)
    repo.write("package.json", json.dumps({"name": "t", "devDependencies": {"prettier": "3"}, "scripts": {"format": "prettier ."}}))
    row, notices = _result(repo)
    assert row.verdict is Verdict.PASSING, row.evidence
    assert sum("is tooling" in n for n in notices) == 1


def test_a_tools_dotfile_config_is_not_source(repo: Repo) -> None:
    _node(repo)
    repo.write(".dependency-cruiser.cjs", "module.exports = {}\n")
    repo.write("web/.eslintrc.cjs", "module.exports = {}\n")
    row, _ = _result(repo)
    assert row.verdict is Verdict.PASSING, row.evidence


def test_a_dev_folder_of_scripts_is_no_finding_in_a_node_service(repo: Repo) -> None:
    _node(repo)
    repo.write("dev/dev-server.mjs", "export {}\n")
    row, _ = _result(repo)
    assert row.verdict is Verdict.PASSING, row.evidence


def test_a_node_service_still_obeys_the_folder_cap(repo: Repo) -> None:
    _node(repo)
    for i in range(26):
        repo.write(f"dev/s{i}.mjs", "")
    row, _ = _result(repo)
    assert row.verdict is Verdict.FAILING
    assert "dev/ holds 26 files" in row.evidence


def test_files_under_a_declared_generator_output_are_not_counted(repo: Repo) -> None:
    _python(repo)
    repo.write("src/app/gen/types.py", "x = 1\n" * 801)
    for i in range(26):
        repo.write(f"src/app/gen/m{i}.py", "")
    row, _ = _result(repo)
    assert row.verdict is Verdict.FAILING
    repo.write(
        "pyproject.toml",
        '[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n'
        '[[tool.blueprint.gate.generated]]\nname = "api"\ncommand = "gen {out}"\noutputs = ["src/app/gen"]\n',
    )
    row, _ = _result(repo)
    assert row.verdict is Verdict.PASSING, row.evidence
