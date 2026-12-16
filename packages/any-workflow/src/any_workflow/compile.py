"""Compile a validated workflow to a plan: the order nodes run in and the edges a retry may take back."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from any_workflow.model import Node, Workflow, fail

if TYPE_CHECKING:
    from collections.abc import Mapping

__all__ = ["Plan", "Step", "compile_plan"]


@dataclass(frozen=True, slots=True)
class Step:
    """A node in run order. ``back_to`` is the earlier node a failure returns to, ``max_tries`` how often this node may run."""

    node: Node
    back_to: str
    max_tries: int


@dataclass(frozen=True, slots=True)
class Plan:
    """The workflow's steps in run order, ``final`` nodes last, pinned to the workflow's digest."""

    name: str
    version: int
    digest: str
    steps: tuple[Step, ...]

    def render(self) -> str:
        """The plan as text, one step per line: what a dry run prints."""
        lines = [f"{self.name} v{self.version} {self.digest}"]
        for number, step in enumerate(self.steps, start=1):
            node = step.node
            how = f"{node.kind}/{node.exec}" if node.exec else node.kind
            notes = [f"after {', '.join(node.depends_on)}"] if node.depends_on else []
            if node.when:
                notes.append(f"when {node.when}")
            if node.foreach:
                notes.append(f"for each {node.foreach}")
            if step.back_to:
                notes.append(f"on failure back to {step.back_to}, at most {step.max_tries - 1} more")
            if node.final:
                notes.append("always runs")
            lines.append(f"{number:>2}. {node.id} [{how}]" + (f" ({'; '.join(notes)})" if notes else ""))
        return "\n".join(lines)


def compile_plan(workflow: Workflow) -> Plan:
    """Order the nodes (dependencies first, declaration order otherwise, ``final`` last) and check every retry goes back."""
    by_id = {n.id: n for n in workflow.nodes}
    ordered = _order(workflow.nodes)
    steps: list[Step] = []
    for node in ordered:
        retry = node.retry
        if retry and retry.goto != node.id and retry.goto not in _ancestors(node.id, by_id):
            fail(f"nodes.{node.id}.retry.goto", f"{retry.goto!r} is not an earlier node this one depends on")
        steps.append(Step(node, retry.goto if retry else "", (retry.max + 1) if retry else 1))
    return Plan(workflow.name, workflow.version, workflow.digest, tuple(steps))


def _order(nodes: tuple[Node, ...]) -> list[Node]:
    done: list[Node] = []
    placed: set[str] = set()
    pending = [n for n in nodes if not n.final] + [n for n in nodes if n.final]
    while pending:
        ready = next((n for n in pending if all(d in placed for d in n.depends_on)), None)
        if ready is None:
            fail(f"nodes.{pending[0].id}.depends_on", f"cycle among {sorted(n.id for n in pending)}")
        pending.remove(ready)
        placed.add(ready.id)
        done.append(ready)
    return done


def _ancestors(node_id: str, by_id: Mapping[str, Node]) -> set[str]:
    seen: set[str] = set()
    stack = list(by_id[node_id].depends_on)
    while stack:
        current = stack.pop()
        if current not in seen:
            seen.add(current)
            stack.extend(by_id[current].depends_on)
    return seen
