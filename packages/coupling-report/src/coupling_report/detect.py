"""The detectors: pure functions from a `Snapshot` (and its `Layout`) to report items. Every item is static (see `report`)."""

from __future__ import annotations

from collections import defaultdict
from typing import TYPE_CHECKING, Any

from . import scc
from .thresholds import THRESHOLDS

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from .model import Import, Snapshot
    from .units import Layout

# parent -> (importing unit, imported unit) -> the statements between them
Cross = dict[str, dict[tuple[str, str], list["Import"]]]


def cross_unit_imports(snapshot: Snapshot, layout: Layout) -> Cross:
    """Each import statement filed under the lowest package that holds both ends, between the two units of that package."""
    cross: Cross = defaultdict(lambda: defaultdict(list))
    for statement in snapshot.imports:
        found = layout.parent_and_units(statement.importer, statement.imported)
        if found is not None:
            parent, a, b = found
            cross[parent][(a, b)].append(statement)
    return cross


def _kind(size: int) -> tuple[str, str]:
    return ("mutual", "mutual-pair") if size == THRESHOLDS["mutual_units"] else ("cluster", "unit-cycle-cluster")


def module_cycles(snapshot: Snapshot) -> list[dict[str, Any]]:  # Any: the report is JSON-shaped data
    edges: dict[str, set[str]] = defaultdict(set)
    for statement in snapshot.imports:
        edges[statement.importer].add(statement.imported)
    return [
        {"modules": members, "size": len(members), "kind": _kind(len(members))[0], "pattern": _kind(len(members))[1]}
        for members in scc.cycles(edges)
    ]


def folder_cycles(cross: Cross) -> list[dict[str, Any]]:  # Any: the report is JSON-shaped data
    items = []
    for parent in sorted(cross):
        edges: dict[str, set[str]] = defaultdict(set)
        for a, b in cross[parent]:
            edges[a].add(b)
        for members in scc.cycles(edges):
            inside = {(a, b): len(found) for (a, b), found in cross[parent].items() if a in members and b in members}
            kind, pattern = _kind(len(members))
            items.append(
                {
                    "parent": parent,
                    "units": members,
                    "size": len(members),
                    "kind": kind,
                    "pattern": pattern,
                    "statements": sum(inside.values()),
                    "edges": [{"from": a, "to": b, "statements": n} for (a, b), n in sorted(inside.items())],
                }
            )
    return items


def _fans(pairs: Mapping[tuple[str, str], list[Import]]) -> tuple[dict[str, set[str]], dict[str, set[str]]]:
    fan_in: dict[str, set[str]] = defaultdict(set)
    fan_out: dict[str, set[str]] = defaultdict(set)
    for a, b in pairs:
        fan_in[b].add(a)
        fan_out[a].add(b)
    return fan_in, fan_out


def hubs(cross: Cross) -> list[dict[str, Any]]:  # Any: the report is JSON-shaped data
    items = []
    for parent in sorted(cross):
        fan_in, fan_out = _fans(cross[parent])
        items.extend(
            {
                "pattern": "fan-in-hub",
                "parent": parent,
                "unit": unit,
                "fan_in": len(importers),
                "fan_out": len(fan_out.get(unit, ())),
                "importers": sorted(importers),
            }
            for unit, importers in fan_in.items()
            if len(importers) >= THRESHOLDS["hub_min_fan_in"]
        )
    return sorted(items, key=lambda h: (-h["fan_in"], h["unit"]))


def prefix_groups(layout: Layout) -> list[dict[str, Any]]:  # Any: the report is JSON-shaped data
    items = []
    for label, members in sorted(layout.group_members.items()):
        parent, _, star = label.rpartition(".")
        prefix = star.removesuffix("_*")
        items.append(
            {
                "pattern": "flat-prefix-group",
                "parent": parent,
                "prefix": prefix,
                "modules": members,
                "candidate_package": f"{parent}.{prefix}" if parent else prefix,
                "existing_package": (f"{parent}.{prefix}" if parent else prefix) in layout.packages,
            }
        )
    return items


def shared_base_layers(snapshot: Snapshot, layout: Layout) -> list[str]:
    """Layers importing no other layer that most others import: everything may import them, so they are no composition target."""
    layers = {layout.layer_of(m) for m in snapshot.modules}
    importers: dict[str, set[str]] = defaultdict(set)
    has_out: set[str] = set()
    for statement in snapshot.imports:
        own, target = layout.layer_of(statement.importer), layout.layer_of(statement.imported)
        if own != target:
            importers[target].add(own)
            has_out.add(own)
    percent = THRESHOLDS["base_layer_min_importer_percent"]
    return sorted(
        layer
        for layer in layers
        if layer not in has_out and len(importers[layer]) * 100 >= percent * (len(layers) - 1) and importers[layer]
    )


def composition_roots(
    snapshot: Snapshot, layout: Layout, tests: Mapping[str, list[str]], bases: Iterable[str] = ()
) -> list[dict[str, Any]]:  # Any: the report is JSON-shaped data
    skip = set(bases)
    reached: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    for statement in snapshot.imports:
        own = layout.layer_of(statement.importer)
        target = layout.layer_of(statement.imported)
        if own == target or target in skip:
            continue
        unit = layout.unit_of(statement.imported, target) if target in layout.packages else statement.imported
        if unit is not None:
            reached[statement.importer][target].add(unit)
    items = []
    for module, layers in reached.items():
        reaches = {layer: len(units) for layer, units in layers.items() if len(units) >= THRESHOLDS["root_min_units"]}
        if reaches:
            items.append(
                {
                    "pattern": "composition-root",
                    "module": module,
                    "layer": layout.layer_of(module),
                    "reaches": dict(sorted(reaches.items())),
                    "also_imports": {layer: len(units) for layer, units in sorted(layers.items()) if layer not in reaches},
                    "tests": tests.get(module, []),
                }
            )
    return sorted(items, key=lambda r: (-max(r["reaches"].values()), r["module"]))


def _offender(statement: Import) -> dict[str, Any]:
    return {"importer": statement.importer, "imported": statement.imported, "line": statement.line, "text": statement.text}


def _layers_order(pairs: Mapping[tuple[str, str], list[Import]]) -> list[str]:
    """Top to bottom: importers above what they import; inside a cycle the least-imported unit goes on top (a heuristic, no minimal cut)."""
    edges: dict[str, set[str]] = defaultdict(set)
    for a, b in pairs:
        edges[a].add(b)
    fan_in, fan_out = _fans(pairs)
    order: list[str] = []
    for component in reversed(scc.components(edges)):
        order.extend(sorted(component, key=lambda u: (len(fan_in.get(u, ())) - len(fan_out.get(u, ())), u)))
    return order


def contracts(cross: Cross) -> list[dict[str, Any]]:  # Any: the report is JSON-shaped data
    """Per folder: the imports an `independence` contract over its units flags, and a `layers` draft with the upward imports."""
    items: list[dict[str, Any]] = []
    for parent in sorted(cross):
        pairs = cross[parent]
        flagged = sorted((s for found in pairs.values() for s in found), key=lambda s: (s.importer, s.imported, s.line))
        units = sorted({u for pair in pairs for u in pair})
        items.append(
            {
                "type": "independence",
                "parent": parent,
                "units": units,
                "blocked_by_flat_prefix_groups": [u for u in units if u.endswith("_*")],
                "count": len(flagged),
                "offenders": [_offender(s) for s in flagged],
            }
        )
        order = _layers_order(pairs)
        position = {unit: i for i, unit in enumerate(order)}
        upward = sorted(
            (s for (a, b), found in pairs.items() if position[a] > position[b] for s in found),
            key=lambda s: (s.importer, s.imported, s.line),
        )
        if upward:
            items.append(
                {
                    "type": "layers",
                    "parent": parent,
                    "order": order,
                    "order_basis": "heuristic: inside a cycle the least-imported unit is placed on top; the minimal cut is not computed",
                    "count": len(upward),
                    "offenders": [_offender(s) for s in upward],
                }
            )
    return items
