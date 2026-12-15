"""Approved upgrades lock, sync, render and verify as one recoverable transaction."""

from __future__ import annotations

import json
import subprocess
from typing import TYPE_CHECKING

import pytest
from blueprint import plan, upgrade, upgrade_steps
from blueprint.model import FixedBy, Profile, Verdict
from blueprint.runner import Row, Run

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path


@pytest.mark.parametrize("failure", ["", "lock", "sync", "render", "verify"])
def test_upgrade_steps_publish_or_restore_every_original(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], failure: str
) -> None:
    manifest = tmp_path / "pyproject.toml"
    manifest.write_bytes(
        b'[tool.uv.sources]\nany-agent = { git = "https://github.com/yoselabs/shelf", '
        b'subdirectory = "packages/any-agent", tag = "blueprint-v0.1" }\n'
    )
    lock = tmp_path / "uv.lock"
    lock.write_bytes(b"# original lock\r\n")
    rendered = tmp_path / ".config/blueprint/base.just"
    rendered.parent.mkdir(parents=True)
    rendered.write_text(upgrade_steps.render.parts(tmp_path)[".config/blueprint/base.just"])
    originals = {p: p.read_bytes() for p in (manifest, lock, rendered)}
    row = Row("consumer.test", "test", "consumer tests pass", Verdict.FAILING, True, False, "tests failed", "fix code", FixedBy.OWNER)
    audit = Run(Profile("library", (), (), (), None), "", (row,), ("consumer code fails",))
    proposal = plan.build(audit, repo=tmp_path, target="blueprint-v1", projects=(".",))
    calls: list[str] = []

    def fake_process(argv: tuple[str, ...], *, cwd: Path, env: Mapping[str, str]) -> None:
        assert cwd == tmp_path
        assert "GIT_DIR" not in env
        assert env["PATH"] == "/tools"
        step = argv[1]
        assert argv == (("uv", "lock") if step == "lock" else ("uv", "sync", "--locked"))
        calls.append(step)
        lock.write_bytes(
            b'[[package]]\nname="any-agent"\nsource={git="https://github.com/yoselabs/shelf'
            b'?subdirectory=packages/any-agent&tag=blueprint-v1#abc"}\n'
        )
        if failure == step:
            message = f"injected {step} failure"
            raise OSError(message)

    def fake_render(repo: Path) -> list[str]:
        calls.append("render")
        rendered.write_bytes(b"# new render\n")
        (repo / "justfile").write_text("# newly created\n")
        if failure == "render":
            message = "injected render failure"
            raise OSError(message)
        return [".config/blueprint/base.just", "justfile"]

    def fake_verify(repo: Path, *, env: dict[str, str]) -> Run:
        calls.append("verify")
        if failure == "verify":
            message = "injected verify failure"
            raise OSError(message)
        return audit

    monkeypatch.setattr(upgrade_steps.render, "write", fake_render)
    monkeypatch.setattr(upgrade_steps.render, "drift", lambda repo: [])
    monkeypatch.setattr(upgrade_steps.runner, "run_audit", fake_verify)
    environment = {"PATH": "/tools", "GIT_DIR": "/unsafe"}
    if failure:
        with pytest.raises(OSError, match=f"injected {failure}"):
            upgrade.apply(tmp_path, proposal, proposal.digest, no_git_check=True, env=environment, process=fake_process)
        assert {p: p.read_bytes() for p in originals} == originals
        assert not (tmp_path / "justfile").exists()
        ordered = ["lock", "sync", "render", "verify"]
        assert calls == ordered[: ordered.index(failure) + 1]
    else:
        result = upgrade.apply(tmp_path, proposal, proposal.digest, no_git_check=True, env=environment, process=fake_process)
        assert calls == ["lock", "sync", "render", "verify"]
        assert result.verification is not None
        assert result.verification.problems == ("consumer code fails",)
        assert result.forecast == "forecast unavailable"
        assert result.verification.exit_code == 1
        _steps_assert_report(result, capsys)
        assert set(result.timings) >= {"patch", "lock", "forecast", "sync", "render", "verify", "total"}
        calls.clear()
        identities = {p: p.stat().st_mtime_ns for p in (*originals, tmp_path / "justfile")}
        warm = plan.build(audit, repo=tmp_path, target=proposal.target, projects=(".",))
        result = upgrade.apply(tmp_path, warm, warm.digest, no_git_check=True, env=environment, process=fake_process)
        assert not calls
        assert not result.wrote
        assert "total" in result.timings
        upgrade._upgrade_output(result, as_json=False)
        assert "total=" in capsys.readouterr().out
        assert {p: p.stat().st_mtime_ns for p in identities} == identities


def _steps_assert_report(result: upgrade.Upgraded, capsys: pytest.CaptureFixture[str]) -> None:
    upgrade._upgrade_output(result, as_json=True)
    report = json.loads(capsys.readouterr().out)
    assert report["verification"]["counts"] == {"failing": 1}
    assert report["verification"]["first_failures"] == ["consumer.test: tests failed", "consumer code fails"]
    upgrade._upgrade_output(result, as_json=False)
    assert "lock=" in capsys.readouterr().out


@pytest.mark.parametrize("workspace", [True, False])
def test_upgrade_runs_each_lock_owner_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, workspace: bool) -> None:
    manifest = (
        '[tool.uv.sources]\nany-agent = { git = "https://github.com/yoselabs/shelf", '
        'subdirectory = "packages/any-agent", tag = "blueprint-v0.1" }\n'
    )
    for folder in (tmp_path, tmp_path / "backend"):
        folder.mkdir(exist_ok=True)
        (folder / "pyproject.toml").write_text(manifest)
    if workspace:
        with (tmp_path / "pyproject.toml").open("a") as stream:
            stream.write('[tool.uv.workspace]\nmembers = ["backend"]\n')
    audit = Run(Profile("library", (), (), (), None), "", (), ())
    proposal = plan.build(audit, repo=tmp_path, target="blueprint-v1", projects=(".",))
    calls: list[tuple[str, str]] = []

    def record(argv: tuple[str, ...], *, cwd: Path, env: Mapping[str, str]) -> None:
        calls.append((argv[1], cwd.relative_to(tmp_path).as_posix()))

    monkeypatch.setattr(upgrade_steps.render, "write", lambda repo: [])
    monkeypatch.setattr(upgrade_steps.runner, "run_audit", lambda *args, **kwargs: audit)
    upgrade.apply(tmp_path, proposal, proposal.digest, no_git_check=True, env={}, process=record)
    owners = ["."] if workspace else [".", "backend"]
    assert calls == [(step, owner) for step in ("lock", "sync") for owner in owners]


def test_upgrade_default_process_is_bounded_and_scrubs_git(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    calls: list[tuple[object, ...]] = []

    def fake_subprocess(argv: tuple[str, ...], **kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append((argv, kwargs))
        return subprocess.CompletedProcess(argv, 0)

    monkeypatch.setattr(upgrade_steps.subprocess, "run", fake_subprocess)
    monkeypatch.setattr(upgrade_steps.subprocess, "Popen", fake_subprocess)
    upgrade_steps.run_process(("uv", "lock"), cwd=tmp_path, env={"GIT_DIR": "bad", "PATH": "/tools"})
    assert calls == [
        (
            ("uv", "lock"),
            {
                "cwd": tmp_path,
                "env": {"PATH": "/tools"},
                "check": True,
                "capture_output": True,
                "text": True,
                "timeout": 300,
            },
        )
    ]


def test_upgrade_real_render_is_included_in_publication(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    manifest = tmp_path / "pyproject.toml"
    manifest.write_text(
        '[tool.uv.sources]\nany-agent = { git = "https://github.com/yoselabs/shelf", '
        'subdirectory = "packages/any-agent", tag = "blueprint-v0.1" }\n'
    )
    audit = Run(Profile("library", (), (), (), None), "", (), ())
    proposal = plan.build(audit, repo=tmp_path, target="blueprint-v1", projects=(".",))
    monkeypatch.setattr(upgrade_steps.runner, "run_audit", lambda *args, **kwargs: audit)
    result = upgrade.apply(tmp_path, proposal, proposal.digest, no_git_check=True, env={}, process=lambda *args, **kwargs: None)
    assert ".config/blueprint/base.just" in result.wrote
    assert not upgrade_steps.render.drift(tmp_path)


def test_upgrade_step_restore_failure_reports_exit_three_and_continues(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    manifest = tmp_path / "pyproject.toml"
    original = (
        b'[tool.uv.sources]\nany-agent = { git = "https://github.com/yoselabs/shelf", '
        b'subdirectory = "packages/any-agent", tag = "blueprint-v0.1" }\n'
    )
    manifest.write_bytes(original)
    lock = tmp_path / "uv.lock"
    lock.write_bytes(b"old lock")
    audit = Run(Profile("library", (), (), (), None), "", (), ())
    proposal = plan.build(audit, repo=tmp_path, target="blueprint-v1", projects=(".",))

    def fail_lock(argv: tuple[str, ...], *, cwd: Path, env: Mapping[str, str]) -> None:
        lock.write_bytes(b"new lock")
        message = "injected lock failure"
        raise OSError(message)

    def fail_restore(self: upgrade_steps.Steps, parent: int, name: str, data: bytes, *, mode: int) -> None:
        message = f"injected restore failure: {name}"
        raise OSError(message)

    monkeypatch.setattr(upgrade_steps, "run_process", fail_lock)
    monkeypatch.setattr(upgrade_steps.Steps, "restore_bytes", fail_restore)
    monkeypatch.setattr(upgrade, "locate", lambda repo, env: (repo, "."))
    monkeypatch.setattr(upgrade.plan, "build", lambda *args, **kwargs: proposal)
    assert upgrade.command(tmp_path, proposal.digest, as_json=False, no_git_check=True, env={}) == 3
    error = capsys.readouterr().err
    assert "unknown state: uv.lock" in error
    assert "injected lock failure" in error
    assert "injected restore failure" in error
    assert manifest.read_bytes() == original
