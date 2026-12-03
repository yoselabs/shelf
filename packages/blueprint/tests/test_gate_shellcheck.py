"""shellcheck over recipe bodies: the `scripts` step lints `*.sh` files, never a shebang or `[script]` body (shelf-zc4m.9)."""

from __future__ import annotations

import shutil
import subprocess
from typing import TYPE_CHECKING

import pytest
from blueprint import gate_graph
from blueprint.model import Context, Finding, Profile, Verdict
from blueprint.runner import judge_row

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
    """The row's own function over the repo: no audit of the other rows."""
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
@needs_shellcheck
def test_a_loop_over_a_variadic_parameter_is_not_a_single_iteration_loop(repo: Repo) -> None:
    """a2kay's `eval` recipe (2026-12-04): `for w in {{ names }}` read `for w in placeholder`, SC2043 the placeholder's doing."""
    repo.write("justfile", 'check: lint\n\nlint *names:\n    #!/usr/bin/env bash\n    for w in {{ names }}; do echo "$w"; done\n')
    verdict, evidence = _row(repo)
    assert verdict is Verdict.PASSING, evidence
