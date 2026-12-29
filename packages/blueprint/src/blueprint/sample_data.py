from __future__ import annotations

from pathlib import PurePosixPath

_SAMPLE_POSITION_PARTS = 2


def position(rel: str, roots: tuple[str, ...] = (".",)) -> str | None:
    path = PurePosixPath(rel)
    for root in roots:
        base = PurePosixPath(root)
        if not path.is_relative_to(base):
            continue
        parts = path.relative_to(base).parts
        if len(parts) >= _SAMPLE_POSITION_PARTS and parts[:_SAMPLE_POSITION_PARTS] == ("tests", "fixtures"):
            return (base / "tests/fixtures").as_posix()
        if len(parts) >= _SAMPLE_POSITION_PARTS and parts[0] == "evals" and "fixtures" in parts[1:]:
            return base.joinpath(*parts[: parts.index("fixtures", 1) + 1]).as_posix()
    return None
