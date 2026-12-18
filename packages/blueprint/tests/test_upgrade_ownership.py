"""Only uv workspaces and ancestor locks own Python upgrades."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from blueprint import plan, upgrade, upgrade_steps
from blueprint.model import Profile
from blueprint.runner import Run

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize(
    "layout",
    ["node", "uv", "excluded", "unlisted", "leftover", "ancestor-lock", "parent-project", "no-manifest", "no-manifest-parent", "deep"],
)
def test_upgrade_resolves_python_lock_ownership(tmp_path: Path, layout: str) -> None:
    folder = "backend/more/levels/service" if layout == "deep" else "backend"
    project = tmp_path / folder
    project.mkdir(parents=True)
    (project / "pyproject.toml").write_text('[project]\nname="service"\nversion="1"\n')
    (tmp_path / "package.json").write_text('{"workspaces":["backend"]}')
    expected = folder
    if layout in {"uv", "excluded", "unlisted", "leftover", "deep"}:
        exclusion = 'exclude=["backend"]\n' if layout == "excluded" else ""
        member = "other" if layout == "unlisted" else folder
        (tmp_path / "pyproject.toml").write_text(f'[tool.uv.workspace]\nmembers=["{member}"]\n{exclusion}')
        (tmp_path / "uv.lock").write_text("version=1\n")
        if layout not in {"excluded", "unlisted"}:
            expected = "."
        if layout == "leftover":
            (project / "uv.lock").write_text("# ignored member lock\n")
    if layout in {"ancestor-lock", "parent-project", "no-manifest", "no-manifest-parent"}:
        (tmp_path / "uv.lock").write_text("version=1\n")
    if layout in {"parent-project", "no-manifest-parent"}:
        (tmp_path / "pyproject.toml").write_text('[project]\nname="parent"\nversion="1"\n')
    if layout in {"no-manifest", "no-manifest-parent"}:
        (project / "pyproject.toml").unlink()
        expected = "."
    assert upgrade_steps.lock_owners(tmp_path, (f"{folder}/pyproject.toml",)) == (expected,)


def test_deep_ancestor_lock_is_captured_before_failure(tmp_path: Path) -> None:
    folder = "backend/more/levels/service"
    project = tmp_path / folder
    project.mkdir(parents=True)
    manifest = project / "pyproject.toml"
    original = (
        b'[tool.uv.sources]\nany-agent={git="https://github.com/yoselabs/shelf",subdirectory="packages/any-agent",tag="blueprint-v0"}\n'
    )
    manifest.write_bytes(original)
    lock = tmp_path / "uv.lock"
    lock.write_bytes(b"# original ancestor lock\r\n")
    audit = Run(Profile("library", (), (), (), None), "", (), ())
    proposal = plan.build(audit, repo=tmp_path, target="blueprint-v1", projects=(folder,))

    def failed_lock(*args: object, **kwargs: object) -> None:
        lock.write_bytes(b"# resolver partially wrote ancestor lock\n")
        message = "injected deep lock failure"
        raise OSError(message)

    with pytest.raises(OSError, match="deep lock failure"):
        upgrade.apply(tmp_path, proposal, proposal.digest, no_git_check=True, env={}, process=failed_lock)
    assert lock.read_bytes() == b"# original ancestor lock\r\n"
    assert manifest.read_bytes() == original


@pytest.mark.parametrize("failure", [True, False])
def test_member_leftover_lock_never_hides_root_lock_publication(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, failure: bool) -> None:
    (tmp_path / "pyproject.toml").write_text('[tool.uv.workspace]\nmembers=["backend"]\n')
    backend = tmp_path / "backend"
    backend.mkdir()
    (backend / "pyproject.toml").write_text(
        '[tool.uv.sources]\nany-agent={git="https://github.com/yoselabs/shelf",subdirectory="packages/any-agent",tag="blueprint-v0"}\n'
    )
    root_lock = tmp_path / "uv.lock"
    root_lock.write_bytes(b"# root lock\r\n")
    member_lock = backend / "uv.lock"
    member_lock.write_bytes(b"# leftover member lock\r\n")
    audit = Run(Profile("library", (), (), (), None), "", (), ())
    proposal = plan.build(audit, repo=tmp_path, target="blueprint-v1", projects=(".",))
    original = (backend / "pyproject.toml").read_bytes()

    def lock_root(*args: object, **kwargs: object) -> None:
        root_lock.write_bytes(b"# changed root lock\n")
        if failure:
            message = "injected workspace failure"
            raise OSError(message)

    monkeypatch.setattr(upgrade_steps.render, "write", lambda repo: [])
    monkeypatch.setattr(upgrade_steps.runner, "run_audit", lambda *args, **kwargs: audit)
    if failure:
        with pytest.raises(OSError, match="workspace failure"):
            upgrade.apply(tmp_path, proposal, proposal.digest, no_git_check=True, env={}, process=lock_root)
        assert root_lock.read_bytes() == b"# root lock\r\n"
        assert (backend / "pyproject.toml").read_bytes() == original
    else:
        result = upgrade.apply(tmp_path, proposal, proposal.digest, no_git_check=True, env={}, process=lock_root)
        assert "uv.lock" in result.wrote
        assert "backend/uv.lock" not in result.wrote
    assert member_lock.read_bytes() == b"# leftover member lock\r\n"
