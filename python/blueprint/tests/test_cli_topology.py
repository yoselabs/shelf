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
    for word in ("apply", "relay", "gate", "steps of `just check`"):
        assert word in out
    for gone in ("survey", "recipe", "checkpoints", "template"):
        assert gone not in out
