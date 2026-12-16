"""The command rows: `gate.one-command`, `gate.no-ci` and `gate.ci`."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from blueprint.model import FixedBy, Verdict
from blueprint.report import gate as gate_report
from blueprint.report import markdown as markdown_report
from blueprint.runner import run

if TYPE_CHECKING:
    from blueprint.testing import Repo
from packages.blueprint.tests.gate_support import verdict_of


def test_one_command_passes_when_check_resolves(repo: Repo) -> None:
    repo.write("justfile", "check: lint\nlint:\n\ttrue\n")
    assert verdict_of(repo, "gate.one-command")[0] is Verdict.PASSING


def test_one_command_is_not_set_up_without_a_makefile(repo: Repo) -> None:
    assert verdict_of(repo, "gate.one-command")[0] is Verdict.NOT_SET_UP


def test_one_command_fails_when_check_names_a_missing_target(repo: Repo) -> None:
    repo.write("justfile", "check: lint preset\nlint:\n\ttrue\n")
    verdict, evidence = verdict_of(repo, "gate.one-command")
    assert verdict is Verdict.FAILING
    assert "preset" in evidence


def test_no_ci_passes_in_a_repo_without_github_actions(repo: Repo) -> None:
    repo.write(".github/dependabot.yml", "version: 2\n")
    repo.write(".github/CODEOWNERS", "* @owner\n")
    assert verdict_of(repo, "gate.no-ci")[0] is Verdict.PASSING


@pytest.mark.parametrize(
    "path",
    [
        ".github/workflows/check.yml",
        ".github/workflows/release.yaml",
        ".github/actions/setup/action.yml",
        ".github/actions/setup/action.yaml",
    ],
)
def test_no_ci_fails_on_github_actions_config(repo: Repo, path: str) -> None:
    repo.write(path, "on: [push]\n")
    repo.write(".github/workflows/ignored.txt", "not a workflow\n")
    verdict, evidence = verdict_of(repo, "gate.no-ci")
    assert verdict is Verdict.FAILING
    assert path in evidence
    assert "ignored.txt" not in evidence


def test_no_ci_is_excused_per_workflow_by_a_justified_override(repo: Repo) -> None:
    repo.write(".github/workflows/deploy.yml", "on: [push]\n")
    repo.write(".github/workflows/lint.yml", "on: [push]\n")
    repo.write(
        ".config/blueprint.toml",
        '[[override]]\nid = "gate.no-ci"\nscope = ".github/workflows/deploy.yml"\nreason = "deploys the stack"\nexpires = 2099-01-01\n',
    )
    verdict, evidence = verdict_of(repo, "gate.no-ci")
    assert verdict is Verdict.FAILING
    assert "lint.yml" in evidence
    assert "deploy.yml" not in evidence
    (repo.root / ".github/workflows/lint.yml").unlink()
    assert verdict_of(repo, "gate.no-ci")[0] is Verdict.PASSING


def test_no_ci_remediation_deletes_and_never_silently_keeps_a_non_ci_duty(repo: Repo) -> None:
    repo.write(".github/workflows/publish.yml", "on: [push]\n")
    row = {r.id: r for r in run(repo.root, concern="gate", env=repo.env).rows}["gate.no-ci"]
    assert "delete" in row.remediation
    assert "local command" in row.remediation
    assert "owner decision" in row.remediation
    assert row.fixed_by is FixedBy.OWNER


def test_the_brief_form_clips_long_evidence_and_points_to_the_full_report(repo: Repo) -> None:
    for n in range(6):  # the evidence lists every file: six long names pass 200 characters
        repo.write(f".github/workflows/{'x' * 60}{n}.yml", "on: [push]\n")
    result = run(repo.root, concern="gate", env=repo.env)
    brief = gate_report(result)
    line = next(ln for ln in brief.splitlines() if "gate.no-ci" in ln)
    assert "…" in line
    assert "x" * 60 + "5" not in brief
    assert "cut text: `blueprint check`" in brief
    assert "x" * 60 + "5" in markdown_report(result)


def test_a_leftover_override_of_a_removed_ci_checkpoint_is_a_notice_not_a_failure(repo: Repo) -> None:
    repo.write(".config/blueprint.toml", '[[override]]\nid = "gate.ci"\nreason = "no CI here"\nexpires = 2099-01-01\n')
    result = run(repo.root, env=repo.env)
    assert any("`gate.ci` names no checkpoint" in n for n in result.notices)
    assert not any("gate.ci" in p for p in result.problems)


def test_a_copied_gate_script_the_shelf_now_ships_as_a_package_is_flagged(repo: Repo) -> None:
    repo.write("justfile", "check:\n\ttrue\n")
    repo.write("tools/gate_state.py", "# a2kay's copy\n")
    repo.write("scripts/changed.py", "")
    repo.write("tools/check_images.py", "")  # the repo's own, not a retired shelf script
    verdict, evidence = verdict_of(repo, "gate.superseded-scripts")
    assert verdict is Verdict.FAILING
    assert "tools/gate_state.py" in evidence
    assert "gate_runner" in evidence
    assert "scripts/changed.py" in evidence
    assert "check_images" not in evidence


def test_a_repo_with_none_of_the_retired_scripts_passes(repo: Repo) -> None:
    repo.write("justfile", "check:\n\ttrue\n")
    repo.write("tools/check_images.py", "")
    assert verdict_of(repo, "gate.superseded-scripts")[0] is Verdict.PASSING


def test_a_retired_script_kept_on_purpose_is_excused_by_a_scoped_override(repo: Repo) -> None:
    repo.write("justfile", "check:\n\ttrue\n")
    repo.write("tools/gate_state.py", "")
    repo.write(
        ".config/blueprint.toml",
        '[[override]]\nid = "gate.superseded-scripts"\nscope = "tools/gate_state.py"\nreason = "x"\nexpires = 2099-01-01\n',
    )
    assert verdict_of(repo, "gate.superseded-scripts")[0] is Verdict.PASSING
