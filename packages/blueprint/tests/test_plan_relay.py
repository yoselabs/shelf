"""`blueprint relay` (the block a run sends back to the shelf), shelf-fkx.9."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from blueprint.__main__ import main

if TYPE_CHECKING:
    from blueprint.testing import Repo

_SURVEY = (
    "## experience\n\n| id | question | answer | evidence |\n|---|---|---|---|\n"
    "| E1 | the report says tools | yes | README row 3 |\n"
    "| E2 | one table per concern | partly | gate table merged |\n"
    "| E3 | remediation named | no | none |\n"
)


def _relay(repo: Repo, capsys: pytest.CaptureFixture[str], *flags: str) -> tuple[int, str]:
    code = main(["relay", "--repo", str(repo.root), *flags])
    return code, capsys.readouterr().out


def test_the_relay_block_names_the_repo_the_survey_and_its_non_yes_rows(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    repo.write("docs/blueprint/survey.md", _SURVEY)
    code, out = _relay(
        repo, capsys, "--bead", "shelf-abc=checkpoint missed a fact", "--friction", "engine-defect=survey accepts blank evidence"
    )
    assert code == 0
    assert out.startswith(f"Blueprint run on {repo.root.name} (")
    assert "checkpoint set " in out
    assert f"Survey: {repo.root.resolve() / 'docs/blueprint/survey.md'} (non-yes rows: E2, E3)" in out
    assert "Beads filed in the shelf: shelf-abc: checkpoint missed a fact" in out
    assert "Friction no checkpoint covers: engine-defect: survey accepts blank evidence" in out
    assert "Profile drafts: none" in out


def test_the_relay_lists_profile_drafts_and_says_none_for_no_friction(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    repo.write("docs/blueprint/survey.md", _SURVEY)
    repo.write("docs/blueprint/proposals/rust.toml", "x = 1\n")
    _, out = _relay(repo, capsys)
    assert "Profile drafts: docs/blueprint/proposals/rust.toml" in out
    assert "Beads filed in the shelf: none" in out
    assert "Friction no checkpoint covers: none" in out


def test_the_relay_without_a_survey_fails_and_says_so(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    code, out = _relay(repo, capsys)
    assert code == 1
    assert "survey" in out


def test_a_friction_kind_outside_the_four_classes_is_refused(repo: Repo) -> None:
    repo.write("docs/blueprint/survey.md", _SURVEY)
    with pytest.raises(SystemExit) as stop:
        main(["relay", "--repo", str(repo.root), "--friction", "vibes=bad"])
    assert stop.value.code == 2
