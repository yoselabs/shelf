from __future__ import annotations

import os
import re
import shutil
import subprocess
import tomllib
from datetime import date
from typing import TYPE_CHECKING

import pytest
from any_proc.testing import runnable_tool
from blueprint.model import Verdict
from blueprint.runner import run_audit
from blueprint.stacks.node import discovery, gate_js, node_gate
from blueprint.stacks.node.testing import node_workspace

from blueprint import floor_adoption, init, render

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from blueprint.engine.ownership import Part
    from blueprint.testing import Repo

PACKAGE = '{"name":"ui","scripts":{"test":"vitest run --coverage"},"devDependencies":{"vitest":"1"}}'
ALL_CONFIG = {
    "biome.json": '{"extends": ["../.config/blueprint/biome.base.json"]}',
    "tsconfig.json": '{"extends": "../.config/blueprint/tsconfig.base.json"}',
    "knip.json": "{}",
    "vitest.config.ts": "export default {test:{coverage:{thresholds:{lines:80}}}};",
    ".dependency-cruiser.cjs": (
        'module.exports = { forbidden: [{ name: "no-circular", severity: "error", from: {}, to: { circular: true } }] }'
    ),
}
MODULE = ".config/blueprint/modules/ui.just"
NODE = ".config/blueprint/node.just"


@pytest.mark.parametrize("consumer", ["a2kay", "ogy"])
def test_generated_output_claim_preserves_legacy_consumer_build_recipes(repo: Repo, consumer: str) -> None:
    _node(repo)
    repo.write("ui/vite.config.ts", "export default {};\n")
    state = repo.root / ".config/blueprint.toml"
    legacy = state.read_text() + f'build = "{consumer}/page"\n'
    state.write_text(legacy)
    before = node_gate.plans(repo.root)
    rendered_before = render.parts(repo.root)[MODULE].splitlines()[1:]
    state.write_text(f'[[gate.generated]]\nname = "page"\nproject = "ui"\noutputs = ["{consumer}/page"]\n')
    after = node_gate.plans(repo.root)
    assert before == after
    assert "\nbuild: install\n" in after[0].files[MODULE]
    assert "\nbuild-check: install\n" in after[0].files[MODULE]
    assert render.parts(repo.root)[MODULE].splitlines()[1:] == rendered_before


def test_three_manifest_parts_require_no_module_declarations(repo: Repo) -> None:
    node_workspace(repo)
    repo.write("pnpm-lock.yaml", "")
    rendered = render.parts(repo.root)
    for name in ("backend", "frontend", "e2e"):
        body = rendered[f".config/blueprint/modules/{name}.just"]
        assert all(f"\n{slot}: install\n" in body for slot in ("lint", "types", "deps", "arch", "test"))
        assert f"{name}::types" in _steps(repo)


@pytest.mark.parametrize(
    "declaration",
    ["e2e:\n    true\n", "@e2e:\n    true\n", "alias e2e := own\nown:\n    true\n", "mod e2e 'own.just'\n"],
)
def test_part_module_names_avoid_the_repos_namespace(repo: Repo, declaration: str) -> None:
    node_workspace(repo)
    repo.write("pnpm-lock.yaml", "")
    repo.write("justfile", "import 'recipes.just'\n")
    repo.write("recipes.just", declaration)
    repo.write("own.just", "own:\n    true\n")
    repo.write(".config/blueprint.toml", '[[module]]\npath="frontend/e2e"\nstack="node"\nbuild="backend/static/app"\n')
    repo.write("frontend/e2e/vite.config.ts", "export default {};\n")
    render.write(repo.root)
    dump = subprocess.run(
        ["just", "--dump", "--dump-format", "json"], cwd=repo.root, env=repo.env, capture_output=True, text=True, check=False
    )
    assert dump.returncode == 0, dump.stderr
    assert "frontend-e2e::types" in _steps(repo)
    body = (repo.root / ".config/blueprint/modules/frontend-e2e.just").read_text()
    assert "just frontend-e2e::build" in body
    assert "frontend-e2e::types" in (repo.root / render.INPUTS_PART).read_text()
    assert "--label frontend-e2e::types=frontend/e2e:frontend-e2e::types" in (repo.root / ".config/blueprint/base.just").read_text()
    assert "modules/frontend-e2e.just" in (repo.root / "frontend/e2e/mod.just").read_text()
    assert render.check(repo.root) == 0


def test_parts_with_the_same_basename_are_qualified_without_stealing_another_parts_name(repo: Repo) -> None:
    for folder in ("frontend/e2e", "backend/e2e", "frontend-e2e"):
        _node(repo, folder=folder)
    render.write(repo.root)
    assert {"frontend-e2e::types", "backend-e2e::types", "frontend-e2e-2::types"} <= set(_steps(repo))
    assert render.check(repo.root) == 0


def test_rerender_updates_a_modules_import_without_losing_its_own_recipes(repo: Repo) -> None:
    node_workspace(repo)
    repo.write("pnpm-lock.yaml", "")
    render.write(repo.root)
    mine = repo.root / "frontend/e2e/mod.just"
    mine.write_text(mine.read_text() + "\nown:\n    true\n")
    justfile = repo.root / "justfile"
    justfile.write_text(justfile.read_text() + "\ne2e:\n    true\n")
    render.write(repo.root)
    assert "modules/frontend-e2e.just" in mine.read_text()
    assert "\nown:\n    true\n" in mine.read_text()
    assert not (repo.root / ".config/blueprint/modules/e2e.just").exists()
    assert render.check(repo.root) == 0


def test_module_names_also_avoid_the_rendered_base_recipes(repo: Repo) -> None:
    _node(repo, folder="check")
    render.write(repo.root)
    dump = subprocess.run(
        ["just", "--dump", "--dump-format", "json"], cwd=repo.root, env=repo.env, capture_output=True, text=True, check=False
    )
    assert dump.returncode == 0, dump.stderr
    assert "check-2::types" in _steps(repo)
    assert render.check(repo.root) == 0


@pytest.mark.parametrize(
    ("folder", "config", "slot"),
    [("backend", ".dependency-cruiser.cjs", "arch"), ("frontend/e2e", "tsconfig.json", "types")],
)
def test_each_historical_lost_check_names_its_part(repo: Repo, folder: str, config: str, slot: str) -> None:
    node_workspace(repo)
    repo.write("pnpm-lock.yaml", "")
    (repo.root / folder / config).unlink()
    name = folder.rsplit("/", 1)[-1]
    assert f"{name}::{slot}" not in _steps(repo)
    assert f"frontend::{slot}" in _steps(repo)


def test_removing_only_the_minimum_removes_coverage_from_that_parts_recipe(repo: Repo) -> None:
    node_workspace(repo)
    repo.write("pnpm-lock.yaml", "")
    repo.write("frontend/vitest.config.ts", 'export default {test:{coverage:{provider:"v8"}}};\n')
    rendered = render.parts(repo.root)
    assert "blueprint.node_test --coverage" not in rendered[".config/blueprint/modules/frontend.just"]
    assert "blueprint.node_test --coverage" in rendered[".config/blueprint/modules/e2e.just"]


def test_manifestless_declared_node_parts_keep_their_plan(repo: Repo) -> None:
    repo.declare_module("python/static-kit")
    repo.write("python/static-kit/biome.json", "{}")
    repo.write("python/static-kit/pnpm-lock.yaml", "")
    repo.write("python/static-kit/index.js", "export {};\n")
    assert "static-kit::lint" in _steps(repo)


def _node(repo: Repo, folder: str = "ui", lock: str = "pnpm-lock.yaml", config: dict[str, str] | None = None) -> None:
    prefix = "" if folder == "." else f"{folder}/"
    repo.write(f"{prefix}package.json", PACKAGE)
    repo.write(f"{prefix}{lock}", "")
    repo.declare_module(folder)
    for name, text in (ALL_CONFIG if config is None else config).items():
        repo.write(f"{prefix}{name}", text)


def _steps(repo: Repo) -> list[str]:
    base = render.parts(repo.root)[".config/blueprint/base.just"]
    line = next(line for line in base.splitlines() if line.startswith("check:"))
    return re.findall(r'"([\w:-]+)"', line.split("(steps ", 1)[1].split(")", 1)[0])


def test_each_recipe_runs_its_tool_in_the_module_folder_with_the_pinned_binary(repo: Repo) -> None:
    _node(repo)
    module = render.parts(repo.root)[MODULE]
    assert "cd " not in module.replace("( cd", "")
    assert "python -I -m blueprint gate folder-lint --repo .." in module
    assert "python -I -m blueprint gate folder-types --repo .." in module
    assert "python -I -m blueprint gate folder-deps --repo .." in module
    assert "python -I -m blueprint gate folder-arch --repo .." in module
    assert "    uv run python -I -m blueprint.node_test --coverage\n" in module


@pytest.mark.parametrize("missing", ["biome.json", "tsconfig.json", "knip.json", ".dependency-cruiser.cjs"])
def test_a_step_is_rendered_only_for_a_tool_the_folder_configures(repo: Repo, missing: str) -> None:
    _node(repo, config={k: v for k, v in ALL_CONFIG.items() if k != missing})
    slot = {"biome.json": "lint", "tsconfig.json": "types", "knip.json": "deps", ".dependency-cruiser.cjs": "arch"}[missing]
    assert f"ui::{slot}" not in _steps(repo)
    assert f"\n{slot}:" not in render.parts(repo.root)[MODULE]


def test_a_spell_step_runs_typos_from_the_folder_when_a_typos_config_is_committed(repo: Repo) -> None:
    _node(repo)
    repo.write("ui/typos.toml", "[default]\n")
    assert "ui::spell" in _steps(repo)
    assert "\nspell:\n    typos\n" in render.parts(repo.root)[MODULE]
    assert tomllib.loads(render.parts(repo.root)[render.INPUTS_PART])["ui::spell"] == ["ui/*", "*typos.toml", "mise.*", "*config/mise.*"]


def test_the_typos_config_may_sit_above_the_folder_where_typos_finds_it(repo: Repo) -> None:
    _node(repo)
    repo.write("typos.toml", "[default]\n")
    assert "ui::spell" in _steps(repo)


def test_a_typos_config_in_the_repos_config_folder_is_passed_to_typos(repo: Repo) -> None:
    _node(repo)
    repo.write(".config/typos.toml", "[default]\n")
    assert "\nspell:\n    typos --config ../.config/typos.toml\n" in render.parts(repo.root)[MODULE]


def test_no_typos_config_renders_no_spell_step(repo: Repo) -> None:
    _node(repo)
    assert "ui::spell" not in _steps(repo)
    assert "\nspell:" not in render.parts(repo.root)[MODULE]


def test_a_codespell_config_runs_the_spelling_check_in_the_node_gate(repo: Repo) -> None:
    _node(repo, folder=".")
    repo.write(".codespellrc", "[codespell]\ncheck-hidden = true\n")
    assert "ui-spell" in _steps(repo)
    assert "blueprint gate spell" in render.parts(repo.root)[NODE]
    render.write(repo.root)
    assert _audit_rows(repo, "stack.node.spelling")["stack.node.spelling"] is Verdict.PASSING


def test_a_flat_node_folder_names_its_spell_recipe_with_the_prefix(repo: Repo) -> None:
    _node(repo, folder=".")
    repo.write("_typos.toml", "[default]\n")
    assert "\nui-spell:\n    typos\n" in render.parts(repo.root)[NODE]


def test_knip_in_package_json_counts_as_its_config(repo: Repo) -> None:
    _node(repo, config={})
    repo.write("ui/package.json", '{"knip":{},"devDependencies":{"vitest":"1"}}')
    assert "ui::deps" in _steps(repo)


@pytest.mark.parametrize("lock", ["yarn.lock"])
def test_an_npm_or_yarn_lock_renders_no_node_steps(repo: Repo, lock: str) -> None:
    _node(repo, lock=lock)
    assert NODE not in render.parts(repo.root)
    assert MODULE not in render.parts(repo.root)


def test_a_node_repo_with_no_lockfile_renders_no_node_steps(repo: Repo) -> None:
    repo.write("ui/package.json", PACKAGE)
    repo.write("ui/biome.json", "{}")
    assert NODE not in render.parts(repo.root)


def test_installing_a_flat_node_lockfile_removes_the_obsolete_loose_js_import(repo: Repo) -> None:
    _node(repo, folder=".")
    (repo.root / "pnpm-lock.yaml").unlink()
    repo.write("src/main.ts", "export {}")
    render.write(repo.root)
    assert "import '.config/blueprint/js.just'" in (repo.root / "justfile").read_text()
    repo.write("pnpm-lock.yaml", "")
    render.write(repo.root)
    assert not (repo.root / ".config/blueprint/js.just").exists()
    assert "import '.config/blueprint/js.just'" not in (repo.root / "justfile").read_text()
    assert render.check(repo.root) == 0


def test_the_defaults_name_the_folder_and_mise(repo: Repo) -> None:
    _node(repo)
    table = tomllib.loads(render.parts(repo.root)[render.INPUTS_PART])
    for step in ("ui::lint", "ui::types", "ui::deps", "ui::arch", "ui::test"):
        assert table[step][:3] == ["ui/*", "mise.*", "*config/mise.*"]


def test_a_node_folder_at_the_repo_root_stays_flat_with_no_cd_and_no_narrow_default(repo: Repo) -> None:
    _node(repo, folder=".")
    parts = render.parts(repo.root)
    assert "python -I -m blueprint gate folder-lint --repo ." in parts[NODE]
    assert "cd ." not in parts[NODE]
    assert "mod " not in parts[NODE]
    assert tomllib.loads(parts[render.INPUTS_PART])["ui-lint"] == ["*"]


@pytest.mark.parametrize("workspace", [False, True])
def test_depcruise_uses_the_owner_adapter_with_nested_sources(repo: Repo, *, workspace: bool) -> None:
    _node(repo)
    folder = "ui/cube" if workspace else "ui"
    repo.write(f"{folder}/src/a.ts", "export {}")
    if workspace:
        repo.write(f"{folder}/package.json", '{"name":"cube"}')
    assert "blueprint gate folder-arch --repo .." in render.parts(repo.root)[MODULE]


def test_write_creates_the_modules_own_justfile_once_and_never_overwrites_it(repo: Repo) -> None:
    _node(repo)
    render.write(repo.root)
    assert (repo.root / "ui/mod.just").read_text().startswith("import '../.config/blueprint/modules/ui.just'")
    repo.write("ui/mod.just", "import '../.config/blueprint/modules/ui.just'\n\nstorybook:\n    pnpm exec storybook dev\n")
    render.write(repo.root)
    assert "storybook:" in (repo.root / "ui/mod.just").read_text()
    assert render.check(repo.root) == 0


def test_check_reports_a_module_justfile_that_does_not_import_its_rendered_part(repo: Repo) -> None:
    _node(repo)
    render.write(repo.root)
    repo.write("ui/mod.just", "storybook:\n    true\n")
    assert any("ui/mod.just" in line for line in render.drift(repo.root))


@pytest.mark.skipif(shutil.which("just") is None, reason="just is not installed")
@pytest.mark.parametrize("folder", ["ui", ".hweb"])
def test_the_rendered_module_is_valid_just_and_check_resolves_it(repo: Repo, folder: str) -> None:
    _node(repo, folder=folder)
    render.write(repo.root)
    done = subprocess.run(["just", "--list", "--list-submodules"], cwd=repo.root, capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
    assert "lint" in done.stdout
    dry = subprocess.run(["just", "--dry-run", f"{folder.lstrip('.')}::lint"], cwd=repo.root, capture_output=True, text=True, check=False)
    assert dry.returncode == 0, dry.stderr
    assert render.check(repo.root) == 0


def _audit_rows(repo: Repo, prefix: str) -> dict[str, Verdict]:
    return {r.id: r.verdict for r in run_audit(repo.root, env=repo.env).rows if r.id.startswith(prefix)}


def test_the_stack_node_rows_accept_what_the_render_wrote(repo: Repo) -> None:
    _node(repo)
    repo.write(
        "ui/package.json",
        '{"name":"ui","engines":{"node":">=24"},"packageManager":"pnpm@10.0.0",'
        '"scripts":{"test":"vitest run --coverage"},"devDependencies":{"vitest":"1","typescript":"5","@vitest/coverage-v8":"1"}}',
    )
    repo.write("ui/vitest.config.js", "export default { test: { coverage: { thresholds: { lines: 80 } } } }")
    repo.write("ui/biome.json", ALL_CONFIG["biome.json"])
    repo.write("ui/src/owned.test.ts", 'import {test} from "vitest"; test("owned", () => {});')
    render.write(repo.root)
    rows = _audit_rows(repo, "stack.node.")
    judged = {
        k: v
        for k, v in rows.items()
        if k.split(".")[-1] in {"toolchain", "formatter", "linter", "types", "dependencies", "tests", "coverage", "architecture"}
    }
    assert judged
    assert {k: v for k, v in judged.items() if v is not Verdict.PASSING} == {}


def _release(repo: Repo) -> None:
    repo.write("pyproject.toml", '[project]\nname = "x"\nversion = "0"\n[tool.blueprint.gate]\nrelease-gate = true\n')


def test_the_node_test_step_keeps_its_whole_gate_without_an_opt_in(repo: Repo) -> None:
    _node(repo)
    _release(repo)
    base = render.parts(repo.root)[".config/blueprint/base.just"]
    assert '"ui::test-all"' in base.split("check-all:")[1].split("\n")[0]
    assert '"ui::test"' in base.split("check:")[1].split("\n")[0]
    repo.write("pyproject.toml", '[project]\nname = "x"\nversion = "0"\n')
    without = render.parts(repo.root)
    assert "test-all: install" in without[MODULE]
    assert '"ui::test-all"' in without[".config/blueprint/base.just"].split("check-all:")[1].split("\n")[0]


def test_a_folder_without_a_coverage_setup_plans_without_the_coverage_flag(repo: Repo) -> None:
    _node(repo)
    (repo.root / "ui/vitest.config.ts").unlink()
    repo.write("ui/package.json", '{"name":"ui","devDependencies":{"vitest":"1"}}')
    module = render.parts(repo.root)[MODULE]
    assert "    uv run python -I -m blueprint.node_test\n" in module
    assert "--coverage" not in module


def test_a_flat_node_folder_renders_the_same_planner_under_flat_names(repo: Repo) -> None:
    _node(repo, folder=".")
    _release(repo)
    parts = render.parts(repo.root)
    flat = parts[NODE]
    assert "\nui-test: ui-install\n    uv run python -I -m blueprint.node_test --coverage\n" in flat
    assert "\nui-test-all: ui-install\n    GATE_BACKGROUND=1 uv run python -I -m blueprint.node_test --coverage --all\n" in flat
    assert '"ui-test-all"' in parts[".config/blueprint/base.just"].split("check-all:")[1].split("\n")[0]
    repo.write("pyproject.toml", '[project]\nname = "x"\nversion = "0"\n')
    assert "ui-test-all: ui-install" in render.parts(repo.root)[NODE]


def test_a_node_folder_renders_the_dep_audit_step_beside_its_tools(repo: Repo) -> None:
    _node(repo)
    module = render.parts(repo.root)[MODULE]
    assert "\ndep-audit:\n    uv run python -I -m blueprint.node_audit --repo ..\n" in module
    assert "ui::dep-audit" in _steps(repo)


def test_a_node_folder_with_no_tool_config_still_gets_the_dep_audit_step(repo: Repo) -> None:
    _node(repo, config={})
    assert "ui::dep-audit" in _steps(repo)
    assert "ui::lint" not in _steps(repo)


def test_a_flat_node_folder_names_the_dep_audit_recipe_with_the_prefix(repo: Repo) -> None:
    _node(repo, folder=".")
    assert "\nui-dep-audit:\n    uv run python -I -m blueprint.node_audit --repo .\n" in render.parts(repo.root)[NODE]
    assert "ui-dep-audit" in _steps(repo)


def test_a_module_two_folders_deep_points_the_audit_at_the_repo_root(repo: Repo) -> None:
    _node(repo, folder="apps/ui")
    assert "    uv run python -I -m blueprint.node_audit --repo ../..\n" in render.parts(repo.root)[".config/blueprint/modules/ui.just"]


def test_dep_audit_declares_the_lock_the_manifest_and_the_exceptions(repo: Repo) -> None:
    _node(repo)
    inputs = tomllib.loads(render.parts(repo.root)[render.INPUTS_PART])["ui::dep-audit"]
    assert inputs == [
        "ui/pnpm-lock.yaml",
        "ui/package.json",
        "ui/pnpm-workspace.yaml",
        "ui/.npmrc",
        "*.config/dep-audit/*",
        "mise.*",
        "*config/mise.*",
    ]


def test_the_flat_dep_audit_inputs_are_the_root_files(repo: Repo) -> None:
    _node(repo, folder=".")
    inputs = tomllib.loads(render.parts(repo.root)[render.INPUTS_PART])["ui-dep-audit"]
    assert inputs[:4] == ["pnpm-lock.yaml", "package.json", "pnpm-workspace.yaml", ".npmrc"]


def test_the_dep_audit_row_passes_on_the_render_and_fails_without_the_step(repo: Repo) -> None:
    _node(repo)
    assert _audit_rows(repo, "stack.node.dep-audit")["stack.node.dep-audit"] is not Verdict.PASSING
    render.write(repo.root)
    assert _audit_rows(repo, "stack.node.dep-audit")["stack.node.dep-audit"] is Verdict.PASSING


@pytest.mark.parametrize("workspace", [False, True], ids=["standalone", "workspace"])
def test_every_node_part_has_recipes_and_scoped_inputs(repo: Repo, *, workspace: bool) -> None:
    for folder in ("backend", "frontend"):
        _node(repo, folder=folder)
        repo.write(f"{folder}/src/index.ts", "export {}\n")
        if workspace:
            (repo.root / folder / "pnpm-lock.yaml").unlink()
    if workspace:
        repo.write("package.json", '{"private":true}')
        repo.write("pnpm-workspace.yaml", "packages: [backend, frontend]\n")
        repo.write("pnpm-lock.yaml", "lockfileVersion: '9.0'\n")
    parts = render.parts(repo.root)
    inputs = tomllib.loads(parts[render.INPUTS_PART])
    for folder in ("backend", "frontend"):
        body = parts[f".config/blueprint/modules/{folder}.just"]
        for slot in ("lint", "types", "deps", "arch", "test"):
            assert f"{folder}::{slot}" in _steps(repo)
            assert f"{folder}/*" in inputs[f"{folder}::{slot}"]
            assert f"\n{slot}: install\n" in body
    assert sum(step.endswith("::dep-audit") for step in _steps(repo)) == (1 if workspace else 2)
    assert sum("pnpm install --frozen-lockfile" in line for line in parts[".config/blueprint/base.just"].splitlines()) == (
        1 if workspace else 2
    )
    assert node_gate.coverage(repo.root) is None


@pytest.mark.parametrize("workspace", [False, True], ids=["standalone", "workspace"])
@pytest.mark.parametrize("partial", [False, True], ids=["undeclared", "partial"])
def test_apply_discovers_node_parts_without_synthesizing_declarations(repo: Repo, *, workspace: bool, partial: bool) -> None:
    repo.write(".config/blueprint.toml", "[settings]\nno-hooks = true\n")
    if partial:
        repo.declare_module("backend")
    for folder in ("backend", "frontend"):
        repo.write(f"{folder}/package.json", PACKAGE)
        repo.write(f"{folder}/src/index.ts", "export {}\n")
        repo.write(f"{folder}/tsconfig.json", "{}")
        if not workspace:
            repo.write(f"{folder}/pnpm-lock.yaml", "")
    if workspace:
        repo.write("package.json", '{"private":true}')
        repo.write("pnpm-workspace.yaml", "packages: [backend, frontend]\n")
        repo.write("pnpm-lock.yaml", "")
    written = init.render_plan(repo.root, repo.env, frozenset())
    assert isinstance(written, list), written
    state = tomllib.loads((repo.root / ".config/blueprint.toml").read_text())
    assert [(m["path"], m["stack"]) for m in state.get("module", [])] == ([("backend", "node")] if partial else [])
    assert "frontend::types" in _steps(repo)
    assert floor_adoption.declare_modules(repo.root, date(2026, 12, 30)) == []


def test_workspace_biome_and_knip_config_apply_to_each_declared_member(repo: Repo) -> None:
    repo.write("package.json", '{"private":true}')
    repo.write("pnpm-workspace.yaml", "packages: [backend, frontend]\n")
    repo.write("pnpm-lock.yaml", "")
    repo.write("biome.json", "{}")
    repo.write("knip.json", '{"workspaces":{"backend":{},"frontend":{}}}')
    for folder in ("backend", "frontend"):
        repo.write(f"{folder}/package.json", PACKAGE)
        repo.write(f"{folder}/tsconfig.json", "{}")
        repo.write(f"{folder}/src/index.ts", "export {}\n")
        repo.declare_module(folder)
    parts = render.parts(repo.root)
    for folder in ("backend", "frontend"):
        body = parts[f".config/blueprint/modules/{folder}.just"]
        assert "blueprint gate folder-deps --repo .." in body
        assert f"{folder}::lint" in _steps(repo)
    assert gate_js.loose_from(repo.root, ["backend/src/index.ts", "frontend/src/index.ts", "tools/loose.ts"]) == ["tools/loose.ts"]
    assert gate_js.untyped(repo.root, ["backend/src/index.ts", "frontend/src/index.ts"]) == []
    assert node_gate.coverage(repo.root) is None


def test_biome_really_resolves_the_workspace_config_from_a_member(repo: Repo) -> None:
    biome = runnable_tool("biome")
    assert biome is not None, "the pinned Biome tool must be installed"
    repo.write(
        "biome.json",
        '{"formatter":{"enabled":false},"assist":{"enabled":false},"linter":{"rules":{"suspicious":{"noDebugger":"error"}}}}',
    )
    repo.write("frontend/package.json", '{"name":"frontend"}')
    for code, expected in (("debugger;\n", 1), ("export {};\n", 0)):
        repo.write("frontend/index.js", code)
        done = subprocess.run(
            [biome, "ci", "--colors=off", "--reporter=json", "."],
            cwd=repo.root / "frontend",
            env=repo.env,
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
        assert done.returncode == expected, done.stdout + done.stderr
        if expected:
            assert "noDebugger" in done.stdout


def test_workspace_members_use_their_vitest_config_with_the_runner_installed_at_the_root(repo: Repo) -> None:
    repo.write("package.json", '{"private":true,"devDependencies":{"vitest":"1","@vitest/coverage-v8":"1"}}')
    repo.write("pnpm-workspace.yaml", "packages: [backend, frontend]\n")
    repo.write("pnpm-lock.yaml", "")
    for folder in ("backend", "frontend"):
        repo.write(f"{folder}/package.json", '{"name":"' + folder + '"}')
        repo.write(f"{folder}/vitest.config.ts", "export default {test:{coverage:{thresholds:{lines:80}}}}")
        repo.declare_module(folder)
    parts = render.parts(repo.root)
    for folder in ("backend", "frontend"):
        assert f"{folder}::test" in _steps(repo)
        assert "blueprint.node_test --coverage" in parts[f".config/blueprint/modules/{folder}.just"]


def test_plans_discovers_once_for_many_parts_and_files(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    repo.write("package.json", '{"private":true}')
    repo.write("pnpm-workspace.yaml", "packages: ['part*']\n")
    repo.write("pnpm-lock.yaml", "")
    for i in range(12):
        repo.write(f"part{i}/package.json", '{"name":"part"}')
        for j in range(30):
            repo.write(f"part{i}/src/generated{j}.ts", "export {};\n")
    calls: list[Path] = []
    walked: list[Path] = []
    walk = os.walk

    def counted_walk(root: Path) -> Iterator[tuple[str, list[str], list[str]]]:
        walked.append(root)
        return walk(root)

    monkeypatch.setattr(os, "walk", counted_walk)

    def discover(root: Path) -> tuple[Part, ...]:
        calls.append(root)
        return discovery.parts(root)

    assert len(node_gate.plans(repo.root, discover=discover)) == 12
    assert calls == [repo.root]
    assert walked == [repo.root]
    repo.write("part12/package.json", '{"name":"part12"}')
    assert len(node_gate.plans(repo.root, discover=discover)) == 13
    assert calls == [repo.root, repo.root]
    assert walked == [repo.root, repo.root]
