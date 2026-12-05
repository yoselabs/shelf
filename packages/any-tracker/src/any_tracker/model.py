"""The two plain records the plan reads: what is wanted, and what the tracker holds."""

from __future__ import annotations

import json
from dataclasses import dataclass

from content_digest import digest_text


def fingerprint(title: str, body: str, acceptance: str = "") -> str:
    """A hash of a task's title, body and acceptance, line endings and outer blanks aside, so a tracker that trims still reads equal."""
    parts = [part.replace("\r\n", "\n").strip() for part in (title, body, acceptance)]
    return digest_text(json.dumps(parts), length=16)  # a list, so no part can run into the next


@dataclass(frozen=True)
class Item:
    """A task the caller wants, keyed by ``key`` (held by the tracker as its external ref).

    ``owed`` False says the work is done: the task closes. A done item with a title refreshes the task's text first when it differs;
    one with no title leaves the text alone.

    ``acceptance`` is what must be true for the task to be done, written by the caller who knows it. An item with a title, owed or
    done, cannot leave it empty (a write carries all three); a done item with no title
    writes nothing.
    """

    key: str
    title: str = ""
    body: str = ""
    labels: tuple[str, ...] = ()
    owed: bool = True
    acceptance: str = ""

    def __post_init__(self) -> None:
        if not self.key.strip():
            msg = "an item needs a key"
            raise ValueError(msg)
        if self.owed and not self.title.strip():
            msg = f"an owed item needs a title: {self.key!r}"
            raise ValueError(msg)
        if self.title.strip() and not self.acceptance.strip():
            msg = f"an item with a title needs acceptance, what must be true for it to be done: {self.key!r}"
            raise ValueError(msg)

    @property
    def fingerprint(self) -> str:
        return fingerprint(self.title, self.body, self.acceptance)


@dataclass(frozen=True)
class Held:
    """One task as the tracker holds it, read once: plain data, never a live client, so a cached read can stand in for a fresh one.

    ``version`` is the tracker's opaque mark of the state this was read in; every write presents it and a stale one is refused.
    ``touched`` is True when someone claimed or started the task or wrote in it.
    """

    id: str
    key: str
    fingerprint: str
    closed: bool = False
    touched: bool = False
    version: str = ""
    close_reason: str = ""  # why a closed task was closed, as the tracker recorded it ("" when open or unrecorded)


@dataclass(frozen=True)
class Revision:
    """One state of a task's text, as the tracker's own history recorded it."""

    at: str
    title: str
    body: str
    closed: bool
    acceptance: str = ""
