"""`set minimum-version`: an older just says "needs 1.58" instead of a parse error that names nothing (shelf-zc4m.3).

The blueprint renders the setting into `base.just`; `gate.just-minimum-version` fails a gate whose just text lacks it.
"""

from __future__ import annotations

import shutil
import subprocess
from typing import TYPE_CHECKING

import pytest
from blueprint import gate_graph, render
from blueprint.model import Verdict
from blueprint.runner import run_audit

if TYPE_CHECKING:
    from blueprint.testing import Repo

ROW = "gate.just-minimum-version"
BASE = ".config/blueprint/base.just"
SETTING = f"set minimum-version := '{gate_graph.MINIMUM_JUST}'"
needs_just = pytest.mark.skipif(shutil.which("just") is None, reason="just is not installed")


def _row(repo: Repo) -> tuple[Verdict, str]:
    """The verdict and what a reader sees: the evidence and the fix."""
    row = {r.id: r for r in run_audit(repo.root, concern="gate", env=repo.env).rows}[ROW]
    return row.verdict, f"{row.evidence} {row.remediation}"


def test_a_gate_that_declares_the_minimum_version_passes(repo: Repo) -> None:
    repo.write("justfile", f"{SETTING}\ncheck:\n    true\n")
    verdict, evidence = _row(repo)
    assert verdict is Verdict.PASSING
    assert gate_graph.MINIMUM_JUST in evidence


def test_the_setting_in_an_imported_part_counts(repo: Repo) -> None:
    repo.write("justfile", "import 'base.just'\n")
    repo.write("base.just", f"{SETTING}\ncheck:\n    true\n")
    assert _row(repo)[0] is Verdict.PASSING


def test_a_gate_without_it_fails_and_names_the_line_to_add(repo: Repo) -> None:
    repo.write("justfile", "check:\n    true\n")
    verdict, evidence = _row(repo)
    assert verdict is Verdict.FAILING
    assert SETTING in evidence


def test_a_commented_setting_is_not_a_declaration(repo: Repo) -> None:
    repo.write("justfile", f"# {SETTING}\ncheck:\n    true\n")
    assert _row(repo)[0] is Verdict.FAILING


def test_a_repo_with_no_gate_is_not_judged(repo: Repo) -> None:
    assert _row(repo)[0] is not Verdict.FAILING


def test_the_rendered_base_declares_the_minimum_version(repo: Repo) -> None:
    repo.write("justfile", "check:\n    true\n")
    assert SETTING in render.parts(repo.root)[BASE]


def test_a_repo_that_declares_its_own_keeps_it_and_the_render_adds_none(repo: Repo) -> None:
    repo.write("justfile", "set minimum-version := '1.50.0'\nimport '.config/blueprint/base.just'\n")
    assert "set minimum-version" not in render.parts(repo.root)[BASE]


@needs_just
def test_the_rendered_gate_is_valid_just_with_the_setting_and_without_a_second_one(repo: Repo) -> None:
    repo.write("justfile", "import '.config/blueprint/base.just'\n")
    render.write(repo.root)
    done = subprocess.run(["just", "--dry-run", "check"], cwd=repo.root, capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
    repo.write("justfile", "set minimum-version := '1.50.0'\nimport '.config/blueprint/base.just'\n")
    render.write(repo.root)
    done = subprocess.run(["just", "--dry-run", "check"], cwd=repo.root, capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr


def test_the_row_is_passing_on_what_the_render_wrote(repo: Repo) -> None:
    repo.write("justfile", "import '.config/blueprint/base.just'\n")
    render.write(repo.root)
    assert _row(repo)[0] is Verdict.PASSING
