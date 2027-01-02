from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from any_proc.testing import runnable_tool
from blueprint.__main__ import main
from blueprint.config import SettingsConfig
from python.blueprint.tests.apply_support import apply_plan
from stream_proc.testing import popen_from_run

from blueprint import agents_docs, init, render

if TYPE_CHECKING:
    from collections.abc import Mapping

    from blueprint.testing import Repo


@pytest.fixture
def setup_repo(repo: Repo) -> Repo:
    repo.write("pyproject.toml", '[project]\nname = "example"\nversion = "0"\n[dependency-groups]\ndev = ["blueprint"]\n')
    repo.write("uv.lock", "")
    for name in ("git", "cat", "mv", "mkdir"):
        executable = shutil.which(name)
        if executable is None:
            pytest.skip(f"{name} is not installed")
        (repo.bin_dir / name).symlink_to(executable)
    repo.env["PATH"] = str(repo.bin_dir)
    global_config = repo.root.parent / "isolated.gitconfig"
    global_config.write_text("")
    repo.env.update(GIT_CONFIG_GLOBAL=str(global_config), GIT_CONFIG_NOSYSTEM="1")
    return repo


def _written(root: Path, repo: Repo, *, hooks: bool) -> list[str]:
    written = init.write_plan(root, repo.env, frozenset(), SettingsConfig(no_hooks=not hooks))
    assert isinstance(written, list)
    return written


def _installer(repo: Repo) -> None:
    script = repo.bin_dir / "prek"
    script.write_text(
        '#!/bin/sh\nif [ "$1" = "install" ]; then\n'
        "common=$(git rev-parse --git-common-dir) || exit 1\n"
        'hooks="$common/hooks"\n'
        'mkdir -p "$hooks"\n'
        'if [ -f "$hooks/pre-commit" ]; then mv "$hooks/pre-commit" "$hooks/pre-commit.legacy"; fi\n'
        'echo installed > "$hooks/pre-commit"\nfi\n'
    )
    script.chmod(0o755)


def test_hooks_accept_read_only_foreign_hook_in_writable_directory(setup_repo: Repo) -> None:
    repo = setup_repo
    folder = repo.root / ".git/hooks"
    folder.mkdir(exist_ok=True)
    hook = folder / "pre-commit"
    hook.write_text("owner hook\n")
    hook.chmod(0o444)
    _installer(repo)
    assert apply_plan(repo.root, repo.env, hooks=True, beads=False) == 0
    assert hook.read_text() == "installed\n"
    assert hook.with_suffix(".legacy").read_text() == "owner hook\n"


@pytest.mark.parametrize("blocked", ["hooks", "legacy", "mise.lock"])
def test_setup_refuses_blocked_destinations_before_writes(setup_repo: Repo, capsys: pytest.CaptureFixture[str], blocked: str) -> None:
    if os.geteuid() == 0:
        pytest.skip("root bypasses permissions")
    repo = setup_repo
    _installer(repo)
    repo.write(".git/hooks/pre-commit.legacy", "preserve\n")
    if blocked == "legacy":
        (repo.root / ".git/hooks/pre-commit.legacy").unlink()
        (repo.root / ".git/hooks/pre-commit.legacy").mkdir()
    repo.fake_tool(repo.bin_dir / "uv", "uv 0.13.0")
    repo.write(".config/mise.lock", "preserve\n")
    target = repo.root / {"hooks": ".git/hooks", "legacy": ".git/hooks/pre-commit.legacy", "mise.lock": ".config/mise.lock"}[blocked]
    before = {p: p.read_bytes() for p in repo.root.rglob("*") if p.is_file()}
    mode = target.stat().st_mode
    target.chmod(0o555 if target.is_dir() else 0o444)
    try:
        assert apply_plan(repo.root, repo.env, hooks=True, beads=False) == 2
        assert ("is a directory" if blocked == "legacy" else "permission denied") in capsys.readouterr().err
        assert {p: p.read_bytes() for p in repo.root.rglob("*") if p.is_file()} == before
    finally:
        target.chmod(mode)


@pytest.mark.parametrize("problem", ["utf8", "unreadable"])
def test_bad_git_file_is_a_refusal_before_writes(setup_repo: Repo, capsys: pytest.CaptureFixture[str], problem: str) -> None:
    repo = setup_repo
    shutil.rmtree(repo.root / ".git")
    gitfile = repo.root / ".git"
    gitfile.write_bytes(b"\xff" if problem == "utf8" else b"gitdir: absent\n")
    if problem == "unreadable":
        if os.geteuid() == 0:
            pytest.skip("root bypasses permissions")
        gitfile.chmod(0o000)
    _installer(repo)
    try:
        assert apply_plan(repo.root, repo.env, hooks=True, beads=False) == 2
        assert "hooks" in capsys.readouterr().err
        assert not (repo.root / "justfile").exists()
        assert not (repo.root / ".config/pre-commit-config.yaml").exists()
    finally:
        gitfile.chmod(0o644)


def test_hooks_lookup_ignores_inherited_git_location(setup_repo: Repo) -> None:
    repo = setup_repo
    repo.env.update(GIT_DIR=str(repo.root / "absent"), GIT_WORK_TREE=str(repo.root / "elsewhere"))
    _installer(repo)
    assert apply_plan(repo.root, repo.env, hooks=True, beads=False) == 0
    assert (repo.root / ".git/hooks/pre-commit").read_text() == "installed\n"


@pytest.mark.parametrize("destination", ["allowed", "blocked"])
@pytest.mark.parametrize("operation", ["file", "directory"])
def test_dangling_write_link_checks_its_destination(tmp_path: Path, destination: str, operation: str) -> None:
    if os.geteuid() == 0:
        pytest.skip("root bypasses permissions")
    folder = tmp_path / "destination"
    folder.mkdir()
    link = tmp_path / "output"
    link.symlink_to(folder / "missing")
    restricted = folder if destination == "blocked" else tmp_path
    require = agents_docs.require_writable if operation == "file" else agents_docs.require_writable_directory
    restricted.chmod(0o555)
    try:
        if destination == "blocked" or operation == "directory":
            with pytest.raises(ModuleNotFoundError, match="cannot write"):
                require(tmp_path, "output")
        else:
            require(tmp_path, "output")
    finally:
        restricted.chmod(0o755)


def test_invalid_pyproject_is_refused_before_writes(setup_repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    repo = setup_repo
    repo.write("pyproject.toml", "[project\n")
    before = set(repo.root.rglob("*"))
    assert apply_plan(repo.root, repo.env, hooks=False, beads=False) == 2
    assert "Expected ']'" in capsys.readouterr().err
    assert set(repo.root.rglob("*")) == before


def test_preset_that_would_make_invalid_toml_preserves_the_owner_manifest(setup_repo: Repo) -> None:
    repo = setup_repo
    original = "tool = {}\n" + (repo.root / "pyproject.toml").read_text()
    repo.write("pyproject.toml", original)
    assert apply_plan(repo.root, repo.env, hooks=False, beads=False) == 0
    assert (repo.root / "pyproject.toml").read_text() == original
    assert (repo.root / ".config/blueprint/python.just").is_file()
    assert not (repo.root / ".config/blueprint/guards.just").exists()


def test_planned_manifest_derives_additional_render_targets(setup_repo: Repo) -> None:
    repo = setup_repo
    original = (repo.root / "pyproject.toml").read_text()
    planned = original + '\n[tool.shelf-size]\nfile-lines = 800\n[tool.importlinter]\nroot_packages = ["example"]\n'
    before = render.parts(repo.root)
    targets = render.preflight(repo.root, pyproject_text=planned)
    assert (repo.root / "pyproject.toml").read_text() == original
    (repo.root / "pyproject.toml").write_text(planned)
    after = render.parts(repo.root)
    assert targets == after
    assert set(after) - set(before) == {".config/blueprint/guards.just"}


def test_mise_lock_tool_writes_the_preflighted_lock(setup_repo: Repo) -> None:
    repo = setup_repo
    repo.fake_tool(repo.bin_dir / "uv", "uv 0.13.0")
    repo.write_executable("../bin/mise", '#!/bin/sh\n[ "$1" != lock ] || echo locked > .config/mise.lock\n')
    written = _written(repo.root, repo, hooks=False)
    assert (repo.root / ".config/mise.lock").read_text() == "locked\n"
    assert any(".config/mise.lock" in row for row in written)


@pytest.mark.parametrize("linked", ["gitfile", "commondir"])
def test_hook_preflight_resolves_linked_git_metadata(setup_repo: Repo, linked: str) -> None:
    repo = setup_repo
    shared = repo.root.parent / "shared.git"
    shutil.move(repo.root / ".git", shared)
    gitdir = shared
    if linked == "commondir":
        gitdir = repo.root.parent / "worktree.git"
        gitdir.mkdir()
        (gitdir / "commondir").write_text("../shared.git\n")
        (gitdir / "HEAD").write_text("ref: refs/heads/main\n")
    repo.write(".git", f"gitdir: ../{gitdir.name}\n")
    _installer(repo)
    assert apply_plan(repo.root, repo.env, hooks=True, beads=False) == 0
    assert (shared / "hooks/pre-commit").read_text() == "installed\n"


@pytest.mark.parametrize("scope", ["local", "global"])
@pytest.mark.parametrize("value", ["custom-hooks", "~/hooks"])
@pytest.mark.parametrize("hooks", [True, False])
def test_configured_hooks_path_refuses_install_before_any_write(
    setup_repo: Repo, capsys: pytest.CaptureFixture[str], scope: str, value: str, *, hooks: bool
) -> None:
    repo = setup_repo
    config = repo.root / ".git/config" if scope == "local" else repo.root.parent / "global.gitconfig"
    with config.open("a") as stream:
        stream.write(f"\n[core]\n hooksPath = {value}\n")
    if scope == "global":
        repo.env["GIT_CONFIG_GLOBAL"] = str(config)
    prek = runnable_tool("prek")
    assert prek is not None
    (repo.bin_dir / "prek").symlink_to(prek)
    before = {p: p.read_bytes() for p in repo.root.rglob("*") if p.is_file()}
    directories = set(repo.root.rglob("*"))
    code = apply_plan(repo.root, repo.env, hooks=hooks, beads=False)
    captured = capsys.readouterr()
    if hooks:
        assert code == 2
        assert f"core.hooksPath is set to {value}: prek will not install hooks" in captured.err
        unset = "git config --global --unset core.hooksPath" if scope == "global" else "git config --unset core.hooksPath"
        assert unset in captured.err
        assert "blueprint apply" in captured.err
        assert "no-hooks" not in captured.err
        assert {p: p.read_bytes() for p in repo.root.rglob("*") if p.is_file()} == before
        assert set(repo.root.rglob("*")) == directories
    else:
        assert code == 0
        assert (repo.root / "justfile").exists()


@pytest.mark.parametrize("missing", ["repository", "git"])
def test_missing_git_setup_keeps_other_init_writes_and_reports_a_note(setup_repo: Repo, missing: str) -> None:
    repo = setup_repo
    if missing == "repository":
        shutil.rmtree(repo.root / ".git")
    else:
        (repo.bin_dir / "git").unlink()
    repo.fake_tool(repo.bin_dir / "prek", "prek 0.6.0")
    out = "\n".join(_written(repo.root, repo, hooks=True))
    assert ("not a git repository: hooks not installed" if missing == "repository" else "git not found") in out
    assert "git hooks FAILED" not in out
    assert (repo.root / ".config/pre-commit-config.yaml").is_file()
    assert (repo.root / "justfile").is_file()


@pytest.mark.parametrize("manager", ["prek", "pre-commit"])
def test_read_only_managed_hook_is_refused_before_any_write(setup_repo: Repo, capsys: pytest.CaptureFixture[str], manager: str) -> None:
    if os.geteuid() == 0:
        pytest.skip("root bypasses permissions")
    repo = setup_repo
    hook = repo.write(".git/hooks/pre-commit", f"#!/bin/sh\n# File generated by {manager}: https://example.invalid\n")
    hook.chmod(0o444)
    repo.fake_tool(repo.bin_dir / "prek", "prek 0.6.0")
    before = {p: p.read_bytes() for p in repo.root.rglob("*") if p.is_file()}
    assert apply_plan(repo.root, repo.env, hooks=True, beads=False) == 2
    assert "read-only" in capsys.readouterr().err
    assert {p: p.read_bytes() for p in repo.root.rglob("*") if p.is_file()} == before


@pytest.mark.parametrize("link", ["file", "parent"])
def test_missing_link_destination_parent_is_refused(tmp_path: Path, link: str) -> None:
    target = tmp_path / "missing/parent"
    named = tmp_path / "output"
    named.symlink_to(target if link == "file" else target.parent, target_is_directory=link == "parent")
    path = "output" if link == "file" else "output/result"
    with pytest.raises(ModuleNotFoundError, match="cannot write"):
        agents_docs.require_writable(tmp_path, path)


def test_dangling_hooks_directory_is_refused_before_writes(setup_repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    repo = setup_repo
    shutil.rmtree(repo.root / ".git/hooks")
    (repo.root / ".git/hooks").symlink_to(repo.root / "missing-hooks", target_is_directory=True)
    repo.fake_tool(repo.bin_dir / "prek", "prek 0.6.0")
    before = {p: p.read_bytes() for p in repo.root.rglob("*") if p.is_file()}
    assert apply_plan(repo.root, repo.env, hooks=True, beads=False) == 2
    assert "dangling directory symlink" in capsys.readouterr().err
    assert {p: p.read_bytes() for p in repo.root.rglob("*") if p.is_file()} == before


def test_planned_manifest_keeps_subfolder_stack_detection(setup_repo: Repo) -> None:
    repo = setup_repo
    (repo.root / "backend").mkdir()
    shutil.move(repo.root / "pyproject.toml", repo.root / "backend/pyproject.toml")
    shutil.move(repo.root / "uv.lock", repo.root / "backend/uv.lock")
    repo.write("frontend/package.json", '{"name":"web","devDependencies":{"vitest":"1"},"scripts":{"test":"vitest"}}')
    repo.write("frontend/pnpm-lock.yaml", "{}")
    repo.declare_module("frontend")
    repo.write("packages/member/pyproject.toml", '[project]\nname = "member"\n')
    manifest = repo.root / "backend/pyproject.toml"
    original = manifest.read_text()
    planned = original + '\n[tool.shelf-size]\nfile-lines = 800\n[tool.importlinter]\nroot_packages = ["example"]\n'
    before = render.parts(repo.root)
    targets = render.preflight(repo.root, pyproject_text=planned)
    assert manifest.read_text() == original
    manifest.write_text(planned)
    after = render.parts(repo.root)
    assert targets == after
    assert before[".config/blueprint/python.just"] != targets[".config/blueprint/python.just"]


@pytest.mark.parametrize("obstacle", ["unreadable", "dangling-just"])
def test_unrelated_tree_obstacles_do_not_refuse_init(setup_repo: Repo, obstacle: str) -> None:
    repo = setup_repo
    folder = repo.root / "data/postgres"
    folder.mkdir(parents=True)
    if obstacle == "unreadable":
        if os.geteuid() == 0:
            pytest.skip("root bypasses permissions")
        folder.chmod(0o000)
    else:
        (repo.root / "unused.just").symlink_to(repo.root / "missing.just")
    try:
        assert apply_plan(repo.root, repo.env, hooks=False, beads=False) == 0
        assert (repo.root / ".config/blueprint/guards.just").is_file()
    finally:
        folder.chmod(0o755)


@pytest.mark.parametrize("command", ["render", "init"])
@pytest.mark.parametrize("part", ["base.just", "python.just"])
def test_looping_render_target_is_an_exit_two_refusal(
    setup_repo: Repo, capsys: pytest.CaptureFixture[str], command: str, part: str
) -> None:
    repo = setup_repo
    target = repo.root / ".config/blueprint" / part
    target.parent.mkdir(parents=True)
    target.symlink_to(part)
    code = (
        main(["gate", "render", "--repo", str(repo.root)])
        if command == "render"
        else apply_plan(repo.root, repo.env, hooks=False, beads=False)
    )
    assert code == 2
    assert "cannot write" in capsys.readouterr().err
    assert not (repo.root / "justfile").exists()


@pytest.mark.parametrize("scope", ["local", "global"])
def test_empty_hooks_path_allows_installation(setup_repo: Repo, capsys: pytest.CaptureFixture[str], scope: str) -> None:
    repo = setup_repo
    config = repo.root / ".git/config" if scope == "local" else Path(repo.env["GIT_CONFIG_GLOBAL"])
    with config.open("a") as stream:
        stream.write("\n[core]\n hooksPath =\n")
    prek = runnable_tool("prek")
    assert prek is not None
    (repo.bin_dir / "prek").symlink_to(prek)
    repo.env["PREK_HOME"] = str(repo.root.parent / "prek-home")
    written = _written(repo.root, repo, hooks=True)
    assert "git hooks" in "\n".join(written)
    assert "core.hooksPath is set to" not in capsys.readouterr().err
    assert (repo.root / ".config/pre-commit-config.yaml").is_file()


def test_hooks_install_from_a_subfolder_of_a_git_worktree(setup_repo: Repo) -> None:
    repo = setup_repo
    nested = repo.root / "nested"
    nested.mkdir()
    shutil.move(repo.root / "pyproject.toml", nested / "pyproject.toml")
    shutil.move(repo.root / "uv.lock", nested / "uv.lock")
    _installer(repo)
    assert "not a git repository" not in "\n".join(_written(nested, repo, hooks=True))
    assert (repo.root / ".git/hooks/pre-commit").read_text() == "installed\n"


def test_git_timeout_after_writes_reports_the_completed_setup(setup_repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = setup_repo
    _installer(repo)
    original = subprocess.run

    def query(
        argv: list[str],
        *,
        cwd: Path | None = None,
        env: Mapping[str, str] | None = None,
        capture_output: bool,
        text: bool = True,
        check: bool,
        timeout: float | None = None,
        errors: str | None = None,
    ) -> subprocess.CompletedProcess[str]:
        if argv[:2] == ["git", "config"] and (repo.root / ".config/pre-commit-config.yaml").exists():
            raise subprocess.TimeoutExpired(argv, 30)
        assert text
        return original(argv, cwd=cwd, env=env, capture_output=capture_output, text=True, check=check, timeout=timeout, errors=errors)

    monkeypatch.setattr(init.subprocess, "run", query)
    monkeypatch.setattr(subprocess, "Popen", popen_from_run(query))
    out = "\n".join(_written(repo.root, repo, hooks=True))
    assert ".config/pre-commit-config.yaml" in out
    assert "git hooks FAILED:" in out
    assert "timed out" in out


def test_state_move_is_reported_when_a_later_step_refuses(
    setup_repo: Repo, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    setup_repo.write("docs/blueprint/blueprint.toml", '[profile]\nkind = "infrastructure"\ntraits = ["deployed"]\n')

    def refuse(*args: object, **kwargs: object) -> list[str]:
        message = "injected later failure"
        raise ValueError(message)

    monkeypatch.setattr(init, "_apply", refuse)
    assert apply_plan(setup_repo.root, setup_repo.env, hooks=False, beads=False) == 2
    error = capsys.readouterr().err
    assert "injected later failure" in error
    assert "docs/blueprint/blueprint.toml -> .config/blueprint.toml" in error
    assert (setup_repo.root / ".config/blueprint.toml").is_file()


def test_beads_git_failure_reports_the_files_already_written(setup_repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    script = setup_repo.bin_dir / "bd"
    script.write_text("#!/bin/sh\nexit 0\n")
    script.chmod(0o755)

    def unresolvable(*args: object, **kwargs: object) -> object:
        message = "cannot resolve git hooks: injected"
        raise ValueError(message)

    monkeypatch.setattr(init.init_hooks, "git_query", unresolvable)
    written = init.write_plan(setup_repo.root, setup_repo.env, frozenset(), SettingsConfig(beads=True, no_hooks=True))
    assert isinstance(written, list)
    assert any(path.endswith("base.just") for path in written)
    assert any(line.startswith("beads FAILED:") and "injected" in line for line in written)


def _fake_git(common_dir: str, *, config_code: int = 1, common_code: int = 0) -> object:
    def query(repo: Path, env: Mapping[str, str], argv: list[str]) -> subprocess.CompletedProcess[str]:
        if "--is-inside-work-tree" in argv:
            return subprocess.CompletedProcess(argv, 0, "true\n", "")
        if "config" in argv:
            return subprocess.CompletedProcess(argv, config_code, "", "config exploded")
        return subprocess.CompletedProcess(argv, common_code, common_dir, "common exploded")

    return query


@pytest.mark.parametrize(("config_code", "common_code", "command"), [(2, 0, "git config"), (1, 2, "git rev-parse --git-common-dir")])
def test_hook_resolution_errors_name_the_failed_command(
    setup_repo: Repo, monkeypatch: pytest.MonkeyPatch, config_code: int, common_code: int, command: str
) -> None:
    monkeypatch.setattr(init.init_hooks, "git_query", _fake_git("", config_code=config_code, common_code=common_code))
    with pytest.raises(ValueError, match="cannot resolve git hooks") as raised:
        init.init_hooks.hooks_directory(setup_repo.root, setup_repo.env)
    assert command in str(raised.value)


def test_hooks_directory_keeps_whitespace_in_the_git_reported_path(setup_repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(init.init_hooks, "git_query", _fake_git("padded \n"))
    assert init.init_hooks.hooks_directory(setup_repo.root, setup_repo.env) == setup_repo.root / "padded " / "hooks"
