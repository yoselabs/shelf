"""The `workflows` gate step: rendered only when `.github/workflows/` holds a workflow; actionlint and a pinned-SHA check on every `uses:`.

The shelf has no CI (ADR 0027), so the step is for a consumer that does: a workflow that deploys is as much code as the code it deploys.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from typing import TYPE_CHECKING

import pytest
from blueprint import render, workflow_pins
from blueprint.model import Verdict
from blueprint.runner import run

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.testing import Repo

SHA = "a" * 40
PINNED = f"jobs:\n  b:\n    steps:\n      - uses: actions/checkout@{SHA} # v4.2.2\n      - run: echo hi\n"
UNPINNED = "jobs:\n  b:\n    steps:\n      - uses: actions/checkout@v4\n      - run: echo hi\n"
needs_just = pytest.mark.skipif(shutil.which("just") is None, reason="just is not installed")


def _steps(repo: Repo) -> list[str]:
    base = render.parts(repo.root)[".config/blueprint/base.just"]
    line = next(line for line in base.splitlines() if line.startswith("check:"))
    return re.findall(r'"([\w-]+)"', line.split("(steps ", 1)[1].split(")", 1)[0])


def _pins(repo: Path, text: str, name: str = "ci.yml") -> tuple[int, str]:
    (repo / ".github/workflows").mkdir(parents=True, exist_ok=True)
    (repo / ".github/workflows" / name).write_text(text, encoding="utf-8")
    problems = workflow_pins.problems(repo)
    return len(problems), "\n".join(problems)


@pytest.mark.parametrize(
    ("uses", "ok"),
    [
        (f"actions/checkout@{SHA}", True),
        ("actions/checkout@v4", False),
        ("actions/checkout@main", False),
        ("actions/checkout", False),
        (f"org/repo/.github/workflows/build.yml@{SHA}", True),
        ("org/repo/.github/workflows/build.yml@v2", False),
        ("./.github/actions/setup", True),
        (f"docker://alpine@sha256:{'b' * 64}", True),
        ("docker://alpine:3.20", False),
        (f"'actions/checkout@{SHA}'", True),
        ('"actions/checkout@v4"', False),
    ],
)
def test_a_uses_is_pinned_only_by_a_full_commit_sha_or_a_digest_or_a_local_path(tmp_path: Path, uses: str, ok: bool) -> None:
    found, text = _pins(tmp_path, f"jobs:\n  b:\n    steps:\n      - uses: {uses}\n")
    assert (found == 0) is ok, text


def test_an_unpinned_uses_is_named_with_its_file_and_line(tmp_path: Path) -> None:
    found, text = _pins(tmp_path, UNPINNED)
    assert found == 1
    assert ".github/workflows/ci.yml:4" in text
    assert "actions/checkout@v4" in text


def test_a_commented_out_uses_and_a_run_script_mentioning_one_are_not_read(tmp_path: Path) -> None:
    body = "jobs:\n  b:\n    steps:\n      # - uses: actions/checkout@v4\n      - run: echo 'uses: x/y@v1'\n"
    assert _pins(tmp_path, body)[0] == 0


def test_a_yaml_workflow_is_read_as_well_as_a_yml_one(tmp_path: Path) -> None:
    assert _pins(tmp_path, UNPINNED, "release.yaml")[0] == 1


def test_a_repo_with_no_workflows_has_nothing_to_pin(tmp_path: Path) -> None:
    assert workflow_pins.problems(tmp_path) == []
    assert workflow_pins.main(["--repo", str(tmp_path)]) == 0


def test_main_exits_one_on_an_unpinned_uses_and_names_it(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _pins(tmp_path, UNPINNED)
    assert workflow_pins.main(["--repo", str(tmp_path)]) == 1
    assert "workflow-pins: .github/workflows/ci.yml:4" in capsys.readouterr().err


def test_a_repo_with_no_workflow_renders_no_workflows_step(repo: Repo) -> None:
    repo.write("README.md", "x\n")
    repo.commit()
    assert ".config/blueprint/workflows.just" not in render.parts(repo.root)
    assert "workflows" not in _steps(repo)
    repo.write(".github/workflows/.keep", "")  # a folder with no workflow file is no workflow
    assert "workflows" not in _steps(repo)


def test_a_workflow_renders_the_step_with_actionlint_and_the_pin_check_and_its_inputs(repo: Repo) -> None:
    repo.write(".github/workflows/ci.yml", PINNED)
    repo.commit()
    parts = render.parts(repo.root)
    just = parts[".config/blueprint/workflows.just"]
    assert "workflows" in _steps(repo)
    assert "command -v actionlint" in just
    assert "uv run python -I -m blueprint.workflow_pins" in just
    assert ".github/workflows/*" in parts[".config/blueprint/step-inputs.toml"]


def _fake_tools(repo: Repo) -> None:
    repo.fake_tool(repo.bin_dir / "actionlint", "")
    uv = repo.bin_dir / "uv"
    uv.write_text(f'#!/bin/sh\nshift 2\nexec {sys.executable} "$@"\n', encoding="utf-8")  # `uv run python ARGS`
    uv.chmod(0o755)


def _just_workflows(repo: Repo) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["just", "workflows"], cwd=repo.root, env=repo.env, capture_output=True, text=True, check=False)


@needs_just
def test_a_consumer_with_an_unpinned_uses_fails_its_gate_and_passes_when_pinned(repo: Repo) -> None:
    _fake_tools(repo)
    repo.write(".github/workflows/ci.yml", UNPINNED)
    repo.commit()
    render.write(repo.root)
    failed = _just_workflows(repo)
    assert failed.returncode == 1
    assert "actions/checkout@v4" in failed.stderr
    repo.write(".github/workflows/ci.yml", PINNED)
    passed = _just_workflows(repo)
    assert passed.returncode == 0, passed.stderr


@needs_just
def test_a_missing_actionlint_is_exit_two_naming_it(repo: Repo) -> None:
    repo.write(".github/workflows/ci.yml", PINNED)
    repo.commit()
    render.write(repo.root)
    (repo.bin_dir / "actionlint").unlink(missing_ok=True)
    # A PATH with no actionlint on it and only the tools the recipe runs on: linked into a folder of their own, so the test holds
    # on a host that keeps them anywhere (/usr/bin on a Mac, a Nix profile on NixOS) and one that keeps actionlint beside them.
    tools = repo.bin_dir.parent / "no-actionlint"
    tools.mkdir()
    for name in ("bash", "git", "sh", "env"):
        found = shutil.which(name)
        assert found, f"no {name} on PATH: this test needs it"
        (tools / name).symlink_to(found)
    env = {**repo.env, "PATH": f"{repo.bin_dir}{os.pathsep}{tools}"}
    done = subprocess.run([str(shutil.which("just")), "workflows"], cwd=repo.root, env=env, capture_output=True, text=True, check=False)
    assert done.returncode == 2
    assert "actionlint is not installed" in done.stderr


def _row(repo: Repo) -> tuple[Verdict, str]:
    repo.commit()
    rows = run(repo.root, concern="workflows", env=repo.env).rows
    assert [r.id for r in rows] == ["workflows.lint"]
    return rows[0].verdict, rows[0].evidence


def test_the_row_is_not_applicable_without_a_workflow(repo: Repo) -> None:
    repo.write("README.md", "x\n")
    assert _row(repo)[0] is Verdict.NOT_APPLICABLE


def test_the_row_fails_when_actionlint_is_not_pinned_in_mise(repo: Repo) -> None:
    repo.write(".github/workflows/ci.yml", PINNED)
    verdict, evidence = _row(repo)
    assert verdict is Verdict.FAILING
    assert "actionlint" in evidence
    assert "mise.toml" in evidence


def test_the_row_fails_when_the_gate_does_not_run_both_checks_and_passes_when_it_does(repo: Repo) -> None:
    repo.write(".github/workflows/ci.yml", PINNED)
    repo.write(".config/mise.toml", '[tools]\nactionlint = "1.7.12"\n')
    repo.write("justfile", "check:\n    echo hi\n")
    verdict, evidence = _row(repo)
    assert verdict is Verdict.FAILING
    assert "actionlint" in evidence
    assert "workflow_pins" in evidence
    render.write(repo.root)
    verdict, evidence = _row(repo)
    assert verdict is Verdict.PASSING, evidence
