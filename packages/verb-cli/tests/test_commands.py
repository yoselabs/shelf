"""add_command and add_group build a tree that passes the shared help-tree test, and a flag is not abbreviable."""

from __future__ import annotations

import argparse

import pytest
from verb_cli import add_command, add_group
from verb_cli.testing import assert_help_tree


def _tree() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="tool", description="The tool.")
    commands = parser.add_subparsers(dest="command", required=True)
    show = add_command(commands, "show", "Show one thing.")
    show.add_argument("--name", help="which thing")
    operations = add_group(commands, "slot", "Work with slots.")
    add_command(operations, "list", "List the slots.")
    return parser


def test_a_tree_built_with_the_helpers_explains_itself() -> None:
    assert_help_tree(_tree())


def test_a_group_needs_an_operation() -> None:
    with pytest.raises(SystemExit) as result:
        _tree().parse_args(["slot"])
    assert result.value.code == 2


def test_the_operation_lands_in_operation() -> None:
    assert _tree().parse_args(["slot", "list"]).operation == "list"


def test_a_flag_is_not_abbreviable() -> None:
    with pytest.raises(SystemExit) as result:
        _tree().parse_args(["show", "--na", "x"])
    assert result.value.code == 2
