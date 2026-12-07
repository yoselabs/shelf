#!/usr/bin/env python3
"""Report which releases of the pinned dev tools are newer than the pins, pre-releases included, with a link to read. Shelf-only.

Constitution Article XI: a bump is read, not just taken. Run it before a bump (`just version-watch`), read each linked changelog,
adopt what helps in the same change. Network only; never part of `just check`. Exit 0 always: a report, not a gate.
"""

from __future__ import annotations

import argparse
import json
import re
import tomllib
import urllib.request
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Protocol, cast

ROOT = Path(__file__).resolve().parents[2]
# mise tools without a PyPI page: where their releases are published.
GITHUB = {
    "uv": "astral-sh/uv",
    "prek": "j178/prek",
    "conftest": "open-policy-agent/conftest",
    "shellcheck": "koalaman/shellcheck",
    "gitleaks": "gitleaks/gitleaks",
    "ripgrep": "BurntSushi/ripgrep",
    "ast-grep": "ast-grep/ast-grep",
    "github:gastownhall/beads": "gastownhall/beads",
}
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*")
_PRE = re.compile(r"(a|b|rc|dev|alpha|beta|pre)[.-]?\d*$", re.IGNORECASE)
_CHANGELOG = re.compile(r"change|release|history|news", re.IGNORECASE)


class Fetcher(Protocol):
    def get_json(self, url: str) -> object: ...


class Web:
    def get_json(self, url: str) -> object:
        request = urllib.request.Request(url, headers={"User-Agent": "version-watch"})  # noqa: S310  # fixed https URLs
        with urllib.request.urlopen(request, timeout=20) as response:  # noqa: S310
            return json.load(response)


@dataclass(frozen=True)
class Row:
    name: str
    locked: str
    stable: str | None
    pre: str | None
    status: str
    link: str


def _key(version: str) -> tuple[int, ...]:
    return tuple(int(n) for n in re.findall(r"\d+", _PRE.sub("", version)))


def _is_pre(version: str) -> bool:
    return bool(_PRE.search(version))


def _split(versions: list[str]) -> tuple[str | None, str | None]:
    stable = max((v for v in versions if not _is_pre(v)), key=_key, default=None)
    pre = max((v for v in versions if _is_pre(v)), key=_key, default=None)
    if pre is not None and stable is not None and _key(pre) <= _key(stable):
        pre = None
    return stable, pre


def pypi_latest(payload: dict[str, object]) -> tuple[str | None, str | None]:
    """The newest stable and the newest pre-release newer than it; yanked releases do not count."""
    releases = cast("dict[str, list[dict[str, object]]]", payload["releases"])
    live = [v for v, files in releases.items() if files and not all(f.get("yanked") for f in files)]
    return _split(live)


def github_latest(releases: list[dict[str, object]]) -> tuple[str | None, str | None, str]:
    """The newest stable, the newest pre-release newer than it, and the stable's release page; drafts do not count."""
    live = [r for r in releases if not r.get("draft")]
    tags = {str(r["tag_name"]).removeprefix("v"): r for r in live}
    stable, pre = _split(list(tags))
    link = str(tags[stable]["html_url"]) if stable else ""
    return stable, pre, link


def changelog_link(payload: dict[str, object]) -> str:
    info = cast("dict[str, object]", payload["info"])
    urls = cast("dict[str, str]", info.get("project_urls") or dict[str, str]())
    for label, url in urls.items():
        if _CHANGELOG.search(label):
            return url
    return str(info.get("package_url", ""))


def python_pins(root: Path) -> dict[str, str]:
    """name -> locked version, for each registry package of the root dev dependency group."""
    groups = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["dependency-groups"]
    names = {m[0].lower().replace("_", "-") for spec in groups["dev"] if (m := _NAME.match(spec.strip()))}
    locked = tomllib.loads((root / "uv.lock").read_text(encoding="utf-8"))["package"]
    registry = (p for p in sorted(locked, key=lambda p: p["name"]) if "editable" not in p.get("source", {}))
    return {p["name"]: p["version"] for p in registry if p["name"] in names}


def mise_pins(path: Path) -> dict[str, str]:
    tools = tomllib.loads(path.read_text(encoding="utf-8"))["tools"]
    return {name: spec["version"] if isinstance(spec, dict) else spec for name, spec in tools.items()}


def _status(locked: str, stable: str | None, pre: str | None) -> str:
    if stable is None:
        return "unreachable"
    if _key(stable) > _key(locked):
        return "behind"
    return "pre-release ahead" if pre else "current"


def build_rows(fetch: Fetcher, python: dict[str, str], mise: dict[str, str]) -> list[Row]:
    rows = []
    for name, locked in python.items():
        try:
            payload = cast("dict[str, object]", fetch.get_json(f"https://pypi.org/pypi/{name}/json"))
            stable, pre = pypi_latest(payload)
            rows.append(Row(name, locked, stable, pre, _status(locked, stable, pre), changelog_link(payload)))
        except (OSError, ValueError, KeyError):
            rows.append(Row(name, locked, None, None, "unreachable", ""))
    for name, locked in mise.items():
        try:
            payload = cast("list[dict[str, object]]", fetch.get_json(f"https://api.github.com/repos/{GITHUB[name]}/releases?per_page=30"))
            stable, pre, link = github_latest(payload)
            rows.append(Row(name, locked, stable, pre, _status(locked, stable, pre), link))
        except (OSError, ValueError, KeyError):
            rows.append(Row(name, locked, None, None, "unreachable", ""))
    return rows


def render_markdown(rows: list[Row]) -> str:
    look = [r for r in rows if r.status != "current"]
    lines = ["| tool | locked | newest stable | newest pre-release | read |", "|---|---|---|---|---|"]
    lines += [f"| {r.name} | {r.locked} | {r.stable or '?'} | {r.pre or ''} | {r.link} |" for r in look]
    done = len(rows) - len(look)
    lines.append(f"\n{done} of {len(rows)} current. Read each link, then adopt what helps in the same change (constitution Article XI).")
    return "\n".join(lines)


def render_json(rows: list[Row]) -> str:
    return json.dumps([asdict(r) for r in rows], indent=2)


def main(argv: list[str] | None = None, fetch: Fetcher | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="every row as JSON, not just the ones to read")
    args = parser.parse_args(argv)
    rows = build_rows(fetch or Web(), python_pins(ROOT), mise_pins(ROOT / ".config" / "mise.toml"))
    print(render_json(rows) if args.json else render_markdown(rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
