"""The one rewriter for a direct Git requirement on a shelf package: the snapshot move retags it or names why it cannot."""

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
    """The retagged requirement text, or why the requirement cannot move; both None when it is already at the target."""

    after: str | None = None
    problem: str | None = None


def _refusal(name: str, why: str, fix: str) -> Move:
    return Move(problem=f"direct Git requirement {name}: {why}; fix: {fix}")


def held_tag(requirement: str) -> str | None:
    """The git ref a direct requirement names (`blueprint-v0.44.4`, `verbs-v0.7.0`); None when it is not name @ git+url@ref."""
    match = _REQUIREMENT.match(requirement)
    ref = match["url"].partition("://")[2].partition("/")[2].partition("@")[2] if match else ""
    return ref or None


def retag(requirement: str, target_tag: str) -> Move:
    """Move `name @ git+<shelf>@<tag>#subdirectory=packages/<name>` to the snapshot tag, byte-preserving the rest."""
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
    pin = f"git+{shelf_sources.canonical_url()}@{target_tag}#subdirectory=packages/{name}"
    for broken, why in (
        (not scheme.startswith("git+"), f"{url} is not a git+ requirement"),
        (
            not ref.startswith(_SNAPSHOT_PREFIX) and shelf_snapshot.per_package(ref) != (name, ref.rpartition("-v")[2]),
            f"pinned to {ref or 'no ref'}, not a blueprint-v snapshot or a {name}-v<version> tag",
        ),
        (f"subdirectory=packages/{name}" not in fragment, f"subdirectory must be packages/{name}"),
    ):
        if broken:
            return _refusal(name, why, f"write it as {pin}, or drop it and rely on the [tool.uv.sources] entry")
    if ref == target_tag:
        return Move()
    return Move(after=requirement[: match.start("url") + len(url) - len(ref)] + target_tag + requirement[match.end("url") :])
