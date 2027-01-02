from __future__ import annotations

import json
from dataclasses import replace
from typing import TYPE_CHECKING

import pytest
from blueprint.__main__ import main
from blueprint.part_checks import report
from blueprint.stacks.node.description import description
from blueprint.stacks.node.testing import node_workspace

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.engine.ownership import Part
    from blueprint.gate_step import Step
    from blueprint.testing import Repo


@pytest.mark.parametrize(
    ("folder", "job", "slot"),
    [("backend", "architecture", "arch"), ("frontend", "coverage minimum", "test"), ("frontend/e2e", "types", "types")],
)
def test_a_missing_planned_job_names_its_part(repo: Repo, folder: str, job: str, slot: str) -> None:
    node_workspace(repo)
    repo.write("pnpm-lock.yaml", "")
    stack = description()

    def plan(root: Path, part: Part, parts: tuple[Part, ...]) -> tuple[Step, ...]:
        steps = stack.plan(root, part, parts)
        if part.folder != folder:
            return steps
        if job == "coverage minimum":
            return tuple(replace(step, whole=None) for step in steps)
        return tuple(step for step in steps if not step.name.endswith(f"::{slot}"))

    rows = report(repo.root, descriptions=(replace(stack, plan=plan),))
    assert [(row.part.folder, row.state) for row in rows if row.job == job] == [
        (part, "missing" if part == folder else "in place") for part in ("backend", "frontend", "frontend/e2e")
    ]


def test_three_manifest_parts_require_no_module_declarations(repo: Repo) -> None:
    node_workspace(repo)
    repo.write("pnpm-lock.yaml", "")
    rows = report(repo.root)
    assert {row.part.folder for row in rows} == {"backend", "frontend", "frontend/e2e"}
    assert all(row.state == "in place" for row in rows)
    assert "module" not in (repo.root / ".config/blueprint.toml").read_text()


@pytest.mark.parametrize(
    ("folder", "job", "config"),
    [
        ("backend", "architecture", ".dependency-cruiser.cjs"),
        ("frontend", "coverage minimum", "vitest.config.ts"),
        ("frontend/e2e", "types", "tsconfig.json"),
    ],
)
def test_each_historical_lost_check_names_its_part(repo: Repo, folder: str, job: str, config: str) -> None:
    node_workspace(repo)
    repo.write("pnpm-lock.yaml", "")
    (repo.root / folder / config).unlink()
    rows = [row for row in report(repo.root) if row.job == job]
    assert [(row.part.folder, row.state) for row in rows] == [
        (part, "missing" if part == folder else "in place") for part in ("backend", "frontend", "frontend/e2e")
    ]


def test_removing_only_thresholds_leaves_the_parts_minimum_missing(repo: Repo) -> None:
    node_workspace(repo)
    repo.write("pnpm-lock.yaml", "")
    repo.write("frontend/vitest.config.ts", 'export default {test:{coverage:{provider:"v8"}}};\n')
    rows = report(repo.root)
    assert [(row.part.folder, row.state) for row in rows if row.job == "coverage minimum"] == [
        ("backend", "in place"),
        ("frontend", "missing"),
        ("frontend/e2e", "in place"),
    ]


@pytest.mark.parametrize("settings", ["root", "local"])
def test_split_parts_expose_lost_jobs(repo: Repo, settings: str) -> None:
    local = settings == "local"
    repo.write("package.json", '{"type":"module","devDependencies":{"vitest":"1","coverage":"1"}}')
    repo.write("pnpm-workspace.yaml", "packages: ['backend', 'frontend', 'frontend/e2e']\n")
    repo.write("pnpm-lock.yaml", "lockfileVersion: '9.0'\n")
    repo.write(".dependency-cruiser.cjs", "module.exports = {}\n")
    repo.write("vitest.config.ts", "export default {test: {coverage: {thresholds: {lines: 80}}}}\n")
    for folder in ("backend", "frontend", "frontend/e2e"):
        repo.write(f"{folder}/package.json", json.dumps({"name": folder, "devDependencies": {"vitest": "1"}}))
        repo.write(f"{folder}/src/owned.test.ts", 'import {test} from "vitest"; test("owned", () => {});\n')
        repo.declare_module(folder)
        if folder != "frontend/e2e" or local:
            repo.write(f"{folder}/tsconfig.json", "{}")
        if local:
            repo.write(f"{folder}/.dependency-cruiser.cjs", "module.exports = {}\n")
            repo.write(f"{folder}/vitest.config.ts", "export default {test: {coverage: {thresholds: {lines: 80}}}}\n")
    found = {(row.part.folder, row.job): row.state for row in report(repo.root)}
    expected = "in place" if local else "missing"
    assert found["frontend/e2e", "types"] == expected
    for folder in ("backend", "frontend", "frontend/e2e"):
        assert found[folder, "architecture"] == "in place"
        assert found[folder, "coverage minimum"] == "in place"


def test_workspace_settings_are_planned_separately_for_a_member(repo: Repo) -> None:
    repo.write("package.json", '{"name":"root","knip":{},"devDependencies":{"vitest":"1","coverage":"1","knip":"1"}}')
    repo.write("pnpm-workspace.yaml", "packages: ['apps/*']\n")
    repo.write("pnpm-lock.yaml", "lockfileVersion: '9.0'\n")
    repo.write("tsconfig.json", '{"include":["src/**/*.ts"]}')
    repo.write("biome.json", "{}")
    repo.write(".dependency-cruiser.cjs", "module.exports = {}\n")
    repo.write("apps/web/package.json", '{"name":"web"}')
    repo.write("apps/web/app.ts", "export const app = 1;\n")
    repo.write("apps/web/app.test.ts", 'import {test} from "vitest"; test("owned", () => {});\n')
    repo.declare_module(".")
    rows = [row for row in report(repo.root) if row.part.folder == "apps/web"]
    assert [(row.job, row.state, row.folder) for row in rows] == [
        ("lint", "in place", "apps/web"),
        ("types", "missing", "apps/web"),
        ("tests", "in place", "apps/web"),
        ("coverage minimum", "missing", "apps/web"),
        ("architecture", "in place", "apps/web"),
        ("unused code", "in place", "."),
    ]


def test_python_members_share_the_workspace_floor(repo: Repo) -> None:
    repo.write("pyproject.toml", '[tool.uv.workspace]\nmembers=["packages/*"]\n[tool.coverage.report]\nfail_under=80\n')
    for member in ("a", "b"):
        repo.write(f"packages/{member}/pyproject.toml", f'[project]\nname="{member}"\n')
    rows = report(repo.root)
    floors = [row for row in rows if row.job == "coverage minimum"]
    assert [(row.part.folder, row.state, row.folder) for row in floors] == [
        ("packages/a", "in place", "."),
        ("packages/b", "in place", "."),
    ]
    assert [(row.part.folder, row.state, row.evidence, row.folder) for row in rows if row.job == "unused code"] == [
        ("packages/a", "in place", "deps", "."),
        ("packages/b", "in place", "deps", "."),
    ]


def test_python_reporting_keeps_cross_language_fixture_exclusions(repo: Repo) -> None:
    repo.write("app/package.json", '{"name":"app"}')
    repo.write("app/tests/fixtures/sample/pyproject.toml", '[project]\nname="sample"\n')
    assert not any(row.part.language == "python" for row in report(repo.root))


def test_parts_command_prints_unknown_jobs_and_exits_zero(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    repo.write("go.mod", "module app\n")
    assert main(["parts", "--repo", str(repo.root)]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 6
    assert lines[0] == ". go lint: unknown"
