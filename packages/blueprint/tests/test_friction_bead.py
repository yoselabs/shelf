"""`blueprint relay --row ID`: a failed row as ready-to-file bead text (shelf-nbmm.12)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint.__main__ import main
from blueprint.runner import run

if TYPE_CHECKING:
    import pytest
    from blueprint.testing import Repo


def _first_bad_row(repo: Repo) -> str:
    return next(r.id for r in run(repo.root).rows if r.verdict.is_bad)


def test_a_failed_row_prints_bead_text_with_consumer_version_set_and_evidence(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    row = next(r for r in run(repo.root).rows if r.verdict.is_bad)
    code = main(["relay", "--repo", str(repo.root), "--row", row.id])
    out = capsys.readouterr().out
    assert code == 0
    assert out.startswith(f"title: blueprint friction: {row.id} ({repo.root.name})")
    assert f"bd search {row.id}" in out
    assert f"row {row.key}" in out
    assert "checkpoint set " in out
    assert f"statement: {row.statement}" in out
    assert "minimal reproduction: <fill in" in out


def test_the_row_flag_needs_no_survey_and_files_nothing(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    before = sorted(p.relative_to(repo.root).as_posix() for p in repo.root.rglob("*") if p.is_file())
    code = main(["relay", "--repo", str(repo.root), "--row", _first_bad_row(repo)])
    capsys.readouterr()
    after = sorted(p.relative_to(repo.root).as_posix() for p in repo.root.rglob("*") if p.is_file())
    assert code == 0
    assert before == after


def test_an_unknown_row_is_refused_and_names_the_listing(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    code = main(["relay", "--repo", str(repo.root), "--row", "no.such-row"])
    assert code == 1
    assert "blueprint --list" in capsys.readouterr().out
