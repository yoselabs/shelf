from __future__ import annotations

import sys
from typing import TYPE_CHECKING

from blueprint.model import Verdict
from blueprint.runner import run_audit

if TYPE_CHECKING:
    from blueprint.testing import Repo

_ROW = "stack.python-uv.bdd-rows-collected"
_OUTLINE = """\
Feature: cuts

  Scenario Outline: cut <colour>
    Given a thing <colour>

    Examples:
      | colour |
      | red    |
      | blue   |
      | red    |

  Scenario: plain
    Given a thing plain
"""
_STEPS = """\
from pytest_bdd import given, parsers, scenarios

scenarios({paths})


@given(parsers.parse("a thing {{c}}"))
def _(c):
    pass
"""


def _row(repo: Repo):
    repo.env["PYTEST_PLUGINS"] += ",pytest_bdd.plugin"
    repo.write("pyproject.toml", '[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n')
    repo.write("uv.lock", "version = 1\n")
    uv = repo.bin_dir / "uv"
    uv.write_text(f'#!/bin/sh\nshift 3\nexec {sys.executable} "$@"\n', encoding="utf-8")
    uv.chmod(0o755)
    return next(r for r in run_audit(repo.root, concern="stack", env=repo.env).rows if r.id == _ROW)


def test_every_row_collected_passes(repo: Repo) -> None:
    repo.write("tests/features/cuts.feature", _OUTLINE)
    repo.write("tests/test_cuts.py", _STEPS.format(paths='"features/cuts.feature"'))
    row = _row(repo)
    assert row.verdict is Verdict.PASSING, row.evidence
    assert "4" in row.evidence


def test_a_feature_no_test_module_binds_fails_naming_its_rows(repo: Repo) -> None:
    repo.write("tests/features/cuts.feature", _OUTLINE)
    repo.write("tests/features/orphan.feature", _OUTLINE.replace("cuts", "orphans"))
    repo.write("tests/test_cuts.py", _STEPS.format(paths='"features/cuts.feature"'))
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert "orphan.feature" in row.evidence
    assert "cuts.feature" not in row.evidence


def test_a_repo_without_feature_files_is_not_applicable(repo: Repo) -> None:
    repo.write("tests/test_plain.py", "def test_x():\n    pass\n")
    assert _row(repo).verdict is Verdict.NOT_APPLICABLE


def test_a_collection_error_is_not_checked_not_a_pass(repo: Repo) -> None:
    repo.write("tests/features/cuts.feature", _OUTLINE)
    repo.write("tests/test_cuts.py", "import no_such_module_anywhere\n")
    assert _row(repo).verdict is Verdict.NOT_CHECKED


def test_a_scenario_inspection_error_cannot_hide_behind_other_collected_rows(repo: Repo) -> None:
    repo.write("tests/features/cuts.feature", _OUTLINE)
    repo.write("tests/test_cuts.py", _STEPS.format(paths='"features/cuts.feature"') + "\n\ndef test_plain():\n    pass\n")
    repo.write(
        "tests/conftest.py",
        """import pytest

@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(items):
    for item in items:
        if item.name == "test_plain":
            item.obj.__scenario__ = object()
""",
    )
    row = _row(repo)
    assert row.verdict is Verdict.NOT_CHECKED
    assert "collect" in row.evidence


def test_the_expected_count_is_one_per_examples_row_and_one_per_plain_scenario() -> None:
    from blueprint.concerns.python.bdd_rows import expected  # noqa: PLC0415

    text = (
        _OUTLINE
        + '''
  Scenario Outline: doc
    Given the doc:
      """
      | not | a row |
      """

    Examples: first
      | v |
      | 1 |

    Examples: second
      | v |
      | 2 |
      | 3 |
'''
    )
    assert dict(expected(text)) == {"cut <colour>": 3, "plain": 1, "doc": 3}
