"""`gate.one-test-run` (shelf-nbmm.91, fda-docs-agent item 30): a second pytest under `check-extra` runs the suite twice."""

from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint.model import Verdict
from blueprint.runner import run

if TYPE_CHECKING:
    from blueprint.runner import Row
    from blueprint.testing import Repo

_ROW = "gate.one-test-run"
_IMPORTS = "import '.config/blueprint/base.just'\nimport '.config/blueprint/python.just'\n"


def _row(repo: Repo, justfile: str) -> Row:
    repo.write(".config/blueprint/base.just", "check: test lint check-extra\n    true\n\n[private]\ncheck-extra:\n    @:\n")
    repo.write(".config/blueprint/python.just", "test:\n    uv run blueprint gate test\n\nlint:\n    true\n")
    repo.write("justfile", "set allow-duplicate-recipes\n" + _IMPORTS + justfile)
    return {r.id: r for r in run(repo.root, concern="gate", env=repo.env).rows}[_ROW]


def test_a_second_pytest_under_check_extra_fails_naming_the_recipe_and_the_fix(repo: Repo) -> None:
    row = _row(repo, "check-extra: python-tests\n\npython-tests:\n    uv run pytest --cov --cov-fail-under=75\n")
    assert row.verdict is Verdict.FAILING
    assert "python-tests" in row.evidence
    assert "[tool.blueprint.test] floor" in row.remediation


def test_a_coverage_run_under_check_extra_is_a_second_run_too(repo: Repo) -> None:
    row = _row(repo, "check-extra:\n    uv run coverage run -m pytest\n")
    assert row.verdict is Verdict.FAILING


def test_check_extra_without_a_test_run_passes(repo: Repo) -> None:
    assert _row(repo, "check-extra:\n    ./scripts/verify-docs.sh\n").verdict is Verdict.PASSING


def test_a_message_that_names_pytest_runs_nothing(repo: Repo) -> None:
    assert _row(repo, 'check-extra:\n    echo "pytest runs in the test step"\n').verdict is Verdict.PASSING


def test_a_justfile_with_no_rendered_test_step_has_no_duplicate(repo: Repo) -> None:
    repo.write("justfile", "check: check-extra\n    true\ncheck-extra:\n    uv run pytest\n")
    rows = {r.id: r for r in run(repo.root, concern="gate", env=repo.env).rows}
    assert rows[_ROW].verdict is Verdict.NOT_APPLICABLE
