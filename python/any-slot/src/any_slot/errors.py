from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence

__all__ = [
    "BrokenLimitError",
    "DirtySlotError",
    "DiskLowError",
    "EnvironmentUnavailableError",
    "KeptLimitError",
    "NeedsPersonError",
    "NoFreeSlotError",
    "NotConfirmedError",
    "PoolUnstableError",
    "RepoNotReadyError",
    "SaveFailedError",
    "SlotError",
    "SlotReusedError",
    "StateDamagedError",
]


class SlotError(Exception):
    pass


class NoFreeSlotError(SlotError):
    def __init__(self, reasons: Sequence[str] = ()) -> None:
        super().__init__("no free slot: " + "; ".join(reasons) if reasons else "no free slot")
        self.reasons = tuple(reasons)


class DirtySlotError(SlotError):
    def __init__(self, name: str, files: Sequence[str]) -> None:
        super().__init__(f"{name} has leftovers: {', '.join(files[:10])}")
        self.name = name
        self.files = tuple(files)


class SlotReusedError(SlotError):
    def __init__(self, owner: str) -> None:
        super().__init__(f"no slot holds the work of {owner}: it was used by another run and nothing was saved")
        self.owner = owner


class RepoNotReadyError(SlotError):
    def __init__(self, step: str, output: str) -> None:
        super().__init__(f"the commit is not ready: {step} fails in a fresh checkout too; no slot was marked broken")
        self.step = step
        self.output = output


class EnvironmentUnavailableError(SlotError):
    def __init__(self, step: str, output: str) -> None:
        super().__init__(f"{step} failed for a reason outside the slot and the commit; nothing was blamed")
        self.step = step
        self.output = output


class NeedsPersonError(SlotError):
    def __init__(self, name: str, why: str) -> None:
        super().__init__(f"{name} waits for a person: {why}")
        self.name = name
        self.why = why


class PoolUnstableError(SlotError):
    def __init__(self, retired: int, window_s: float) -> None:
        super().__init__(f"{retired} slots were retired in {window_s:.0f} seconds; no more are replaced until someone looks")
        self.retired = retired


class BrokenLimitError(SlotError):
    def __init__(self, kept: Sequence[str]) -> None:
        super().__init__(f"{len(kept)} broken slots with unsaved work are kept ({', '.join(kept)}); look at them first")
        self.kept = tuple(kept)


class KeptLimitError(SlotError):
    def __init__(self, tickets: Sequence[str]) -> None:
        super().__init__(f"{len(tickets)} tickets have kept work nobody has looked at ({', '.join(tickets)})")
        self.tickets = tuple(tickets)


class DiskLowError(SlotError):
    def __init__(self, free_gb: float, floor_gb: float) -> None:
        super().__init__(f"{free_gb:.1f} GB free is below the floor of {floor_gb:.1f} GB")
        self.free_gb = free_gb
        self.floor_gb = floor_gb


class SaveFailedError(SlotError):
    def __init__(self, why: str) -> None:
        super().__init__(f"saving failed, nothing was touched: {why}")
        self.why = why


class NotConfirmedError(SlotError):
    def __init__(self, files: Sequence[str]) -> None:
        super().__init__(f"the files to discard are not the ones confirmed: {', '.join(files[:10])}")
        self.files = tuple(files)


class StateDamagedError(SlotError):
    def __init__(self, where: str, why: str) -> None:
        super().__init__(f"{where} is damaged ({why}); a person must look before the pool trusts it")
        self.where = where
        self.why = why
