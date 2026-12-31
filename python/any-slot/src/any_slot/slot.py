from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, Self

if TYPE_CHECKING:
    from types import TracebackType

    from any_lease import Held

    from any_slot.model import Claim, Save, SavedWork, SlotInfo

__all__ = ["Slot", "SlotHost"]


class SlotHost(Protocol):
    def finish(self, slot: Slot, save: Save | None) -> SlotInfo: ...

    def keep(self, slot: Slot, why: str) -> SlotInfo: ...

    def note_writer(self, slot: Slot, pgid: int) -> None: ...

    def forget_writer(self, slot: Slot, pgid: int) -> None: ...


class Slot:
    def __init__(self, host: SlotHost, claim: Claim, held: Held) -> None:
        self.name = claim.name
        self.path = claim.path
        self.owner = claim.owner
        self.ticket = claim.ticket
        self.at = claim.at
        self.fresh = claim.fresh
        self.saved: tuple[SavedWork, ...] = ()
        self.restored = False
        self._host = host
        self._held: Held | None = held

    @property
    def holding(self) -> bool:
        return self._held is not None

    def finish(self, save: Save | None = None) -> SlotInfo:
        return self._host.finish(self, save)

    def keep(self, why: str) -> SlotInfo:
        return self._host.keep(self, why)

    def note_writer(self, pgid: int) -> None:
        self._host.note_writer(self, pgid)

    def forget_writer(self, pgid: int) -> None:
        self._host.forget_writer(self, pgid)

    def drop_lease(self) -> None:
        held, self._held = self._held, None
        if held is not None:
            held.release()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, kind: type[BaseException] | None, _value: BaseException | None, _trace: TracebackType | None) -> None:
        if not self.holding:
            return
        if kind is not None:
            self.drop_lease()
            return
        try:
            self.finish()
        except BaseException:
            self.drop_lease()
            raise
