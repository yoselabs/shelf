from __future__ import annotations

THRESHOLDS: dict[str, int] = {
    "mutual_units": 2,
    "cluster_min_units": 3,
    "hub_min_fan_in": 5,
    "prefix_group_min_modules": 3,
    "root_min_units": 4,
    "base_layer_min_importer_percent": 50,
}
