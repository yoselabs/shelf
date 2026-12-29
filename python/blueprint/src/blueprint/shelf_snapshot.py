from __future__ import annotations

import re
from pathlib import Path

from blueprint.names import canonical_name
from blueprint.release_inventory import Inventory

INVENTORY = Path(__file__).resolve().parent / "data" / "release_inventory.json"
_PER_PACKAGE = re.compile(r"^(?P<name>.+)-v(?P<version>\d[^-]*)$")
_RELEASE = re.compile(r"^\d+(?:\.\d+)*")


def packaged_versions() -> dict[str, str]:
    inventory = Inventory.from_json(INVENTORY.read_text(encoding="utf-8"))
    return {package.name: package.version for package in inventory.packages}


def subdirectory(name: str) -> str:
    inventory = Inventory.from_json(INVENTORY.read_text(encoding="utf-8"))
    return next(package.subdirectory for package in inventory.packages if package.name == canonical_name(name))


def legacy_subdirectory(name: str) -> str:
    return f"packages/{canonical_name(name)}"


def accepts_subdirectory(name: str, held: object) -> bool:
    directories = {legacy_subdirectory(name)}
    if canonical_name(name) in packaged_versions():
        directories.add(subdirectory(name))
    return isinstance(held, str) and held in directories


def per_package(tag: str | None) -> tuple[str, str] | None:
    match = _PER_PACKAGE.match(tag or "")
    if match is None or match["name"] == "blueprint":
        return None
    return canonical_name(match["name"]), match["version"]


def _release(version: str) -> tuple[int, ...] | None:
    match = _RELEASE.match(version)
    return tuple(int(part) for part in match[0].split(".")) if match else None


def _at_least(have: tuple[int, ...], want: tuple[int, ...]) -> bool:
    width = max(len(have), len(want))
    return have + (0,) * (width - len(have)) >= want + (0,) * (width - len(want))


def problem(name: str, tag: str, versions: dict[str, str], target_tag: str) -> str | None:
    pinned = per_package(tag)
    if pinned is None:
        return None
    held_name, pinned_version = pinned
    if held_name != name:
        return (
            f"tag {tag} names package {held_name}, not {name}; "
            f"step: pin {name} at its own tag or at {target_tag}, then rerun bare `blueprint`"
        )
    carried = versions.get(name)
    if carried is None:
        return (
            f"{name} is pinned at {tag} ({pinned_version}) and {target_tag} carries no package {name}; "
            f"step: keep the per-package pin with a waiver of `stack.shelf-sources` in .config/blueprint.toml, "
            f"or move off {name}, then rerun bare `blueprint`"
        )
    have, want = _release(carried), _release(pinned_version)
    if have is not None and want is not None and _at_least(have, want):
        return None
    return (
        f"{name} is pinned at {pinned_version} ({tag}) but {target_tag} carries {name} {carried}; "
        f"step: release {name} >= {pinned_version} in the shelf and cut a blueprint release carrying it "
        f"(`uv run python -I tools/release_blueprint/release_blueprint.py bump <next>`), "
        f"or keep the per-package pin with a waiver of `stack.shelf-sources` in .config/blueprint.toml, then rerun bare `blueprint`"
    )
