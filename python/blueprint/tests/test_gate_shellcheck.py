from __future__ import annotations

import shutil
import subprocess
from datetime import date
from typing import TYPE_CHECKING

import pytest
from blueprint.model import Context, Finding, Profile, Verdict
from blueprint.runner import judge_row

from blueprint import apply, floor_adoption, gate_graph

if TYPE_CHECKING:
    from blueprint.testing import Repo

ROW = "gate.just-shellcheck"
SETTING = gate_graph.SCRIPT_INTERPRETER
needs_just = pytest.mark.skipif(shutil.which("just") is None, reason="just is not installed")
_WORKS = (
    shutil.which("shellcheck") is not None and subprocess.run(["shellcheck", "--version"], capture_output=True, check=False).returncode == 0
)
needs_shellcheck = pytest.mark.skipif(not _WORKS, reason="shellcheck is not installed")
_UNQUOTED = 'name="a b"\ntouch $name\n'


def _finding(repo: Repo, env: dict[str, str]) -> Finding:
    return judge_row(ROW, Context(repo.root, Profile("library", (), (), (), None), env=env)).finding


def _row(repo: Repo) -> tuple[Verdict, str]:
    row = _finding(repo, repo.env)
    return row.verdict, f"{row.evidence} {row.remediation}"


def _shebang(body: str) -> str:
    return "check: lint\n\nlint:\n    #!/usr/bin/env bash\n" + "".join(f"    {line}\n" for line in body.splitlines())


def _script(body: str) -> str:
    return f"{SETTING}\n\ncheck: lint\n\n[script]\nlint:\n" + "".join(f"    {line}\n" for line in body.splitlines())


@needs_just
@needs_shellcheck
def test_an_unquoted_variable_in_a_shebang_body_fails_naming_recipe_and_code(repo: Repo) -> None:
    repo.write("justfile", _shebang(_UNQUOTED))
    verdict, evidence = _row(repo)
    assert verdict is Verdict.FAILING
    assert "lint" in evidence
    assert "SC2086" in evidence


@needs_just
@needs_shellcheck
def test_an_unquoted_variable_in_a_script_body_fails(repo: Repo) -> None:
    repo.write("justfile", _script(_UNQUOTED))
    verdict, evidence = _row(repo)
    assert verdict is Verdict.FAILING
    assert "SC2086" in evidence


@needs_just
@needs_shellcheck
def test_a_clean_body_passes(repo: Repo) -> None:
    repo.write("justfile", _script('name="a b"\ntouch "$name"\n'))
    assert _row(repo)[0] is Verdict.PASSING


@needs_just
@needs_shellcheck
def test_interpolations_in_a_path_and_a_flag_raise_no_finding(repo: Repo) -> None:
    body = 'dir="{{ invocation_directory() }}/out"\nmkdir -p "$dir"\nuv run tool --scope {{ scope }} --dir {{ justfile_directory() }}/x\n'
    repo.write(
        "justfile",
        f'{SETTING}\n\ncheck: (lint "all")\n\n[script]\nlint scope="all":\n' + "".join(f"    {line}\n" for line in body.splitlines()),
    )
    assert _row(repo)[0] is Verdict.PASSING


@needs_just
@needs_shellcheck
def test_a_python_script_body_is_not_shellchecked(repo: Repo) -> None:
    repo.write("justfile", "check: lint\n\n[script('python3')]\nlint:\n    print('$x is fine here')\n")
    assert _row(repo)[0] is Verdict.PASSING


@needs_just
def test_without_shellcheck_the_row_is_not_checked(repo: Repo) -> None:
    repo.write("justfile", _shebang(_UNQUOTED))
    path = ":".join(p for p in repo.env["PATH"].split(":") if not (shutil.which("shellcheck", path=p)))
    env = {**repo.env, "PATH": path}
    row = _finding(repo, env)
    assert row.verdict is Verdict.NOT_CHECKED
    assert "shellcheck" in row.evidence


def test_a_repo_with_no_gate_is_not_judged(repo: Repo) -> None:
    assert _row(repo)[0] is not Verdict.FAILING


@needs_just
def test_shellcheck_options_cannot_weaken_recipe_checks(repo: Repo) -> None:
    repo.write("justfile", _script("echo ok\n"))
    row = _finding(repo, {**repo.env, "SHELLCHECK_OPTS": "--severity=error"})
    assert row.verdict is Verdict.FAILING
    assert "SHELLCHECK_OPTS" in row.evidence


@needs_just
@needs_shellcheck
def test_a_loop_over_a_variadic_parameter_is_not_a_single_iteration_loop(repo: Repo) -> None:
    repo.write("justfile", 'check: lint\n\nlint *names:\n    #!/usr/bin/env bash\n    for w in {{ names }}; do echo "$w"; done\n')
    verdict, evidence = _row(repo)
    assert verdict is Verdict.PASSING, evidence


@needs_just
@needs_shellcheck
@pytest.mark.parametrize("prefix", ["", "@", "-", "@-", "-@"])
def test_line_recipes_lint_each_shell_command(repo: Repo, prefix: str) -> None:
    repo.write("justfile", f"check: lint\n\nlint:\n    {prefix}echo $unknown\n")
    verdict, evidence = _row(repo)
    assert verdict is Verdict.FAILING
    assert "SC2086" in evidence
    assert "lint:1" in evidence


@needs_just
@needs_shellcheck
@pytest.mark.parametrize(
    "body",
    [
        'echo "{{ value }}"\n@-echo finished',
        'name=value\necho "$name"',
        "echo ok " + chr(92) + "\n    && echo finished",
        'for name in {{ value }}; do echo "$name"; done',
    ],
)
def test_line_recipe_shells_do_not_share_state_or_just_syntax(repo: Repo, body: str) -> None:
    repo.write("justfile", 'value := "one two"\ncheck: lint\n\nlint:\n' + "".join(f"    {line}\n" for line in body.splitlines()))
    verdict, evidence = _row(repo)
    if body.startswith("name="):
        assert verdict is Verdict.FAILING
        assert "SC2034" in evidence
    else:
        assert verdict is Verdict.PASSING, evidence


@needs_just
@needs_shellcheck
def test_apply_freezes_historical_line_findings_once_and_new_findings_fail(repo: Repo) -> None:
    repo.write("justfile", "check: lint\n\nlint:\n    echo $unknown\n")
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
    accepted = apply.apply(repo.root, ROW, yes=True, env=repo.env)
    assert accepted.applied, accepted.message
    assert _row(repo)[0] is Verdict.PASSING
    repo.write("justfile", "check: lint\n\nlint:\n    echo $unknown\n    echo $another\n")
    assert _row(repo)[0] is Verdict.FAILING
    apply.apply(repo.root, ROW, yes=True, env=repo.env)
    assert _row(repo)[0] is Verdict.FAILING


@needs_just
@needs_shellcheck
@pytest.mark.parametrize("absolute", [False, True])
def test_line_recipes_use_the_declared_shell(repo: Repo, *, absolute: bool) -> None:
    shell = shutil.which("bash") if absolute else "bash"
    if shell is None:
        pytest.skip("bash is not installed")
    repo.write("justfile", f'set shell := ["{shell}", "-c"]\ncheck: lint\nlint:\n    [[ -n "$PATH" ]]\n')
    verdict, evidence = _row(repo)
    assert verdict is Verdict.PASSING, evidence


@needs_just
@needs_shellcheck
def test_floor_upgrade_freezes_before_new_line_findings_and_never_freezes_scripts(repo: Repo) -> None:
    repo.write("justfile", "check: lint\nlint:\n    echo $unknown\n")
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
    assert floor_adoption.remove_unused(repo.root, date(2026, 12, 30), repo.env) == ""
    assert _row(repo)[0] is Verdict.PASSING
    repo.write("justfile", "check: lint\nlint:\n    #!/bin/sh\n    echo $unknown\n")
    floor_adoption.freeze_recipes(repo.root, repo.env)
    verdict, evidence = _row(repo)
    assert verdict is Verdict.FAILING
    assert "SC2086" in evidence


@needs_just
@needs_shellcheck
def test_a_clean_upgrade_records_zero_and_later_findings_cannot_be_adopted(repo: Repo) -> None:
    repo.write("justfile", "check: lint\nlint:\n    echo ok\n")
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
    assert floor_adoption.freeze_recipes(repo.root, repo.env)
    repo.write("justfile", "check: lint\nlint:\n    echo $unknown\n")
    floor_adoption.freeze_recipes(repo.root, repo.env)
    assert _row(repo)[0] is Verdict.FAILING
