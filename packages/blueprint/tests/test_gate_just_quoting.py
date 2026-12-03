"""`gate.just-quoting`: `{{ param }}` outside quotes in a shell recipe body splits on spaces (shelf-zc4m.8)."""

from __future__ import annotations

import shutil
from typing import TYPE_CHECKING

import pytest
from blueprint import render
from blueprint.model import Context, Finding, Profile, Verdict
from blueprint.runner import judge_row

if TYPE_CHECKING:
    from blueprint.testing import Repo

ROW = "gate.just-quoting"
needs_just = pytest.mark.skipif(shutil.which("just") is None, reason="just is not installed")
pytestmark = needs_just


def _finding(repo: Repo) -> Finding:
    """The row's own function over the repo: no audit of the other rows, which is what made these files slow."""
    return judge_row(ROW, Context(repo.root, Profile("library", (), (), (), None), env=repo.env)).finding


def _row(repo: Repo, text: str) -> tuple[Verdict, str]:
    repo.write("justfile", text)
    row = _finding(repo)
    return row.verdict, f"{row.evidence} {row.remediation}"


def test_a_bare_parameter_fails_naming_recipe_and_parameter(repo: Repo) -> None:
    verdict, evidence = _row(repo, "lint scope:\n    ruff check --scope {{ scope }}\n")
    assert verdict is Verdict.FAILING
    assert "lint" in evidence
    assert "scope" in evidence


@pytest.mark.parametrize(
    "body",
    [
        'ruff --scope "{{ scope }}"',
        "ruff --scope '{{scope}}'",
        "ruff --scope {{ quote(scope) }}",
        "echo \"a {{ scope }} b\" && ruff 'it''s {{ scope }}'",
        'ruff --scope "it\'s" "{{ scope }}"',
        "ruff # {{ scope }} and a don't",
        'ruff --scope \\"x "{{ scope }}"',
    ],
)
def test_a_quoted_parameter_passes(repo: Repo, body: str) -> None:
    assert _row(repo, f"lint scope:\n    {body}\n")[0] is Verdict.PASSING


def test_a_variadic_parameter_is_a_list_and_passes(repo: Repo) -> None:
    assert _row(repo, "steps +names:\n    run {{ names }}\n")[0] is Verdict.PASSING
    assert _row(repo, "steps *names:\n    run {{ names }}\n")[0] is Verdict.PASSING


def test_a_parameter_whose_pattern_forbids_spaces_passes(repo: Repo) -> None:
    guarded = "[arg('scope', pattern='[a-z]+')]\nlint scope:\n    ruff --scope {{ scope }}\n"
    assert _row(repo, guarded)[0] is Verdict.PASSING


def test_a_pattern_that_allows_spaces_does_not_excuse(repo: Repo) -> None:
    loose = "[arg('scope', pattern='.*')]\nlint scope:\n    ruff --scope {{ scope }}\n"
    assert _row(repo, loose)[0] is Verdict.FAILING


def test_a_second_line_after_a_quoted_one_is_judged_on_its_own(repo: Repo) -> None:
    assert _row(repo, 'lint scope:\n    echo "{{ scope }}"\n    ruff {{ scope }}\n')[0] is Verdict.FAILING


def test_a_script_recipe_keeps_a_quote_open_across_lines_and_a_python_one_is_not_judged(repo: Repo) -> None:
    shell = '[script]\nlint scope:\n    echo "a\n    {{ scope }}"\n'
    assert _row(repo, shell)[0] is Verdict.PASSING
    python = "[script('python3')]\nlint scope:\n    print({{ scope }})\n"
    assert _row(repo, python)[0] is Verdict.PASSING
    bare = "[script]\nlint scope:\n    ruff {{ scope }}\n"
    assert _row(repo, bare)[0] is Verdict.FAILING


def test_a_justfile_variable_and_a_recipe_without_parameters_pass(repo: Repo) -> None:
    assert _row(repo, "dir := 'a b'\nlint:\n    ls {{ dir }}\n")[0] is Verdict.PASSING


def test_a_module_recipe_is_judged_as_folder_recipe(repo: Repo) -> None:
    repo.write("ui/mod.just", "lint scope:\n    ruff {{ scope }}\n")
    verdict, evidence = _row(repo, "mod ui\ncheck:\n    true\n")
    assert verdict is Verdict.FAILING
    assert "ui::lint" in evidence


def test_a_repo_with_no_gate_is_not_judged(repo: Repo) -> None:
    row = _finding(repo)
    assert row.verdict is not Verdict.FAILING


def test_the_rendered_parts_pass(repo: Repo) -> None:
    repo.write("justfile", "import '.config/blueprint/base.just'\n")
    render.write(repo.root)
    row = _finding(repo)
    assert row.verdict is Verdict.PASSING, row.evidence
