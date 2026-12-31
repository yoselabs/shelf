from __future__ import annotations

import fnmatch
import os
import shutil
import subprocess
import sys
import tomllib
from typing import TYPE_CHECKING

import pytest
from blueprint.__main__ import main
from blueprint.concerns.gate import gate_inputs
from blueprint.errors import BlueprintError
from gate_runner import inputs

from blueprint import render, template

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.testing import Repo

needs_just = pytest.mark.skipif(shutil.which("just") is None, reason="just is not installed")


def test_missing_templates_raise_for_library_and_exit_two_for_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "AGENTS.md").write_text("<!-- blueprint:begin -->\n<!-- blueprint:end -->\n")
    monkeypatch.setattr(template, "templates_dir", lambda: None)
    with pytest.raises(ModuleNotFoundError) as stopped:
        render.write(tmp_path)
    assert main(["gate", "render", "--repo", str(tmp_path)]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == f"render: {stopped.value}\n"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["AGENTS.md"]


def _python(repo: Repo) -> None:
    repo.write("pyproject.toml", '[project]\nname = "x"\n')
    repo.write("uv.lock", "")


def test_check_refreshes_after_tree_changes(repo: Repo) -> None:
    _python(repo)
    render.write(repo.root)
    assert render.check(repo.root) == 0
    repo.write("loose.js", "const x = 1;\n")
    assert render.check(repo.root) == 1
    render.write(repo.root)
    assert render.check(repo.root) == 0
    (repo.root / "loose.js").unlink()
    assert render.check(repo.root) == 1


def test_render_refreshes_rewritten_shebangs(repo: Repo) -> None:
    repo.write("tool", "#!/usr/bin/env node\nconst x = 1;\n")
    first = render.parts(repo.root)
    assert f"{render.FOLDER}/js.just" in first
    repo.write("tool", "#!/usr/bin/env bash\necho hello\n")
    second = render.parts(repo.root)
    assert f"{render.FOLDER}/js.just" not in second
    assert f"{render.FOLDER}/shell.just" in second


def test_check_judges_drift_after_write_protection_refuses(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _python(repo)
    render.write(repo.root)
    (repo.root / render.FOLDER / "base.just").unlink()

    def denied(_path: object, _mode: int) -> bool:
        return False

    monkeypatch.setattr(os, "access", denied)
    assert render.check(repo.root) == 1
    error = capsys.readouterr().err
    assert "render: read-only checkout, judging drift only" in error
    assert f"{render.FOLDER}/base.just: missing" in error


@needs_just
def test_rendered_recipes_remove_git_location_before_starting_python(repo: Repo) -> None:
    _python(repo)
    base = render.parts(repo.root)[".config/blueprint/base.just"]
    repo.write("base.just", base)
    repo.write("justfile", "import 'base.just'\nprobe:\n    @env\n")
    names = (
        "GIT_DIR",
        "GIT_WORK_TREE",
        "GIT_INDEX_FILE",
        "GIT_PREFIX",
        "GIT_COMMON_DIR",
        "GIT_OBJECT_DIRECTORY",
        "GIT_ALTERNATE_OBJECT_DIRECTORIES",
        "GIT_NAMESPACE",
        "GIT_IMPLICIT_WORK_TREE",
    )
    done = subprocess.run(
        ["just", "probe"],
        cwd=repo.root,
        env={**os.environ, **dict.fromkeys(names, "/unused"), "GIT_CONFIG_COUNT": "0"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    inherited = dict(line.split("=", 1) for line in done.stdout.splitlines() if "=" in line)
    assert not set(names).intersection(inherited)
    assert inherited["GIT_CONFIG_COUNT"] == "0"


def test_lowering_precedes_the_gate_tree_and_preflight_steps(repo: Repo) -> None:
    _python(repo)
    base = render.parts(repo.root)[".config/blueprint/base.just"]
    assert "gate-start: gate-lower\n" in base
    assert "preflight: gate-lower\n" in base
    assert "gate-lower:\n    uv run blueprint gate lower --repo .\n" in base


def test_lint_and_types_cancel_the_tests_of_the_everyday_gate_and_never_of_the_release(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "example"\n[tool.blueprint.gate]\nrelease-gate = true\n')
    (tmp_path / "uv.lock").touch()
    base = render.parts(tmp_path)[".config/blueprint/base.just"]
    assert "--test-step test --static-step lint-changed --static-step typecheck " in base
    assert [line for line in base.splitlines() if "steps --all" in line and "--test-step" in line] == []


def test_planned_manifest_renders_against_the_live_tree_without_writes(repo: Repo) -> None:
    _python(repo)
    repo.write("Dockerfile", "FROM python:3.12\n")
    manifest = repo.root / "pyproject.toml"
    original = manifest.read_text()
    before = render.parts(repo.root)
    assert render.parts(repo.root, pyproject_text=original) == before
    planned = original + (
        '\n[tool.shelf-size]\nfile-lines = 800\n[tool.importlinter]\nroot_packages = ["example"]\n'
        '[tool.blueprint.gate]\nsteps = ["custom"]\nrelease-gate = true\nimage-pins = true\n'
        '[[tool.blueprint.gate.generated]]\nname = "schema"\ncommand = "echo {out}"\noutputs = ["schema.json"]\n'
    )
    rendered = render.parts(repo.root, pyproject_text=planned)
    assert manifest.read_text() == original
    assert render.parts(repo.root) == before
    manifest.write_text(planned)
    assert rendered == render.parts(repo.root)


def _python_and_shell(repo: Repo) -> None:
    _python(repo)
    repo.write("tools/run.sh", "#!/usr/bin/env bash\n" + "echo hi\n" * 10)


def _just(repo: Repo, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["just", *args], cwd=repo.root, capture_output=True, text=True, check=False)


def test_a_path_the_repo_excepts_from_detection_is_still_shellchecked(repo: Repo) -> None:
    _python_and_shell(repo)
    repo.write(
        ".config/blueprint.toml",
        '[[override]]\nid = "detection"\nscope = "tools"\nreason = "fixtures, not shipped shell"\nexpires = 2999-01-01\n',
    )
    assert ".config/blueprint/shell.just" in render.parts(repo.root)


def test_every_repo_gets_the_secret_scan_step_and_its_recipes(repo: Repo) -> None:
    base = render.parts(repo.root)[".config/blueprint/base.just"]
    assert '"blueprint" "secrets"' in base
    assert "\nsecrets:\n    uv run python -m blueprint.secret_scan range" in base
    assert "\nsecrets-all:" not in base


def test_a_repo_with_no_known_stack_gets_only_the_base(repo: Repo) -> None:
    assert sorted(render.parts(repo.root)) == [".config/blueprint/base.just", ".config/blueprint/step-inputs.toml"]


@pytest.mark.parametrize(
    ("folder", "lock", "command"),
    [
        ("", "package-lock.json", ""),
        ("", "pnpm-lock.yaml", "pnpm install --frozen-lockfile"),
        ("apps/web/", "pnpm-lock.yaml", "pnpm install --frozen-lockfile"),
    ],
)
def test_tools_installs_in_detected_node_folder_using_its_lock(repo: Repo, folder: str, lock: str, command: str) -> None:
    repo.write(folder + "package.json", '{"scripts": {"build": "vite build"}}')
    if lock:
        repo.write(folder + lock, "")
    repo.declare_module(folder)
    tools = render.parts(repo.root)[".config/blueprint/base.just"].split("\ntools:\n", 1)[1].split("\n\n", 1)[0]
    lines = tools.splitlines()[2:]
    expected = f"cd {folder.rstrip('/')} && {command}" if folder else command
    assert lines == ([f"    {expected}"] if command else [])
    assert render.parts(repo.root) == render.parts(repo.root)


@pytest.mark.parametrize(
    ("manifests", "install_lines"),
    [
        (("pyproject.toml",), ()),
        (("package.json", "pnpm-lock.yaml", "pyproject.toml"), ("pnpm install --frozen-lockfile",)),
    ],
    ids=["python-only", "python-and-node-tooling"],
)
def test_tools_installs_each_stacks_dependencies_after_mise(repo: Repo, manifests: tuple[str, ...], install_lines: tuple[str, ...]) -> None:
    for manifest in manifests:
        repo.write(manifest, '{"scripts": {"build": "vite build"}}' if manifest == "package.json" else '[project]\nname = "x"\n')
    if "package.json" in manifests:
        repo.declare_module(".")
    base = render.parts(repo.root)[".config/blueprint/base.just"]
    tools = base.split("\ntools:\n", 1)[1].split("\n\n", 1)[0]
    assert tools.splitlines() == [
        "    mise trust --yes .",
        '    MISE_IGNORED_CONFIG_PATHS="$HOME/.config/mise" MISE_SYSTEM_CONFIG_FILE=/nonexistent/mise/config.toml mise install --locked',
        *(f"    {line}" for line in install_lines),
    ]


@pytest.mark.parametrize("stacks", [("node", "node-tooling")])
def test_node_install_is_rendered_once_for_either_node_stack(repo: Repo, monkeypatch: pytest.MonkeyPatch, stacks: tuple[str, ...]) -> None:
    repo.write("package.json", "{}")
    repo.write("pnpm-lock.yaml", "")
    repo.declare_module(".")
    monkeypatch.setattr(render, "detect_stacks", lambda _repo, _skip=(): stacks)
    base = render.parts(repo.root)[".config/blueprint/base.just"]
    assert base.count("    pnpm install --frozen-lockfile\n") == 1


def test_write_creates_the_parts_and_a_justfile_importing_them(repo: Repo) -> None:
    _python_and_shell(repo)
    render.write(repo.root)
    text = (repo.root / "justfile").read_text()
    for name in render.parts(repo.root):
        if name.endswith(".just"):
            assert f"import '{name}'" in text
    assert "set allow-duplicate-recipes" in text
    assert render.check(repo.root) == 0


def test_write_keeps_the_repos_own_recipes_and_adds_only_the_missing_imports(repo: Repo) -> None:
    _python(repo)
    repo.write("justfile", "check-extra:\n    echo mine\n")
    render.write(repo.root)
    text = (repo.root / "justfile").read_text()
    assert "check-extra:\n    echo mine\n" in text
    assert text.count("import '.config/blueprint/base.just'") == 1
    render.write(repo.root)
    assert (repo.root / "justfile").read_text() == text


@needs_just
def test_a_recipe_the_repo_defines_wins_over_the_base_one(repo: Repo) -> None:
    _python(repo)
    render.write(repo.root)
    with (repo.root / "justfile").open("a") as fh:
        fh.write("\nlint:\n    echo repo-lint\n")
    shown = _just(repo, "--show", "lint")
    assert shown.returncode == 0, shown.stderr
    assert "repo-lint" in shown.stdout
    assert render.check(repo.root) == 0, "an override in the repo's justfile is not drift of the base"


def test_a_hand_edited_base_is_drift_and_names_the_file(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    _python(repo)
    render.write(repo.root)
    base = repo.root / ".config/blueprint" / "base.just"
    base.write_text(base.read_text() + "\nsneaky:\n    true\n")
    assert render.check(repo.root) == 2
    assert ".config/blueprint/base.just" in capsys.readouterr().err


def test_a_missing_part_is_drift(repo: Repo) -> None:
    _python(repo)
    render.write(repo.root)
    (repo.root / ".config/blueprint" / "python.just").unlink()
    assert render.check(repo.root) == 1


def test_a_part_of_a_stack_the_repo_no_longer_has_is_drift(repo: Repo) -> None:
    _python(repo)
    render.write(repo.root)
    (repo.root / ".config/blueprint" / "shell.just").write_text("scripts:\n    true\n")
    assert render.check(repo.root) == 2


def test_a_justfile_that_does_not_import_a_part_is_drift(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    _python(repo)
    render.write(repo.root)
    (repo.root / "justfile").write_text("check:\n    true\n")
    assert render.check(repo.root) == 1
    assert "import '.config/blueprint/base.just'" in capsys.readouterr().err


def test_a_repo_that_never_rendered_fails_the_check_not_passes(repo: Repo) -> None:
    _python(repo)
    assert render.check(repo.root) == 1


def test_the_check_on_a_read_only_checkout_reports_drift_as_one_not_two(repo: Repo) -> None:
    _python(repo)
    render.write(repo.root)
    (repo.root / ".config" / "blueprint" / "base.just").unlink()
    for path in (repo.root / ".config" / "blueprint", repo.root / ".config", repo.root):
        path.chmod(0o555)
    try:
        assert render.check(repo.root) == 1
    finally:
        for path in (repo.root, repo.root / ".config", repo.root / ".config" / "blueprint"):
            path.chmod(0o755)


def test_the_cli_writes_then_checks(repo: Repo, tmp_path: Path) -> None:
    _python(repo)
    assert main(["gate", "render", "--repo", str(repo.root), "--check"]) == 1
    assert main(["gate", "render", "--repo", str(repo.root)]) == 0
    assert main(["gate", "render", "--repo", str(repo.root), "--check"]) == 0


def test_the_release_gate_runs_the_whole_form_of_each_step_and_a_floor(repo: Repo) -> None:
    repo.write("pyproject.toml", '[project]\nname = "x"\n[tool.blueprint.gate]\nrelease-gate = true\n')
    repo.write("uv.lock", "")
    parts = render.parts(repo.root)
    assert '"secrets-all"' in parts[".config/blueprint/base.just"]
    assert '"test-all"' in parts[".config/blueprint/base.just"]
    assert "blueprint gate test-all" in parts[".config/blueprint/python.just"]
    assert "\ntest-all *args:" in parts[".config/blueprint/python.just"]
    for part in ("base", "python"):
        assert "GATE_BACKGROUND=1 GATE_TEST_BUDGET=strict" in parts[f".config/blueprint/{part}.just"]


def test_release_recipes_are_absent_by_default(repo: Repo) -> None:
    _python(repo)
    text = "\n".join(render.parts(repo.root).values())
    for name in ("check-all", "steps-all", "test-all", "secrets-all"):
        assert f"\n{name}:" not in text
        assert f"\n{name} +" not in text
    assert "\ncheck-extra:" in text


@pytest.mark.parametrize("step", ["test-all", "steps-all"])
def test_a_whole_recipe_referenced_by_the_repo_stays_without_release_gate(repo: Repo, step: str) -> None:
    _python(repo)
    repo.write("justfile", f"check-extra: {step}\n")
    text = "\n".join(render.parts(repo.root).values())
    assert f"\n{step}:" in text or f"\n{step} +" in text or f"\n{step} *args:" in text
    assert "\ncheck-all:" not in text


def test_the_defaults_cover_exactly_the_steps_this_gate_runs(repo: Repo) -> None:
    _python(repo)
    table = tomllib.loads(render.parts(repo.root)[render.INPUTS_PART])
    assert {k for k, v in table.items() if isinstance(v, list)} == {
        "blueprint",
        "secrets",
        "lint-changed",
        "typecheck",
        "deps",
        "test",
        "stdlib-shadow",
        "dep-audit",
        "scripts",
    }
    assert table["typecheck"] == ["*"]
    assert table["wide"]["typecheck"].startswith("reads-everything:")


@pytest.mark.parametrize(
    ("step", "path"),
    [
        ("typecheck", ".config/rule-floor.json"),
        ("typecheck", "hook"),
        ("scripts", ".config/blueprint.toml"),
        ("lint-changed", ".config/rule-floor.json"),
    ],
)
@pytest.mark.parametrize("folder", ["backend/"])
def test_a_change_to_a_read_file_invalidates_the_rendered_step_receipt(repo: Repo, step: str, path: str, folder: str) -> None:
    repo.write(f"{folder}pyproject.toml", '[project]\nname = "x"\n')
    repo.write(f"{folder}uv.lock", "")
    if step == "typecheck" and not path.startswith(".config/"):
        repo.write_executable(path, "#!/usr/bin/env python3\nx = 1\n")
    table = tomllib.loads(render.parts(repo.root)[render.INPUTS_PART])
    assert any(fnmatch.fnmatchcase(path, pattern) for pattern in table[step]), (step, path, table[step])


@pytest.mark.parametrize("folder", ["", "backend/"])
@pytest.mark.parametrize("path", ["hook", ".hidden/hooks/job", "tools/job.custom"])
def test_a_new_python_script_invalidates_typecheck_without_rendering_again(repo: Repo, folder: str, path: str) -> None:
    repo.write(f"{folder}pyproject.toml", '[project]\nname = "x"\n')
    repo.write(f"{folder}uv.lock", "")
    render.write(repo.root)
    rendered = (repo.root / render.INPUTS_PART).read_bytes()
    files = {f"{folder}pyproject.toml": "manifest", f"{folder}uv.lock": "lock"}
    before = inputs.step_keys(repo.root, ["typecheck"], files)["typecheck"]
    repo.write_executable(path, "#!/usr/bin/env python3\nx = 1\n")
    added = inputs.step_keys(repo.root, ["typecheck"], {**files, path: "script"})["typecheck"]
    edited = inputs.step_keys(repo.root, ["typecheck"], {**files, path: "edited script"})["typecheck"]
    assert before != added != edited
    assert (repo.root / render.INPUTS_PART).read_bytes() == rendered


def test_a_shell_stack_adds_the_scripts_default(repo: Repo) -> None:
    _python_and_shell(repo)
    table = tomllib.loads(render.parts(repo.root)[render.INPUTS_PART])
    assert table["scripts"] == [
        "*.sh",
        "*.bash",
        "*.bats",
        "*.ksh",
        "*.shellcheckrc",
        "*.config/blueprint.toml",
        ".config/blueprint/workspace-init",
    ]


@pytest.mark.parametrize(
    ("python_folders", "node_folders", "audits"),
    [
        ((".",), (), ("dep-audit",)),
        (("backend",), (".",), ("dep-audit", "ui-dep-audit")),
        (("api", "worker"), ("typescript",), ("dep-audit", "python-2-dep-audit", "typescript::dep-audit")),
        ((".",), ("apps/frontend", "apps/admin"), ("dep-audit", "frontend::dep-audit", "admin::dep-audit")),
    ],
)
def test_every_wide_default_says_why_and_advisory_audits_always_run(
    repo: Repo, python_folders: tuple[str, ...], node_folders: tuple[str, ...], audits: tuple[str, ...]
) -> None:
    for folder in python_folders:
        repo.write(f"{folder}/pyproject.toml", '[project]\nname = "x"\n')
        repo.write(f"{folder}/uv.lock", "")
    for folder in node_folders:
        repo.write(f"{folder}/package.json", '{"name":"ui"}')
        repo.write(f"{folder}/pnpm-lock.yaml", "")
        repo.declare_module(folder)
    render.write(repo.root)
    table = tomllib.loads((repo.root / render.INPUTS_PART).read_text())
    wide = [s for s, v in table.items() if isinstance(v, list) and "*" in v]
    assert set(wide) | set(audits) == set(table["wide"])
    assert all(reason.split(":")[0] in gate_inputs.WIDE_KINDS for reason in table["wide"].values())
    for step in audits:
        assert step in table
        assert table["wide"][step].startswith("outside-files:")
        assert step in inputs.always_steps(repo.root)


def test_an_extra_step_named_like_a_default_gets_that_default(repo: Repo) -> None:
    repo.write("pyproject.toml", '[project]\nname = "x"\n[tool.blueprint.gate]\nsteps = ["arch"]\n')
    repo.write("uv.lock", "")
    table = tomllib.loads(render.parts(repo.root)[render.INPUTS_PART])
    assert "*.py" in table["arch"]


_IMPORTLINTER = '[project]\nname = "x"\n[tool.importlinter]\nroot_package = "x"\n'


def test_a_python_repo_with_import_linter_contracts_renders_the_arch_step(repo: Repo) -> None:
    repo.write("pyproject.toml", _IMPORTLINTER)
    repo.write("uv.lock", "")
    parts = render.parts(repo.root)
    python = parts[".config/blueprint/python.just"]
    assert "\narch:\n    uv run lint-imports --cache-dir {{ justfile_directory() }}/.cache/import_linter" in python
    assert 'export HYPOTHESIS_STORAGE_DIRECTORY := justfile_directory() / ".cache/hypothesis"' in parts[".config/blueprint/python.just"]
    assert '"arch"' in parts[".config/blueprint/base.just"]
    assert "*.py" in tomllib.loads(parts[render.INPUTS_PART])["arch"]


def test_a_python_repo_without_contracts_renders_no_arch_step(repo: Repo) -> None:
    _python(repo)
    parts = render.parts(repo.root)
    assert "arch:" not in parts[".config/blueprint/python.just"]
    assert '"arch"' not in parts[".config/blueprint/base.just"]


def test_an_importlinter_file_also_counts_as_contracts(repo: Repo) -> None:
    _python(repo)
    repo.write(".importlinter", "[importlinter]\nroot_package = x\n")
    assert "\narch:" in render.parts(repo.root)[".config/blueprint/python.just"]


def test_a_step_named_twice_is_run_once(repo: Repo) -> None:
    repo.write("pyproject.toml", _IMPORTLINTER + '[tool.blueprint.gate]\nsteps = ["arch"]\n')
    repo.write("uv.lock", "")
    assert _base_steps(repo).count('"arch"') == 1


def _preflight_steps(repo: Repo) -> list[str]:
    base = render.parts(repo.root)[".config/blueprint/base.just"]
    line = next(line for line in base.splitlines() if line.startswith("    uv run python -m gate_runner steps --gate-slots 0 "))
    return line.split("{{ just_executable() }} ", 1)[1].replace('"', "").split()


def test_every_repo_gets_a_preflight_of_the_quick_steps_its_gate_runs(repo: Repo) -> None:
    repo.write("pyproject.toml", _IMPORTLINTER + "[tool.shelf-size]\ncode-file = 400\nfunction = 80\ntest-file = 800\n")
    repo.write("uv.lock", "")
    quick = _preflight_steps(repo)
    assert quick == ["blueprint", "lint-changed", "arch", "size", "stdlib-shadow", "scripts", "typecheck"]
    assert set(quick) <= set(_base_steps(repo).replace('"', "").split()), "preflight runs no check the gate does not"
    assert "test" not in quick


def test_a_repos_own_step_joins_the_preflight_when_it_declares_so(repo: Repo) -> None:
    repo.write("pyproject.toml", '[project]\nname = "x"\n[tool.blueprint.gate]\nsteps = ["scans", "slow"]\npreflight = ["scans"]\n')
    repo.write("uv.lock", "")
    assert _preflight_steps(repo)[-1] == "scans"
    assert "slow" not in _preflight_steps(repo)


def test_a_preflight_step_the_gate_does_not_run_is_refused(repo: Repo) -> None:
    repo.write("pyproject.toml", '[project]\nname = "x"\n[tool.blueprint.gate]\npreflight = ["ghost"]\n')
    repo.write("uv.lock", "")
    with pytest.raises(BlueprintError, match="ghost"):
        render.parts(repo.root)


def _base_steps(repo: Repo) -> str:
    base = render.parts(repo.root)[".config/blueprint/base.just"]
    return next(line for line in base.splitlines() if line.startswith("check:")).split("(steps ", 1)[1].split(")", 1)[0]


def test_a_python_uv_repo_renders_the_stdlib_shadow_and_dep_audit_steps_after_the_tests(repo: Repo) -> None:
    _python(repo)
    parts = render.parts(repo.root)
    assert '"test" "stdlib-shadow" "dep-audit"' in _base_steps(repo)
    python = parts[".config/blueprint/python.just"]
    assert "\nstdlib-shadow:\n    uv run python -I -m blueprint.stdlib_shadow --repo {{ justfile_directory() }}\n" in python
    assert "\ndep-audit:\n    uv run python -I -m blueprint.dep_audit\n" in python
    inputs = tomllib.loads(parts[".config/blueprint/step-inputs.toml"])
    assert inputs["dep-audit"] == ["*uv.lock", "*pyproject.toml", "*.config/dep-audit/*"]
    assert inputs["stdlib-shadow"] == ["*.py", "*.config/stdlib-shadow/*"]
    assert "blind-spots" not in _base_steps(repo)
    assert "blind-spots" not in python
    assert "blind-spots" not in inputs


def test_a_python_folder_below_the_root_scopes_dep_audit_to_it_and_leaves_stdlib_shadow_the_whole_repo(repo: Repo) -> None:
    repo.write("backend/pyproject.toml", '[project]\nname = "x"\n')
    repo.write("backend/uv.lock", "")
    repo.commit()
    parts = render.parts(repo.root)
    inputs = tomllib.loads(parts[".config/blueprint/step-inputs.toml"])
    assert inputs["dep-audit"] == ["backend/*uv.lock", "backend/*pyproject.toml", "backend/*.config/dep-audit/*"]
    assert inputs["stdlib-shadow"] == ["*.py", "*.config/stdlib-shadow/*"]
    python = parts[".config/blueprint/python.just"]
    assert "stdlib-shadow:\n    uv run python -I -m blueprint.stdlib_shadow --repo {{ justfile_directory() }}" in python
    assert "[group('gate')]\n[working-directory('backend')]\ndep-audit:" in python


def _fake_uv(repo: Repo) -> None:
    uv = repo.bin_dir / "uv"
    uv.write_text(f'#!/bin/sh\nshift 2\nexec {sys.executable} "$@"\n', encoding="utf-8")
    uv.chmod(0o755)


@needs_just
def test_a_consumer_with_a_script_named_like_a_stdlib_module_fails_its_gate_and_passes_without_it(repo: Repo) -> None:
    _python(repo)
    _fake_uv(repo)
    render.write(repo.root)
    repo.write("scripts/queue.py", "x = 1\n")
    failed = subprocess.run(["just", "stdlib-shadow"], cwd=repo.root, env=repo.env, capture_output=True, text=True, check=False)
    assert failed.returncode == 1
    assert "scripts/queue.py" in failed.stderr
    (repo.root / "scripts/queue.py").unlink()
    repo.write("scripts/jobs_queue.py", "x = 1\n")
    passed = subprocess.run(["just", "stdlib-shadow"], cwd=repo.root, env=repo.env, capture_output=True, text=True, check=False)
    assert passed.returncode == 0, passed.stderr
    repo.write("scripts/queue.py", "x = 1\n")
    repo.write(".config/stdlib-shadow/allow.toml", '[allow]\n"scripts/queue.py" = "run only as python -m"\n')
    allowed = subprocess.run(["just", "stdlib-shadow"], cwd=repo.root, env=repo.env, capture_output=True, text=True, check=False)
    assert allowed.returncode == 0, allowed.stderr


@needs_just
def test_a_repo_recipe_that_needs_check_all_gets_the_release_gate(repo: Repo) -> None:
    _python(repo)
    repo.write("justfile", "tag: check-all\n    git tag v1\n")
    render.write(repo.root)
    done = _just(repo, "--dry-run", "tag")
    assert done.returncode == 0, done.stderr
    base = render.parts(repo.root)[".config/blueprint/base.just"]
    assert '"test-all"' in base.split("\ncheck-all:")[1].splitlines()[0]


def test_a_whole_recipe_called_only_from_a_just_module_stays(repo: Repo) -> None:
    _python(repo)
    repo.write("justfile", "mod ops\n")
    repo.write("ops/mod.just", "ship:\n    just test-all\n")
    assert "\ntest-all *args:" in render.parts(repo.root)[".config/blueprint/python.just"]
