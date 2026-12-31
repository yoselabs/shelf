from __future__ import annotations

import json
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from blueprint.fix import Fix
from blueprint.model import REGISTRY, check, failing, passing
from blueprint.runner import run
from blueprint.testing import Repo, run_cli
from python.blueprint.tests.agents_docs_support import VALUES, agent_repo
from python.blueprint.tests.apply_plan_support import audit_checks, copy_of, fake_the_cli_tools, plan_cli_env, tree_digest

from blueprint import findings, init, render, shelf_sources, status, upgrade, workspace_init

if TYPE_CHECKING:
    import subprocess
    from collections.abc import Callable, Generator, Mapping

    from blueprint.model import Context, Finding
    from blueprint.predicted import Planned


pytestmark = pytest.mark.usefixtures("_the_cli_runs_with_the_repos_fake_tools")


@pytest.fixture
def _the_cli_runs_with_the_repos_fake_tools(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_the_cli_tools(repo, monkeypatch)


PY = '[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n'


def _digest(repo: Repo) -> str:
    return _build(repo).digest


def _python(repo: Repo) -> None:
    repo.write("pyproject.toml", PY + '[dependency-groups]\ndev = ["blueprint"]\n')
    repo.write("uv.lock", "version = 1\n")
    repo.commit()


def _apply(repo: Repo, digest: str) -> subprocess.CompletedProcess[str]:
    return run_cli(["apply", "--repo", str(repo.root), "--approve", digest], cwd=repo.root)


def test_ordinary_approval_preserves_the_separate_biome_hook_proposal(repo: Repo) -> None:
    _python(repo)
    before = "repos:\n- repo: local\n  hooks:\n  - id: biome\n    entry: biome check .\n    language: system\n    pass_filenames: false\n"
    repo.write(".pre-commit-config.yaml", before)
    found = _build(repo)
    assert "--approve-biome-hook" in status.text(found)
    done = _apply(repo, found.digest)
    assert "apply: applied" in done.stdout
    assert (repo.root / ".pre-commit-config.yaml").read_text() == before
    assert "hook can fail on findings blueprint has frozen" in done.stdout


@dataclass(frozen=True)
class _Applied:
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
    before = tree_digest(repo.root)
    done = _apply(repo, "000000000000")
    assert done.returncode == 2
    assert "plan changed" in done.stderr
    assert tree_digest(repo.root) == before


def test_the_digest_of_the_plan_writes_the_parts_and_the_plan_shrinks(python_applied: _Applied) -> None:
    assert python_applied.done.returncode == 1, python_applied.done.stderr
    assert (python_applied.repo.root / ".config/blueprint").is_dir()
    assert python_applied.after.digest != python_applied.plan.digest


def test_the_repos_own_config_survives_an_apply(repo: Repo) -> None:
    _python(repo)
    own = '[[module]]\npath = "."\nstack = "python-uv"\n\n# the owner wrote this\n'
    repo.write(".config/blueprint.toml", own)
    _apply(repo, _digest(repo))
    assert "# the owner wrote this" in (repo.root / ".config/blueprint.toml").read_text()


def test_apply_declares_a_committed_bundle_in_its_plan_and_preserves_its_bytes(repo: Repo) -> None:
    _python(repo)
    repo.write(".config/blueprint.toml", '[[module]]\npath = "."\nstack = "node"\n')
    repo.write("package.json", '{"name":"app","devDependencies":{"vite":"7"}}')
    repo.write("pnpm-lock.yaml", "")
    repo.write("vite.config.ts", 'export default {build: {outDir: "served"}};\n')
    repo.write("served/index.html", '<script type="module" src="index-AbCd1234.js"></script>\n')
    repo.write("served/index-AbCd1234.js", 'const a="' + "x" * 300 + '";export{a};\n')
    repo.commit()
    before = (repo.root / "served/index-AbCd1234.js").read_bytes()
    plan = _build(repo)
    assert any('build = "served"' in step and "Vite config" in step for step in plan.writes)
    assert status.apply(repo.root, repo.env, plan.digest) in {0, 1}
    state = tomllib.loads((repo.root / ".config/blueprint.toml").read_text())
    assert state["module"][0]["build"] == "served"
    assert (repo.root / "served/index-AbCd1234.js").read_bytes() == before
    assert not any('declare build = "served"' in step for step in _build(repo).writes)


@pytest.mark.parametrize("state", ["missing", "undeclared", "declared", "partial", "unadopted"])
def test_apply_plans_missing_modules_only_for_an_adopted_floor_without_declarations(
    repo: Repo, state: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    audit_checks(monkeypatch, "layout.stacks-in-own-folders")
    _python(repo)
    before = "[settings]\nno-hooks = true\n"
    if state in {"declared", "partial"}:
        before += '[[module]]\npath = "."\nstack = "python"\n'
    if state != "missing":
        repo.write(".config/blueprint.toml", before)
    repo.write("src/app/main.py", "value = 1\n")
    if state == "partial":
        repo.write("scripts/build.js", "export const value = 1;\n")
    if state != "unadopted":
        repo.write(findings.RECORD, "{}\n")
    repo.commit()
    plan = _build(repo)
    wanted = state == "undeclared"
    assert any("declare modules" in step for step in plan.writes) is wanted
    if not wanted:
        if state in {"declared", "partial"}:
            assert status.apply(repo.root, repo.env, plan.digest) in {0, 1}
            assert (repo.root / ".config/blueprint.toml").read_bytes() == before.encode()
        return
    assert status.apply(repo.root, repo.env, plan.digest) in {0, 1}
    path = repo.root / ".config/blueprint.toml"
    after = path.read_bytes()
    assert tomllib.loads(after.decode())["module"] == [{"path": ".", "stack": "python"}]
    assert after.startswith(before.encode())
    assert (repo.root / findings.RECORD).read_bytes() == b"{}\n"
    assert (repo.root / "src/app/main.py").read_bytes() == b"value = 1\n"
    again = _build(repo)
    assert not any("declare modules" in step for step in again.writes)
    assert status.apply(repo.root, repo.env, again.digest) in {0, 1}
    assert path.read_bytes() == after


def test_module_declarations_refuse_to_overwrite_uncommitted_state(repo: Repo) -> None:
    _python(repo)
    repo.write(".config/blueprint.toml", "[settings]\nno-hooks = true\n")
    repo.write(findings.RECORD, "{}\n")
    repo.write("src/app/main.py", "value = 1\n")
    repo.commit()
    repo.write(".config/blueprint.toml", "[settings]\nno-hooks = true\nbeads = false\n")
    plan = _build(repo)
    assert any("declare modules" in step for step in plan.writes)
    before = tree_digest(repo.root)
    done = _apply(repo, plan.digest)
    assert done.returncode == 2
    assert "uncommitted" in done.stderr
    assert tree_digest(repo.root) == before


def test_a_hand_edited_doc_is_overwritten_only_when_the_digest_was_read_with_it(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    audit_checks(monkeypatch, "agents.instructions")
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
    digest = next(line.removeprefix("Digest: ") for line in shown.splitlines() if line.startswith("Digest: "))
    done = _apply(repo, digest)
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
    before = tree_digest(root)
    done = _apply(repo, digest)
    assert done.returncode == 2
    assert "uncommitted" in done.stderr
    assert f"blueprint apply --approve {digest}" in done.stderr
    assert tree_digest(root) == before


_PIN = '[tool.uv.sources]\nany-agent = {git="https://github.com/yoselabs/shelf", subdirectory="packages/any-agent", tag="%s"}\n'


def _pinned(repo: Repo, tag: str) -> None:
    repo.write("pyproject.toml", PY + _PIN % tag)
    repo.write("uv.lock", "version = 1\n")
    repo.commit()


def test_a_stale_shelf_pin_is_part_of_the_plan_and_apply_moves_it(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    audit_checks(monkeypatch, "stack.shelf-sources")
    target = shelf_sources.snapshot_tag()
    _pinned(repo, "blueprint-v0")
    found = _build(repo)
    assert any(f"shelf pins to {target}" in step for step in found.writes)
    assert status.apply(repo.root, repo.env, found.digest) in {0, 1}
    assert f'tag="{target}"' in (repo.root / "pyproject.toml").read_text().replace(" ", "")
    assert not any("shelf pins" in step for step in _build(repo).writes)
    out = capsys.readouterr().out
    assert out.count("wrote ") >= 1
    assert "apply: wrote nothing" not in out


_LEGACY = "check:\n    echo the old hand-copied base\n"
_BASE = ".config/blueprint/base.just"


def _legacy_part(repo: Repo, *, committed: bool = True) -> None:
    _python(repo)
    repo.write(".config/blueprint.toml", "")
    repo.write(_BASE, _LEGACY)
    if committed:
        repo.commit()


def test_a_legacy_part_is_a_plan_item_with_a_diff_and_apply_reconciles_it(legacy_applied: _Applied) -> None:
    repo, found, done = legacy_applied.repo, legacy_applied.plan, legacy_applied.done
    assert any(step.startswith(f"reconcile legacy part {_BASE}") for step in found.writes)
    assert not any("legacy part, cannot tell" in line for line in found.drift)
    assert any(label == f"reconcile {_BASE}" and "the old hand-copied base" in diff for label, diff in found.reconciles)
    assert "cannot write rendered parts" not in done.stderr
    assert done.returncode in {0, 1}, done.stderr
    assert (repo.root / _BASE).read_text().startswith("# rendered by `blueprint gate render`")
    assert _LEGACY not in (repo.root / _BASE).read_text()
    assert not any("legacy part" in step for step in legacy_applied.after.writes)
    shown = status.text(found)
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
    verdict = status.render_verdict(repo.root, repo.env)
    planned = status.judged(repo.root, repo.env, audit=False, concern=None, verdict=verdict)
    return status.build(repo.root, repo.env, planned.run, planned.fixable, verdict)


def test_a_repo_with_a_failing_row_is_not_current(configured_applied: _Applied) -> None:
    found = configured_applied.after
    assert any(r.verdict.is_bad for r in found.run.rows)
    assert found.state == "failing"
    root = configured_applied.repo.root
    assert run_cli(["--repo", str(root)], cwd=root).returncode == 1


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


@pytest.mark.parametrize(
    "row_id",
    ["agents.bd-metrics-off", "agents.session-hooks", "stack.python-uv.python-pin", "stack.python-uv.uv-version"],
)
def test_approved_apply_fixes_missing_upgrade_settings_in_an_adopted_repo(
    repo: Repo, row_id: str, capsys: pytest.CaptureFixture[str]
) -> None:
    _python(repo)
    repo.write(findings.RECORD, "{}\n")
    repo.write("mise.toml", '[tools]\npython="3.12.9"\nuv="0.13.0"\n')
    repo.write(".beads/config.yaml", "")
    repo.write(".claude/settings.json", '{"env":{"OWN":"kept"}}\n')
    repo.commit()
    found = _build(repo)
    assert row_id in dict(found.diffs)
    before = tree_digest(repo.root)
    assert status.apply(repo.root, repo.env, "000000000000") == 2
    assert tree_digest(repo.root) == before
    assert status.apply(repo.root, repo.env, found.digest) in {0, 1}
    assert f"apply: {row_id}: {row_id}: nothing to apply" not in capsys.readouterr().out
    assert row_id not in dict(_build(repo).diffs)
    assert '"kept"' in (repo.root / ".claude/settings.json").read_text()


@pytest.mark.parametrize("contents", ["current", "older"])
def test_apply_removes_the_unused_dockerfile_checker_and_does_not_copy_it_back(repo: Repo, contents: str) -> None:
    _python(repo)
    repo.write("Dockerfile", "FROM python:3.12-slim\n")
    text = (
        (Path(init.__file__).parent / "recipes/check_dockerfile_pins.py").read_text() if contents == "current" else "raise SystemExit(0)\n"
    )
    repo.write("tools/check_dockerfile_pins.py", text)
    repo.commit()
    found = _build(repo)
    assert any("reconcile legacy part tools/check_dockerfile_pins.py" in step for step in found.writes)
    done = _apply(repo, found.digest)
    assert done.returncode in {0, 1}, done.stderr
    assert not (repo.root / "tools/check_dockerfile_pins.py").exists()
    assert not any("tools/check_dockerfile_pins.py" in step for step in _build(repo).writes)


def test_apply_never_copies_a_local_checker_into_a_fresh_dockerfile_repo(repo: Repo) -> None:
    _python(repo)
    repo.write("Dockerfile", "FROM python:3.12-slim\n")
    repo.commit()
    done = _apply(repo, _digest(repo))
    assert done.returncode in {0, 1}, done.stderr
    assert not (repo.root / "tools/check_dockerfile_pins.py").exists()


def test_apply_preserves_uncommitted_changes_to_the_retired_checker(repo: Repo) -> None:
    _python(repo)
    repo.write("Dockerfile", "FROM python:3.12-slim\n")
    repo.write("tools/check_dockerfile_pins.py", "raise SystemExit(0)\n")
    repo.commit()
    edited = "raise SystemExit(1)\n"
    repo.write("tools/check_dockerfile_pins.py", edited)
    found = _build(repo)
    assert not any("reconcile legacy part tools/check_dockerfile_pins.py" in step for step in found.writes)
    _apply(repo, found.digest)
    assert (repo.root / "tools/check_dockerfile_pins.py").read_text() == edited


@pytest.mark.parametrize("caller", ["recipe", "hook"])
def test_the_plan_keeps_a_local_checker_that_the_repo_still_runs(repo: Repo, caller: str) -> None:
    _python(repo)
    repo.write("tools/check_dockerfile_pins.py", "raise SystemExit(0)\n")
    if caller == "recipe":
        repo.write("justfile", "check:\n    python tools/check_dockerfile_pins.py\n")
    else:
        repo.write(
            ".config/pre-commit-config.yaml",
            "repos:\n  - repo: local\n    hooks:\n      - id: pins\n"
            "        entry: python tools/check_dockerfile_pins.py\n        language: system\n",
        )
    repo.commit()
    assert not any("reconcile legacy part tools/check_dockerfile_pins.py" in step for step in _build(repo).writes)


def test_a_blocked_pin_is_shown_blocked_and_is_not_in_the_digest(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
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


_OLD_SHELL = ".config/blueprint/gone.just"
_OLD_IMPORT = f"import '{_OLD_SHELL}'"


def _legacy_part_the_justfile_imports(repo: Repo) -> None:
    _python(repo)
    repo.write(".config/blueprint.toml", "")
    repo.write(_OLD_SHELL, "scripts:\n    echo old\n")
    repo.write("justfile", f"{_OLD_IMPORT}\n\nmine:\n    echo mine\n")
    repo.commit()


def test_removing_a_legacy_part_also_drops_the_justfile_import_of_it_and_the_plan_shows_the_edit(repo: Repo) -> None:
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
    repo = copy_of(legacy_applied.repo, tmp_path / "copy")
    assert legacy_applied.done.returncode in {0, 1}
    monkeypatch.setattr(upgrade, "pending", lambda *_args: "nothing to migrate, but NOT converged: a reason")
    capsys.readouterr()
    assert status.apply(repo.root, repo.env, _build(repo).digest) in {0, 1}
    out = capsys.readouterr()
    assert "uncommitted" not in out.err
    assert "nothing to write" in out.out


def test_a_dirty_owned_file_that_differs_from_the_render_still_refuses(legacy_applied: _Applied, tmp_path: Path) -> None:
    repo = copy_of(legacy_applied.repo, tmp_path / "copy")
    path = repo.root / _BASE
    path.write_text(path.read_text() + "\nmine:\n    echo mine\n")
    done = _apply(repo, _build(repo).digest)
    assert done.returncode == 2
    assert f"uncommitted changes in files it would overwrite: {_BASE}" in done.stderr


def test_approved_local_repairs_recheck_the_rows_and_report_remaining_failures(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    row_ids = {"agents.worktrees", "backlog.lock-ignored", "gate.no-audit-leftovers"}
    _python(repo)
    repo.write(".config/blueprint.toml", "[settings]\nno-hooks = true\n")
    repo.write(".beads/config.yaml", "")
    repo.write(".gitignore", "# owner text\n")
    repo.write("docs/blueprint/checkpoints.txt", "old baseline\n")
    repo.commit()
    found = _build(repo)
    assert row_ids <= dict(found.diffs).keys()
    before = tree_digest(repo.root)
    assert status.apply(repo.root, repo.env, "000000000000") == 2
    assert tree_digest(repo.root) == before
    assert status.apply(repo.root, repo.env, found.digest) in {0, 1}
    assert row_ids.isdisjoint(dict(_build(repo).diffs))
    out = capsys.readouterr().out
    assert "apply: failing rows after verification:" in out
    assert "# owner text" in (repo.root / ".gitignore").read_text()


@pytest.mark.parametrize("path", [".gitignore", "docs/blueprint/checkpoints.txt"])
def test_a_local_row_repair_refuses_uncommitted_targets_before_any_write(repo: Repo, path: str) -> None:
    _python(repo)
    repo.write(".config/blueprint.toml", "[settings]\nno-hooks = true\n")
    repo.write(".gitignore", "# owner text\n")
    repo.write("docs/blueprint/checkpoints.txt", "old baseline\n")
    repo.commit()
    repo.write(path, "uncommitted owner text\n")
    found = _build(repo)
    before = tree_digest(repo.root)
    done = _apply(repo, found.digest)
    assert done.returncode == 2
    assert "uncommitted" in done.stderr
    assert path in done.stderr
    assert tree_digest(repo.root) == before


def test_a_local_row_repair_refuses_owner_protected_targets(repo: Repo) -> None:
    _python(repo)
    repo.write(
        ".config/blueprint.toml",
        '[settings]\nno-hooks = true\n\n[[protected]]\npath = ".gitignore"\nmay = "own change"\nstop = "other changes"\n',
    )
    repo.write(".gitignore", "# owner text\n")
    repo.commit()
    found = _build(repo)
    before = tree_digest(repo.root)
    done = _apply(repo, found.digest)
    assert done.returncode == 2
    assert ".gitignore: protected" in done.stderr
    assert tree_digest(repo.root) == before


def test_the_approval_digest_covers_the_content_of_deleted_audit_files(repo: Repo) -> None:
    _python(repo)
    repo.write(".config/blueprint.toml", "[settings]\nno-hooks = true\n")
    repo.write("docs/blueprint/checkpoints.txt", "old baseline\n")
    repo.commit()
    digest = _build(repo).digest
    repo.write("docs/blueprint/checkpoints.txt", "different baseline\n")
    repo.commit()
    before = tree_digest(repo.root)
    done = _apply(repo, digest)
    assert done.returncode == 2
    assert "plan changed" in done.stderr
    assert tree_digest(repo.root) == before


@pytest.fixture
def audit_repair(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> Generator[str]:
    before = list(REGISTRY)
    row_id = "scratch.audit-repair"

    @check(
        row_id,
        "worktrees are ignored",
        audit_only=True,
        fix=lambda _ctx: Fix(edits={".gitignore": lambda text: text + ".worktrees/\n"}),
    )
    def repair(ctx: Context) -> Finding:
        if ".worktrees/" in (ctx.read(".gitignore") or ""):
            return passing("worktrees ignored")
        return failing("worktrees not ignored", "add .worktrees/ to .gitignore")

    try:
        audit_checks(monkeypatch, row_id)
        _python(repo)
        repo.write(".config/blueprint.toml", "[settings]\nno-hooks = true\n")
        repo.write(".gitignore", "# owner text\n")
        repo.commit()
        yield row_id
    finally:
        REGISTRY[:] = before


def test_stale_plain_approval_never_runs_the_audit(
    repo: Repo, audit_repair: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    status.command(repo.root, repo.env, audit=False, as_json_=True, concern=None, write=False)
    digest = json.loads(capsys.readouterr().out)["digest"]
    repo.write(".config/blueprint.toml", "[settings]\nno-hooks = false\n")
    before = tree_digest(repo.root)
    judged = status.judged
    passes: list[bool] = []

    def tracked(root: Path, env: Mapping[str, str], *, audit: bool, concern: str | None, verdict: status.Verdict | None = None) -> Planned:
        passes.append(audit)
        return judged(root, env, audit=audit, concern=concern, verdict=verdict)

    monkeypatch.setattr(status, "judged", tracked)
    assert status.apply(repo.root, repo.env, digest) == 2
    assert passes == [False]
    assert "plan changed" in capsys.readouterr().err
    assert tree_digest(repo.root) == before


@pytest.mark.parametrize("as_json", [False, True])
@pytest.mark.parametrize("scope", ["bare", "audit"], ids=["shelf-tym2-bare", "shelf-tym2-audit"])
def test_apply_writes_only_the_repairs_in_the_displayed_scope(
    repo: Repo, audit_repair: str, capsys: pytest.CaptureFixture[str], scope: str, *, as_json: bool
) -> None:
    before = tree_digest(repo.root)
    status.command(repo.root, repo.env, audit=scope == "audit", as_json_=as_json, concern=None, write=False)
    shown = capsys.readouterr().out
    assert tree_digest(repo.root) == before
    if as_json:
        found = json.loads(shown)
        digest = found["digest"]
        assert any(audit_repair in step for step in found["writes"]) == (scope == "audit")
        blocked = any("reconcile then render" in line or line.lstrip().startswith("shelf pins: cannot be read") for line in found["drift"])
        assert found["next"] == ("blueprint" if blocked else f"blueprint apply --approve {digest}")
    else:
        digest = next(line.removeprefix("Digest: ") for line in shown.splitlines() if line.startswith("Digest: "))
        assert (f"fix {audit_repair}:" in shown) == (scope == "audit")
        assert f"blueprint apply --approve {digest}" in shown.splitlines()[-1]
    assert digest.startswith("audit-") == (scope == "audit")
    assert status.apply(repo.root, repo.env, digest) in {0, 1}
    ignored = (repo.root / ".gitignore").read_text()
    assert ignored.startswith("# owner text\n")
    assert (".worktrees/" in ignored) == (scope == "audit")


def test_an_audit_approval_refuses_changed_repair_content_before_any_write(
    repo: Repo, audit_repair: str, capsys: pytest.CaptureFixture[str]
) -> None:
    status.command(repo.root, repo.env, audit=True, as_json_=True, concern=None, write=False)
    digest = json.loads(capsys.readouterr().out)["digest"]
    repo.write(".gitignore", "# changed owner text\n")
    repo.commit()
    before = tree_digest(repo.root)
    assert status.apply(repo.root, repo.env, digest) == 2
    assert "plan changed" in capsys.readouterr().err
    assert tree_digest(repo.root) == before
