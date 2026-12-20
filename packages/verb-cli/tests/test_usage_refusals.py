"""A command line argparse would guess at or silently overwrite is refused: an abbreviation, a single-value flag given twice."""

from __future__ import annotations

from typing import Annotated

import pytest
from verb_cli import MANY, GroupedCli, VerbCli


def put(file: str, *, preview: bool = False, view: str = "a") -> tuple[str, bool, str]:
    """Put a file."""
    return file, preview, view


def tag(*, tags: list[str] | None = None, cards: Annotated[list[str] | None, MANY] = None) -> tuple[list[str] | None, list[str] | None]:
    """Tag things."""
    return tags, cards


def _flat() -> VerbCli:
    return VerbCli({"put": put, "tag": tag})


def _grouped() -> GroupedCli:
    return GroupedCli({"put": (None, put), "store_put": ("store", put), "store_tag": ("store", tag)})


def _refused(cli: VerbCli | GroupedCli, argv: list[str], capsys: pytest.CaptureFixture[str]) -> str:
    with pytest.raises(SystemExit) as stop:
        cli.parse(argv)
    assert stop.value.code == 2
    return capsys.readouterr().err


@pytest.mark.parametrize(
    "argv",
    [["put", "--file", "f", "--prev"], ["put", "--fil", "f"], ["store", "put", "--file", "f", "--prev"], ["store", "put", "--fi", "f"]],
)
def test_an_abbreviated_flag_is_refused_at_every_level(argv: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    assert "error:" in _refused(_grouped(), argv, capsys)


def test_an_abbreviated_flag_is_refused_by_a_flat_cli(capsys: pytest.CaptureFixture[str]) -> None:
    assert "unrecognized arguments: --prev" in _refused(_flat(), ["put", "--file", "f", "--prev"], capsys)


def test_a_full_flag_still_parses() -> None:
    assert _grouped().parse(["store", "put", "--file", "f", "--preview"]).call() == ("f", True, "a")


@pytest.mark.parametrize(
    "argv", [["put", "--file", "f", "--view", "a", "--view", "b"], ["store", "put", "--file", "f", "--view=a", "--view=b"]]
)
def test_a_single_value_flag_given_twice_is_refused(argv: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    assert "--view was given twice" in _refused(_grouped(), argv, capsys)


def test_a_required_single_value_flag_given_twice_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    assert "--file was given twice" in _refused(_flat(), ["put", "--file", "a", "--file", "b"], capsys)


def test_a_repeatable_flag_keeps_accepting_repeats() -> None:
    assert _flat().parse(["tag", "--tags", "a", "--tags", "b", "--cards", "x", "y", "--cards", "z"]).call() == (["a", "b"], ["x", "y", "z"])


def test_a_flag_given_once_is_not_a_repeat() -> None:
    assert _flat().parse(["put", "--file", "f", "--view", "b"]).call() == ("f", False, "b")


def dump(*, json_: bool = False, all_: bool = False, type_: str = "x", dry_run: bool = False) -> tuple[bool, bool, str, bool]:
    """Names that dodge a Python keyword or builtin with a trailing underscore."""
    return json_, all_, type_, dry_run


def test_a_trailing_underscore_is_not_part_of_the_flag_name() -> None:
    cli = VerbCli({"dump": dump})
    assert {s.dest: s.flag for s in cli.specs("dump")} == {"json_": "--json", "all_": "--all", "type_": "--type", "dry_run": "--dry-run"}
    assert cli.parse(["dump", "--json", "--all", "--type", "y", "--dry-run"]).call() == (True, True, "y", True)
