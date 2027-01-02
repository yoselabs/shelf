from __future__ import annotations

import json
import subprocess
import tomllib
from typing import TYPE_CHECKING

import pytest
from blueprint.stacks.node import node_openapi
from blueprint.stacks.node.testing import node_workspace
from stream_proc.testing import popen_from_run

from blueprint import render

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.testing import Repo


@pytest.mark.parametrize("removed", ["artifact", "manifest"])
def test_openapi_removal_in_an_undeclared_nested_part_is_protected(repo: Repo, monkeypatch: pytest.MonkeyPatch, removed: str) -> None:
    node_workspace(repo)
    if removed == "manifest":
        (repo.root / "frontend/e2e/package.json").unlink()

    def execute(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        if cmd[:2] == ["git", "for-each-ref"]:
            return subprocess.CompletedProcess(cmd, 0, "refs/remotes/origin/main", "")
        if cmd[:2] == ["git", "merge-base"]:
            return subprocess.CompletedProcess(cmd, 0, "base", "")
        if cmd[:2] == ["git", "ls-tree"]:
            return subprocess.CompletedProcess(cmd, 0, "frontend/e2e/package.json\0frontend/e2e/openapi.json\0", "")
        assert cmd[:2] == ["git", "show"]
        if not cmd[2].startswith("base:./frontend/e2e/"):
            return subprocess.CompletedProcess(cmd, 1, "", "absent")
        text = '{"name":"frontend-e2e","scripts":{"openapi":"generate"}}' if cmd[2].endswith("package.json") else "{}"
        return subprocess.CompletedProcess(cmd, 0, text, "")

    monkeypatch.setattr(subprocess, "run", execute)
    assert node_openapi.removals(repo.root) == 1


@pytest.mark.parametrize(
    "scenario",
    [
        ("old\n", True, "new\n", 0, 1),
        ("new\n", True, "new\n", 0, 0),
        ("old\n", True, "partial\n", 7, 1),
        (None, True, "new\n", 0, 0),
        ("old\n", False, "new\n", 0, 0),
    ],
)
def test_node_step_checks_generated_openapi_and_restores_the_tree(
    repo: Repo,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    scenario: tuple[str | None, bool, str, int, int],
) -> None:
    artifact, script, generated, status, expected = scenario
    repo.declare_module("server")
    repo.write("server/pnpm-lock.yaml", "")
    repo.write("server/package.json", json.dumps({"scripts": {"openapi": "node tools/openapi.ts"} if script else {}}))
    repo.write("contract/openapi.json", "Python contract\n")
    if artifact is not None:
        repo.write("server/openapi.json", artifact)
    before = {p.relative_to(repo.root): p.read_bytes() for p in repo.root.rglob("*") if p.is_file()}
    calls: list[list[str]] = []

    def execute(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(cmd)
        if cmd[:3] == ["pnpm", "run", "openapi"]:
            assert kwargs["cwd"] == repo.root / "server"
            (repo.root / "server/openapi.json").write_text(generated)
            return subprocess.CompletedProcess(cmd, status, "", "generator failed" if status else "")
        if cmd[:2] == ["pnpm", "audit"]:
            return subprocess.CompletedProcess(cmd, 0, '{"advisories":{}}', "")
        return subprocess.CompletedProcess(cmd, 1, "", "no base")

    monkeypatch.setattr(subprocess, "run", execute)
    monkeypatch.setattr(subprocess, "Popen", popen_from_run(execute))

    assert node_openapi.check(repo.root, repo.root / "server") == expected
    after = {p.relative_to(repo.root): p.read_bytes() for p in repo.root.rglob("*") if p.is_file()}
    assert after == before
    assert (["pnpm", "run", "openapi"] in calls) == (artifact is not None and script)
    if expected:
        assert "pnpm --dir server run openapi" in capsys.readouterr().err


def test_openapi_has_its_own_step_with_repo_wide_inputs(repo: Repo) -> None:
    repo.declare_module("server")
    repo.write("server/package.json", '{"scripts":{"openapi":"node tools/openapi.ts"}}')
    repo.write("server/pnpm-lock.yaml", "")
    repo.write("server/openapi.json", "{}")
    parts = render.parts(repo.root)
    inputs = tomllib.loads(parts[render.INPUTS_PART])
    assert inputs["server::openapi"] == ["*"]
    assert "server::openapi" in inputs["wide"]
    assert inputs["server::dep-audit"] != ["*"]
    assert "dep-audit:\n" in parts[".config/blueprint/modules/server.just"]
    assert "openapi: install" in parts[".config/blueprint/modules/server.just"]


@pytest.mark.parametrize(
    "approval",
    [
        ("", 1),
        (
            (
                'rule = "node.openapi-removal"\nfile = "server/openapi.json"\n'
                'decided_by = "owner"\nconfirmed_on = 2000-01-01\nuntil = 2099-01-01\n'
            ),
            0,
        ),
        (
            (
                'rule = "node.openapi-removal"\nfile = "server/openapi.json"\n'
                'decided_by = "owner"\nconfirmed_on = 2000-01-01\nuntil = 2001-01-01\n'
            ),
            1,
        ),
        ('rule = "node.openapi-removal"\nfile = "server/openapi.json"\ndecided_by = "agent"\nconfirmed_on = 2000-01-01\n', 1),
        ('rule = "node.openapi-removal"\nfile = "other/openapi.json"\ndecided_by = "owner"\nconfirmed_on = 2000-01-01\n', 1),
        ('rule = "node.openapi-removal"\nfile = "server/openapi.json"\ndecided_by = "owner"\nconfirmed_on = 2999-01-01\n', 1),
        ('rule = "node.openapi-removal"\nfile = "server/openapi.json"\ndecided_by = "owner"\n', 1),
    ],
)
@pytest.mark.parametrize("removed", ["script", "file", "both"])
def test_removing_an_enrolled_openapi_pair_fails(
    repo: Repo,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    removed: str,
    approval: tuple[str, int],
) -> None:
    repo.declare_module("server")
    repo.write("server/pnpm-lock.yaml", "")
    repo.write("server/package.json", '{"scripts":{}}' if removed in {"script", "both"} else '{"scripts":{"openapi":"generate"}}')
    if removed == "script":
        repo.write("server/openapi.json", "{}")

    def execute(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        if cmd[:2] == ["git", "for-each-ref"]:
            return subprocess.CompletedProcess(cmd, 0, "refs/remotes/origin/main", "")
        if cmd[:2] == ["git", "merge-base"]:
            return subprocess.CompletedProcess(cmd, 0, "base", "")
        if cmd[:2] == ["git", "ls-tree"]:
            return subprocess.CompletedProcess(cmd, 0, "", "")
        assert cmd[:2] == ["git", "show"]
        text = '{"scripts":{"openapi":"generate"}}' if cmd[2].endswith("package.json") else "{}"
        return subprocess.CompletedProcess(cmd, 0, text, "")

    record, expected = approval
    if record:
        config = repo.root / ".config/blueprint.toml"
        config.write_text(config.read_text() + '\n[[approval]]\nreason = "retiring this API"\ncount = 1\n' + record)
    assert "server::openapi" not in tomllib.loads(render.parts(repo.root)[render.INPUTS_PART])
    monkeypatch.setattr(subprocess, "run", execute)
    monkeypatch.setattr(subprocess, "Popen", popen_from_run(execute))
    assert node_openapi.removals(repo.root) == expected
    if expected:
        message = capsys.readouterr().err
        assert "restore openapi.json and its openapi script" in message
        assert "blueprint exception add approval node.openapi-removal --file server/openapi.json" in message
        assert "blueprint exception yes" in message


@pytest.mark.parametrize("failure", ["timeout", "missing-command", "deleted-file"])
def test_generator_failures_restore_the_artifact(
    repo: Repo,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    failure: str,
) -> None:
    repo.declare_module("server")
    repo.write("server/pnpm-lock.yaml", "")
    repo.write("server/package.json", '{"scripts":{"openapi":"generate"}}')
    repo.write("server/openapi.json", "original\r\n")
    artifact = repo.root / "server/openapi.json"
    before = artifact.read_bytes()

    def execute(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        if cmd[0] == "git":
            return subprocess.CompletedProcess(cmd, 1, "", "no base")
        artifact.unlink()
        if failure == "timeout":
            raise subprocess.TimeoutExpired(cmd, 120)
        if failure == "missing-command":
            message = "pnpm"
            raise FileNotFoundError(message)
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(subprocess, "run", execute)
    monkeypatch.setattr(subprocess, "Popen", popen_from_run(execute))
    assert node_openapi.check(repo.root, repo.root / "server") == 1
    assert artifact.read_bytes() == before
    assert "pnpm --dir server run openapi" in capsys.readouterr().err


def test_workspace_packages_have_independent_checks(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    repo.write("package.json", '{"private":true}')
    repo.write("pnpm-lock.yaml", "")
    repo.write("pnpm-workspace.yaml", "packages: [client, server]\n")
    for folder in ("client", "server"):
        repo.declare_module(folder)
        repo.write(f"{folder}/package.json", '{"scripts":{"openapi":"generate"}}')
        repo.write(f"{folder}/openapi.json", "original\n")
    generated: list[Path] = []

    def execute(cmd: list[str], *, cwd: Path, **kwargs: object) -> subprocess.CompletedProcess[str]:
        if cmd[0] == "git":
            return subprocess.CompletedProcess(cmd, 1, "", "no base")
        assert cmd == ["pnpm", "run", "openapi"]
        generated.append(cwd)
        (cwd / "openapi.json").write_text("stale\n")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(subprocess, "run", execute)
    monkeypatch.setattr(subprocess, "Popen", popen_from_run(execute))
    assert [node_openapi.check(repo.root, repo.root / folder) for folder in ("client", "server")] == [1, 1]
    assert generated == [repo.root / "client", repo.root / "server"]
    for folder in ("client", "server"):
        assert (repo.root / folder / "openapi.json").read_text() == "original\n"


@pytest.mark.parametrize("half", ["file", "script"])
def test_unenrolled_packages_render_identical_gates(repo: Repo, half: str) -> None:
    repo.declare_module("server")
    repo.write("server/package.json", "{}")
    repo.write("server/pnpm-lock.yaml", "")
    before = render.parts(repo.root)
    if half == "file":
        repo.write("server/openapi.json", "{}")
    else:
        repo.write("server/package.json", '{"scripts":{"openapi":"generate"}}')
    assert render.parts(repo.root) == before


def test_root_node_package_uses_flat_step_names(repo: Repo) -> None:
    repo.declare_module(".")
    repo.write("package.json", '{"scripts":{"openapi":"generate"}}')
    repo.write("pnpm-lock.yaml", "")
    repo.write("openapi.json", "{}")
    parts = render.parts(repo.root)
    assert tomllib.loads(parts[render.INPUTS_PART])["ui-openapi"] == ["*"]
    assert "ui-openapi: ui-install" in parts[".config/blueprint/node.just"]
