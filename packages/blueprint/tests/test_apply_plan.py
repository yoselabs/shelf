"""`blueprint apply --approve DIGEST` (shelf-nbmm.118, docs/missions/blueprint-next/cli-design.md): writes the plan the digest names,
keeps the repo's own config, refuses a changed plan and uncommitted work in files it would overwrite."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import TYPE_CHECKING

import pytest
from blueprint import render, shelf_sources, status, upgrade, workspace_init
from blueprint.runner import run
from blueprint.testing import Repo, run_cli

from packages.blueprint.tests.agents_docs_support import VALUES, agent_repo
from packages.blueprint.tests.apply_plan_support import copy_of, fake_the_cli_tools, plan_cli_env

if TYPE_CHECKING:
    import subprocess
    from collections.abc import Callable
    from pathlib import Path


@pytest.fixture(autouse=True)
def _the_cli_runs_with_the_repos_fake_tools(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_the_cli_tools(repo, monkeypatch)


PY = '[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n'


def _digest(repo: Repo) -> str:
    return _build(repo).digest


def _tree(root: Path) -> dict[str, str]:
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file() and ".git/" not in p.as_posix()
    }


def _python(repo: Repo) -> None:
    repo.write("pyproject.toml", PY)
    repo.write("uv.lock", "version = 1\n")
    repo.commit()


def _apply(repo: Repo, digest: str):
    return run_cli(["apply", "--repo", str(repo.root), "--approve", digest], cwd=repo.root)


@dataclass(frozen=True)
class _Applied:
    """A repo set up, its plan read, the plan approved and applied: once per module; a test reads it or works on `copy_of` it."""

    repo: Repo
    plan: status.Status
    done: subprocess.CompletedProcess[str]
    after: status.Status


def _applied(factory: pytest.TempPathFactory, name: str, prepare: Callable[[Repo], None]) -> _Applied:
    where = factory.mktemp(name)
    repo = Repo.create(where / "repo", where / "bin")
    with plan_cli_env(repo):
        prepare(repo)
        plan = _build(repo)
        done = _apply(repo, plan.digest)
        return _Applied(repo, plan, done, _build(repo))


def _python_and_empty_config(repo: Repo) -> None:
    _python(repo)
    repo.write(".config/blueprint.toml", "")
    repo.commit()


@pytest.fixture(scope="module")
def python_applied(tmp_path_factory: pytest.TempPathFactory) -> _Applied:
    return _applied(tmp_path_factory, "python", _python)


@pytest.fixture(scope="module")
def configured_applied(tmp_path_factory: pytest.TempPathFactory) -> _Applied:
    return _applied(tmp_path_factory, "configured", _python_and_empty_config)


@pytest.fixture(scope="module")
def legacy_applied(tmp_path_factory: pytest.TempPathFactory) -> _Applied:
    return _applied(tmp_path_factory, "legacy", _legacy_part)


def test_a_digest_that_does_not_name_the_plan_writes_nothing(repo: Repo) -> None:
    _python(repo)
    before = _tree(repo.root)
    done = _apply(repo, "000000000000")
    assert done.returncode == 2
    assert "plan changed" in done.stderr
    assert _tree(repo.root) == before


def test_the_digest_of_the_plan_writes_the_parts_and_the_plan_shrinks(python_applied: _Applied) -> None:
    assert python_applied.done.returncode in {0, 1}, python_applied.done.stderr
    assert (python_applied.repo.root / ".config/blueprint").is_dir()
    assert python_applied.after.digest != python_applied.plan.digest


def test_the_repos_own_config_survives_an_apply(repo: Repo) -> None:
    _python(repo)
    own = '[[module]]\npath = "."\nstack = "python-uv"\n\n# the owner wrote this\n'
    repo.write(".config/blueprint.toml", own)
    _apply(repo, _digest(repo))
    assert "# the owner wrote this" in (repo.root / ".config/blueprint.toml").read_text()


@pytest.mark.slow(budget=45, reason="two applies on a real python repo, each audits with real tool probes and renders the parts")
def test_an_apply_when_nothing_is_stale_writes_nothing(repo: Repo) -> None:
    repo.write("pyproject.toml", PY)
    repo.write("uv.lock", "version = 1\n")
    root = agent_repo(repo.root)
    repo.commit()
    first = _apply(repo, _digest(repo))
    assert first.returncode in {0, 1}, first.stderr
    repo.commit()
    again = _tree(repo.root)
    _apply(repo, _digest(repo))
    assert _tree(root) == again


@pytest.mark.slow(budget=62, reason="the plan judges the repo twice: as it is, and in a copy with the plan written")
def test_a_hand_edited_doc_is_overwritten_only_when_the_digest_was_read_with_it(repo: Repo) -> None:
    repo.write("pyproject.toml", PY)
    repo.write("uv.lock", "version = 1\n")
    root = agent_repo(repo.root, values=VALUES)
    render.write(root)
    repo.commit()
    doc = root / "docs/agents/gate.md"
    rendered = doc.read_text()
    doc.write_text(rendered + "\nmy own rule\n")
    repo.commit()
    shown = run_cli(["--repo", str(root)], cwd=root).stdout
    assert "docs/agents/gate.md" in shown
    assert "edited by hand" in shown
    done = _apply(repo, _digest(repo))
    assert doc.read_text() == rendered, done.stderr + done.stdout


def test_uncommitted_work_in_a_file_apply_would_overwrite_stops_it_before_any_write(repo: Repo) -> None:
    repo.write("pyproject.toml", PY)
    repo.write("uv.lock", "version = 1\n")
    root = agent_repo(repo.root, values=VALUES)
    render.write(root)
    repo.commit()
    doc = root / "docs/agents/gate.md"
    doc.write_text(doc.read_text() + "\nuncommitted\n")
    digest = _digest(repo)
    before = _tree(root)
    done = _apply(repo, digest)
    assert done.returncode == 2
    assert "uncommitted" in done.stderr
    assert f"blueprint apply --approve {digest}" in done.stderr
    assert _tree(root) == before


_PIN = '[tool.uv.sources]\nany-agent = {git="https://github.com/yoselabs/shelf", subdirectory="packages/any-agent", tag="%s"}\n'


def _pinned(repo: Repo, tag: str) -> None:
    repo.write("pyproject.toml", PY + _PIN % tag)
    repo.write("uv.lock", "version = 1\n")
    repo.commit()


def test_a_stale_shelf_pin_is_part_of_the_plan_and_apply_moves_it(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(shelf_sources, "snapshot_tag", lambda: "blueprint-v1")
    _pinned(repo, "blueprint-v0")
    found = _build(repo)
    assert any("shelf pins to blueprint-v1" in step for step in found.writes)
    assert status.apply(repo.root, repo.env, found.digest) in {0, 1}
    assert 'tag="blueprint-v1"' in (repo.root / "pyproject.toml").read_text().replace(" ", "")
    assert not any("shelf pins" in step for step in _build(repo).writes)
    assert "wrote" in capsys.readouterr().out


def test_current_shelf_pins_add_nothing_to_the_plan(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shelf_sources, "snapshot_tag", lambda: "blueprint-v1")
    _pinned(repo, "blueprint-v1")
    found = _build(repo)
    assert not any("shelf pins" in step for step in found.writes)


_LEGACY = "check:\n    echo the old hand-copied base\n"
_BASE = ".config/blueprint/base.just"


def _legacy_part(repo: Repo, *, committed: bool = True) -> None:
    _python(repo)
    repo.write(".config/blueprint.toml", "")
    repo.write(_BASE, _LEGACY)
    if committed:
        repo.commit()


def test_a_legacy_part_is_a_plan_item_with_a_diff_and_apply_reconciles_it(legacy_applied: _Applied) -> None:
    """shelf-nbmm.141: apply refused (exit 2) the very parts its plan listed; the fix is known: delete the part, render it."""
    repo, found, done = legacy_applied.repo, legacy_applied.plan, legacy_applied.done
    assert any(step.startswith(f"reconcile legacy part {_BASE}") for step in found.writes)
    assert not any("legacy part, cannot tell" in line for line in found.drift)
    assert any(label == f"reconcile {_BASE}" and "the old hand-copied base" in diff for label, diff in found.reconciles)
    assert "cannot write rendered parts" not in done.stderr
    assert done.returncode in {0, 1}, done.stderr
    assert (repo.root / _BASE).read_text().startswith("# rendered by `blueprint gate render`")
    assert _LEGACY not in (repo.root / _BASE).read_text()
    assert not any("legacy part" in step for step in legacy_applied.after.writes)


def test_the_plan_text_shows_the_reconcile_diff(repo: Repo) -> None:
    _legacy_part(repo)
    shown = run_cli(["--repo", str(repo.root)], cwd=repo.root).stdout
    assert f"reconcile {_BASE}:" in shown
    assert "-    echo the old hand-copied base" in shown


def test_a_legacy_part_git_does_not_hold_is_blocked_with_the_step_and_apply_offers_no_write_of_it(repo: Repo) -> None:
    _legacy_part(repo, committed=False)
    found = _build(repo)
    assert not any("legacy part" in step for step in found.writes)
    shown = run_cli(["--repo", str(repo.root)], cwd=repo.root).stdout
    assert f"blocked: {_BASE}" in shown
    assert "Next: blocked" in shown
    assert (repo.root / _BASE).read_text() == _LEGACY


def test_a_legacy_part_with_uncommitted_edits_is_blocked_and_apply_never_deletes_it(repo: Repo) -> None:
    """The owner's edit is the one thing the git copy cannot give back: the plan names the part blocked, apply leaves it."""
    _legacy_part(repo)
    edited = _LEGACY + "\nmine:\n    echo mine\n"
    (repo.root / _BASE).write_text(edited)
    found = _build(repo)
    assert not any(step.startswith("reconcile legacy part") for step in found.writes)
    assert any(_BASE in line and "legacy part, cannot tell" in line for line in found.drift)
    status.apply(repo.root, repo.env, found.digest)
    assert (repo.root / _BASE).read_text() == edited


def test_a_hand_edited_rendered_part_is_never_reconciled(repo: Repo) -> None:
    _python(repo)
    repo.write(".config/blueprint.toml", "")
    render.write(repo.root)
    (repo.root / _BASE).write_text((repo.root / _BASE).read_text() + "\nmine:\n    echo mine\n")
    repo.commit()
    assert not any("reconcile" in step for step in _build(repo).writes)


def _build(repo: Repo) -> status.Status:
    planned = status.judged(repo.root, repo.env, audit=False, concern=None)
    return status.build(repo.root, repo.env, planned.run, planned.fixable)


def test_apply_prints_what_it_wrote_once_and_never_claims_nothing_after_writing(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(shelf_sources, "snapshot_tag", lambda: "blueprint-v1")
    _pinned(repo, "blueprint-v0")
    status.apply(repo.root, repo.env, _build(repo).digest)
    out = capsys.readouterr().out
    assert out.count("wrote ") >= 1
    assert "apply: wrote nothing" not in out


def test_a_repo_with_a_failing_row_is_not_current(configured_applied: _Applied) -> None:
    found = configured_applied.after
    assert any(r.verdict.is_bad for r in found.run.rows)
    assert found.state == "failing"
    root = configured_applied.repo.root
    assert run_cli(["--repo", str(root)], cwd=root).returncode == 1


def test_apply_exits_nonzero_while_a_row_still_fails(python_applied: _Applied) -> None:
    assert python_applied.done.returncode == 1


def test_apply_writes_the_workspace_init_hook_into_claude_settings(repo: Repo) -> None:
    _python(repo)
    repo.write(".config/mise.toml", "[tools]\n")
    repo.write(".claude/settings.json", '{"permissions": {"allow": ["Bash(ls)"]}}\n')
    repo.commit()
    found = _build(repo)
    assert any(row_id == "agents.workspace-init-hook" for row_id, _ in found.diffs)
    _apply(repo, found.digest)
    settings = json.loads((repo.root / ".claude/settings.json").read_text())
    assert settings["permissions"]["allow"][0] == "Bash(ls)"
    commands = [h["command"] for entry in settings["hooks"]["SessionStart"] for h in entry["hooks"]]
    assert commands == [workspace_init.HOOK_COMMAND]
    rows = {r.id: r.verdict for r in run(repo.root, concern="agents", env=repo.env).rows}
    assert rows["agents.workspace-init-hook"].is_bad is False


def test_a_blocked_pin_is_shown_blocked_and_is_not_in_the_digest(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    """ogy proof 2026-12-18: `shelf pins: cannot be read` read as a change; the plan must call it blocked and not approve it."""
    _python(repo)
    repo.write(".config/blueprint.toml", "")
    repo.commit()
    monkeypatch.setattr(upgrade, "pending", lambda *_args: "blocked entry pyproject.toml: a dependency was removed (use verbs)")
    found = _build(repo)
    assert any(line.lstrip().startswith("shelf pins: cannot be read") for line in found.drift)
    shown = status.text(found)
    assert "blocked: shelf pins: cannot be read" in shown
    assert "would change: shelf pins" not in shown
    assert "Next: blocked" in shown
    monkeypatch.setattr(upgrade, "pending", lambda *_args: "another reason")
    assert _build(repo).digest == found.digest


_OLD_SHELL = ".config/blueprint/shell.just"
_OLD_IMPORT = f"import '{_OLD_SHELL}'"


def _legacy_part_the_justfile_imports(repo: Repo) -> None:
    _python(repo)
    repo.write(".config/blueprint.toml", "")
    repo.write(_OLD_SHELL, "scripts:\n    echo old\n")
    repo.write("justfile", f"{_OLD_IMPORT}\n\nmine:\n    echo mine\n")
    repo.commit()


def test_removing_a_legacy_part_also_drops_the_justfile_import_of_it_and_the_plan_shows_the_edit(repo: Repo) -> None:
    """shelf-nbmm.147: apply deleted a legacy part the repo's justfile still imported, so `just check` could not start."""
    _legacy_part_the_justfile_imports(repo)
    found = _build(repo)
    shown = status.text(found)
    assert any(label == f"reconcile {_OLD_SHELL}" and f"-{_OLD_IMPORT}" in diff for label, diff in found.reconciles)
    assert f"-{_OLD_IMPORT}" in shown
    done = _apply(repo, found.digest)
    assert done.returncode in {0, 1}, done.stderr
    assert not (repo.root / _OLD_SHELL).exists()
    text = (repo.root / "justfile").read_text()
    assert _OLD_SHELL not in text
    assert "mine:\n    echo mine" in text


def test_the_import_edit_is_covered_by_the_digest(repo: Repo) -> None:
    _legacy_part_the_justfile_imports(repo)
    with_import = _build(repo).digest
    (repo.root / "justfile").write_text("mine:\n    echo mine\n")
    repo.commit()
    assert _build(repo).digest != with_import


def test_a_rendered_legacy_part_keeps_its_justfile_import(repo: Repo) -> None:
    _legacy_part(repo)
    repo.write("justfile", f"import '{_BASE}'\n")
    repo.commit()
    assert _apply(repo, _digest(repo)).returncode in {0, 1}
    assert f"import '{_BASE}'" in (repo.root / "justfile").read_text()


def test_a_second_apply_before_a_commit_says_nothing_to_write_and_exits_zero(
    legacy_applied: _Applied, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """shelf-nbmm.148: the dirty tree the first apply left made the second one refuse; with only a blocked pin left, nothing is to write."""
    repo = copy_of(legacy_applied.repo, tmp_path / "copy")
    assert legacy_applied.done.returncode in {0, 1}
    monkeypatch.setattr(upgrade, "pending", lambda *_args: "blocked entry pyproject.toml: a dependency was removed")
    capsys.readouterr()
    assert status.apply(repo.root, repo.env, _build(repo).digest) in {0, 1}
    out = capsys.readouterr()
    assert "uncommitted" not in out.err
    assert "nothing to write" in out.out


def test_dirty_owned_files_equal_to_what_apply_would_write_do_not_refuse(legacy_applied: _Applied) -> None:
    repo = legacy_applied.repo
    assert legacy_applied.done.returncode in {0, 1}
    assert (repo.root / _BASE).read_text() != _LEGACY  # base.just is a tracked file apply rewrote: dirty
    assert status._uncommitted(repo.root, render.drift(repo.root)) == []


def test_a_dirty_owned_file_that_differs_from_the_render_still_refuses(legacy_applied: _Applied, tmp_path: Path) -> None:
    repo = copy_of(legacy_applied.repo, tmp_path / "copy")
    path = repo.root / _BASE
    path.write_text(path.read_text() + "\nmine:\n    echo mine\n")
    assert status._uncommitted(repo.root, render.drift(repo.root)) == [_BASE]


def test_apply_prints_a_progress_line_per_stage_on_stderr(python_applied: _Applied) -> None:
    done = python_applied.done
    stages = [line.split(" done ")[0] for line in done.stderr.splitlines() if line.startswith("blueprint: ") and " done " in line]
    assert stages[:2] == ["blueprint: audit", "blueprint: plan"]
    assert "blueprint: write files" in stages
    assert stages.count("blueprint: audit") == 2  # the plan is judged, then the result is judged again


def test_nothing_to_write_names_the_plan_digest(configured_applied: _Applied, tmp_path: Path) -> None:
    repo = copy_of(configured_applied.repo, tmp_path / "copy")
    digest = _digest(repo)
    done = _apply(repo, digest)
    assert f"apply: nothing to write (plan {digest})" in done.stdout, done.stderr
