from __future__ import annotations

import json
import subprocess
from typing import TYPE_CHECKING

import pytest
from blueprint.engine import ownership
from blueprint.stacks.node import discovery
from blueprint.stacks.node.checked_files import checked_files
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
        inputs = argv[argv.index("depcruise") + 1 : argv.index("--config")]
        assert str(repo.root / "backend/src/value.ts") in inputs
        assert str(repo.root / "frontend/e2e/src/value.ts") in inputs
        assert str(repo.root / "frontend/e2e/.dependency-cruiser.cjs") not in inputs
        assert str(repo.root) not in inputs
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


def test_knip_retains_workspace_settings_without_nesting_the_root_config(repo: Repo) -> None:
    node_workspace(repo)
    repo.write("src/root.ts", "export const root = 1;\n")
    root_settings = {"entry": ["src/root.ts"], "project": ["src/**/*.ts"]}
    repo.write("knip.json", json.dumps({"$schema": "https://unpkg.com/knip@6/schema.json", "workspaces": {".": root_settings}}))
    part = discovery.part(repo.root, ".")

    def execute(argv: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
        path = cwd / argv[argv.index("--config") + 1]
        code = f"import config from {json.dumps(path.as_uri())}; process.stdout.write(JSON.stringify(config));"
        done = subprocess.run(["node", "--input-type=module", "-e", code], capture_output=True, text=True, check=True, cwd=cwd)
        settings = json.loads(done.stdout)
        assert settings["workspaces"]["."] == root_settings
        assert {"backend", "frontend", "frontend/e2e"} <= settings["workspaces"].keys()
        return subprocess.CompletedProcess(argv, 0, '{"issues":[]}', "")

    assert run_job(repo.root, part, "unused code", resolve_settings(repo.root, part), execute=execute).state == "passed"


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


def test_standalone_knip_keeps_its_original_configuration_location(repo: Repo) -> None:
    repo.write("frontend/package.json", '{"name":"frontend"}')
    repo.write("frontend/knip.json", '{"entry":["src/main.ts"],"project":["src/**/*.ts"]}')
    repo.write("frontend/src/main.ts", "export {};")
    part = discovery.part(repo.root, "frontend")

    def execute(argv: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
        assert argv[argv.index("--config") + 1] == str(repo.root / "frontend/knip.json")
        return subprocess.CompletedProcess(argv, 0, '{"issues":[]}', "")

    assert run_job(repo.root, part, "unused code", resolve_settings(repo.root, part), execute=execute).state == "passed"


@pytest.mark.parametrize(
    ("vite", "outside", "folders"),
    [
        (None, (), ("public",)),
        ("export default {}", ("public",), ("public",)),
        ('export default {publicDir:"static"}', ("static",), ("public", "static")),
        ('export default defineConfig({plugins:[react()],publicDir:"static"})', ("static",), ("public", "static")),
        ("export default {publicDir: process.env.ASSETS}", ("public",), ("public",)),
        ('export default {publicDir:"static" + suffix}', ("public",), ("public", "static")),
        ('export default {other:{publicDir:"static"}}', ("public",), ("public", "static")),
        ("export default {publicDir:false}", (), ("public",)),
    ],
)
def test_public_assets_only_leave_the_vite_module_graph(
    repo: Repo, vite: str | None, outside: tuple[str, ...], folders: tuple[str, ...]
) -> None:
    node_workspace(repo)
    config = repo.root / "frontend/vite.config.ts"
    config.unlink()
    if vite is not None:
        repo.write("frontend/vite.config.ts", vite)
    for folder in folders:
        repo.write(f"frontend/{folder}/init.js", "globalThis.theme = 'dark';")
    part = discovery.part(repo.root, "frontend")

    def execute(argv: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
        inputs = argv[argv.index("depcruise") + 1 : argv.index("--config")]
        violations = []
        for folder in folders:
            path = str(repo.root / f"frontend/{folder}/init.js")
            assert (path in inputs) == (folder not in outside)
            if path in inputs:
                violations.append({"from": path, "rule": {"severity": "error", "name": "no-orphans"}})
        return subprocess.CompletedProcess(argv, int(bool(violations)), json.dumps({"summary": {"violations": violations}}), "")

    result = run_job(repo.root, part, "architecture", resolve_settings(repo.root, part), execute=execute)
    assert result.state == ("failed" if set(folders) - set(outside) else "passed")
    assert {path for path, _ in result.issues} == {f"frontend/{folder}/init.js" for folder in folders if folder not in outside}
    linted = checked_files(repo.root, part, "lint")
    for folder in folders:
        path = f"frontend/{folder}/init.js"
        assert path in linted
        assert ownership.owner_from(path, {p.folder: p for p in discovery.parts(repo.root)}.get) == part
