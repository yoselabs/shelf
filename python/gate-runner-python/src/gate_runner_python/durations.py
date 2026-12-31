from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, TypedDict

from gate_runner_python.graph import member_dirs, owner

if TYPE_CHECKING:
    from collections.abc import Mapping

__all__ = ["Slow", "Summary", "package_of", "summarize"]

TOP = 5


class Slow(TypedDict):
    test: str
    seconds: float


class Summary(TypedDict):
    slowest: list[Slow]
    top5: list[str]
    packages: dict[str, float]


def package_of(nodeid: str) -> str:
    return _package(nodeid, member_dirs(Path.cwd()))


def _package(nodeid: str, directories: dict[str, str]) -> str:
    path = nodeid.split("::", 1)[0]
    if (package := owner(path, directories)) is not None:
        return directories[package]
    parts = path.split("/")
    return parts[0] if len(parts) > 1 else "."


def summarize(seconds: Mapping[str, float], keep: int = 30) -> Summary:
    ranked = sorted(seconds.items(), key=lambda item: -item[1])
    per: dict[str, float] = {}
    directories = member_dirs(Path.cwd())
    for nodeid, secs in seconds.items():
        package = _package(nodeid, directories)
        per[package] = round(per.get(package, 0.0) + secs, 2)
    return {
        "slowest": [{"test": nodeid, "seconds": round(secs, 2)} for nodeid, secs in ranked[:keep]],
        "top5": [f"{secs:.1f}s {nodeid}" for nodeid, secs in ranked[:TOP]],
        "packages": dict(sorted(per.items(), key=lambda item: -item[1])),
    }
