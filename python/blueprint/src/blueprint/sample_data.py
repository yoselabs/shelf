from __future__ import annotations

from functools import lru_cache
from pathlib import PurePosixPath

_SAMPLE_POSITION_PARTS = 2


@lru_cache
def _root_positions(roots: tuple[str, ...]) -> dict[tuple[str, ...], int]:
    positions: dict[tuple[str, ...], int] = {}
    for index, root in enumerate(roots):
        positions.setdefault(PurePosixPath(root).parts, index)
    return positions


def position(rel: str, roots: tuple[str, ...] = (".",)) -> str | None:
    path_parts = PurePosixPath(rel).parts
    positions = _root_positions(roots)
    first = len(roots)
    result = None
    for depth in range(len(path_parts) + 1):
        if depth == 0 and path_parts and path_parts[0] in {"/", "//"}:
            continue
        index = positions.get(path_parts[:depth])
        if index is None or index >= first:
            continue
        parts = path_parts[depth:]
        if len(parts) >= _SAMPLE_POSITION_PARTS and parts[:_SAMPLE_POSITION_PARTS] == ("tests", "fixtures"):
            result = (PurePosixPath(roots[index]) / "tests/fixtures").as_posix()
        elif len(parts) >= _SAMPLE_POSITION_PARTS and parts[0] == "evals" and "fixtures" in parts[1:]:
            result = PurePosixPath(roots[index]).joinpath(*parts[: parts.index("fixtures", 1) + 1]).as_posix()
        else:
            continue
        first = index
    return result
