"""The CLI verbs: bare, apply, upgrade, relay and the gate steps (verb-review.md; `template` became `gate render`: shelf-m9xf.2)."""

from __future__ import annotations

import pytest
from blueprint.__main__ import main


def _help(capsys: pytest.CaptureFixture[str], *argv: str) -> str:
    with pytest.raises(SystemExit) as stop:
        main([*argv, "--help"])
    assert stop.value.code == 0
    return capsys.readouterr().out


def test_the_top_level_help_names_the_verbs_and_calls_gate_the_steps_of_just_check(capsys: pytest.CaptureFixture[str]) -> None:
    out = _help(capsys)
    for word in ("apply", "upgrade", "relay", "gate", "steps of `just check`"):
        assert word in out
    for gone in ("survey", "recipe", "checkpoints", "template"):
        assert gone not in out


def test_the_gate_help_says_what_each_step_does_and_that_the_justfile_runs_them(capsys: pytest.CaptureFixture[str]) -> None:
    out = _help(capsys, "gate")
    assert "justfile" in out
    for step in ("guard", "preset", "render", "test"):
        assert step in out


@pytest.mark.parametrize("old", ["guard", "preset", "render", "test", "adr-index", "checkpoints", "survey", "recipe"])
def test_the_old_top_level_verbs_are_gone(old: str) -> None:
    with pytest.raises(SystemExit) as stop:
        main([old])
    assert stop.value.code == 2


def test_the_bare_command_has_no_summary_or_gate_flag() -> None:
    for flag in ("--summary", "--gate"):
        with pytest.raises(SystemExit) as stop:
            main([flag])
        assert stop.value.code == 2


@pytest.mark.parametrize("gone", ["init", "check", "plan"])
def test_the_retired_verbs_are_refused(gone: str) -> None:
    with pytest.raises(SystemExit) as stop:
        main([gone])
    assert stop.value.code == 2
