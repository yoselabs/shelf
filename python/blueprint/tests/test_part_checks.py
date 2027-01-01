from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest
from blueprint.__main__ import main
from blueprint.part_checks import report

if TYPE_CHECKING:
    from blueprint.testing import Repo


@pytest.mark.parametrize("settings", ["root", "local"])
def test_split_parts_expose_lost_jobs(repo: Repo, settings: str) -> None:
    local = settings == "local"
    repo.write("package.json", '{"type":"module","devDependencies":{"vitest":"1","coverage":"1"}}')
    repo.write("pnpm-workspace.yaml", "packages: ['backend', 'frontend', 'frontend/e2e']\n")
    repo.write("pnpm-lock.yaml", "lockfileVersion: '9.0'\n")
    repo.write(".dependency-cruiser.cjs", "module.exports = {}\n")
    repo.write("vitest.config.ts", "export default {coverage: {thresholds: {lines: 80}}}\n")
    for folder in ("backend", "frontend", "frontend/e2e"):
        repo.write(f"{folder}/package.json", json.dumps({"name": folder, "devDependencies": {"vitest": "1"}}))
        repo.declare_module(folder)
        if folder != "frontend/e2e" or local:
            repo.write(f"{folder}/tsconfig.json", "{}")
        if local:
            repo.write(f"{folder}/.dependency-cruiser.cjs", "module.exports = {}\n")
            repo.write(f"{folder}/vitest.config.ts", "export default {coverage: {thresholds: {lines: 80}}}\n")
    found = {(row.part.folder, row.job): row.state for row in report(repo.root)}
    expected = "in place" if local else "missing"
    for key in (
        ("backend", "architecture"),
        ("backend", "coverage minimum"),
        ("frontend", "coverage minimum"),
        ("frontend/e2e", "types"),
    ):
        assert found[key] == expected


def test_workspace_plan_cannot_prove_member_type_coverage(repo: Repo) -> None:
    repo.write("package.json", '{"name":"root","devDependencies":{"vitest":"1","coverage":"1","knip":"1"}}')
    repo.write("pnpm-workspace.yaml", "packages: ['apps/*']\n")
    repo.write("pnpm-lock.yaml", "lockfileVersion: '9.0'\n")
    repo.write("tsconfig.json", '{"include":["src/**/*.ts"]}')
    repo.write("biome.json", "{}")
    repo.write(".dependency-cruiser.cjs", "module.exports = {}\n")
    repo.write("apps/web/package.json", '{"name":"web"}')
    repo.write("apps/web/app.ts", "export const app = 1;\n")
    repo.declare_module(".")
    rows = [row for row in report(repo.root) if row.part.folder == "apps/web"]
    assert [(row.job, row.state, row.folder) for row in rows] == [
        ("lint", "in place", "."),
        ("types", "unknown", "."),
        ("tests", "in place", "."),
        ("coverage minimum", "in place", "."),
        ("architecture", "in place", "."),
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


def test_parts_command_prints_unknown_jobs_and_exits_zero(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    repo.write("go.mod", "module app\n")
    assert main(["parts", "--repo", str(repo.root)]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 6
    assert lines[0] == ". go lint: unknown"
