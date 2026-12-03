"""`[arg(pattern=...)]`: a bad value for an enumerated parameter fails at parse time, before the body runs (shelf-zc4m.5)."""

from __future__ import annotations

import shutil
import subprocess
from typing import TYPE_CHECKING

import pytest
from blueprint import render
from blueprint.model import Verdict
from blueprint.runner import run_audit

if TYPE_CHECKING:
    from blueprint.testing import Repo

ROW = "gate.just-arg"
needs_just = pytest.mark.skipif(shutil.which("just") is None, reason="just is not installed")
_BODY = '    [ "{{ scope }}" = all ] && echo whole\n'


def _row(repo: Repo) -> tuple[Verdict, str]:
    row = {r.id: r for r in run_audit(repo.root, concern="gate", env=repo.env).rows}[ROW]
    return row.verdict, f"{row.evidence} {row.remediation}"


@needs_just
def test_a_compared_parameter_with_no_pattern_fails_naming_recipe_and_parameter(repo: Repo) -> None:
    repo.write("justfile", f'check: (lint "all")\n\nlint scope="changed":\n{_BODY}')
    verdict, evidence = _row(repo)
    assert verdict is Verdict.FAILING
    assert "lint parameter scope" in evidence


@needs_just
def test_a_case_on_the_parameter_counts_as_a_comparison(repo: Repo) -> None:
    repo.write("justfile", 'check: (lint "all")\n\nlint scope="changed":\n    case "{{ scope }}" in all) echo;; esac\n')
    assert _row(repo)[0] is Verdict.FAILING


@needs_just
def test_the_same_recipe_with_a_pattern_passes(repo: Repo) -> None:
    repo.write("justfile", f"check: lint\n\n[arg('scope', pattern='changed|all')]\nlint scope=\"changed\":\n{_BODY}")
    assert _row(repo)[0] is Verdict.PASSING


@needs_just
def test_a_parameter_that_is_only_passed_on_needs_no_pattern(repo: Repo) -> None:
    repo.write("justfile", 'check: lint\n\nlint scope="changed":\n    echo {{ scope }}\n')
    assert _row(repo)[0] is Verdict.PASSING


@needs_just
def test_an_arg_naming_a_missing_parameter_is_never_a_pass(repo: Repo) -> None:
    repo.write("justfile", "check: lint\n\n[arg('nope', pattern='a')]\nlint scope=\"a\":\n    true\n")
    verdict, evidence = _row(repo)
    assert verdict is Verdict.NOT_CHECKED
    assert "nope" in evidence


def test_a_repo_with_no_gate_is_not_judged(repo: Repo) -> None:
    assert _row(repo)[0] is not Verdict.FAILING


@needs_just
def test_the_rendered_enumerated_parameters_carry_a_pattern_and_the_row_passes(repo: Repo) -> None:
    repo.write("justfile", "import '.config/blueprint/base.just'\n")
    repo.write("pyproject.toml", '[project]\nname = "x"\nversion = "0"\n')
    repo.write("uv.lock", "")
    render.write(repo.root)
    assert "[arg('scope', pattern='changed|all')]" in (repo.root / ".config/blueprint/python.just").read_text()
    assert _row(repo)[0] is Verdict.PASSING


@needs_just
def test_just_rejects_a_value_outside_the_pattern_and_accepts_one_inside(repo: Repo) -> None:
    repo.write("justfile", f"[arg('scope', pattern='changed|all')]\nlint scope=\"changed\":\n{_BODY}")
    bad = subprocess.run(["just", "lint", "everything"], cwd=repo.root, capture_output=True, text=True, check=False)
    assert bad.returncode != 0
    assert "does not match pattern" in bad.stderr
    assert subprocess.run(["just", "lint", "all"], cwd=repo.root, capture_output=True, text=True, check=False).returncode == 0
    assert subprocess.run(["just", "lint", "xalls"], cwd=repo.root, capture_output=True, text=True, check=False).returncode != 0


@needs_just
@pytest.mark.parametrize(
    "line",
    [
        '[[ "{{ scope }}" == all ]] && echo whole',
        '[[ all == "{{ scope }}" ]] && echo whole',
        '[ all = "{{ scope }}" ] && echo whole',
        'test "{{ scope }}" = all && echo whole',
        '[[ "{{ scope }}" =~ ^(all|changed)$ ]] && echo ok',
    ],
)
def test_every_form_of_comparing_a_parameter_to_a_word_counts(repo: Repo, line: str) -> None:
    repo.write("justfile", f'check: (lint "all")\n\nlint scope="changed":\n    {line}\n')
    assert _row(repo)[0] is Verdict.FAILING


@needs_just
def test_a_parameter_the_doc_lists_as_an_enum_needs_a_pattern(repo: Repo) -> None:
    repo.write("justfile", '# Lint: scope=changed|all.\nlint scope="changed":\n    echo {{ scope }}\n')
    verdict, evidence = _row(repo)
    assert verdict is Verdict.FAILING
    assert "lint parameter scope" in evidence
    assert "documented" in evidence


@needs_just
def test_a_documented_enum_with_its_pattern_passes(repo: Repo) -> None:
    repo.write(
        "justfile", "# Lint: scope=changed|all.\n[arg('scope', pattern='changed|all')]\nlint scope=\"changed\":\n    echo {{ scope }}\n"
    )
    assert _row(repo)[0] is Verdict.PASSING
