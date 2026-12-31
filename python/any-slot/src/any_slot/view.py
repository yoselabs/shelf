from __future__ import annotations

from typing import TYPE_CHECKING

from any_slot.errors import StateDamagedError
from any_slot.model import SlotInfo

if TYPE_CHECKING:
    from pathlib import Path

    from any_lease import Leases

    from any_slot.evidence import Evidence
    from any_slot.tree import Tree
    from any_slot.writers import Writers

__all__ = ["View", "lease_key"]


def lease_key(name: str) -> str:
    return f"slot:{name}"


class View:
    def __init__(self, evidence: Evidence, tree: Tree, leases: Leases, writers: Writers, root: Path) -> None:
        self._writers = writers
        self._evidence = evidence
        self._tree = tree
        self._leases = leases
        self._root = root

    def live(self, name: str) -> SlotInfo:
        return self._live(name, held=False)

    def live_while_held(self, name: str) -> SlotInfo:
        return self._live(name, held=True)

    def _live(self, name: str, *, held: bool) -> SlotInfo:
        path = self._root / name
        files = self._tree.files(path)
        try:
            evidence = self._evidence.read(name)
            self._writers.holders(path)
        except StateDamagedError as exc:
            return SlotInfo(name, path, "dirty", files=files, why=str(exc))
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
        try:
            why = str(self._evidence.read(name).get("why", ""))
        except StateDamagedError as exc:
            why = str(exc)
        return SlotInfo(name, path, "broken", why=why, files=self._tree.files(path))

    def unfit(self, name: str) -> str:
        try:
            evidence = self._evidence.read(name)
            self._writers.holders(self._root / name)
        except StateDamagedError as exc:
            return f"{name} waits for a person: {exc}"
        if evidence.get("suspect"):
            return f"{name} waits for a person: {evidence.get('why', 'suspect')}"
        return ""

    def _busy(self, name: str) -> bool:
        probe = self._leases.try_claim(lease_key(name), label="peek")
        if probe is None:
            return True
        probe.release()
        return False
