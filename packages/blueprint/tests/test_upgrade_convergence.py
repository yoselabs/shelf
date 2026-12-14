"""An interrupted upgrade cannot pass as a converged empty plan."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from blueprint import plan, shelf_sources, template, upgrade, upgrade_steps
from blueprint.model import Profile
from blueprint.runner import Run

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize("state", ["stale", "render", "converged", "missing", "foreign", "malformed"])
@pytest.mark.parametrize("approved", [True, False])
def test_empty_upgrade_checks_convergence_without_processes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], state: str, *, approved: bool
) -> None:
    (tmp_path / ".config").mkdir()
    (tmp_path / ".config/blueprint.toml").write_text("")
    (tmp_path / "pyproject.toml").write_text(
        '[tool.uv.sources]\nany-agent={git="https://github.com/yoselabs/shelf",subdirectory="packages/any-agent",tag="blueprint-v1"}\n'
    )
    tag = "blueprint-v0" if state == "stale" else "blueprint-v1"
    url = "https://example.com/foreign" if state == "foreign" else "https://github.com/yoselabs/shelf"
    if state != "missing":
        text = f'[[package]]\nname="any-agent"\nversion="1"\nsource={{git="{url}?subdirectory=packages/any-agent&tag={tag}#abc"}}\n'
        (tmp_path / "uv.lock").write_text("[invalid" if state == "malformed" else text)
    monkeypatch.setattr(shelf_sources, "snapshot_tag", lambda: "blueprint-v1")
    monkeypatch.setattr(upgrade, "locate", lambda repo, env: (repo, "."))
    monkeypatch.setattr(upgrade_steps.render, "drift", lambda repo: ["  .config/blueprint/base.just: missing"] if state == "render" else [])
    calls: list[object] = []
    monkeypatch.setattr(upgrade_steps, "run_process", lambda *args, **kwargs: calls.append(args))
    audit = Run(Profile("library", (), (), (), None), "", (), ())
    proposal = plan.build(audit, repo=tmp_path, target="blueprint-v1", projects=(".",))
    identities = {path: path.stat().st_mtime_ns for path in tmp_path.iterdir()}
    code = upgrade.command(tmp_path, proposal.digest if approved else None, as_json=False, no_git_check=True, env={})
    captured = capsys.readouterr()
    if state == "converged":
        assert code == 0
        assert "nothing to upgrade" in captured.out
    else:
        assert code == 2
        assert ("run blueprint gate render" if state == "render" else "run uv lock") in captured.err
    assert not calls
    assert {path: path.stat().st_mtime_ns for path in identities} == identities


def test_converged_real_render_and_lock_are_a_zero_write_rerun(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[tool.uv.sources]\nany-agent={git="https://github.com/yoselabs/shelf",subdirectory="packages/any-agent",tag="blueprint-v1"}\n'
    )
    (tmp_path / "uv.lock").write_text(
        '[[package]]\nname="any-agent"\nsource={git="https://github.com/yoselabs/shelf'
        '?subdirectory=packages%2Fany-agent&tag=blueprint-v1#abc"}\n'
    )
    upgrade_steps.render.write(tmp_path)
    monkeypatch.setattr(shelf_sources, "snapshot_tag", lambda: "blueprint-v1")
    monkeypatch.setattr(upgrade, "locate", lambda repo, env: (repo, "."))
    calls: list[object] = []
    monkeypatch.setattr(upgrade_steps, "run_process", lambda *args, **kwargs: calls.append(args))
    identities = {path: (path.stat().st_ino, path.stat().st_mtime_ns) for path in tmp_path.rglob("*")}
    assert upgrade.command(tmp_path, None, as_json=False, no_git_check=True, env={}) == 0
    assert "nothing to upgrade" in capsys.readouterr().out
    assert not calls
    assert {path: (path.stat().st_ino, path.stat().st_mtime_ns) for path in identities} == identities


@pytest.mark.parametrize("case", ["unadopted", "adr", "templates", "real-templates", "placeholder", "unused-source"])
def test_empty_upgrade_ignores_findings_that_render_cannot_fix(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], case: str
) -> None:
    if case != "unadopted":
        (tmp_path / ".config").mkdir()
        (tmp_path / ".config/blueprint.toml").write_text("")
    if case == "unused-source":
        (tmp_path / "pyproject.toml").write_text(
            '[tool.uv.sources]\nany-agent={git="https://github.com/yoselabs/shelf",subdirectory="packages/any-agent",tag="blueprint-v1"}\n'
        )
        (tmp_path / "uv.lock").write_text('[[package]]\nname="consumer"\nversion="1"\nsource={virtual="."}\n')
    if case == "real-templates":
        folder = tmp_path / "templates"
        folder.mkdir()
        (tmp_path / "AGENTS.md").write_text("<!-- blueprint:begin -->\n<!-- blueprint:end -->\n")
        monkeypatch.setattr(template, "templates_dir", lambda: folder)
    findings = {
        "adr": ["  docs/adr/INDEX.md: missing link to 0001.md"],
        "templates": ["agent-doc templates unavailable: required templates missing"],
        "placeholder": ["  docs/agents/testing.md: set `test` under [agents] in .config/blueprint.toml"],
        "unused-source": [],
    }
    if case not in {"unadopted", "real-templates"}:
        monkeypatch.setattr(upgrade_steps.render, "drift", lambda repo: findings[case])
    monkeypatch.setattr(shelf_sources, "snapshot_tag", lambda: "blueprint-v1")
    monkeypatch.setattr(upgrade, "locate", lambda repo, env: (repo, "."))
    calls: list[object] = []
    monkeypatch.setattr(upgrade_steps, "run_process", lambda *args, **kwargs: calls.append(args))
    assert upgrade.command(tmp_path, None, as_json=False, no_git_check=True, env={}) == 0
    assert "nothing to upgrade" in capsys.readouterr().out
    assert not calls
