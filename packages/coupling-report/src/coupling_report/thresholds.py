"""The numbers the detectors judge by. Each was read off the a2kay slice map (docs/research/a2kay-slice-map.md), and each
anti-pattern in the catalog quotes its own."""

from __future__ import annotations

THRESHOLDS: dict[str, int] = {
    # two units importing each other: the map found nine such pairs
    "mutual_units": 2,
    # three or more units in one cycle cannot be layered until a back-edge is cut: the map found one of twelve
    "cluster_min_units": 3,
    # a unit that this many siblings import: the map's smallest reported hub (addressing) had five
    "hub_min_fan_in": 5,
    # a flat group of this many modules sharing a prefix: the map's smallest groups (entity, discovery, history) had three
    "prefix_group_min_modules": 3,
    # a module importing this many units of one other layer: the map's smallest roots (routers.meta, mcp.resources) had four to six
    "root_min_units": 4,
    # a layer that imports no other layer and is imported by at least this percent of the others is a shared base (`a2kay.core`),
    # not a place a composition root composes; a heuristic, set so a base everyone imports does not make every module a root
    "base_layer_min_importer_percent": 50,
}
