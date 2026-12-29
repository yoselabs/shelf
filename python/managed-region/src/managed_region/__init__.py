from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

_NL = "\n"


class ManagedRegionError(ValueError):
    pass


def replace_region(
    body: str,
    region_content: str,
    *,
    start_marker: str,
    end_marker: str,
    escape: Callable[[str], str] | None = None,
) -> str:
    block = _block(region_content, start_marker, end_marker, escape)
    start = body.find(start_marker)
    end = body.find(end_marker)
    if start != -1 and end != -1 and end > start:
        before = body[:start]
        after = body[end + len(end_marker) :]
        return f"{before}{block}{after}"
    if body == "":
        return f"{block}{_NL}"
    return f"{body.rstrip(_NL)}{_NL}{_NL}{block}{_NL}"


def replace_region_strict(
    body: str,
    region_content: str,
    *,
    start_marker: str,
    end_marker: str,
    escape: Callable[[str], str] | None = None,
) -> str:
    starts = body.count(start_marker)
    ends = body.count(end_marker)
    if starts == 0 and ends == 0:
        return replace_region(body, region_content, start_marker=start_marker, end_marker=end_marker, escape=escape)
    if starts != 1 or ends != 1 or body.find(start_marker) > body.find(end_marker):
        msg = f"expected one {start_marker!r} before one {end_marker!r}, found {starts} start and {ends} end markers"
        raise ManagedRegionError(msg)
    return replace_region(body, region_content, start_marker=start_marker, end_marker=end_marker, escape=escape)


def _block(region_content: str, start_marker: str, end_marker: str, escape: Callable[[str], str] | None) -> str:
    content = escape(region_content) if escape else region_content
    return f"{start_marker}{_NL}{content.rstrip(_NL)}{_NL}{end_marker}"


__all__ = ["ManagedRegionError", "replace_region", "replace_region_strict"]
