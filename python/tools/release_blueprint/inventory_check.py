from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint.release_inventory import Inventory, build_inventory

if TYPE_CHECKING:
    from collections.abc import Mapping

INVENTORY = "src/blueprint/data/release_inventory.json"
POLICY = "src/blueprint/shelf_sources.toml"


def inventories(manifests: Mapping[str, str], policy: str, recorded: str) -> tuple[Inventory, Inventory]:
    return Inventory.from_json(recorded), build_inventory(manifests, {}, removal_map=policy)
