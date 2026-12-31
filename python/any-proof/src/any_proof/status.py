from __future__ import annotations

from typing import TYPE_CHECKING

from any_proof.artifacts import verify
from any_proof.freshness import stale_reason
from any_proof.model import Item, PointStatus, State, Waiver

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

    from any_proof.model import Evidence, Point
    from any_proof.repo import Repo
    from any_proof.store import Found


def item_state(item: Item, point: Point, repo: Repo, tip: str, directory: Path) -> tuple[State, tuple[str, ...]]:
    for artifact in item.artifacts:
        problem = verify(artifact, directory)
        if problem is not None:
            return State.failed, (problem,)
    reason = stale_reason(item, point, repo, tip)
    if reason is not None:
        return State.stale, (reason,)
    if item.status in {State.stale, State.unproven, State.waived}:
        return State.unproven, ("the stored item does not claim proof",)
    return item.status, (item.summary,) if item.summary else ()


def status(
    found: Found | None,
    points: Sequence[Point],
    repo: Repo,
    tip: str,
    waivers: Sequence[Waiver] = (),
) -> tuple[PointStatus, ...]:
    by_point = {i.acceptance: i for i in found.evidence.items} if found is not None else {}
    waiver_for = {w.acceptance: w for w in waivers}
    out = []
    for point in points:
        item = by_point.get(point.acceptance)
        if item is None or found is None:
            state, reasons, items = State.unproven, ("no proof has been made",), ()
        else:
            state, reasons = item_state(item, point, repo, tip, found.directory)
            items = (item,)
        waiver = waiver_for.get(point.acceptance)
        if waiver is not None and state is not State.proven:
            out.append(PointStatus(point.acceptance, State.waived, reasons, items, waiver))
        else:
            out.append(PointStatus(point.acceptance, state, reasons, items))
    return tuple(out)


def stale_items(evidence: Evidence, points: Sequence[Point], repo: Repo, tip: str) -> list[str]:
    by_point = {p.acceptance: p for p in points}
    return [
        item.id
        for item in evidence.items
        if item.acceptance not in by_point or stale_reason(item, by_point[item.acceptance], repo, tip) is not None
    ]
