from __future__ import annotations

from typing import TYPE_CHECKING, Literal, Protocol

if TYPE_CHECKING:
    from collections.abc import Sequence

    from any_tracker.model import Claim, Held, Item, Revision

ErrorKind = Literal["stale", "key_held", "failed", "cycle"]


class TrackerError(Exception):
    kind: ErrorKind = "failed"

    def __init__(self, text: str, ids: tuple[str, ...] = ()) -> None:
        super().__init__(f"{self.kind}: {text}")
        self.text = text
        self.ids = ids


class StaleError(TrackerError):
    kind: ErrorKind = "stale"


class KeyHeldError(TrackerError):
    kind: ErrorKind = "key_held"


class Tracker(Protocol):
    def list(self, label: str, /) -> Sequence[Held]: ...

    def create(self, item: Item, /) -> str: ...

    def update(self, held: Held, item: Item, /) -> Held: ...

    def close(self, held: Held, reason: str, /) -> Held: ...

    def reopen(self, held: Held, /) -> Held: ...

    def comment(self, held: Held, text: str, /) -> None: ...

    def history(self, held: Held, /) -> Sequence[Revision]: ...


class Dispatch(Protocol):
    def ready(self, label: str, /) -> Sequence[Held]: ...

    def claim(self, task: Held, holder: str, /) -> Claim: ...

    def renew(self, claim: Claim, /) -> None: ...

    def release(self, claim: Claim, /) -> None: ...

    def close_claimed(self, claim: Claim, reason: str, /) -> Held: ...

    def park(self, claim: Claim, reason: str, /) -> Held: ...


class Graph(Protocol):
    def children(self, parent_key: str, /) -> Sequence[Held]: ...

    def add_need(self, task: Held, on: Held, /) -> Held: ...

    def drop_need(self, task: Held, on: Held, /) -> Held: ...

    def unpark(self, task: Held, /) -> Held: ...


class CycleError(TrackerError):
    kind: ErrorKind = "cycle"


def cycle(text: str) -> TrackerError:
    return CycleError(text)


def stale(text: str) -> TrackerError:
    return StaleError(text)


def key_held(text: str, ids: tuple[str, ...]) -> TrackerError:
    return KeyHeldError(text, ids)


def failed(text: str) -> TrackerError:
    return TrackerError(text)
