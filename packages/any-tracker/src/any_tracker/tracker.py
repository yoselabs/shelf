"""The tracker protocol and its one error."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal, Protocol

if TYPE_CHECKING:
    from collections.abc import Sequence

    from any_tracker.model import Held, Item, Revision

ErrorKind = Literal["stale", "key_held", "failed"]


class TrackerError(Exception):
    """A tracker refused or could not be asked. ``kind`` says which: ``stale`` (the state a write was planned from changed, nothing
    was written), ``key_held`` (a create found its key already held; ``ids`` names the holders), ``failed`` (the tracker could not be
    asked or refused)."""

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
    """Tasks keyed by an external ref the tracker holds. Every write on an existing task takes the ``Held`` it was planned from and
    is refused with ``TrackerError("stale")`` when the task is no longer in that state; it returns the ``Held`` it leaves behind."""

    def list(self, label: str, /) -> Sequence[Held]:
        """Every task carrying ``label``, closed ones included."""
        ...

    def create(self, item: Item, /) -> str:
        """Make the task and return its id. ``key_held`` when any task, labelled or not, closed or not, holds the key already."""
        ...

    def update(self, held: Held, item: Item, /) -> Held:
        """Rewrite title, body and acceptance; the returned ``Held`` carries the fingerprint of what was written."""
        ...

    def close(self, held: Held, reason: str, /) -> Held: ...

    def reopen(self, held: Held, /) -> Held:
        """Set a closed task back to open; ``stale`` when it is not closed."""
        ...

    def comment(self, held: Held, text: str, /) -> None: ...

    def history(self, held: Held, /) -> Sequence[Revision]:
        """The states the task's text went through, oldest first; a write that changed nothing adds none."""
        ...


def stale(text: str) -> TrackerError:
    return StaleError(text)


def key_held(text: str, ids: tuple[str, ...]) -> TrackerError:
    return KeyHeldError(text, ids)


def failed(text: str) -> TrackerError:
    return TrackerError(text)
