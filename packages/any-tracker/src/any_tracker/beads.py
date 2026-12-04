"""The bd adapter: ``Tracker`` over beads-client. The only module that imports it; needs the ``beads`` extra."""

from __future__ import annotations

import json
from dataclasses import replace
from typing import TYPE_CHECKING

from beads_client import Bd, BdError, NewBead

from any_tracker.model import Held, Item, Revision, fingerprint
from any_tracker.tracker import TrackerError, failed, key_held, stale

if TYPE_CHECKING:
    from collections.abc import Sequence

    from beads_client import Bead


def _version(status: str, assignee: str) -> str:
    return json.dumps([status, assignee])


def _held(bead: Bead) -> Held:
    touched = bool(bead.assignee) or bead.status == "in_progress" or bead.comment_count > 0
    return Held(
        bead.id,
        bead.external_ref,
        fingerprint(bead.title, bead.description),
        closed=bead.status == "closed",
        touched=touched,
        version=_version(bead.status, bead.assignee),
    )


def _fence(held: Held) -> tuple[str, str]:
    status, assignee = json.loads(held.version)
    return status, assignee


def _failed(error: BdError) -> TrackerError:
    text = f"{error.kind}: {error.text}"
    return stale(text) if error.kind == "precondition" else failed(text)


class BeadsTracker:
    """Tasks are beads: the key is the external ref, the version is the (status, assignee) pair bd's ``--if-`` fences compare.

    bd keeps no external ref unique, so ``create`` looks the key up first and looks again after writing: a second holder that
    appeared in between is closed (the new one) and reported as ``key_held``, never left as a duplicate.
    """

    def __init__(self, bd: Bd) -> None:
        self._bd = bd

    def list(self, label: str, /) -> Sequence[Held]:
        try:
            return [_held(b) for b in self._bd.find(label=label, include_closed=True)]
        except BdError as error:
            raise _failed(error) from error

    def create(self, item: Item, /) -> str:
        try:
            if holders := self._holders(item.key):
                msg = f"{item.key!r} is held by {', '.join(holders)}"
                raise key_held(msg, tuple(holders))
            made = self._bd.create(NewBead(item.title, description=item.body, labels=item.labels, external_ref=item.key))
            if rivals := [i for i in self._holders(item.key) if i != made]:
                self._bd.close(made, "duplicate key: another task took it first")
                msg = f"{item.key!r} was taken at the same time by {', '.join(rivals)}"
                raise key_held(msg, tuple(rivals))
        except BdError as error:
            raise _failed(error) from error
        return made

    def update(self, held: Held, item: Item, /) -> Held:
        status, assignee = _fence(held)
        try:
            self._bd.update(held.id, title=item.title, description=item.body, if_status=status, if_assignee=assignee)
        except BdError as error:
            raise _failed(error) from error
        return replace(held, fingerprint=item.fingerprint)

    def close(self, held: Held, reason: str, /) -> Held:
        status, assignee = _fence(held)
        try:
            self._bd.close(held.id, reason, if_status=status, if_assignee=assignee)
        except BdError as error:
            raise _failed(error) from error
        return replace(held, closed=True, version=_version("closed", assignee))

    def reopen(self, held: Held, /) -> Held:
        _, assignee = _fence(held)
        try:
            self._bd.reopen(held.id, if_assignee=assignee)
        except BdError as error:
            raise _failed(error) from error
        return replace(held, closed=False, version=_version("open", assignee))

    def comment(self, held: Held, text: str, /) -> None:
        try:
            self._bd.comment(held.id, text)
        except BdError as error:
            raise _failed(error) from error

    def history(self, held: Held, /) -> Sequence[Revision]:
        try:
            states = [Revision(r.at, r.title, r.description, r.status == "closed") for r in self._bd.history(held.id)]
        except BdError as error:
            raise _failed(error) from error
        # bd's own states also differ by in_progress and open, which a text history does not show
        return [
            s
            for i, s in enumerate(states)
            if i == 0 or (s.title, s.body, s.closed) != (states[i - 1].title, states[i - 1].body, states[i - 1].closed)
        ]

    def _holders(self, key: str) -> Sequence[str]:
        return sorted(b.id for b in self._bd.find(include_closed=True, external_ref=key))
