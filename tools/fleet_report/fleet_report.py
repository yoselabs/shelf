#!/usr/bin/env python3
"""Report, per consumer repo, how far its blueprint pin lags, how many exceptions it holds and what CI it still carries. Shelf-only.

Constitution Article XI: a pin that lags is a defect. This is the instrument: run `just fleet-report ~/Workspaces/ogy ...` and read
the table. Files only, never the network; the newest tag comes from this clone's `blueprint-v*` tags. A report, never a gate: exit 0.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import tomllib
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOON = timedelta(days=30)
CONFIGS = (".config/blueprint.toml", "docs/blueprint/blueprint.toml", "blueprint.toml")
_TAG = re.compile(r"^blueprint-v(\d+)\.(\d+)\.(\d+)$")


@dataclass(frozen=True)
class Consumer:
    name: str
    pin: str | None
    pin_file: str | None
    lag: int | None
    config: str | None
    legacy_config: bool
    overrides: int
    waivers: int
    expired: int
    expiring: int
    open_ended: int
    workflows: int
    makefile: bool


def _key(tag: str) -> tuple[int, ...]:
    m = _TAG.match(tag)
    return tuple(int(n) for n in m.groups()) if m else ()


def blueprint_tags(root: Path = ROOT) -> list[str]:
    done = subprocess.run(["git", "-C", str(root), "tag", "-l", "blueprint-v*"], capture_output=True, text=True, check=True, timeout=30)
    return [t for t in done.stdout.split() if _TAG.match(t)]


def _load(path: Path) -> dict[str, object]:
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return {}


def _pyprojects(repo: Path) -> list[Path]:
    found = [repo / "pyproject.toml", *sorted(repo.glob("*/pyproject.toml"))]
    return [p for p in found if p.is_file() and not p.parent.name.startswith(".") and p.parent.name != "node_modules"]


def _pin_of(data: dict[str, object]) -> str | None:
    tool = data.get("tool")
    uv = tool.get("uv") if isinstance(tool, dict) else None
    sources = uv.get("sources") if isinstance(uv, dict) else None
    source = sources.get("blueprint") if isinstance(sources, dict) else None
    tag = source.get("tag") if isinstance(source, dict) else None
    return tag.removeprefix("blueprint-v") if isinstance(tag, str) and _TAG.match(tag) else None


def _waivers_of(data: dict[str, object]) -> list[object]:
    tool = data.get("tool")
    blueprint = tool.get("blueprint") if isinstance(tool, dict) else None
    waivers = blueprint.get("waivers") if isinstance(blueprint, dict) else None
    return list(waivers) if isinstance(waivers, list) else []


def _date(value: object) -> date | None:
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        return None


def read_consumer(repo: Path, today: date, tags: list[str]) -> Consumer:
    pin: str | None = None
    pin_file: str | None = None
    waivers: list[object] = []
    for path in _pyprojects(repo):
        data = _load(path)
        waivers += _waivers_of(data)
        if pin is None and (found := _pin_of(data)):
            pin, pin_file = found, path.relative_to(repo).as_posix()
    lag = None if pin is None else sum(1 for t in tags if _key(t) > _key(f"blueprint-v{pin}"))
    config = next((c for c in CONFIGS if (repo / c).is_file()), None)
    rows = _load(repo / config).get("override") if config else None
    overrides = [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []
    ends = [_date(r.get("expires")) for r in overrides] + [_date(w.get("until")) for w in waivers if isinstance(w, dict)]
    return Consumer(
        name=repo.name,
        pin=pin,
        pin_file=pin_file,
        lag=lag,
        config=config,
        legacy_config=config is not None and config != CONFIGS[0],
        overrides=len(overrides),
        waivers=len(waivers),
        expired=sum(1 for d in ends if d is not None and d < today),
        expiring=sum(1 for d in ends if d is not None and today <= d <= today + SOON),
        open_ended=sum(1 for r in overrides if "expires" not in r and "adr" not in r),
        workflows=len(sorted((repo / ".github" / "workflows").glob("*.y*ml"))),
        makefile=(repo / "Makefile").is_file(),
    )


def latest_of(tags: list[str]) -> str | None:
    return max(tags, key=_key).removeprefix("blueprint-v") if tags else None


def render_markdown(consumers: list[Consumer], latest: str | None) -> str:
    head = ["repo", "pin", "lag", "overrides", "expired", "expiring", "open-ended", "waivers", "config", "workflows", "Makefile"]
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    for c in consumers:
        config = "none" if c.config is None else f"{c.config}{' (legacy)' if c.legacy_config else ''}"
        cells = [c.name, c.pin or "unpinned", "?" if c.lag is None else str(c.lag), str(c.overrides), str(c.expired), str(c.expiring)]
        cells += [str(c.open_ended), str(c.waivers), config, str(c.workflows), "yes" if c.makefile else "no"]
        lines.append("| " + " | ".join(cells) + " |")
    on_latest = sum(1 for c in consumers if c.pin is not None and c.pin == latest)
    lines.append(f"\n{on_latest} of {len(consumers)} repos are on the latest tag blueprint-v{latest}. Lag counts newer blueprint tags.")
    return "\n".join(lines)


def main(argv: list[str] | None = None, tags: list[str] | None = None, today: date | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repos", nargs="+", type=Path, help="consumer repo folders to read")
    parser.add_argument("--json", action="store_true", help="one JSON object per repo, not the table")
    args = parser.parse_args(argv)
    missing = [str(p) for p in args.repos if not p.is_dir()]
    if missing:
        parser.error(f"not a folder: {', '.join(missing)}")
    known = blueprint_tags() if tags is None else tags
    consumers = [read_consumer(p, today or date.today(), known) for p in args.repos]  # noqa: DTZ011  # local calendar day, a report
    print(json.dumps([asdict(c) for c in consumers], indent=2) if args.json else render_markdown(consumers, latest_of(known)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
