from __future__ import annotations

import json
import subprocess
from typing import TYPE_CHECKING

from blueprint.stacks.node import discovery
from blueprint.stacks.node.jobs import run_job
from blueprint.stacks.node.settings import resolve_settings
from blueprint.stacks.node.testing import node_workspace
from blueprint.testing import run_cli

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.testing import Repo


def test_node_job_cli_explains_its_usage() -> None:
    assert run_cli(["gate", "folder-arch", "--help"]).returncode == 0
    assert run_cli(["gate", "folder-deps", "--help"]).returncode == 0


def test_forbidden_cross_part_import_reports_its_importer(repo: Repo) -> None:
    node_workspace(repo)
    part = discovery.part(repo.root, "frontend/e2e")
    report = {
        "summary": {
            "violations": [
                {
                    "from": str(repo.root / "frontend/e2e/src/value.ts"),
                    "to": "frontend/src/value.tsx",
                    "rule": {"name": "forbidden", "severity": "error"},
                }
            ]
        }
    }

    def execute(argv: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
        assert str(repo.root) in argv
        return subprocess.CompletedProcess(argv, 1, json.dumps(report), "")

    result = run_job(repo.root, part, "architecture", resolve_settings(repo.root, part), execute=execute)
    assert result.state == "failed"
    assert [file for file, _ in result.issues] == ["frontend/e2e/src/value.ts"]
    parent = discovery.part(repo.root, "frontend")
    result = run_job(repo.root, parent, "architecture", resolve_settings(repo.root, parent), execute=execute)
    assert result.state == "passed"


def test_sibling_usage_prevents_false_unused_exports(repo: Repo) -> None:
    node_workspace(repo)
    part = discovery.part(repo.root, "frontend")

    def execute(argv: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
        assert cwd == repo.root
        assert "--workspace" not in argv
        generated = (cwd / argv[argv.index("--config") + 1]).read_text()
        assert "frontend/e2e" in generated
        assert "backend" in generated
        return subprocess.CompletedProcess(argv, 0, '{"issues":[]}', "")

    result = run_job(repo.root, part, "unused code", resolve_settings(repo.root, part), execute=execute)
    assert result.state == "passed"


def test_missing_architecture_is_missing_and_tool_failures_are_never_filtered(repo: Repo) -> None:
    node_workspace(repo)
    part = discovery.part(repo.root, "frontend/e2e")
    (repo.root / "frontend/e2e/.dependency-cruiser.cjs").unlink()
    assert run_job(repo.root, part, "architecture", resolve_settings(repo.root, part)).state == "missing"

    def execute(argv: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(argv, 1, "", "invalid config")

    result = run_job(repo.root, part, "unused code", resolve_settings(repo.root, part), execute=execute)
    assert result.state == "failed"
    assert "invalid config" in result.failed


def test_tool_failure_survives_findings_owned_by_another_part(repo: Repo) -> None:
    node_workspace(repo)
    part = discovery.part(repo.root, "frontend")

    def execute(argv: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
        report = {"issues": [{"file": "backend/src/value.ts", "exports": [{"name": "value"}]}]}
        return subprocess.CompletedProcess(argv, 1, json.dumps(report), "invalid plugin configuration")

    result = run_job(repo.root, part, "unused code", resolve_settings(repo.root, part), execute=execute)
    assert result.state == "failed"
    assert result.failed == "invalid plugin configuration"


def test_architecture_warning_does_not_inherit_another_parts_error(repo: Repo) -> None:
    node_workspace(repo)
    part = discovery.part(repo.root, "frontend")

    def execute(argv: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
        report = {
            "summary": {
                "violations": [
                    {"from": str(repo.root / "frontend/src/value.tsx"), "rule": {"severity": "warn"}},
                    {"from": str(repo.root / "frontend/e2e/src/value.ts"), "rule": {"severity": "error"}},
                ]
            }
        }
        return subprocess.CompletedProcess(argv, 1, json.dumps(report), "")

    result = run_job(repo.root, part, "architecture", resolve_settings(repo.root, part), execute=execute)
    assert result.state == "passed"
    assert [path for path, _ in result.issues] == ["frontend/src/value.tsx"]
