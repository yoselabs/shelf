"""`gate.just-fmt`: `just --fmt --check` over the root justfile, the rendered parts and each folder's `mod.just` (shelf-zc4m.12).

The renderer writes text `just --fmt` leaves alone: a diff on a rendered part is a renderer defect, on the repo's own file a hand edit.
"""

from __future__ import annotations

import shutil
from typing import TYPE_CHECKING

import pytest
from blueprint import render
from blueprint.model import Context, Finding, FixedBy, Profile, Verdict
from blueprint.runner import judge_row

if TYPE_CHECKING:
    from blueprint.testing import Repo

ROW = "gate.just-fmt"
CLEAN = "check:\n    true\n"
DIRTY = "check:\n  true\n\n\n\nother:\n    true\n"
needs_just = pytest.mark.skipif(shutil.which("just") is None, reason="just is not installed")
PACKAGE = '{"name":"ui","scripts":{"test":"vitest run --coverage"},"devDependencies":{"vitest":"1"}}'


def _finding(repo: Repo) -> Finding:
    """The row's own function over the repo: no audit of the other rows, which is what made these files slow."""
    return judge_row(ROW, Context(repo.root, Profile("library", (), (), (), None), env=repo.env)).finding


def _row(repo: Repo) -> tuple[Verdict, str]:
    row = _finding(repo)
    return row.verdict, f"{row.evidence} {row.remediation}"


@needs_just
def test_a_formatted_justfile_passes(repo: Repo) -> None:
    repo.write("justfile", CLEAN)
    assert _row(repo)[0] is Verdict.PASSING


@needs_just
def test_an_unformatted_justfile_fails_and_names_it_and_the_fix(repo: Repo) -> None:
    repo.write("justfile", DIRTY)
    verdict, text = _row(repo)
    assert verdict is Verdict.FAILING
    assert "justfile" in text
    assert "just --fmt" in text


@needs_just
def test_an_unformatted_module_file_fails_and_names_it(repo: Repo) -> None:
    repo.write("justfile", "mod ui\n" + CLEAN)
    repo.write("ui/mod.just", DIRTY)
    verdict, text = _row(repo)
    assert verdict is Verdict.FAILING
    assert "ui/mod.just" in text


@needs_just
def test_an_unformatted_rendered_part_fails(repo: Repo) -> None:
    repo.write("justfile", CLEAN)
    repo.write(".config/blueprint/extra.just", DIRTY)
    assert _row(repo)[0] is Verdict.FAILING


def test_a_repo_with_no_gate_is_not_judged(repo: Repo) -> None:
    assert _row(repo)[0] is not Verdict.FAILING


@needs_just
def test_every_part_the_renderer_writes_is_what_just_fmt_leaves_alone(repo: Repo) -> None:
    """Python, a node module below the root, and a flat node folder: each render passes the row."""
    repo.write("justfile", "import '.config/blueprint/base.just'\n")
    repo.write("pyproject.toml", '[project]\nname = "x"\nversion = "0"\n')
    repo.write("ui/package.json", PACKAGE)
    repo.write("ui/pnpm-lock.yaml", "")
    repo.write("ui/biome.json", "{}")
    repo.write("ui/mod.just", "import '../.config/blueprint/modules/ui.just'\n")
    render.write(repo.root)
    verdict, text = _row(repo)
    assert verdict is Verdict.PASSING, text


@needs_just
def test_own_files_only_are_fixed_by_one_runnable_line(repo: Repo) -> None:
    repo.write("justfile", "mod ui\n" + DIRTY)
    repo.write("ui/mod.just", DIRTY)
    row = _finding(repo)
    assert row.fixed_by is FixedBy.AUTO
    assert "\n" not in row.remediation
    assert row.remediation == "just --fmt --justfile justfile && just --fmt --justfile ui/mod.just"


@needs_just
def test_a_dirty_rendered_part_is_an_agent_fix_that_names_the_renderer(repo: Repo) -> None:
    repo.write("justfile", DIRTY)
    repo.write(".config/blueprint/extra.just", DIRTY)
    row = _finding(repo)
    assert row.fixed_by is FixedBy.AGENT
    assert ".config/blueprint/extra.just" in row.evidence
    assert "renderer" in row.remediation


@needs_just
def test_a_module_whose_file_is_not_called_mod_just_is_checked(repo: Repo) -> None:
    """`mod x 'tools/x.just'`, `mod y` (y.just) and `mod z 'dir'` (dir/mod.just): the dump names each file, not a filename guess."""
    repo.write("justfile", "mod x 'tools/x.just'\nmod y\nmod z 'zdir'\n" + CLEAN)
    repo.write("tools/x.just", DIRTY)
    repo.write("y.just", CLEAN)
    repo.write("zdir/mod.just", DIRTY)
    row = _finding(repo)
    assert row.verdict is Verdict.FAILING
    assert "tools/x.just" in row.evidence
    assert "zdir/mod.just" in row.evidence
    assert "y.just" not in row.evidence.replace("tools/x.just", "")


@needs_just
def test_formatted_modules_of_any_file_name_pass(repo: Repo) -> None:
    repo.write("justfile", "mod x 'tools/x.just'\n" + CLEAN)
    repo.write("tools/x.just", CLEAN)
    assert _row(repo)[0] is Verdict.PASSING
