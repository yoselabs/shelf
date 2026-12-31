from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING, cast

import pytest
from blueprint.model import FixedBy, Verdict
from blueprint.report import gate as gate_report
from blueprint.runner import run, run_audit
from stream_proc.testing import popen_from_run

from blueprint import apply

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.testing import Repo
from python.blueprint.tests.gate_support import verdict_of


def _remote_branch(repo: Repo, name: str, files: dict[str, str]) -> None:
    repo.write("README", name)
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/main", "main")
    repo.git("checkout", "-q", "-b", "scratch")
    for rel, text in files.items():
        repo.write(rel, text)
    repo.commit()
    repo.git("update-ref", f"refs/remotes/origin/{name}", "scratch")
    repo.git("checkout", "-q", "main")
    repo.git("branch", "-q", "-D", "scratch")


def _git_config_row(repo: Repo) -> tuple[Verdict, str, str]:
    row = next(r for r in run_audit(repo.root, concern="gate", env=repo.env).rows if r.id == "gate.git-config-clean")
    return row.verdict, row.evidence, row.remediation


def _linked_verdict(repo: Repo, linked: Path) -> tuple[Verdict, str]:
    rows = {r.id: r for r in run_audit(linked, concern="gate", env=repo.env).rows}
    return rows["gate.default-branch"].verdict, rows["gate.default-branch"].evidence


def test_the_default_branch_must_be_main(repo: Repo) -> None:
    repo.write("a", "x")
    repo.commit()
    assert verdict_of(repo, "gate.default-branch")[0] is Verdict.PASSING
    repo.git("branch", "-m", "main", "master")
    verdict, evidence = verdict_of(repo, "gate.default-branch")
    assert verdict is Verdict.FAILING
    assert "master" in evidence


def test_a_repo_with_no_remote_is_not_set_up_and_one_with_origin_passes(repo: Repo) -> None:
    assert verdict_of(repo, "gate.git-remote")[0] is Verdict.NOT_SET_UP
    repo.git("remote", "add", "upstream", "https://example.invalid/x.git")
    verdict, evidence = verdict_of(repo, "gate.git-remote")
    assert verdict is Verdict.FAILING
    assert "upstream" in evidence
    repo.git("remote", "rename", "upstream", "origin")
    assert verdict_of(repo, "gate.git-remote")[0] is Verdict.PASSING


def test_remote_and_branch_are_left_out_of_the_gate_run(repo: Repo) -> None:
    ids = {r.id for r in run(repo.root, concern="gate", env=repo.env).rows}
    assert not ids & {"gate.default-branch", "gate.git-remote"}


def test_a_gate_row_names_a_remote_branch_ahead_that_holds_gate_files(repo: Repo) -> None:
    _remote_branch(repo, "wip/bootstrap", {"justfile": "check:\n\ttrue\n", "lefthook.yml": "x: 1\n", "src/a.py": ""})
    rows = {r.id: r for r in run_audit(repo.root, concern="gate", env=repo.env).rows}
    for check_id in ("gate.one-command", "gate.hooks-recipe"):
        row = rows[check_id]
        assert row.verdict is Verdict.NOT_SET_UP
        assert "origin/wip/bootstrap" in row.evidence
        assert "justfile" in row.evidence
        assert "lefthook.yml" in row.evidence
        assert "src/a.py" not in row.evidence
        assert "merge that branch or remediate on main" in row.remediation
        assert row.fixed_by is FixedBy.OWNER


def test_a_passing_gate_row_and_a_branch_with_no_gate_files_are_left_alone(repo: Repo) -> None:
    _remote_branch(repo, "feature", {"src/a.py": ""})
    row = {r.id: r for r in run_audit(repo.root, concern="gate", env=repo.env).rows}["gate.one-command"]
    assert "origin/feature" not in row.evidence
    assert "merge that branch" not in row.remediation
    repo.write("justfile", "check:\n\t@true\n")
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/main", "main")
    _remote_branch(repo, "wip/gate", {"justfile": "check:\n\ttrue\n"})
    rows = {r.id: r for r in run_audit(repo.root, concern="gate", env=repo.env).rows}
    assert rows["gate.one-command"].verdict is Verdict.PASSING
    assert "wip/gate" not in rows["gate.one-command"].evidence


def test_a_branch_already_merged_into_main_is_not_flagged(repo: Repo) -> None:
    repo.write("README", "x")
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/main", "main")
    repo.write("justfile", "check:\n\ttrue\n")
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/old", "main")
    repo.git("update-ref", "refs/remotes/origin/main", "main")
    row = {r.id: r for r in run_audit(repo.root, concern="gate", env=repo.env).rows}["gate.hooks-recipe"]
    assert "origin/old" not in row.evidence


def test_the_branch_note_is_audit_only(repo: Repo) -> None:
    _remote_branch(repo, "wip/bootstrap", {"justfile": "check:\n\ttrue\n"})
    row = {r.id: r for r in run(repo.root, concern="gate", env=repo.env).rows}["gate.one-command"]
    assert "wip/bootstrap" not in row.evidence


@pytest.mark.parametrize("config", [None, "repos: []\n"])
@pytest.mark.parametrize("held", ["justfile", ".config/pre-commit-config.yaml"])
def test_backlog_hook_remedies_share_the_gate_owner_decision(repo: Repo, config: str | None, held: str) -> None:
    repo.write(".beads/config.yaml", "no-git-ops: true\n")
    if config is not None:
        repo.write(".pre-commit-config.yaml", config)
    _remote_branch(repo, "claude/dg-dxl", {held: "held gate recipe\n"})
    rows = {r.id: r for r in run_audit(repo.root, concern="backlog", env=repo.env).rows}
    row = rows["backlog.hooks-recipe"]
    assert row.verdict is (Verdict.NOT_SET_UP if config is None else Verdict.FAILING)
    assert row.fixed_by is FixedBy.OWNER
    assert "origin/claude/dg-dxl" in row.evidence
    assert "After the owner decision only" in row.remediation


def test_a_hook_entry_fix_waits_for_the_gate_branch_owner(repo: Repo) -> None:
    repo.write(".pre-commit-config.yaml", "repos:\n- repo: local\n  hooks:\n  - id: gate\n    entry: wrong\n")
    _remote_branch(repo, "release/A1", {"justfile": "check:\n\ttrue\n"})
    rows = run_audit(repo.root, concern="hooks", env=repo.env).rows
    row = next(r for r in rows if r.id == "hooks.entry-is-the-recipe")
    assert row.fixed_by is FixedBy.OWNER
    assert "hooks.entry-is-the-recipe" not in apply.fixes(repo.root, repo.env, rows)
    assert apply.write_files(repo.root, repo.env, [row]) == frozenset()
    assert "entry: wrong" in (repo.root / ".pre-commit-config.yaml").read_text()


def test_a_clean_git_config_passes(repo: Repo) -> None:
    assert _git_config_row(repo)[0] is Verdict.PASSING


def test_a_stray_core_worktree_in_the_clone_config_fails_with_the_unset_command(repo: Repo, tmp_path: Path) -> None:
    repo.git("config", "--local", "core.worktree", str(tmp_path))
    verdict, evidence, fix = _git_config_row(repo)
    assert verdict is Verdict.FAILING
    assert "core.worktree" in evidence
    assert fix == "git config --unset core.worktree"


def test_core_bare_true_in_a_non_bare_clone_fails_with_the_fix(repo: Repo) -> None:
    repo.git("config", "--local", "core.bare", "true")
    verdict, evidence, fix = _git_config_row(repo)
    assert verdict is Verdict.FAILING
    assert "core.bare" in evidence
    assert fix == "git config core.bare false"


@pytest.mark.parametrize("configured,expected", [(None, 120), ("240.5", 240.5), ("1", 120)])
def test_git_timeout_reports_command_and_checkpoint(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, configured: str | None, expected: float
) -> None:
    repo.env.pop("BLUEPRINT_TIMEOUT", None)
    if configured is not None:
        repo.env["BLUEPRINT_TIMEOUT"] = configured

    cmd = "git"

    def slow_run(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
        argv = cast("list[str]", args[0]) if args else []
        if argv and argv[-1] == "remote":
            assert kwargs["timeout"] == expected
        raise subprocess.TimeoutExpired(cmd, expected)

    monkeypatch.setattr(subprocess, "run", slow_run)
    monkeypatch.setattr(subprocess, "Popen", popen_from_run(slow_run))
    result = run_audit(repo.root, concern="gate", env=repo.env)
    row = next(r for r in result.rows if r.id == "gate.git-remote")
    assert row.verdict is Verdict.NOT_CHECKED
    assert f"timed out after {expected:g}s running `git remote`" in row.evidence
    assert "BLUEPRINT_TIMEOUT" in row.evidence
    assert "not a git repository" not in row.evidence
    output = gate_report(result)
    assert "gate.git-remote" in output
    assert row.evidence in output


def test_non_repository_reports_missing_repository(tmp_path: Path) -> None:
    result = run_audit(tmp_path, concern="gate")
    row = next(r for r in result.rows if r.id == "gate.git-remote")
    assert row.verdict is Verdict.NOT_CHECKED
    assert row.evidence == "not a git repository"


def test_a_linked_worktree_on_a_feature_branch_reads_the_default_branch_from_the_main_checkout(repo: Repo, tmp_path: Path) -> None:
    repo.write("a", "x")
    repo.commit()
    repo.git("branch", "-m", "main", "master")
    linked = tmp_path / "linked"
    repo.git("worktree", "add", "-b", "feature", str(linked))
    verdict, evidence = _linked_verdict(repo, linked)
    assert verdict is Verdict.FAILING
    assert "master" in evidence
    assert "feature" not in evidence
