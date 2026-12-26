from __future__ import annotations

from typing import TYPE_CHECKING, TypeAlias

if TYPE_CHECKING:
    import argparse

Subparsers: TypeAlias = "argparse._SubParsersAction[argparse.ArgumentParser]"  # noqa: SLF001


def add_command(subparsers: Subparsers, name: str, text: str) -> argparse.ArgumentParser:
    return subparsers.add_parser(name, help=text, description=text, allow_abbrev=False)


def add_group(subparsers: Subparsers, name: str, text: str) -> Subparsers:
    return add_command(subparsers, name, text).add_subparsers(dest="operation", required=True)
