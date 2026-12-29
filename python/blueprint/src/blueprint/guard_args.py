from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence

REPO, ALL, APPROVED = "--repo", "--all", "--approved"


def parse(argv: Sequence[str], flags: Sequence[str] = (), options: Sequence[str] = ()) -> tuple[Path, dict[str, str]]:
    usage = f"usage: {REPO} <folder> {' '.join(flags)} {' '.join(f'{o} <value>' for o in options)}".rstrip()
    rest = list(argv)
    if len(rest) < 2 or rest[0] != REPO:
        raise SystemExit(usage)
    given: dict[str, str] = {}
    tokens = iter(rest[2:])
    for token in tokens:
        if token in flags:
            given[token] = ""
        elif token in options:
            given[token] = next(tokens, "")
        else:
            message = f"unknown argument {token!r}; {usage}"
            raise SystemExit(message)
    return Path(rest[1]), given
