"""The plan's release-impact lines: what the packaged release inventory says a pin bump moves in a project's lock."""

from __future__ import annotations

import tomllib
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint import impact, shelf_manifest_scan
from blueprint.migration import Entry
from blueprint.model import toml_table
from blueprint.release_inventory import Inventory
from blueprint.tools import uv as uv_tool

if TYPE_CHECKING:
    from collections.abc import Sequence

INVENTORY = Path(__file__).resolve().parent / "data" / "release_inventory.json"


def _text_items(value: object) -> list[str]:
    return [item for item in value if isinstance(item, str)] if isinstance(value, list) else []


def _named_lists(data: dict[str, object], key: tuple[str, ...]) -> dict[str, list[str]]:
    table = data
    for part in key:
        table = toml_table(table, part)
    return {name: _text_items(items) for name, items in table.items()}


def _impact_note(project: str, reason: str) -> Entry:
    return Entry(
        id=f"{project}/impact/note",
        project=project,
        kind="runtime",
        file="",
        selector="release-impact",
        before=None,
        after=None,
        reason=reason,
        requires_approval=False,
        decision_id=f"{project}/shelf-snapshot",
        status="informational",
    )


def _impact_for_project(repo: Path, project: str, inventory: Inventory) -> tuple[Entry, ...]:
    lock = repo / shelf_manifest_scan.lock_owner(repo, repo / project) / uv_tool.LOCK
    manifest = repo / project / "pyproject.toml"
    if not lock.is_file() or not manifest.is_file():
        return (_impact_note(project, f"release impact unknown: no {uv_tool.LOCK} or pyproject.toml for {project}"),)
    try:
        data = tomllib.loads(manifest.read_text(encoding="utf-8"))
        found = impact.assess_impact(
            lock.read_text(encoding="utf-8"),
            _text_items(toml_table(data, "project").get("dependencies")),
            inventory,
            optional=_named_lists(data, ("project", "optional-dependencies")),
            groups=_named_lists(data, ("dependency-groups",)),
        )
    except (OSError, UnicodeError, tomllib.TOMLDecodeError) as error:
        return (_impact_note(project, f"release impact unknown: {project}: {error}"),)
    # Withheld certainty is information for the owner, never a reason to refuse the migration. No file: the lock is read, never
    # patched, and the digest already changes with its content because the apply rebuilds this plan.
    rows = tuple(replace(row, status="informational", file="") for row in found.to_entries(project))
    return rows or (_impact_note(project, "release impact: no shelf package changes in the lock"),)


def entries(repo: Path, projects: Sequence[str]) -> tuple[Entry, ...]:
    """Impact lines for each project in scope, read from the inventory packaged with this blueprint."""
    inventory = Inventory.from_json(INVENTORY.read_text(encoding="utf-8"))
    return tuple(row for project in projects for row in _impact_for_project(repo, project, inventory))
