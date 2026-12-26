from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from beads_client.records import Bead


class TaskReadClient(Protocol):
    def show(self, task_id: str, /) -> Bead | None: ...


class ReadyReadClient(Protocol):
    def ready(self, label: str = "", /) -> list[Bead]: ...
