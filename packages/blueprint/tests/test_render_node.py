"""`blueprint gate render` for a node stack: a just module named after the folder (`ui::lint`), each step rendered only for the tool whose
config the folder commits.

The recipes are what a consumer wrote by hand (Biome, tsc, knip, dependency-cruiser, vitest, one locked `pnpm install`); the tool is the
repo's choice, read from its config file, never hard-coded: no `biome.json`, no `lint`. A folder below the root is a module
(shelf-zc4m.2): `<folder>/mod.just` is the repo's, the rendered recipes are imported into it. A node folder at the root stays flat.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import tomllib
from typing import TYPE_CHECKING

import pytest
from blueprint import render
from blueprint.model import Verdict
from blueprint.runner import run_audit

if TYPE_CHECKING:
    from blueprint.testing import Repo

PACKAGE = '{"name":"ui","scripts":{"test":"vitest run --coverage"},"devDependencies":{"vitest":"1"}}'
ALL_CONFIG = {
    "biome.json": "{}",
    "tsconfig.json": '{"compilerOptions":{"strict":true}}',
    "knip.json": "{}",
    ".dependency-cruiser.cjs": "module.exports = {}",
}
MODULE = ".config/blueprint/modules/ui.just"
NODE = ".config/blueprint/node.just"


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


def test_a_node_folder_with_every_config_renders_a_module_of_five_steps_and_the_install(repo: Repo) -> None:
    _node(repo)
    parts = render.parts(repo.root)
    assert "mod ui '../../ui/mod.just'" in parts[NODE]  # explicit path: a bare `mod ui` in an imported file resolves next to that file
    for recipe in ("install", "lint", "types", "deps", "arch", "test"):
        assert f"\n{recipe}:" in parts[MODULE] or f"\n{recipe}: " in parts[MODULE]
    assert {"ui::lint", "ui::types", "ui::deps", "ui::arch", "ui::test"} <= set(_steps(repo))
    assert "ui::install" not in _steps(repo)
    assert not any(line.startswith("ui-") for text in parts.values() for line in text.splitlines())  # no folder prefix on a recipe


def test_each_recipe_runs_its_tool_in_the_module_folder_with_the_pinned_binary(repo: Repo) -> None:
    _node(repo)
    module = render.parts(repo.root)[MODULE]
    assert "cd " not in module.replace("( cd", "")  # a module recipe already runs in its folder
    assert "    pnpm exec biome ci --error-on-warnings ." in module
    assert "    pnpm exec tsc --noEmit" in module
    assert "    pnpm exec knip" in module
    assert "    pnpm exec depcruise *.js --config .dependency-cruiser.cjs" in module
    assert "    uv run python -I -m blueprint.node_test --coverage\n" in module  # the planner runs vitest: related files, or every one


def test_the_install_takes_an_atomic_mkdir_lock_so_parallel_steps_install_once(repo: Repo) -> None:
    _node(repo)
    module = render.parts(repo.root)[MODULE]
    assert 'until mkdir "$lock"' in module
    assert 'lock="$root/.node-install.lock"' in module
    assert "pnpm install --frozen-lockfile" in module
    assert "install" in module.split("\nlint:")[1].split("\n")[0]  # the step depends on it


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
    repo.write("typos.toml", "[default]\n")  # a consumer keeps it at the repo root; `cd ui && typos` reads it from there
    assert "ui::spell" in _steps(repo)


def test_a_typos_config_in_the_repos_config_folder_is_passed_to_typos(repo: Repo) -> None:
    _node(repo)
    repo.write(".config/typos.toml", "[default]\n")  # where `layout.root-files-in-config` puts it: typos does not look there itself
    assert "\nspell:\n    typos --config ../.config/typos.toml\n" in render.parts(repo.root)[MODULE]


def test_no_typos_config_renders_no_spell_step(repo: Repo) -> None:
    _node(repo)
    assert "ui::spell" not in _steps(repo)
    assert "\nspell:" not in render.parts(repo.root)[MODULE]


def test_a_flat_node_folder_names_its_spell_recipe_with_the_prefix(repo: Repo) -> None:
    _node(repo, folder=".")
    repo.write("_typos.toml", "[default]\n")
    assert "\nui-spell:\n    typos\n" in render.parts(repo.root)[NODE]


def test_knip_in_package_json_counts_as_its_config(repo: Repo) -> None:
    _node(repo, config={})
    repo.write("ui/package.json", '{"knip":{},"devDependencies":{"vitest":"1"}}')
    assert "ui::deps" in _steps(repo)


@pytest.mark.parametrize("lock", ["package-lock.json", "yarn.lock"])
def test_an_npm_or_yarn_lock_renders_no_node_steps(repo: Repo, lock: str) -> None:
    _node(repo, lock=lock)
    assert NODE not in render.parts(repo.root)
    assert MODULE not in render.parts(repo.root)


def test_a_node_repo_with_no_lockfile_renders_no_node_steps(repo: Repo) -> None:
    repo.write("ui/package.json", PACKAGE)
    repo.write("ui/biome.json", "{}")
    assert NODE not in render.parts(repo.root)


def test_the_defaults_name_the_folder_and_mise(repo: Repo) -> None:
    _node(repo)
    table = tomllib.loads(render.parts(repo.root)[render.INPUTS_PART])
    for step in ("ui::lint", "ui::types", "ui::deps", "ui::arch", "ui::test"):
        assert table[step] == ["ui/*", "mise.*", "*config/mise.*"]


def test_a_node_folder_at_the_repo_root_stays_flat_with_no_cd_and_no_narrow_default(repo: Repo) -> None:
    _node(repo, folder=".")
    parts = render.parts(repo.root)
    assert "pnpm exec biome ci --error-on-warnings ." in parts[NODE]
    assert "cd ." not in parts[NODE]
    assert "mod " not in parts[NODE]
    assert tomllib.loads(parts[render.INPUTS_PART])["ui-lint"] == ["*"]


def test_a_depcruise_target_is_src_when_the_folder_has_one(repo: Repo) -> None:
    _node(repo)
    repo.write("ui/src/a.ts", "export {}")
    assert "depcruise src --config" in render.parts(repo.root)[MODULE]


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


def test_the_root_justfile_imports_the_mod_part_and_not_the_module_body(repo: Repo) -> None:
    _node(repo)
    render.write(repo.root)
    root = (repo.root / "justfile").read_text()
    assert "import '.config/blueprint/node.just'" in root
    assert "modules/ui.just" not in root  # the body is imported by ui/mod.just; at the root its recipes would be flat


@pytest.mark.skipif(shutil.which("just") is None, reason="just is not installed")
def test_the_rendered_module_is_valid_just_and_check_resolves_it(repo: Repo) -> None:
    _node(repo)
    render.write(repo.root)
    done = subprocess.run(["just", "--list", "--list-submodules"], cwd=repo.root, capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
    assert "ui::lint" in done.stdout or "lint" in done.stdout
    dry = subprocess.run(["just", "--dry-run", "ui::lint"], cwd=repo.root, capture_output=True, text=True, check=False)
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
    repo.write("ui/biome.json", '{"linter":{"enabled":true}}')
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


def test_the_test_step_has_a_whole_form_in_the_release_gate_and_only_there(repo: Repo) -> None:
    _node(repo)
    _release(repo)
    base = render.parts(repo.root)[".config/blueprint/base.just"]
    assert '"ui::test-all"' in base.split("check-all:")[1].split("\n")[0]
    assert '"ui::test"' in base.split("check:")[1].split("\n")[0]
    repo.write("pyproject.toml", '[project]\nname = "x"\nversion = "0"\n')
    without = render.parts(repo.root)
    assert "test-all" not in without[MODULE]  # release-only: dropped with the release gate, like python's


def test_a_folder_without_a_coverage_setup_plans_without_the_coverage_flag(repo: Repo) -> None:
    _node(repo)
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
    assert "\nui-test-all: ui-install\n    uv run python -I -m blueprint.node_test --coverage --all\n" in flat
    assert '"ui-test-all"' in parts[".config/blueprint/base.just"].split("check-all:")[1].split("\n")[0]
    repo.write("pyproject.toml", '[project]\nname = "x"\nversion = "0"\n')
    assert "ui-test-all" not in render.parts(repo.root)[NODE]


def test_the_rendered_test_recipe_satisfies_the_tests_and_coverage_rows(repo: Repo) -> None:
    _node(repo)
    repo.write(
        "ui/package.json",
        '{"name":"ui","engines":{"node":">=24"},"packageManager":"pnpm@10.0.0",'
        '"scripts":{"test":"vitest run --coverage"},"devDependencies":{"vitest":"1","typescript":"5","@vitest/coverage-v8":"1"}}',
    )
    repo.write("ui/vitest.config.js", "export default { test: { coverage: { thresholds: { lines: 80 } } } }")
    render.write(repo.root)
    rows = _audit_rows(repo, "stack.node.")
    assert rows["stack.node.tests"] is Verdict.PASSING
    assert rows["stack.node.coverage"] is Verdict.PASSING


def test_a_node_folder_renders_the_dep_audit_step_beside_its_tools(repo: Repo) -> None:
    _node(repo)
    module = render.parts(repo.root)[MODULE]
    assert "\ndep-audit:\n    uv run python -I -m blueprint.node_audit --repo ..\n" in module  # no install: pnpm audit reads the lockfile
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


def test_dep_audit_reruns_only_when_the_lock_the_manifest_or_the_exceptions_change(repo: Repo) -> None:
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
    assert _audit_rows(repo, "stack.node.dep-audit")["stack.node.dep-audit"] is not Verdict.PASSING  # nothing rendered yet
    render.write(repo.root)
    assert _audit_rows(repo, "stack.node.dep-audit")["stack.node.dep-audit"] is Verdict.PASSING
