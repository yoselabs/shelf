"""`stack.python-uv.bdd-rows-collected` (shelf-wvf6): every Examples row in a `.feature` file has a collected pytest-bdd test."""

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
    repo.write("pyproject.toml", '[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n')
    repo.write("uv.lock", "version = 1\n")
    # The repo's own interpreter stands in for `uv run --frozen python`: the test runs the real pytest and pytest-bdd of this suite.
    uv = repo.bin_dir / "uv"
    uv.write_text(f'#!/bin/sh\nshift 3\nexec {sys.executable} "$@"\n', encoding="utf-8")
    uv.chmod(0o755)
    return next(r for r in run_audit(repo.root, concern="stack", env=repo.env).rows if r.id == _ROW)


def test_every_row_collected_passes(repo: Repo) -> None:
    repo.write("tests/features/cuts.feature", _OUTLINE)
    repo.write("tests/test_cuts.py", _STEPS.format(paths='"features/cuts.feature"'))
    row = _row(repo)
    assert row.verdict is Verdict.PASSING, row.evidence
    assert "4" in row.evidence  # three Examples rows and one plain scenario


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


def test_the_expected_count_is_one_per_examples_row_and_one_per_plain_scenario() -> None:
    from blueprint.concerns.python.bdd_rows import expected  # noqa: PLC0415 -- the engine package imports every concern; this test needs one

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
