"""`blueprint plan` (what to fix, by who) and `blueprint relay` (the block a run sends back to the shelf), shelf-fkx.9."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest
from blueprint import __main__ as cli
from blueprint.__main__ import main
from blueprint.model import Profile
from blueprint.runner import Run

if TYPE_CHECKING:
    from blueprint.testing import Repo

_SURVEY = (
    "## experience\n\n| id | question | answer | evidence |\n|---|---|---|---|\n"
    "| E1 | the report says tools | yes | README row 3 |\n"
    "| E2 | one table per concern | partly | gate table merged |\n"
    "| E3 | remediation named | no | none |\n"
)


def _plan(repo: Repo, capsys: pytest.CaptureFixture[str], *flags: str) -> str:
    main(["plan", "--repo", str(repo.root), *flags])
    return capsys.readouterr().out


def test_the_plan_groups_what_is_wrong_by_who_fixes_it_in_layer_order(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    repo.write("CLAUDE.md", "# map\n")
    out = _plan(repo, capsys)
    assert "agents.instructions" in out
    assert "git mv CLAUDE.md AGENTS.md" in out
    assert out.index("auto") < out.index("owner") or "owner" not in out
    assert "checkpoint set" in out


def test_the_plan_says_when_nothing_is_left_for_a_repo_with_no_findings_of_a_kind(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    out = _plan(repo, capsys)
    for kind in ("auto", "agent", "owner"):
        assert f"{kind} (" in out


def test_the_plan_as_json_lists_each_row_with_its_fixer(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    repo.write("CLAUDE.md", "# map\n")
    data = json.loads(_plan(repo, capsys, "--json"))
    assert {"auto", "agent", "owner", "to_classify", "set_hash"} <= set(data)
    assert any(item["id"] == "agents.instructions" for kind in ("auto", "agent", "owner") for item in data[kind])


def test_green_cli_plan_discovers_entries_in_both_views(
    repo: Repo, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    repo.write(
        "pyproject.toml",
        '[tool.uv.sources]\nany-agent = { git = "https://github.com/yoselabs/shelf", '
        'subdirectory = "packages/any-agent", tag = "blueprint-v0.1" }\n',
    )
    green = Run(Profile("library", (), (), (), None), "green", (), ())
    monkeypatch.setattr(cli, "run", lambda root: green)
    data = json.loads(_plan(repo, capsys, "--json"))
    output = _plan(repo, capsys)
    assert data["auto"] == data["agent"] == data["owner"] == []
    assert data["entries"][0]["before"] == "blueprint-v0.1"
    assert data["digest"] in output
    assert data["entries"][0]["id"] in output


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
