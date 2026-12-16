"""Stack roots (ADR 0034): a stack is found at the repo root or one folder down, judged with its own profile, and rendered to run there."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from blueprint.profile import load_state
from blueprint.runner import run

if TYPE_CHECKING:
    from blueprint.testing import Repo

_PYPROJECT = '[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n'
_TS_PACKAGE = json.dumps({"name": "web", "scripts": {"test": "vitest run"}, "devDependencies": {"vitest": "1", "typescript": "5"}})
_TOOL_PACKAGE = json.dumps({"name": "css", "scripts": {"build": "tailwindcss -o out.css"}, "devDependencies": {"tailwindcss": "4"}})


def _python(repo: Repo, folder: str = "") -> None:
    repo.write(f"{folder}pyproject.toml", _PYPROJECT)
    repo.write(f"{folder}uv.lock", "version = 1\n")


def _profile(repo: Repo):
    return run(repo.root, concern="stack", env=repo.env).profile


def test_a_single_python_stack_at_the_root_is_rooted_at_the_repo(repo: Repo) -> None:
    _python(repo)
    profile = _profile(repo)
    assert profile.stacks == ("python-uv",)
    assert dict(profile.stack_roots)["python-uv"] == "."
    assert dict(profile.stack_files)["python-uv"] == "pyproject.toml, uv.lock"


def test_backend_and_frontend_are_two_stacks_each_with_its_folder(repo: Repo) -> None:
    _python(repo, "backend/")
    repo.write("frontend/package.json", _TS_PACKAGE)
    repo.write("frontend/pnpm-lock.yaml", "{}")
    profile = _profile(repo)
    assert set(profile.stacks) == {"python-uv", "node"}
    assert dict(profile.stack_roots) == {"python-uv": "backend", "node": "frontend"}
    assert dict(profile.stack_files)["python-uv"] == "backend/pyproject.toml, backend/uv.lock"


def test_root_python_with_a_node_folder_keeps_python_at_the_root(repo: Repo) -> None:
    _python(repo)
    repo.write("ui/package.json", _TS_PACKAGE)
    repo.write("ui/pnpm-lock.yaml", "{}")
    assert dict(_profile(repo).stack_roots) == {"python-uv": ".", "node": "ui"}


def test_a_lone_node_tool_at_the_root_is_the_node_tooling_stack(repo: Repo) -> None:
    _python(repo)
    repo.write("package.json", _TOOL_PACKAGE)
    assert dict(_profile(repo).stack_roots) == {"python-uv": ".", "node-tooling": "."}


@pytest.mark.parametrize("folder", ["packages/lib/", "tests/fixtures/sample/", "node_modules/dep/", ".venv/lib/", "examples/", "fixtures/"])
def test_workspace_members_fixtures_and_dependencies_are_not_stack_roots(repo: Repo, folder: str) -> None:
    repo.write("README.md", "x\n")
    _python(repo, folder)
    assert _profile(repo).stacks == ()


def test_a_root_manifest_wins_over_one_in_a_folder(repo: Repo) -> None:
    _python(repo)
    _python(repo, "backend/")
    assert dict(_profile(repo).stack_roots)["python-uv"] == "."


def test_two_python_folders_are_two_projects_not_a_backend(repo: Repo) -> None:
    _python(repo, "proxy-api/")
    _python(repo, "health-checker/")
    assert _profile(repo).stacks == ()


_CONFIG = (
    '[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n'
    '[tool.ruff]\nline-length = 100\n[tool.ruff.lint]\nselect = ["ALL"]\n'
    '[tool.pyrefly]\nproject-includes = ["src"]\n[tool.codespell]\nskip = "x"\n'
    '[tool.pytest.ini_options]\naddopts = "--strict-markers"\n'
)
_GATE = "lint:\n\tuv run blueprint gate lint\ntypecheck:\n\tuv run pyrefly check\ncheck: lint typecheck\n\tuv lock --check\n"


def _stack_verdicts(repo: Repo, folder: str) -> dict[str, str]:
    prefix = "" if folder == "." else f"{folder}/"
    repo.write(f"{prefix}pyproject.toml", _CONFIG)
    repo.write(f"{prefix}uv.lock", "version = 1\n")
    repo.write(f"{prefix}.python-version", "3.12\n")
    repo.write("justfile", _GATE)
    rows = run(repo.root, concern="stack", env=repo.env).rows
    return {r.id: r.verdict.value for r in rows if r.id.startswith("stack.python-uv.")}


def test_a_python_stack_in_backend_is_judged_as_it_is_at_the_root(repo: Repo, tmp_path: Path) -> None:
    from blueprint.testing import Repo as Fresh  # noqa: PLC0415 -- a second repo in the same test

    (tmp_path / "second").mkdir()

    at_root = _stack_verdicts(repo, ".")
    below = _stack_verdicts(Fresh.create(tmp_path / "second" / "repo", tmp_path / "second" / "bin"), "backend")
    assert at_root == below
    assert {"passing", "not set up"} <= set(at_root.values()), at_root


# --- rendering: each stack's steps run in its folder, and read only it ---------------------------------------------------------


def _both(repo: Repo) -> None:
    _python(repo, "backend/")
    repo.write("frontend/package.json", json.dumps({"name": "web", "scripts": {"test": "vitest run"}, "devDependencies": {"vitest": "1"}}))
    repo.write("frontend/pnpm-lock.yaml", "{}")
    repo.write("frontend/biome.json", "{}")
    repo.declare_module("frontend")


def test_the_backend_recipes_run_in_the_backend_folder(repo: Repo) -> None:
    from blueprint import render  # noqa: PLC0415 -- the engine imports every check

    _both(repo)
    parts = render.parts(repo.root)
    python = parts[".config/blueprint/python.just"]
    assert "[working-directory('backend')]" in python
    assert "@PY@" not in python
    assert python.count("[working-directory('backend')]") == 12  # every recipe but `deps-all` (no body) and `test-all` (release gate)
    assert "mod frontend '../../frontend/mod.just'" in parts[".config/blueprint/node.just"]
    assert "cd " not in parts[".config/blueprint/modules/frontend.just"].replace("( cd", "")  # the module runs in its folder
    base = parts[".config/blueprint/base.just"]
    assert "uv run --project backend python -m gate_runner steps" in base
    assert "uv run --project backend blueprint gate blueprint --repo ." in base
    assert "uv run python" not in base


def test_a_stack_at_the_root_renders_what_it_always_did(repo: Repo) -> None:
    from blueprint import render  # noqa: PLC0415 -- the engine imports every check

    _python(repo)
    parts = render.parts(repo.root)
    assert "working-directory" not in "".join(parts.values())
    assert "--project" not in "".join(parts.values())
    assert "@PY@" not in "".join(parts.values())


def test_just_resolves_a_working_directory_from_the_root_justfile_through_an_import(repo: Repo) -> None:
    just = Path(sys.executable).parent / "just"
    if not just.is_file():
        pytest.skip("rust-just is not installed beside this interpreter")
    repo.write("backend/marker.txt", "x")
    repo.write(".config/blueprint/part.just", "[working-directory('backend')]\nwhere:\n    @pwd\n")
    repo.write("justfile", "import '.config/blueprint/part.just'\n")
    done = subprocess.run([str(just), "where"], cwd=repo.root, capture_output=True, text=True, check=False, timeout=60)
    assert done.stdout.strip().endswith("/backend"), done.stderr


def test_a_frontend_edit_starts_no_python_step_and_a_backend_edit_starts_no_node_step(repo: Repo, tmp_path: Path) -> None:
    from blueprint import render  # noqa: PLC0415 -- the engine imports every check

    inputs = pytest.importorskip("gate_runner.inputs")
    _both(repo)
    repo.write("justfile", "check:\n\t@:\n")
    for name, text in render.parts(repo.root).items():
        repo.write(name, text)
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True, timeout=60)
    repo.git("add", "-A")
    repo.git("commit", "-qm", "base")
    repo.git("remote", "add", "origin", str(remote))
    repo.git("push", "-q", "-u", "origin", "main")
    python_steps = {"typecheck", "deps", "test"}
    node_steps = {"frontend::lint", "frontend::test"}
    names = sorted(python_steps | node_steps)
    store = pytest.importorskip("gate_runner").Receipts(tmp_path / "receipts.json")

    def passed() -> None:  # every step passes on the tree as it is now, as a finished gate leaves it
        for step, found in inputs.step_keys(repo.root, names, inputs.files_of(repo.root, os.environ) or {}).items():
            store.record(inputs.receipt_name(step), found)

    def explain() -> tuple[dict[str, str], dict[str, str]]:
        found: tuple[dict[str, str], dict[str, str]] = inputs.explain(repo.root, names, store, inputs.files_of(repo.root, os.environ))
        return found

    passed()
    repo.write("frontend/app.js", "export const x = 1\n")
    skips, runs = explain()
    assert python_steps <= set(skips), (skips, runs)
    assert node_steps <= set(runs)
    passed()
    repo.write("backend/src/app/x.py", "x = 1\n")
    skips, runs = explain()
    assert node_steps <= set(skips), (skips, runs)
    assert python_steps <= set(runs)


# --- the repo-level checks that read the Python stack's files --------------------------------------------------------------------


def test_the_lint_selection_asked_from_backend_sees_both_tracked_and_untracked_changes(repo: Repo, tmp_path: Path) -> None:
    from blueprint import gate_py  # noqa: PLC0415 -- the engine imports every check

    pytest.importorskip("gate_runner")
    _python(repo, "backend/")
    repo.write("backend/src/app/old.py", "x = 1\n")
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True, timeout=60)
    repo.git("add", "-A")
    repo.git("commit", "-qm", "base")
    repo.git("remote", "add", "origin", str(remote))
    repo.git("push", "-q", "-u", "origin", "main")
    repo.write("backend/src/app/old.py", "x = 2\n")
    repo.write("backend/src/app/new.py", "y = 1\n")
    repo.write("frontend/app.py", "z = 1\n")
    found = gate_py.changed(repo.root / "backend", ["*.py"], gate_py.LINT_CONFIGS, scope="changed")
    assert found is not None
    assert sorted(found) == ["src/app/new.py", "src/app/old.py"]


def test_the_local_shelf_source_guard_reads_the_backend_pyproject(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    from blueprint import guard  # noqa: PLC0415 -- the engine imports every check

    repo.write(
        "backend/pyproject.toml", _PYPROJECT + '[tool.uv.sources]\nany-llm = { path = "../shelf/packages/any-llm", editable = true }\n'
    )
    repo.git("add", "-A")
    repo.git("commit", "-qm", "local source")
    monkeypatch.chdir(repo.root)
    assert guard.check(committed=True) == 1


def test_the_preset_check_finds_the_backend_pyproject_instead_of_refusing_to_verify(repo: Repo) -> None:
    from blueprint import preset  # noqa: PLC0415 -- the engine imports every check

    _python(repo, "backend/")
    assert preset.check(repo.root) in {0, 1}  # 2 is "cannot verify, not a pass"


# --- repo-level config of a multi-stack repo: the root blueprint.toml -------------------------------------------------------------


def test_the_root_blueprint_toml_holds_the_repo_level_config(repo: Repo) -> None:
    _python(repo, "backend/")
    repo.write(
        "blueprint.toml",
        '[[tool.blueprint.waivers]]\nid = "layout.stacks-in-own-folders"\nreason = "r"\nsince = "2026-12-01"\nuntil = "2026-12-31"\n'
        '[[override]]\nid = "detection"\nscope = "fixtures"\nreason = "samples"\nexpires = 2099-01-01\n',
    )
    result = run(repo.root, concern="stack", env=repo.env, today=date(2026, 12, 1))
    assert result.problems == ()
    assert "fixtures" in result.profile.ignore
    assert [w.id for w in load_state(repo.root, date(2026, 12, 1)).waivers] == ["layout.stacks-in-own-folders"]


def test_both_blueprint_toml_files_is_a_problem_that_names_the_move(repo: Repo) -> None:
    repo.write("blueprint.toml", "")
    repo.write("docs/blueprint/blueprint.toml", "")
    problems = run(repo.root, concern="stack", env=repo.env).problems
    assert any("git mv docs/blueprint/blueprint.toml .config/blueprint.toml, merge blueprint.toml into it" in p for p in problems), problems


def test_just_must_be_pinned_in_mise_when_the_python_stack_is_not_at_the_root(repo: Repo) -> None:
    from blueprint.concerns.mise import tool_pins  # noqa: PLC0415 -- the engine imports every check

    _python(repo, "backend/")
    repo.write("backend/pyproject.toml", _PYPROJECT + '[dependency-groups]\ndev = ["rust-just>=1.58"]\n')
    repo.write("justfile", "check:\n\t@:\n")
    ctx = run(repo.root, concern="stack", env=repo.env)
    assert "just" in tool_pins.needed(_context(repo, ctx))


def _context(repo: Repo, result):
    from blueprint.model import Context  # noqa: PLC0415 -- the engine imports every check

    return Context(repo.root, result.profile, env=repo.env)


def test_a_node_project_three_folders_deep_is_a_node_stack_and_banned_tools_see_it(repo: Repo) -> None:
    """shelf-nbmm.65: fda-docs-agent's only manifest was skill/sds-drift-review/ui/package.json; it read as 'stacks: none'."""
    repo.write("skill/sds-drift-review/ui/package.json", _TS_PACKAGE)
    repo.write("skill/sds-drift-review/ui/package-lock.json", "{}")
    profile = _profile(repo)
    assert "node" in profile.stacks
    assert dict(profile.stack_roots)["node"] == "skill/sds-drift-review/ui"
    rows = {r.id: r for r in run(repo.root, concern="tools", env=repo.env, today=date(2026, 12, 1)).rows}
    assert rows["tools.pnpm-only"].verdict.is_bad
    assert "package-lock.json" in rows["tools.pnpm-only"].evidence


def test_a_declared_stack_is_judged_in_the_folder_its_manifest_sits_in(repo: Repo) -> None:
    """shelf-nbmm.73: with [profile] stacks = ["node"], stack.node.* judged ./package.json while the project sat in ui/."""
    repo.write(".config/blueprint.toml", '[profile]\nkind = "application"\nstacks = ["node"]\n')
    repo.write("ui/package.json", _TS_PACKAGE)
    repo.write("ui/pnpm-lock.yaml", "{}")
    assert dict(_profile(repo).stack_roots) == {"node": "ui"}
