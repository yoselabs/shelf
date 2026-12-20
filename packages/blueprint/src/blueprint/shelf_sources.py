"""One snapshot, one spelling: a consumer's shelf git sources share one tag and one URL; no override re-pins a shelf package.

The rule is `shelf_sources.toml`. Why: a package whose siblings are `workspace = true` resolves them at its parent's own
URL and tag, so mixed tags or spellings make `uv lock` fail with conflicting URLs (a consumer kept four overrides over it).
"""

from __future__ import annotations

import re
import tomllib
from importlib import metadata
from pathlib import Path
from urllib.parse import urlsplit

from blueprint.names import canonical_name

TABLE = Path(__file__).resolve().parent / "shelf_sources.toml"
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*")


def canonical_url() -> str:
    return str(tomllib.loads(TABLE.read_text())["url"])


def host_and_repository() -> tuple[str, str]:
    """`("github.com", "yoselabs/shelf")`: the host and `owner/name` of the one URL the rule spells."""
    parts = urlsplit(canonical_url())
    return (parts.hostname or ""), parts.path.strip("/")


def blueprint_version() -> str:
    """The installed blueprint's version; from a source checkout run with `PYTHONPATH` (nothing installed), the checkout's own pyproject."""
    try:
        return metadata.version("blueprint")
    except metadata.PackageNotFoundError:
        return str(tomllib.loads((TABLE.parents[2] / "pyproject.toml").read_text())["project"]["version"])


def snapshot_tag() -> str:
    """The one tag to use: the rule's template filled with blueprint's version."""
    return str(tomllib.loads(TABLE.read_text())["tag"]).format(version=blueprint_version())


def renamed() -> dict[str, str]:
    """old name -> new name, for packages the shelf renamed."""
    return {str(k): str(v) for k, v in tomllib.loads(TABLE.read_text())["renamed"].items()}


def renamed_imports() -> dict[str, dict[str, str]]:
    """old package name -> {old, new} import module, for renames that moved the import path."""
    table = tomllib.loads(TABLE.read_text()).get("renamed_imports", {})
    return {str(k): {str(a): str(b) for a, b in v.items()} for k, v in table.items()}


def import_edit(old_package: str) -> str:
    """The import edit a rename needs, as a clause for a message; empty when the rename changed no import path."""
    by_name = {canonical_name(k): v for k, v in renamed_imports().items()}
    moved = by_name.get(canonical_name(old_package))
    return f"; edit imports: `{moved['old']}` -> `{moved['new']}`" if moved else ""


def removed() -> dict[str, dict[str, str]]:
    """name -> {at, use}, for packages the shelf removed."""
    return {str(k): {str(a): str(b) for a, b in v.items()} for k, v in tomllib.loads(TABLE.read_text())["removed"].items()}


def sources(pyproject: dict[str, object]) -> dict[str, dict[str, object]]:
    """The `[tool.uv.sources]` entries whose git URL points at the shelf."""
    tool = pyproject.get("tool")
    uv = tool.get("uv") if isinstance(tool, dict) else None
    found = uv.get("sources") if isinstance(uv, dict) else None
    if not isinstance(found, dict):
        return {}
    return {n: s for n, s in found.items() if isinstance(s, dict) and host_and_repository()[1] in str(s.get("git", ""))}


def _overrides(pyproject: dict[str, object]) -> list[str]:
    tool = pyproject.get("tool")
    uv = tool.get("uv") if isinstance(tool, dict) else None
    found = uv.get("override-dependencies") if isinstance(uv, dict) else None
    return [str(x) for x in found] if isinstance(found, list) else []


def problems(pyproject: dict[str, object]) -> list[str]:
    """One line per way the shelf sources disagree, or an override re-pins a shelf package."""
    shelf = sources(pyproject)
    out: list[str] = []
    wrong_url = sorted(n for n, s in shelf.items() if str(s["git"]) != canonical_url())
    if wrong_url:
        out.append(f"{', '.join(wrong_url)}: URL is not {canonical_url()} (no `.git`, no trailing slash)")
    for name in sorted(shelf):
        if name in renamed():
            out.append(
                f"{name} was renamed {renamed()[name]}: review the dependency and its source with bare `blueprint`{import_edit(name)}"
            )
        if name in removed():
            gone = removed()[name]
            out.append(f"{name} was removed at {gone['at']} (use {gone['use']}): holding it at its own tag works until you move off it")
    live = {n: s for n, s in shelf.items() if n not in removed()}
    tags = {str(s.get("tag", "<none>")) for s in live.values()}
    if not live:
        pass
    elif len(tags) > 1:
        out.append(f"the shelf sources sit at {len(tags)} tags ({', '.join(sorted(tags))}); use {snapshot_tag()} for all")
    elif tags == {"<none>"}:
        out.append(f"the shelf sources have no tag; use {snapshot_tag()} for all")
    for line in _overrides(pyproject):
        match = _NAME.match(line.strip())
        if match and canonical_name(match.group()) in {canonical_name(n) for n in shelf}:
            out.append(f"override-dependencies re-pins the shelf package {match.group()}: delete it, one snapshot tag needs none")
    return out
