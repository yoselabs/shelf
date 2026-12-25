from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

_SHARED_FLOOR = 4
_EDGES_SHOWN = 12
_MIN_GROUPS = 2
_SHARED = "shared"


def _clusters(imports: Mapping[str, Sequence[str]], modules: Sequence[str]) -> list[list[str]]:
    kept = set(modules)
    links: dict[tuple[str, str], int] = {}
    degree = dict.fromkeys(modules, 0)
    for source in modules:
        for target in imports[source]:
            if target in kept:
                pair = (min(source, target), max(source, target))
                links[pair] = links.get(pair, 0) + 1
                degree[source] += 1
                degree[target] += 1
    total = sum(links.values())
    members = {m: [m] for m in modules}
    while links:
        gain, pair = min((degree[a] * degree[b] - 2 * total * weight, (a, b)) for (a, b), weight in links.items())
        if gain >= 0:
            break
        keep, gone = pair
        members[keep] += members.pop(gone)
        degree[keep] += degree.pop(gone)
        del links[pair]
        for old in sorted(p for p in links if gone in p):
            other = old[0] if old[1] == gone else old[1]
            merged = (min(keep, other), max(keep, other))
            links[merged] = links.get(merged, 0) + links.pop(old)
    return sorted((sorted(c) for c in members.values()), key=lambda c: (-len(c), c[0]))


def _cycle(graph: Mapping[str, set[str]]) -> list[str]:
    done: set[str] = set()

    def walk(node: str, path: list[str]) -> list[str]:
        if node in path:
            return [*path[path.index(node) :], node]
        if node in done:
            return []
        for after in sorted(graph.get(node, ())):
            if found := walk(after, [*path, node]):
                return found
        done.add(node)
        return []

    return next((found for start in sorted(graph) if (found := walk(start, []))), [])


def _cross(imports: Mapping[str, Sequence[str]], groups: Mapping[str, Sequence[str]]) -> list[str]:
    home = {module: name for name, members in groups.items() for module in members}
    edges = [(home[s], home[t], s, t) for s in sorted(home) for t in imports[s] if t in home and home[t] != home[s]]
    between = Counter((a, b) for a, b, _, _ in edges)
    both = sorted((e for e in edges if (e[1], e[0]) in between), key=lambda e: (sorted(e[:2]), between[e[:2]], e))
    lines = ["  imports that cross both ways (break these before the folders can be acyclic):"] if both else []
    lines += [f"    {a} -> {b}: {s} -> {t}" for a, b, s, t in both[:_EDGES_SHOWN]]
    if len(both) > _EDGES_SHOWN:
        lines.append(f"    and {len(both) - _EDGES_SHOWN} more")
    one_way: dict[str, set[str]] = {}
    for a, b in sorted(between):
        if (b, a) not in between:
            one_way.setdefault(a, set()).add(b)
    if cycle := _cycle(one_way):
        lines.append(f"  a longer cycle also remains: {' -> '.join(cycle)}")
    return lines


def proposal(folder: str, imports: Mapping[str, Sequence[str]]) -> str:
    modules = sorted(imports)
    fan_in = dict.fromkeys(modules, 0)
    for source in modules:
        for target in imports[source]:
            fan_in[target] += 1
    threshold = max(_SHARED_FLOOR, -(-len(modules) // 10))
    shared = [m for m in modules if fan_in[m] >= threshold]
    clusters = _clusters(imports, [m for m in modules if m not in shared])
    named = {f"group {i}": c for i, c in enumerate((c for c in clusters if len(c) > 1), 1)}
    if len(named) < _MIN_GROUPS:
        return ""
    ungrouped = sorted(m for c in clusters if len(c) == 1 for m in c)
    lines = [f"proposed grouping of {folder} (advice from its import graph, edit it; never judged):"]
    if shared:
        lines.append(f"  {_SHARED} (imported by {threshold}+ modules): {', '.join(shared)}")
    lines += [f"  {name} ({len(members)}): {', '.join(members)}" for name, members in named.items()]
    if ungrouped:
        lines.append(f"  ungrouped: {', '.join(ungrouped)}")
    return "\n".join([*lines, *_cross(imports, {**({_SHARED: shared} if shared else {}), **named})])
