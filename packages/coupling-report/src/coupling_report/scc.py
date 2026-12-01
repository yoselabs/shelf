"""Strongly connected components (Tarjan, iterative: a deep import chain must not hit the recursion limit)."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator, Mapping


def _pop_component(stack: list[str], on_stack: set[str], root: str) -> list[str]:
    members = []
    while True:
        member = stack.pop()
        on_stack.discard(member)
        members.append(member)
        if member == root:
            return sorted(members)


def components(edges: Mapping[str, Iterable[str]]) -> list[list[str]]:
    """Every component of the graph, each sorted, dependencies first (a component comes after those it points into)."""
    adjacency = {node: sorted(set(targets)) for node, targets in edges.items()}
    for targets in list(adjacency.values()):
        for target in targets:
            adjacency.setdefault(target, [])
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    found: list[list[str]] = []

    def enter(node: str) -> tuple[str, Iterator[str]]:
        index[node] = low[node] = len(index)
        stack.append(node)
        on_stack.add(node)
        return node, iter(adjacency[node])

    for start in sorted(adjacency):
        if start in index:
            continue
        work = [enter(start)]
        while work:
            node, targets = work[-1]
            for target in targets:
                if target not in index:
                    work.append(enter(target))
                    break
                if target in on_stack:
                    low[node] = min(low[node], index[target])
            else:
                work.pop()
                if work:
                    low[work[-1][0]] = min(low[work[-1][0]], low[node])
                if low[node] == index[node]:
                    found.append(_pop_component(stack, on_stack, node))
    return found


def cycles(edges: Mapping[str, Iterable[str]]) -> list[list[str]]:
    """The components with more than one node (a self-import is not a cycle here), ordered by their first member."""
    return sorted(c for c in components(edges) if len(c) > 1)
