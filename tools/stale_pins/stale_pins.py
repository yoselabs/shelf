#!/usr/bin/env python3
"""Report which advertised tool floors lag the latest PyPI release by more than one minor. Shelf-only.

Blueprint advertises tool versions as a floor exported from the shelf's lock (`tools/tool_versions`). The shelf adopts first, so a
stale floor is the shelf's own lag (owner, 2026-12-18: upgrade the shelf's tools from time to time). This reads that file, asks
PyPI read-only (stable releases, reusing `tools/version_watch`) and writes `.cache/stale-pins.md`. Network only; never part of
`just check`. Exit 0 always: a report, not a gate.
"""

from __future__ import annotations

import argparse
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, cast

ROOT = Path(__file__).resolve().parents[2]
FLOORS = ROOT / "packages" / "blueprint" / "src" / "blueprint" / "tool_versions.toml"
REPORT = ROOT / ".cache" / "stale-pins.md"
MAJOR_BEHIND = 99  # a newer major counts as far behind, whatever the minors say
sys.path.insert(0, str(ROOT / "tools" / "version_watch"))
import version_watch as watch  # type: ignore[import-not-found]  # noqa: E402  # reuse its PyPI parsing and version ordering


class Fetcher(Protocol):
    def get_json(self, url: str) -> object: ...


@dataclass(frozen=True)
class Row:
    name: str
    pinned: str
    latest: str | None
    behind: int
    stale: bool


def minors_behind(pinned: str, latest: str) -> int:
    """Minor releases between the two; a newer major is `MAJOR_BEHIND`; never negative."""
    (p_major, p_minor), (l_major, l_minor) = (watch._key(v)[:2] for v in (pinned, latest))  # noqa: SLF001  # reuse the one version ordering
    if l_major > p_major:
        return MAJOR_BEHIND
    return max(0, l_minor - p_minor) if l_major == p_major else 0


def floors(path: Path) -> list[tuple[str, str]]:
    tools = tomllib.loads(path.read_text(encoding="utf-8")).get("tool", [])
    return [(str(t["name"]), str(t["version"])) for t in tools]


def check(pins: list[tuple[str, str]], fetch: Fetcher) -> list[Row]:
    rows = []
    for name, pinned in pins:
        try:
            payload = cast("dict[str, object]", fetch.get_json(f"https://pypi.org/pypi/{name}/json"))
            latest, _pre = watch.pypi_latest(payload)
        except (OSError, ValueError, KeyError):
            latest = None
        behind = minors_behind(pinned, latest) if latest else 0
        rows.append(Row(name, pinned, latest, behind, behind > 1))
    return rows


def render(rows: list[Row]) -> str:
    stale = [r for r in rows if r.stale]
    lines = ["| tool | floor | latest stable | minors behind |", "|---|---|---|---|"]
    lines += [f"| {r.name} | {r.pinned} | {r.latest} | {'major' if r.behind == MAJOR_BEHIND else r.behind} |" for r in stale]
    lost = [r.name for r in rows if r.latest is None]
    lines.append(
        f"\n{len(stale)} of {len(rows)} floors more than one minor behind. Bump the shelf lock, then export (`release_blueprint bump`)."
    )
    if lost:
        lines.append(f"Registry unreachable for: {', '.join(lost)}.")
    return "\n".join(lines)


def main(argv: list[str] | None = None, fetch: Fetcher | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--floors", type=Path, default=FLOORS)
    parser.add_argument("--out", type=Path, default=REPORT)
    args = parser.parse_args(argv)
    text = render(check(floors(args.floors), fetch or watch.Web()))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text + "\n", encoding="utf-8")
    print(f"stale-pins: report written to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
