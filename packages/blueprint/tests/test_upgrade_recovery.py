"""Upgrade failure boundaries preserve causes, modes and the original directory tree."""

from __future__ import annotations

import stat
from typing import TYPE_CHECKING, cast

import pytest
from blueprint import plan, upgrade, upgrade_steps
from blueprint.errors import BlueprintError
from blueprint.migration_snapshot import PrepareError
from blueprint.model import Profile
from blueprint.runner import Run

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.migration import MigrationPlan


@pytest.fixture
def recovery_plan(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> MigrationPlan:
    (tmp_path / "pyproject.toml").write_text(
        '[tool.uv.sources]\nany-agent={git="https://github.com/yoselabs/shelf",subdirectory="packages/any-agent",tag="blueprint-v0"}\n'
    )
    (tmp_path / "uv.lock").write_bytes(b"# original lock\r\n")
    audit = Run(Profile("library", (), (), (), None), "", (), ())
    proposal = plan.build(audit, repo=tmp_path, target="blueprint-v1", projects=(".",))
    monkeypatch.setattr(upgrade, "locate", lambda repo, env: (repo, "."))
    monkeypatch.setattr(upgrade.plan, "build", lambda *args, **kwargs: proposal)
    return proposal


@pytest.mark.parametrize("failure", [BlueprintError, RuntimeError, KeyboardInterrupt, BaseExceptionGroup])
@pytest.mark.parametrize("broken_restore", [True, False])
def test_command_reports_step_failures_after_attempting_every_restore(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    recovery_plan: MigrationPlan,
    failure: type[BaseException],
    *,
    broken_restore: bool,
) -> None:
    manifest = (tmp_path / "pyproject.toml").read_bytes()

    def fail_step(*args: object, **kwargs: object) -> None:
        (tmp_path / "uv.lock").write_text("partial lock")
        message = "injected step failure"
        if failure is BaseExceptionGroup:
            raise BaseExceptionGroup(message, [KeyboardInterrupt(message), RuntimeError(message)])
        raise failure(message)

    def fail_restore(*args: object, **kwargs: object) -> None:
        message = "injected restore failure"
        raise OSError(message)

    monkeypatch.setattr(upgrade_steps, "run_process", fail_step)
    if broken_restore:
        monkeypatch.setattr(upgrade_steps.Steps, "restore_bytes", fail_restore)
    if failure is KeyboardInterrupt and not broken_restore:
        with pytest.raises(KeyboardInterrupt, match="injected step failure") as interrupted:
            upgrade.command(tmp_path, recovery_plan.digest, as_json=False, no_git_check=True, env={})
        error = str(interrupted.value) + "; ".join(interrupted.value.__notes__)
        assert "restored: uv.lock" in error
        assert not capsys.readouterr().err
    else:
        code = upgrade.command(tmp_path, recovery_plan.digest, as_json=False, no_git_check=True, env={})
        assert code == (3 if broken_restore else 2)
        error = capsys.readouterr().err
    assert "injected step failure" in error
    assert "Traceback" not in error
    if broken_restore:
        assert "unknown state: uv.lock" in error
    else:
        assert (tmp_path / "uv.lock").read_bytes() == b"# original lock\r\n"
    assert (tmp_path / "pyproject.toml").read_bytes() == manifest


def test_render_rollback_restores_original_mode_and_removes_created_directories(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, recovery_plan: MigrationPlan
) -> None:
    justfile = tmp_path / "justfile"
    justfile.write_bytes(b"# consumer recipes\r\n")
    justfile.chmod(0o640)
    before = set(tmp_path.rglob("*"))

    def partial_render(repo: Path) -> list[str]:
        justfile.unlink()
        folder = repo / ".config/blueprint"
        folder.mkdir(parents=True)
        (folder / "base.just").write_text("partial render")
        message = "injected render failure"
        raise RuntimeError(message)

    monkeypatch.setattr(upgrade_steps, "run_process", lambda *args, **kwargs: None)
    monkeypatch.setattr(upgrade_steps.render, "write", partial_render)
    assert upgrade.command(tmp_path, recovery_plan.digest, as_json=False, no_git_check=True, env={}) == 2
    assert justfile.read_bytes() == b"# consumer recipes\r\n"
    assert stat.S_IMODE(justfile.stat().st_mode) == 0o640
    assert set(tmp_path.rglob("*")) == before


def test_symlinked_agents_is_explicitly_refused_before_writes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], recovery_plan: MigrationPlan
) -> None:
    held = tmp_path / "held.md"
    held.write_text("# owner text\n")
    (tmp_path / "AGENTS.md").symlink_to(held)
    original = (tmp_path / "pyproject.toml").read_bytes()
    calls: list[object] = []
    monkeypatch.setattr(upgrade_steps, "run_process", lambda *args, **kwargs: calls.append(args))
    assert upgrade.command(tmp_path, recovery_plan.digest, as_json=False, no_git_check=True, env={}) == 2
    error = capsys.readouterr().err
    assert "AGENTS.md" in error
    assert "symlink" in error or "linked" in error
    assert not calls
    assert held.read_text() == "# owner text\n"
    assert (tmp_path / "pyproject.toml").read_bytes() == original


def test_linked_justfile_is_refused_before_lock_and_sync(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], recovery_plan: MigrationPlan
) -> None:
    held = tmp_path / "held.just"
    held.write_text("# owner recipes\n")
    (tmp_path / "justfile").symlink_to(held)
    original = (tmp_path / "pyproject.toml").read_bytes()
    calls: list[object] = []
    monkeypatch.setattr(upgrade_steps, "run_process", lambda *args, **kwargs: calls.append(args))
    assert upgrade.command(tmp_path, recovery_plan.digest, as_json=False, no_git_check=True, env={}) == 2
    assert "justfile" in capsys.readouterr().err
    assert not calls
    assert held.read_text() == "# owner recipes\n"
    assert (tmp_path / "pyproject.toml").read_bytes() == original


def test_restore_skips_identical_read_only_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    held = tmp_path / "held.just"
    held.write_bytes(b"# unchanged\r\n")
    held.chmod(0o444)
    identity = held.stat().st_mtime_ns
    steps = upgrade_steps.Steps(tmp_path, ())
    steps.capture(("held.just",))
    steps.mark(("held.just",))

    def forbidden_restore(*args: object, **kwargs: object) -> None:
        message = "unchanged read-only file must not be rewritten"
        raise PermissionError(message)

    monkeypatch.setattr(steps, "restore_bytes", forbidden_restore)
    assert not steps.restore()
    assert held.stat().st_mtime_ns == identity


@pytest.mark.parametrize("stage", ["render", "verify"])
@pytest.mark.parametrize("failure", [TypeError, KeyError, AttributeError, KeyboardInterrupt])
def test_engine_errors_preserve_notes_and_report_rollback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    recovery_plan: MigrationPlan,
    stage: str,
    *,
    failure: type[BaseException],
) -> None:
    original = (tmp_path / "pyproject.toml").read_bytes()

    def fail_engine(*args: object, **kwargs: object) -> None:
        error = failure("injected engine failure")
        error.add_note("original diagnostic note")
        raise error

    monkeypatch.setattr(upgrade_steps, "run_process", lambda *args, **kwargs: None)
    monkeypatch.setattr(upgrade_steps.render, "write", fail_engine if stage == "render" else lambda repo: [])
    monkeypatch.setattr(upgrade_steps.runner, "run_audit", fail_engine)
    if failure is KeyboardInterrupt:
        with pytest.raises(KeyboardInterrupt, match="injected engine failure") as interrupted:
            upgrade.command(tmp_path, recovery_plan.digest, as_json=False, no_git_check=True, env={})
        error = str(interrupted.value) + "; ".join(interrupted.value.__notes__)
        assert not capsys.readouterr().err
    else:
        assert upgrade.command(tmp_path, recovery_plan.digest, as_json=False, no_git_check=True, env={}) == 2
        error = capsys.readouterr().err
    assert "injected engine failure" in error
    assert "original diagnostic note" in error
    assert "restored" in error
    assert "lock=" in error
    assert "Traceback" not in error
    assert (tmp_path / "pyproject.toml").read_bytes() == original


def test_invalid_process_remains_an_api_type_error(tmp_path: Path, recovery_plan: MigrationPlan) -> None:
    invalid = cast("upgrade_steps.Process", object())
    with pytest.raises(TypeError):
        upgrade.apply(tmp_path, recovery_plan, recovery_plan.digest, no_git_check=True, env={}, process=invalid)


@pytest.mark.parametrize("stage", ["patch", "sync", "capture"])
@pytest.mark.parametrize("existing", [True, False])
def test_targets_discovered_after_patch_are_backed_up_before_render(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, recovery_plan: MigrationPlan, stage: str, *, existing: bool
) -> None:
    manifest = tmp_path / "pyproject.toml"
    original = manifest.read_bytes()
    generated = tmp_path / "new.just"
    if existing:
        generated.write_bytes(b"# original generated file\r\n")
    ready = False
    synced = False
    capture = upgrade_steps.Steps.capture

    def fake_step(argv: tuple[str, ...], **kwargs: object) -> None:
        nonlocal ready, synced
        if argv[1] == "sync":
            synced = True
            ready = ready or stage == "sync"

    def changing_capture(self: upgrade_steps.Steps, names: tuple[str, ...]) -> None:
        nonlocal ready
        capture(self, names)
        if "AGENTS.md" in names and stage == "capture" and synced:
            ready = True

    def target_after_patch(repo: Path) -> dict[str, str]:
        patched = b"blueprint-v1" in manifest.read_bytes()
        return {"new.just": "new target\n"} if patched and (stage == "patch" or ready) else {}

    def partial_new_render(repo: Path) -> list[str]:
        generated.write_text("partial new output\n")
        message = "injected new target failure"
        raise RuntimeError(message)

    monkeypatch.setattr(upgrade_steps, "run_process", fake_step)
    monkeypatch.setattr(upgrade_steps.Steps, "capture", changing_capture)
    monkeypatch.setattr(upgrade_steps.render, "preflight", target_after_patch)
    monkeypatch.setattr(upgrade_steps.render, "write", partial_new_render)
    failure = PrepareError if stage == "capture" else RuntimeError
    message = "render destinations changed" if stage == "capture" else "injected new target failure"
    with pytest.raises(failure, match=message):
        upgrade.apply(tmp_path, recovery_plan, recovery_plan.digest, no_git_check=True, env={})
    if existing:
        assert generated.read_bytes() == b"# original generated file\r\n"
    else:
        assert not generated.exists()
    assert manifest.read_bytes() == original
