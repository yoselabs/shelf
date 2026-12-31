from __future__ import annotations

from typing import TYPE_CHECKING

from any_slot.model import SlotInfo

if TYPE_CHECKING:
    from pathlib import Path

    from any_lease import Leases

    from any_slot.evidence import Evidence
    from any_slot.tree import Tree

__all__ = ["View", "lease_key"]


def lease_key(name: str) -> str:
    return f"slot:{name}"


class View:
    def __init__(self, evidence: Evidence, tree: Tree, leases: Leases, root: Path) -> None:
        self._evidence = evidence
        self._tree = tree
        self._leases = leases
        self._root = root

    def live(self, name: str, *, held: bool = False) -> SlotInfo:
        path = self._root / name
        evidence = self._evidence.read(name)
        files = self._tree.files(path)
        owner, ticket, why = (str(evidence.get(key, "")) for key in ("owner", "ticket", "why"))
        if evidence.get("suspect"):
            return SlotInfo(name, path, "broken", owner, ticket, files, why)
        if not held and self._busy(name):
            return SlotInfo(name, path, "acquired", owner, ticket, files, why)
        if files:
            return SlotInfo(name, path, "dirty", owner, ticket, files, why)
        prepared = "inputs" in evidence and evidence["inputs"] == self._tree.digest(path)
        return SlotInfo(name, path, "ready" if prepared else "unprepared", owner, ticket, (), why)

    def broken(self, name: str) -> SlotInfo:
        path = self._root / ".broken" / name
        return SlotInfo(name, path, "broken", why=str(self._evidence.read(name).get("why", "")), files=self._tree.files(path))

    def _busy(self, name: str) -> bool:
        probe = self._leases.try_claim(lease_key(name), label="peek")
        if probe is None:
            return True
        probe.release()
        return False
