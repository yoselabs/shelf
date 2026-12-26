from __future__ import annotations

from typing import TYPE_CHECKING, TypedDict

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


IN_PACKAGE = 2


def package_of(nodeid: str) -> str:
    parts = nodeid.split("::", 1)[0].split("/")
    if parts[0] == "packages" and len(parts) > IN_PACKAGE:
        return f"packages/{parts[1]}"
    return parts[0] if len(parts) > 1 else "."


def summarize(seconds: Mapping[str, float], keep: int = 20) -> Summary:
    ranked = sorted(seconds.items(), key=lambda item: -item[1])
    per: dict[str, float] = {}
    for nodeid, secs in seconds.items():
        per[package_of(nodeid)] = round(per.get(package_of(nodeid), 0.0) + secs, 2)
    return {
        "slowest": [{"test": nodeid, "seconds": round(secs, 2)} for nodeid, secs in ranked[:keep]],
        "top5": [f"{secs:.1f}s {nodeid}" for nodeid, secs in ranked[:TOP]],
        "packages": dict(sorted(per.items(), key=lambda item: -item[1])),
    }
