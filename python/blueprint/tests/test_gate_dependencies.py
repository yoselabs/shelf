from __future__ import annotations

import json
import multiprocessing
import shlex
import subprocess
import tomllib
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from any_proc.testing import runnable_tool
from blueprint.config import SettingsConfig
from blueprint.runner import run
from blueprint.stack_manifests import python_stack_folder
from blueprint.stacks.node.tools import node_dependencies
from blueprint.tools import pin_project, python_dependencies
from hypothesis import given, settings
from hypothesis import strategies as st
from python.blueprint.tests.apply_plan_support import tree_digest

from blueprint import apply, gate_dependencies, init, shelf_sources, status, workspace_init
from blueprint import initial_tracker as initial

if TYPE_CHECKING:
    from collections.abc import Callable

    from blueprint.testing import Repo


_PYTHON = '[project]\nname = "fresh"\nversion = "0.1.0"\nrequires-python = ">=3.12"\n'
_NPM_INIT = (
    json.dumps(
        {
            "name": "fresh",
            "version": "1.0.0",
            "description": "",
            "main": "index.js",
            "scripts": {"test": 'echo "Error: no test specified" && exit 1'},
            "keywords": [],
            "author": "",
            "license": "ISC",
            "type": "commonjs",
        }
    )
    + "\n"
)
pytestmark = pytest.mark.usefixtures("_tools")


@pytest.fixture
def _tools(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    home = repo.bin_dir.parent / "home"
    home.mkdir()
    repo.env.update(HOME=str(home), XDG_CONFIG_HOME=str(home / ".config"))
    for tool in ("uv", "pnpm", "mise"):
        path = repo.bin_dir / tool
        path.write_text(
            '#!/bin/sh\ncase "$1" in lock|sync|install)\n'
            'printf "%s|%s|%s\\n" "$0" "$PWD" "$*" >> "$(dirname "$0")/dependency-calls"\n'
            'printf "%s\\n%s\\n" "$MISE_IGNORED_CONFIG_PATHS" "$MISE_SYSTEM_CONFIG_FILE" > "$0.env"\n'
            ";; esac\n",
            encoding="utf-8",
        )
        path.chmod(0o755)
    for tool in ("shellcheck", "ast-grep", "prek"):
        repo.fake_tool(repo.bin_dir / tool, "")
    for name in ("PATH", "HOME", "XDG_CONFIG_HOME", "TMPDIR", "BLUEPRINT_SYSTEM_ROOT"):
        monkeypatch.setenv(name, repo.env[name])


def _dependency_calls(repo: Repo) -> list[tuple[tuple[str, ...], Path]]:
    path = repo.bin_dir / "dependency-calls"
    if not path.exists():
        return []
    return [
        ((Path(tool).name, *argv.split()), Path(cwd)) for tool, cwd, argv in (line.split("|") for line in path.read_text().splitlines())
    ]


def _bounded(check: Callable[[], None]) -> None:
    child = multiprocessing.get_context("fork").Process(target=check)
    child.start()
    try:
        child.join(0.2)
        assert not child.is_alive(), "dependency traversal did not terminate"
        assert child.exitcode == 0
    finally:
        if child.is_alive():
            child.kill()
            child.join()
        child.close()


@given(
    st.sets(
        st.tuples(
            st.sampled_from(("blueprint", "gate-runner", "gate-runner-python", "dev", "extra")),
            st.sampled_from(("blueprint", "gate-runner", "gate-runner-python", "dev", "extra")),
        ),
        max_size=20,
    )
)
@settings(derandomize=True, max_examples=20, deadline=None)
def test_dependency_closures_terminate_and_planned_edits_settle_even_with_cycles(edges: set[tuple[str, str]]) -> None:
    def check() -> None:
        packages = {
            name: sorted(target for source, target in edges if source == name)
            for name in ("blueprint", "gate-runner", "gate-runner-python", "dev", "extra")
        }
        closure = set(python_dependencies.shelf_packages(packages))
        assert {"blueprint", "gate-runner", "gate-runner-python"} <= closure <= packages.keys()
        assert all(set(packages[name]) <= closure for name in closure)
        assert all(name not in closure for name in ("dev", "extra") if not any(target == name for _, target in edges))
        groups = "\n".join(
            f"{json.dumps(name)} = [" + ", ".join("{include-group=" + json.dumps(target) + "}" for target in targets) + "]"
            for name, targets in packages.items()
        )
        before = _PYTHON + "[dependency-groups]\n" + groups + "\n"
        wanted = {"ruff": "ruff==0.17.6"}
        after = python_dependencies.planned(before, frozenset(), wanted, {})
        assert "ruff==0.17.6" in tomllib.loads(after)["dependency-groups"]["dev"]
        assert python_dependencies.planned(after, frozenset(), wanted, {}) == after

    _bounded(check)


@pytest.mark.parametrize("node", [False, True])
def test_an_adopted_repo_keeps_its_older_tag_and_partial_tooling(repo: Repo, *, node: bool) -> None:
    repo.write(
        "python/pyproject.toml",
        _PYTHON
        + '\n[dependency-groups]\nchecks = ["blueprint", "ruff>=0.99"]\n'
        + '[tool.uv.sources]\nblueprint = {git="https://github.com/yoselabs/shelf", tag="blueprint-v0.1.0", '
        + 'subdirectory="python/blueprint"}\n',
    )
    if node:
        repo.write("web/package.json", '{"name":"web","private":true}\n')
    original = run(repo.root, env=repo.env)
    original_steps = init.plan_steps(repo.root, (), repo.env, hooks=False, beads=False)

    before = tree_digest(repo.root)
    assert gate_dependencies.planned(repo.root) == {}
    assert gate_dependencies.diffs(repo.root) == {}
    assert not any("dev dependencies" in step for step in init.plan_steps(repo.root, (), repo.env, hooks=False, beads=False))
    assert gate_dependencies.write(repo.root, repo.env, commands=True) == []
    assert tree_digest(repo.root) == before
    assert _dependency_calls(repo) == []
    assert init.plan_steps(repo.root, (), repo.env, hooks=False, beads=False) == original_steps
    assert run(repo.root, env=repo.env).rows == original.rows


@pytest.mark.parametrize(
    "declaration",
    [
        '[project]\nname = "gate-runner"\nversion = "0.1.0"\n',
        '[project]\nname = "Blueprint"\nversion = "0.1.0"\n',
        _PYTHON + "dependencies = [\"Gate_Runner[extra]>=0.1; python_version >= '3.12'\"]\n",
        _PYTHON + '[project.optional-dependencies]\nsetup = ["blueprint"]\n',
        _PYTHON + '[dependency-groups]\nsetup = ["gate-runner"]\n',
        _PYTHON + '[build-system]\nrequires = ["blueprint"]\n',
        _PYTHON + '[tool.uv.sources]\nblueprint = {git="https://github.com/yoselabs/shelf", tag="blueprint-v1"}\n',
        *(
            _PYTHON + f'[tool.uv]\n{key} = ["blueprint"]\n'
            for key in ("dev-dependencies", "override-dependencies", "constraint-dependencies", "build-constraint-dependencies")
        ),
        _PYTHON + '[tool.uv.extra-build-dependencies]\nother = [{requirement="blueprint"}]\n',
    ],
)
def test_setup_is_recognized_in_any_workspace_manifest(repo: Repo, declaration: str) -> None:
    repo.write("pyproject.toml", '[tool.uv.workspace]\nmembers = ["packages/*"]\n')
    repo.write("packages/tool/pyproject.toml", declaration)
    repo.write("web/package.json", '{"name":"web"}\n')
    assert gate_dependencies.planned(repo.root) == {}


@pytest.mark.parametrize("folder", [".venv/lib/tool", "node_modules/tool"])
def test_installed_tools_do_not_mark_a_fresh_repo_as_adopted(repo: Repo, folder: str) -> None:
    repo.write("pyproject.toml", _PYTHON)
    repo.write(f"{folder}/pyproject.toml", '[project]\nname = "gate-runner"\n')
    assert "pyproject.toml" in gate_dependencies.planned(repo.root)


@pytest.mark.parametrize("folder", pin_project.FOLDERS)
def test_a_pin_project_alone_does_not_mark_a_node_repo_as_adopted(repo: Repo, folder: str) -> None:
    repo.write("package.json", '{"name":"fresh","private":true}\n')
    repo.write(f"{folder}/pyproject.toml", pin_project.text(shelf_sources.canonical_url(), shelf_sources.snapshot_tag()))
    changes = gate_dependencies.planned(repo.root)
    assert {"vitest", "typescript"} <= json.loads(changes["package.json"])["devDependencies"].keys()


def test_node_tools_are_locked_without_the_personal_or_system_mise_config(repo: Repo) -> None:
    repo.write("package.json", '{"name":"fresh"}\n')
    repo.env.update(MISE_IGNORED_CONFIG_PATHS="/other", MISE_SYSTEM_CONFIG_FILE="/system/mise.toml")
    gate_dependencies.write(repo.root, repo.env, commands=True)
    assert [call for call in _dependency_calls(repo) if call[0][0] == "mise"] == [(("mise", "lock"), repo.root)]
    assert (repo.bin_dir / "mise.env").read_text().splitlines() == [repo.env["HOME"] + "/.config/mise", "/nonexistent/mise/config.toml"]


def test_npm_init_offers_the_service_and_complete_setup_in_one_plan(repo: Repo) -> None:
    repo.write("package.json", _NPM_INIT)
    before = tree_digest(repo.root)
    changes = gate_dependencies.planned(repo.root)
    assert {
        "src/main.ts",
        "src/greetings/routes.ts",
        "src/greetings/service.ts",
        "tests/greetings.test.ts",
        "AGENTS.md",
        ".codespellrc",
        ".gitignore",
        ".config/blueprint.toml",
    } <= changes.keys()
    assert "repository.ts" not in " ".join(changes)
    steps = init.plan_steps(repo.root, ("node",), repo.env, hooks=True, beads=False)
    assert any("create starter file src/greetings/routes.ts" in step for step in steps)
    assert any("initialize the local task tracker" in step for step in steps)
    assert tree_digest(repo.root) == before
    written = init.write_plan(repo.root, repo.env, frozenset(), None)
    assert isinstance(written, list)
    assert json.loads((repo.root / "package.json").read_text())["name"] == "fresh"
    for name in changes:
        assert (repo.root / name).is_file(), name
    assert (("mise", "install", "--locked"), repo.root) in _dependency_calls(repo)
    assert (("pnpm", "install", "--frozen-lockfile"), repo.root) in _dependency_calls(repo)
    pins = tomllib.loads((repo.root / ".config/mise.toml").read_text())["tools"]
    assert {"uv", "gitleaks", "ast-grep", "shellcheck", "node", "pnpm", "npm:typescript"} <= pins.keys()
    assert any("biome" in key for key in pins)
    assert "biome" in (repo.root / ".config/pre-commit-config.yaml").read_text()
    includes = json.loads((repo.root / "biome.json").read_text())["files"]["includes"]
    assert {".claude/**", ".config/**"} <= set(includes)
    assert 'stack = "node"' in (repo.root / ".config/blueprint.toml").read_text()
    assert gate_dependencies.planned(repo.root) == {}


@pytest.mark.parametrize("history", [False, True])
@pytest.mark.parametrize("customized", [False, True])
def test_only_an_untouched_npm_init_without_history_can_be_overwritten(repo: Repo, *, history: bool, customized: bool) -> None:
    repo.write("package.json", _NPM_INIT)
    if history:
        repo.commit()
    if customized:
        repo.write("package.json", json.dumps(json.loads(_NPM_INIT) | {"description": "Owner's service"}))
    elif history:
        repo.write("package.json", _NPM_INIT + "\n")
    judged = status.judged(repo.root, repo.env, audit=False, concern=None)
    refusal = apply.preflight(repo.root, repo.env, list(apply.fixes(repo.root, repo.env, judged.fixable)))
    assert ("package.json" in refusal) == (history or customized)


def test_npm_starter_locks_all_node_tools_before_the_first_locked_install(repo: Repo) -> None:
    repo.write("package.json", _NPM_INIT)
    repo.fake_tool(repo.bin_dir / "node", "v26.14.0")
    repo.env.update(MISE_IGNORED_CONFIG_PATHS="/other", MISE_SYSTEM_CONFIG_FILE="/system/mise.toml")
    mise = repo.bin_dir / "mise"
    mise.write_text(
        '#!/bin/sh\ncase "$1" in\n'
        'lock) if [ ! -f "$0.first-lock" ]; then\n'
        'cp .config/mise.toml "$0.first-lock"\n'
        'printf "%s\\n%s\\n" "$MISE_IGNORED_CONFIG_PATHS" "$MISE_SYSTEM_CONFIG_FILE" > "$0.first-env"\n'
        "fi;;\n"
        'install) cmp .config/mise.toml "$0.first-lock" || exit 1;;\n'
        "esac\n"
    )
    mise.chmod(0o755)
    assert isinstance(init.write_plan(repo.root, repo.env, frozenset(), None), list)
    locked = tomllib.loads((repo.bin_dir / "mise.first-lock").read_text())["tools"]
    assert {"node", "pnpm", "npm:typescript"} <= locked.keys()
    assert locked["node"] == "26.14.0"
    assert (repo.bin_dir / "mise.first-env").read_text().splitlines() == [
        repo.env["HOME"] + "/.config/mise",
        "/nonexistent/mise/config.toml",
    ]


def test_npm_apply_continues_past_coverage_satisfied_by_the_starter(repo: Repo) -> None:
    biome = runnable_tool("biome")
    assert biome is not None, "the pinned Biome tool must be installed"
    repo.write("package.json", _NPM_INIT)
    repo.write_executable(
        "../bin/pnpm",
        '#!/bin/sh\nif [ "$1 $2" = "install --lockfile-only" ]; then touch pnpm-lock.yaml; fi\n'
        f'if [ "$1 $2 $3" = "exec biome format" ]; then shift 2; exec {shlex.quote(biome)} "$@"; fi\n',
    )
    repo.write_executable(
        "../bin/mise",
        '#!/bin/sh\nif [ "$1" = lock ]; then mkdir -p .config/mise/locks/tool; '
        'printf "key:  true\\n" > .config/mise/locks/tool/aube-lock.yaml; fi\n',
    )
    planned = status.judged(repo.root, repo.env, audit=False, concern=None)
    found = status.build(repo.root, repo.env, planned.run, planned.fixable)
    assert {"stack.node.coverage", "agents.workspace-init-hook"} <= dict(found.diffs).keys()
    status.apply(repo.root, repo.env, found.digest)
    settings = json.loads((repo.root / ".claude/settings.json").read_text())
    commands = [hook["command"] for entry in settings["hooks"]["SessionStart"] for hook in entry["hooks"]]
    assert workspace_init.HOOK_COMMAND in commands
    checked = subprocess.run([biome, "ci", "."], cwd=repo.root, capture_output=True, text=True, check=False, timeout=30)
    assert checked.returncode == 0, checked.stdout + checked.stderr


@pytest.mark.parametrize(
    "owned", ["src/main.ts", "src/greetings/service.ts", "tests/greetings.test.ts", "README.md", "AGENTS.md", ".gitignore"]
)
def test_a_node_repo_with_owner_files_never_gets_a_sample(repo: Repo, owned: str) -> None:
    repo.write("package.json", _NPM_INIT)
    repo.write(owned, "owner's content\n")
    changes = gate_dependencies.planned(repo.root)
    assert not any(name.startswith(("src/", "tests/")) for name in changes)
    assert owned not in changes


@pytest.mark.parametrize(
    "addition",
    [{"private": True}, {"dependencies": {"fastify": "5.12.10"}}, {"scripts": {"test": "vitest"}}, {"description": "Owner's service"}],
)
def test_customized_node_manifests_never_get_a_sample(repo: Repo, addition: dict[str, object]) -> None:
    repo.write("package.json", json.dumps(json.loads(_NPM_INIT) | addition))
    assert not any(name.startswith(("src/", "tests/")) for name in gate_dependencies.planned(repo.root))


@pytest.mark.parametrize("adopted", ["parts", "pin", "state"])
def test_an_adopted_npm_init_keeps_its_plan_and_verdicts(repo: Repo, adopted: str) -> None:
    repo.write("package.json", _NPM_INIT)
    if adopted == "parts":
        repo.write(".config/blueprint/base.just", "")
    elif adopted == "pin":
        repo.write("checks/pyproject.toml", _PYTHON + '[dependency-groups]\ndev = ["blueprint"]\n')
    else:
        repo.write(
            ".config/blueprint.toml",
            '[[tool.blueprint.waivers]]\nid = "tools.pnpm-only"\nreason = "existing setup"\nsince = "2026-12-01"\nuntil = "2099-01-01"\n',
        )
    steps = init.plan_steps(repo.root, ("node",), repo.env, hooks=False, beads=False)
    rows = run(repo.root, env=repo.env).rows
    before = tree_digest(repo.root)
    assert gate_dependencies.write(repo.root, repo.env, commands=True) == []
    assert init.plan_steps(repo.root, ("node",), repo.env, hooks=False, beads=False) == steps
    assert run(repo.root, env=repo.env).rows == rows
    assert tree_digest(repo.root) == before
    assert not any("create starter" in step or "initialize the local task tracker" in step for step in steps)


def test_matching_node_pins_without_a_lockfile_are_locked_on_setup(repo: Repo) -> None:
    repo.write("package.json", '{"name":"fresh"}\n')
    repo.write(".config/mise.toml", "[tools]\n" + "".join(f'{k} = "{v}"\n' for k, v in node_dependencies.pins().items()))
    gate_dependencies.write(repo.root, repo.env, commands=True)
    assert (("mise", "lock"), repo.root) in _dependency_calls(repo)


def test_declared_node_dependencies_still_install_when_the_lock_is_missing(repo: Repo) -> None:
    package = json.loads(node_dependencies.planned('{"name":"fresh"}', node_dependencies.requirements(repo.root)))
    repo.write("package.json", json.dumps(package))
    gate_dependencies.write(repo.root, repo.env, commands=True)
    assert (("pnpm", "install", "--lockfile-only"), repo.root) in _dependency_calls(repo)
    assert (("pnpm", "install", "--frozen-lockfile"), repo.root) in _dependency_calls(repo)


@pytest.mark.parametrize("stack", ["python", "node"])
def test_a_fresh_repo_plans_and_installs_the_dependencies_its_gate_runs(repo: Repo, stack: str) -> None:
    if stack == "python":
        repo.write("pyproject.toml", _PYTHON)
        repo.write("src/fresh/__init__.py", "")
    else:
        repo.write("package.json", '{"name":"fresh","private":true}\n')
        repo.write("src/main.ts", "export const value = 1;\n")
    before = tree_digest(repo.root)
    steps = init.plan_steps(repo.root, (stack,), repo.env, hooks=False, beads=False)
    assert any("dev dependencies" in step for step in steps)
    assert tree_digest(repo.root) == before
    assert _dependency_calls(repo) == []
    written = init.write_plan(repo.root, repo.env, frozenset(), SettingsConfig(no_hooks=True))
    calls = _dependency_calls(repo)
    assert isinstance(written, list)
    project = repo.root / python_stack_folder(repo.root)
    data = tomllib.loads((project / "pyproject.toml").read_text())
    names = {dep.split("==")[0].split("[")[0] for dep in data["dependency-groups"]["dev"]}
    assert {"blueprint", "gate-runner", "gate-runner-python", "rust-just", "codespell"} <= names
    sources = data["tool"]["uv"]["sources"]
    for name in ("blueprint", "gate-runner", "gate-runner-python", "any-knowledge"):
        assert sources[name] == {
            "git": shelf_sources.canonical_url(),
            "tag": shelf_sources.snapshot_tag(),
            "subdirectory": f"python/{name}",
        }
    assert (("uv", "lock"), project) in calls
    assert (("uv", "sync", "--locked"), project) in calls
    if stack == "node":
        package = json.loads((repo.root / "package.json").read_text())
        assert {"@biomejs/biome", "typescript", "knip", "dependency-cruiser", "vitest", "@vitest/coverage-v8"} <= set(
            package["devDependencies"]
        )
        assert package["packageManager"].startswith("pnpm@")
        assert package["engines"]["node"].startswith(">=")
        assert (("pnpm", "install", "--lockfile-only"), repo.root) in calls
        assert (("pnpm", "install", "--frozen-lockfile"), repo.root) in calls
    settled = tree_digest(repo.root)
    (repo.bin_dir / "dependency-calls").unlink()
    assert init.write_plan(repo.root, repo.env, frozenset(), SettingsConfig(no_hooks=True)) == []
    assert tree_digest(repo.root) == settled
    assert _dependency_calls(repo) == []


def test_the_file_only_preview_never_locks_or_installs(repo: Repo) -> None:
    repo.write("pyproject.toml", _PYTHON)
    assert isinstance(init.render_plan(repo.root, repo.env, frozenset()), list)
    assert "gate-runner" in (repo.root / "pyproject.toml").read_text()
    assert _dependency_calls(repo) == []


def test_a_fresh_python_package_gets_the_standard_gate_configuration(repo: Repo) -> None:
    repo.write("pyproject.toml", _PYTHON)
    repo.write("src/fresh/__init__.py", "")
    repo.write(".gitignore", ".venv/\n")
    before = tree_digest(repo.root)
    changes = gate_dependencies.planned(repo.root)
    assert tree_digest(repo.root) == before
    data = tomllib.loads(changes["pyproject.toml"])
    assert data["tool"]["pytest"]["ini_options"] == {
        "addopts": "--strict-markers",
        "filterwarnings": ["error"],
        "timeout": 900,
        "testpaths": ["tests"],
    }
    assert data["tool"]["codespell"] == {"check-hidden": True}
    assert data["tool"]["ruff"]["cache-dir"] == ".cache/ruff"
    assert data["tool"]["coverage"]["run"] == {"source": ["src"], "data_file": ".cache/coverage"}
    assert data["tool"]["blueprint"]["test"]["floor"] == 65
    assert data["tool"]["blueprint"]["test"]["coverage"] == "pytest-cov"
    assert tomllib.loads(changes[".config/blueprint.toml"])["module"] == [{"path": ".", "stack": "python"}]
    assert changes[".gitignore"] == ".venv/\n.cache/\n.claude/worktrees/\n.worktrees/\n"


def test_first_setup_preserves_owner_configuration(repo: Repo) -> None:
    own = (
        _PYTHON
        + "[tool.pytest.ini_options]\ntimeout = 120\n"
        + '[tool.coverage.run]\nsource = ["custom"]\ndata_file = ".cache/custom"\n'
        + '[tool.blueprint.test]\nfloor = 90\ncoverage = "coverage"\n'
        + "[tool.codespell]\ncheck-hidden = false\n"
        + '[tool.ruff]\ncache-dir = ".cache/custom-ruff"\n'
    )
    repo.write("pyproject.toml", own)
    repo.write(".config/blueprint.toml", '[[module]]\npath = "src"\nstack = "python"\n')
    repo.write(".gitignore", ".cache/\n.claude/worktrees/\n.worktrees/\n")
    changes = gate_dependencies.planned(repo.root)
    assert changes["pyproject.toml"].startswith(own)
    assert ".config/blueprint.toml" not in changes
    assert ".gitignore" not in changes


@pytest.mark.parametrize("edited", [False, True])
def test_only_the_untouched_uv_sample_gets_a_tested_starter(repo: Repo, *, edited: bool) -> None:
    repo.write("pyproject.toml", _PYTHON + '[project.scripts]\nfresh = "fresh:main"\n')
    sample = 'def main() -> None:\n    print("Hello from fresh!")\n'
    original = sample + ("\nvalue = 1\n" if edited else "")
    repo.write("src/fresh/__init__.py", original)
    changes = gate_dependencies.planned(repo.root)
    assert "AGENTS.md" in changes
    assert "mise exec -- printenv PATH" in changes["justfile"]
    assert "[tool.importlinter]" in changes["pyproject.toml"]
    if edited:
        assert "src/fresh/__init__.py" not in changes
    else:
        assert changes["src/fresh/__init__.py"] == ""
        assert "uvicorn.run" in changes["src/fresh/main.py"]
        assert "Starlette" in changes["src/fresh/greetings/routes.py"]
        assert "starlette" not in changes["src/fresh/greetings/service.py"]
        assert "tests/test_greetings.py" in changes
        assert "fresh.main:main" in changes["pyproject.toml"]
        contracts = tomllib.loads(changes["pyproject.toml"])["tool"]["importlinter"]["contracts"]
        protected = next(contract for contract in contracts if contract["type"] == "protected")
        assert protected["allowed_importers"] == ["fresh.main", "fresh.greetings.routes"]
    assert (repo.root / "src/fresh/__init__.py").read_text() == original


def test_initial_tool_environment_is_loaded_only_for_new_python_repos(repo: Repo) -> None:
    repo.write("pyproject.toml", _PYTHON)
    repo.write(".config/mise.toml", '[tools]\nuv = "0.13.13"\n')
    tool = repo.bin_dir / "mise"
    tool.write_text('#!/bin/sh\nprintf \'{"PATH":"/pinned/tools"}\\n\'\n')
    tool.chmod(0o755)
    activated = gate_dependencies.environment(repo.root, repo.env, first_setup=True)
    assert activated["PATH"] == str(repo.root / ".venv/bin") + ":/pinned/tools"
    assert gate_dependencies.environment(repo.root, repo.env, first_setup=False) == repo.env


def test_first_setup_plans_local_tracker_and_pins_missing_tools(repo: Repo) -> None:
    repo.write("pyproject.toml", _PYTHON)
    steps = init.plan_steps(repo.root, ("python",), repo.env, hooks=True, beads=False)
    assert any("local task tracker" in step for step in steps)
    assert isinstance(init.write_plan(repo.root, repo.env, frozenset(), SettingsConfig()), list)
    pins = tomllib.loads((repo.root / ".config/mise.toml").read_text())["tools"]
    assert pins["shellcheck"] == "0.12.0"
    assert pins["gitleaks"] == "8.30.1"
    assert pins["github:j178/prek"] == {"version": "0.6.1", "bin": "prek"}


def test_tracker_initialization_leaves_previously_planned_fixes_for_the_apply_stage(repo: Repo) -> None:
    repo.write("pyproject.toml", _PYTHON)
    repo.write(".config/mise.toml", '[tools]\nuv = "0.13.13"\n')
    tool = repo.bin_dir / "mise"
    tool.write_text('#!/bin/sh\nmkdir -p .beads\nprintf "{}\\n" > .beads/config.yaml\n')
    tool.chmod(0o755)
    assert initial.write(repo.root, repo.env, ["initialize the local task tracker"])
    settings = (repo.root / ".claude/settings.json").read_text()
    assert "bd prime" in settings
    assert "workspace-init" not in settings


def test_first_setup_pins_tools_that_the_generated_gate_introduces(repo: Repo) -> None:
    repo.write("pyproject.toml", _PYTHON)
    for tool, version in (("uv", "0.13.13"), ("shellcheck", "0.12.0"), ("prek", "0.6.1"), ("gitleaks", "8.30.1")):
        repo.fake_tool(repo.bin_dir / tool, f"{tool} {version}")
    assert isinstance(init.write_plan(repo.root, repo.env, frozenset(), SettingsConfig()), list)
    pins = tomllib.loads((repo.root / ".config/mise.toml").read_text())["tools"]
    assert {"uv", "shellcheck", "github:j178/prek", "gitleaks"} <= pins.keys()
    data = tomllib.loads((repo.root / "pyproject.toml").read_text())
    assert data["tool"]["uv"]["required-version"] == ">=0.13.13"


def test_existing_requirements_sources_and_comments_survive(repo: Repo) -> None:
    own = (
        _PYTHON
        + '\n[dependency-groups]\ndev = [\n    "ruff>=0.99", # keep this pin\n    {include-group="checks"},\n]\n'
        + 'checks = ["pytest==9.0"]\n\n[tool.uv.sources]\nblueprint = {path="../blueprint"} # local engine\n'
    )
    repo.write("pyproject.toml", own)
    init.write_plan(repo.root, repo.env, frozenset(), SettingsConfig(no_hooks=True))
    after = (repo.root / "pyproject.toml").read_text()
    assert '"ruff>=0.99", # keep this pin' in after
    assert 'checks = ["pytest==9.0"]' in after
    assert 'blueprint = {path="../blueprint"} # local engine' in after
    data = tomllib.loads(after)
    assert not any(dep.startswith("pytest==") for dep in data["dependency-groups"]["dev"] if isinstance(dep, str))


def test_dependency_edits_are_shown_in_the_plan_and_an_edit_invalidates_its_approval(repo: Repo) -> None:
    repo.write("pyproject.toml", _PYTHON)
    before = tree_digest(repo.root)
    found = status.build(repo.root, repo.env, run(repo.root, env=repo.env))
    shown = status.text(found)
    assert "dev dependencies in pyproject.toml" in shown
    assert '+"dev" = [' in shown
    assert "gate-runner" in shown
    assert tree_digest(repo.root) == before
    repo.write("pyproject.toml", _PYTHON + '\n[dependency-groups]\ndev = ["ruff==0.17.6"]\n')
    changed = tree_digest(repo.root)
    assert status.apply(repo.root, repo.env, found.digest) == 2
    assert tree_digest(repo.root) == changed


def test_node_keeps_existing_pins_and_the_complete_setup_has_no_further_plan(repo: Repo) -> None:
    own = (
        '{\n  "name": "fresh",\n  "packageManager": "pnpm@10.1.0",\n'
        '  "engines": {"node": ">=22", "npm": ">=10"},\n'
        '  "devDependencies": {"vitest": "5.0.0", "@vitest/coverage-v8": "5.0.0"}\n}\n'
    )
    repo.write("package.json", own)
    repo.write(".config/mise.toml", '[tools]\nnode = "22.0.0" # owner pin\npnpm = "10.1.0"\n')
    assert isinstance(init.render_plan(repo.root, repo.env, frozenset()), list)
    after = (repo.root / "package.json").read_text()
    assert '"packageManager": "pnpm@10.1.0"' in after
    assert '"engines": {"node": ">=22", "npm": ">=10"}' in after
    assert '"vitest": "5.0.0", "@vitest/coverage-v8": "5.0.0"' in after
    assert (repo.root / ".config/mise.toml").read_text() == '[tools]\nnode = "22.0.0" # owner pin\npnpm = "10.1.0"\n'
    assert gate_dependencies.planned(repo.root) == {}


@pytest.mark.parametrize("sources", ["[tool.uv.sources]\n", "[tool]\nuv = {sources = {}}\n"])
def test_existing_source_tables_can_be_extended_without_rewriting_them(repo: Repo, sources: str) -> None:
    repo.write("pyproject.toml", _PYTHON + sources)
    assert isinstance(init.render_plan(repo.root, repo.env, frozenset()), list)
    text = (repo.root / "pyproject.toml").read_text()
    assert "stream-proc" in tomllib.loads(text)["tool"]["uv"]["sources"]
    assert gate_dependencies.planned(repo.root) == {}


def test_a_vite_build_gets_its_missing_build_tool(repo: Repo) -> None:
    repo.write("package.json", '{"name":"fresh","private":true}\n')
    repo.write("vite.config.ts", "export default {};\n")
    init.render_plan(repo.root, repo.env, frozenset())
    assert "vite" in json.loads((repo.root / "package.json").read_text())["devDependencies"]


def test_build_tooling_keeps_its_stack_and_an_existing_just_pin_is_not_duplicated(repo: Repo) -> None:
    repo.write("package.json", '{"name":"assets","scripts":{"build":"tailwindcss -i input.css -o output.css"}}\n')
    repo.write(".config/mise.toml", '[tools]\njust = "1.59.0"\n')
    init.render_plan(repo.root, repo.env, frozenset())
    dependencies = json.loads((repo.root / "package.json").read_text())["devDependencies"]
    assert "vitest" not in dependencies
    assert "typescript" not in dependencies
    dev = tomllib.loads((repo.root / "pyproject.toml").read_text())["dependency-groups"]["dev"]
    assert not any(dep.startswith("rust-just") for dep in dev)


@pytest.mark.parametrize("part", [".config/blueprint/base.just", ".blueprint/base.just"])
def test_a_previously_rendered_repo_without_a_declared_engine_keeps_its_plan(repo: Repo, part: str) -> None:
    repo.write("pyproject.toml", _PYTHON)
    repo.write(part, "check:\n    true\n")
    before = tree_digest(repo.root)
    rows = run(repo.root, env=repo.env).rows
    assert gate_dependencies.planned(repo.root) == {}
    assert gate_dependencies.write(repo.root, repo.env, commands=True) == []
    assert tree_digest(repo.root) == before
    assert run(repo.root, env=repo.env).rows == rows
    assert _dependency_calls(repo) == []


@pytest.mark.parametrize("table", ["tool = {}\n", "tool = {pytest = {ini_options = {timeout = 120}}}\n"])
def test_fresh_setup_handles_an_inline_tool_table_without_changing_owned_settings(repo: Repo, table: str) -> None:
    repo.write("pyproject.toml", table + _PYTHON)
    changes = gate_dependencies.planned(repo.root)
    data = tomllib.loads(changes["pyproject.toml"])
    assert data["dependency-groups"]["dev"]
    if "timeout = 120" in table:
        assert data["tool"]["pytest"]["ini_options"] == {"timeout": 120}
    else:
        assert data["tool"]["pytest"]["ini_options"]["timeout"] == 900


def test_untouched_uv_library_gets_only_hello_logic_and_its_test(repo: Repo) -> None:
    repo.write("pyproject.toml", _PYTHON)
    repo.write("src/fresh/__init__.py", 'def hello() -> str:\n    return "Hello from fresh!"\n')
    changes = gate_dependencies.planned(repo.root)
    assert "tests/test_greetings.py" in changes
    assert "src/fresh/main.py" not in changes
    assert "starlette" not in changes["pyproject.toml"]
