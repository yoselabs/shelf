from __future__ import annotations

import re
from dataclasses import dataclass

from blueprint import shelf_snapshot, shelf_sources
from blueprint.names import canonical_name
from blueprint.shelf_manifest_scan import repository

_SNAPSHOT_PREFIX = "blueprint-v"
_REQUIREMENT = re.compile(
    r"^(?P<head>\s*(?P<name>[A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:\[[^\]]*\])?\s*@\s*)(?P<url>[^\s;#]+)(?P<fragment>#[^\s;]*)?(?P<tail>.*)$",
    re.DOTALL,
)


@dataclass(frozen=True)
class Move:
    after: str | None = None
    problem: str | None = None


def _refusal(name: str, why: str, fix: str) -> Move:
    return Move(problem=f"direct Git requirement {name}: {why}; fix: {fix}")


def held_tag(requirement: str) -> str | None:
    match = _REQUIREMENT.match(requirement)
    ref = match["url"].partition("://")[2].partition("/")[2].partition("@")[2] if match else ""
    return ref or None


def retag(requirement: str, target_tag: str) -> Move:
    match = _REQUIREMENT.match(requirement)
    if match is None:
        return Move(problem=f"direct Git requirement {requirement!r} is not name @ url; fix: declare it in [tool.uv.sources]")
    name = canonical_name(match["name"])
    url = match["url"]
    if repository(url) != repository(shelf_sources.canonical_url()):
        why = f"{url} is not the shelf repository {shelf_sources.canonical_url()}"
        return _refusal(name, why, "declare it in [tool.uv.sources] with a reviewed source, or require it from an index")
    scheme, _, rest = url.partition("://")
    ref = rest.partition("/")[2].partition("@")[2]
    fragment = (match["fragment"] or "").removeprefix("#").split("&")
    if name not in shelf_snapshot.packaged_versions():
        return _refusal(name, "absent from the target inventory", "review the dependency before upgrading")
    directory = shelf_snapshot.subdirectory(name)
    pin = f"git+{shelf_sources.canonical_url()}@{target_tag}#subdirectory={directory}"
    held_directory = next((p.removeprefix("subdirectory=") for p in fragment if p.startswith("subdirectory=")), None)
    for broken, why in (
        (not scheme.startswith("git+"), f"{url} is not a git+ requirement"),
        (
            not ref.startswith(_SNAPSHOT_PREFIX) and shelf_snapshot.per_package(ref) != (name, ref.rpartition("-v")[2]),
            f"pinned to {ref or 'no ref'}, not a blueprint-v snapshot or a {name}-v<version> tag",
        ),
        (not shelf_snapshot.accepts_subdirectory(name, held_directory), f"subdirectory must be {directory}"),
    ):
        if broken:
            return _refusal(name, why, f"write it as {pin}, or drop it and rely on the [tool.uv.sources] entry")
    if ref == target_tag and held_directory == directory:
        return Move()
    moved_fragment = "#" + "&".join(f"subdirectory={directory}" if p.startswith("subdirectory=") else p for p in fragment)
    return Move(after=requirement[: match.start("url") + len(url) - len(ref)] + target_tag + moved_fragment + match["tail"])
