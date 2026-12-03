"""The anti-pattern catalog, as data: id, detector, threshold, remedy and where the pattern was seen.

Only patterns seen in the a2kay slice map (docs/research/a2kay-slice-map.md) are here; one more needs its own evidence first.
Each threshold is the value in `THRESHOLDS` the named detector reads, so the catalog and the detectors cannot drift apart.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from .thresholds import THRESHOLDS

if TYPE_CHECKING:
    from .model import Antipattern

_MAP = "docs/research/a2kay-slice-map.md"

ANTIPATTERNS: tuple[Antipattern, ...] = (
    {
        "id": "mutual-pair",
        "detector": "folder_cycles, module_cycles: a cycle of exactly two units",
        "threshold": {"mutual_units": THRESHOLDS["mutual_units"]},
        "remedy": (
            "Cut the smaller direction (move the shared type to a third module, or pass the dependency in); "
            "until then the two are one slice."
        ),
        "seen_in": [
            f"{_MAP} §2: nine mutual pairs, e.g. graph<->files, entity<->links, retrieval<->search, jobs<->llm, content_checks<->excerpts",
        ],
    },
    {
        "id": "unit-cycle-cluster",
        "detector": "folder_cycles, module_cycles: a cycle of three or more units",
        "threshold": {"cluster_min_units": THRESHOLDS["cluster_min_units"]},
        "remedy": (
            "Cannot be layered or made independent until its back-edges are cut; "
            "find the minimal set of imports to cut before moving files."
        ),
        "seen_in": [
            (
                f"{_MAP} §2: one component of 12 slices (action_source, addressing, effective_trust, entity, files, graph, indexes, "
                "links, ontology_store, query_filter, suggest, validation)"
            ),
        ],
    },
    {
        "id": "fan-in-hub",
        "detector": "hubs: a unit imported by this many sibling units",
        "threshold": {"hub_min_fan_in": THRESHOLDS["hub_min_fan_in"]},
        "remedy": "Keep the hub small and import-free of its importers (a kernel); a hub inside a cycle is the first thing to split.",
        "seen_in": [
            f"{_MAP} §1: fan-in graph 21, files 10, content_checks 8, ontology_store 7, addressing 5",
        ],
    },
    {
        "id": "flat-prefix-group",
        "detector": "prefix_groups: flat modules of one folder sharing a name prefix",
        "threshold": {"prefix_group_min_modules": THRESHOLDS["prefix_group_min_modules"]},
        "remedy": (
            "Move the group into a subpackage named by the prefix; "
            "import-linter's independence contract rejects a wildcard over flat modules until then."
        ),
        "seen_in": [
            f"{_MAP} §1: graph_* (6 modules), entity_* (3), discovery_* (3), history_* (3)",
            f"{_MAP} §4: import-linter rejects `a2kay.services.history_*` (a wildcard can only replace a whole module)",
        ],
    },
    {
        "id": "composition-root",
        "detector": "composition_roots: a module importing this many units of one other layer, with the test files importing it",
        "threshold": {
            "root_min_units": THRESHOLDS["root_min_units"],
            "base_layer_min_importer_percent": THRESHOLDS["base_layer_min_importer_percent"],
        },
        "remedy": (
            "Expected at the edge (app, routers): keep it thin and out of the layers below; "
            "every test importing it reaches all those units. "
            "A shared base layer (imports no layer, imported by most) is not counted as a target."
        ),
        "seen_in": [
            (
                f"{_MAP} §3: routers.entity (20 service slices, 45 test files), app (13 slices, 83 test files), "
                "routers.admin (15), routers.graph (12)"
            ),
        ],
    },
)
