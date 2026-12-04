"""Hand-built command trees: a subcommand whose help is its description, and a group that needs an operation.

For a CLI whose commands are written with argparse directly (not derived from a signature by :class:`VerbCli`).
The policy is fixed so ``assert_help_tree`` passes by construction: the one text is both the line in the
parent's listing and the description above the options, and a flag is never matched by an abbreviation.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, TypeAlias

if TYPE_CHECKING:
    import argparse

Subparsers: TypeAlias = "argparse._SubParsersAction[argparse.ArgumentParser]"  # noqa: SLF001


def add_command(subparsers: Subparsers, name: str, text: str) -> argparse.ArgumentParser:
    """The subcommand ``name``: ``text`` is its listing line and its description; flags are not abbreviable."""
    return subparsers.add_parser(name, help=text, description=text, allow_abbrev=False)


def add_group(subparsers: Subparsers, name: str, text: str) -> Subparsers:
    """The subcommand ``name`` that only holds operations: its subparsers are required and land in ``operation``."""
    return add_command(subparsers, name, text).add_subparsers(dest="operation", required=True)
