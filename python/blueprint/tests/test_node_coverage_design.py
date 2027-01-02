from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest
from blueprint.part_checks import report
from blueprint.stacks.node.design_rules import node_design
from blueprint.stacks.node.testing import node_workspace

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.testing import Repo

RULE = "node-coverage-all-sources"


@pytest.mark.parametrize("config_name", ["vitest.config.ts", "vite.config.mjs"])
@pytest.mark.parametrize(
    ("coverage", "missing"),
    [
        ("{}", {"src/main.ts", "src/unloaded.ts"}),
        ("{ include: ['src/**/*.ts'] }", set()),
        ("{ include: ['src/**'], thresholds: { lines: 90.5, branches: -1 } }", set()),
        ("{ include: ['src'] }", set()),
        ("{ include: ['src/**/*.{ts,tsx}'], exclude: ['**/unloaded.ts'] }", {"src/unloaded.ts"}),
        ("{ include: ['src/main.ts'] }", {"src/unloaded.ts"}),
        ("{ include: [] }", {"src/main.ts", "src/unloaded.ts"}),
        ("{ include: patterns }", {"src/main.ts", "src/unloaded.ts"}),
        ("{ ...shared, include: ['src/**'] }", {"src/main.ts", "src/unloaded.ts"}),
        ("{ include: ['src/**'], exclude: exclusions }", {"src/main.ts", "src/unloaded.ts"}),
        ("{ include: ['src/**'], exclude: ['!src/main.ts'] }", {"src/main.ts", "src/unloaded.ts"}),
        ("{ include: ['src/**'], exclude: ['src/!(main).ts'] }", {"src/main.ts", "src/unloaded.ts"}),
    ],
)
def test_every_source_is_counted_without_running_tests(tmp_path: Path, config_name: str, coverage: str, missing: set[str]) -> None:
    (tmp_path / "package.json").write_text(json.dumps({"scripts": {"coverage": "vitest run --coverage"}}))
    (tmp_path / config_name).write_text(f"export default defineConfig({{ test: {{ coverage: {coverage} }} }});")
    files = [
        "src/main.ts",
        "src/unloaded.ts",
        "src/main.test.ts",
        "src/types.d.ts",
        "tests/helper.ts",
        "e2e/browser.ts",
        ".dependency-cruiser.cjs",
        "tools/eslint.config.mjs",
        "tools/.eslintrc.cjs",
        "src/generated/schema.ts",
        "src/client.generated.ts",
        ".dependency-cruiser.cjs",
        ".dependency-cruiser.js",
        ".dependency-cruiser.mjs",
        config_name,
    ]
    for path in files[:-1]:
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text("export {};\n")
    found = node_design.scan(tmp_path, files, files)
    assert {path for rule, path in found if rule == RULE} == missing
    assert all(len(lines) == 1 for (rule, _), lines in found.items() if rule == RULE)


@pytest.mark.parametrize("config", ["export default makeConfig();", "export default defineConfig(() => ({}));"])
def test_dynamic_coverage_config_reports_uncertainty(tmp_path: Path, config: str) -> None:
    (tmp_path / "package.json").write_text('{"scripts":{"test":"vitest run --coverage"}}')
    (tmp_path / "vitest.config.ts").write_text(config)
    (tmp_path / "app.ts").write_text("export {};")
    found = node_design.scan(tmp_path, ["app.ts"], ["app.ts", "vitest.config.ts"])
    assert "cannot statically" in found[RULE, "app.ts"][0]


def test_projects_use_root_coverage_and_refresh_after_config_writes(tmp_path: Path) -> None:
    (tmp_path / "package.json").write_text('{"scripts":{"coverage":"vitest run --coverage"}}')
    config = tmp_path / "vitest.config.ts"
    config.write_text("export default { test: { projects: ['packages/*'], coverage: { include: ['packages/**/src/**'] } } };")
    path = "packages/one/src/app.ts"
    (tmp_path / path).parent.mkdir(parents=True)
    (tmp_path / path).write_text("export {};")
    assert node_design.scan(tmp_path, [path], [path, "vitest.config.ts"]) == {}
    config.write_text("export default { test: { projects: ['packages/*'], coverage: {} } };")
    assert (RULE, path) in node_design.scan(tmp_path, [path], [path, "vitest.config.ts"])


@pytest.mark.parametrize("config", ["export default {test:{}};", "export default makeConfig();"])
def test_unreadable_local_coverage_keeps_frozen_sources_on_apply(repo: Repo, config: str) -> None:
    node_workspace(repo)
    repo.write("backend/vitest.config.ts", "export default {test:{coverage:{}}};")
    paths = [f"backend/src/source{index}.ts" for index in range(38)]
    for path in paths:
        repo.write(path, "export {};")
    assert node_design.adopt(repo.root) == 0
    held = (repo.root / node_design.RECORD).read_bytes()
    assert all(json.loads(held)[f"{RULE} {path}"] == 1 for path in paths)
    repo.write("backend/vitest.config.ts", config)
    found = node_design.scan(repo.root, paths, paths)
    assert {key for key in found if key[0] == RULE} == {(RULE, path) for path in paths}
    if config is not None:
        for path in paths:
            assert found[RULE, path] == (
                (
                    f"{path}: coverage must count every authored source: no Vitest config with explicit coverage.include: "
                    "declare coverage.include; the default counts only files imported by tests"
                ),
            )
    assert not any("lower" in action for action in node_design.plan(repo.root))
    assert node_design.adopt(repo.root) == 0
    assert (repo.root / node_design.RECORD).read_bytes() == held


def test_no_coverage_request_adds_no_design_findings_but_package_obligation_is_red(repo: Repo) -> None:
    node_workspace(repo)
    package = repo.root / "package.json"
    package.write_text(package.read_text().replace('"@vitest/coverage-v8":"5.1.2",', ""))
    repo.write("backend/vitest.config.ts", "export default {test:{}};")
    paths = ["backend/src/value.ts"]
    assert not any(rule == RULE for rule, _ in node_design.scan(repo.root, paths, paths))
    assert next(row for row in report(repo.root) if row.part.folder == "backend" and row.job == "coverage minimum").state == "missing"


def test_embedded_script_part_has_no_coverage_design_findings(repo: Repo) -> None:
    repo.declare_module("scripts")
    repo.write("scripts/app.js", "export const value = 1;")
    repo.write("scripts/vitest.config.ts", "export default {test:{coverage:{}}};")
    assert not any(rule == RULE for rule, _ in node_design.scan(repo.root, ["scripts/app.js"], ["scripts/app.js"]))
