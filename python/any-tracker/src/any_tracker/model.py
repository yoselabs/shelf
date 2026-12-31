from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Literal

from content_digest import digest_text


def fingerprint(title: str, body: str, acceptance: str = "") -> str:
    parts = [part.replace("\r\n", "\n").strip() for part in (title, body, acceptance)]
    return digest_text(json.dumps(parts), length=16)


@dataclass(frozen=True)
class Item:
    key: str
    title: str = ""
    body: str = ""
    labels: tuple[str, ...] = ()
    owed: bool = True
    acceptance: str = ""
    parent: str = ""
    needs: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.key.strip():
            msg = "an item needs a key"
            raise ValueError(msg)
        if self.parent == self.key or self.key in self.needs:
            msg = f"an item cannot be its own parent or need itself: {self.key!r}"
            raise ValueError(msg)
        if len(set(self.needs)) != len(self.needs):
            msg = f"an item lists a need twice: {self.key!r}"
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
    id: str
    key: str
    fingerprint: str
    closed: bool = False
    touched: bool = False
    version: str = ""
    close_reason: str = ""
    status: Literal["open", "in_progress", "closed"] = "open"
    parent: str = ""
    needs: tuple[str, ...] = ()
    blocked_by: tuple[str, ...] = ()
    holder: str = ""
    lapsed: bool = False
    parked: str = ""


@dataclass(frozen=True)
class Revision:
    at: str
    title: str
    body: str
    closed: bool
    acceptance: str = ""


@dataclass(frozen=True)
class Claim:
    id: str
    holder: str
