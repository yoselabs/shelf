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


NO_BODY = "(no description)"  # a strict bd refuses an empty description; read back as an empty body
MARK = "[any-tracker]"  # last line of every comment this adapter writes


def _written(body: str) -> str:
    if body.strip() == NO_BODY:  # it would read back as empty, so every sync would plan a Rewrite
        msg = f"a body of {NO_BODY!r} is the placeholder for an empty body and cannot be written"
        raise failed(msg)
    return body if body.strip() else NO_BODY


def _read(description: str) -> str:
    return "" if description == NO_BODY else description


def _shown(r: Revision) -> tuple[str, str, bool, str]:
    return (r.title, r.body, r.closed, r.acceptance)


def _version(status: str, assignee: str) -> str:
    return json.dumps([status, assignee])


def _held(bead: Bead, *, written_in: bool) -> Held:
    touched = bool(bead.assignee) or bead.status == "in_progress" or written_in
    return Held(
        bead.id,
        bead.external_ref,
        fingerprint(bead.title, _read(bead.description), bead.acceptance_criteria),
        closed=bead.status == "closed",
        touched=touched,
        version=_version(bead.status, bead.assignee),
        close_reason=bead.close_reason,
    )


def _fence(held: Held) -> tuple[str, str]:
    try:
        status, assignee = json.loads(held.version)
    except (TypeError, ValueError):  # JSONDecodeError, or a value that is not a pair
        status = assignee = None
    if not isinstance(status, str) or not isinstance(assignee, str):
        msg = f"{held.id}: the version {held.version!r} was not read by this adapter"
        raise failed(msg)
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
            return [_held(b, written_in=self._written_in(b)) for b in self._bd.find(label=label, include_closed=True)]
        except BdError as error:
            raise _failed(error) from error

    def create(self, item: Item, /) -> str:
        try:
            if holders := [b.id for b in self._holders(item.key)]:
                msg = f"{item.key!r} is held by {', '.join(holders)}"
                raise key_held(msg, tuple(holders))
            made = self._bd.create(
                NewBead(
                    item.title,
                    description=_written(item.body),
                    acceptance_criteria=item.acceptance,
                    labels=item.labels,
                    external_ref=item.key,
                )
            )
            first = self._holders(item.key)[0]
            if first.id != made:  # the earliest keeps the key; each racer decides the same way, so exactly one is left
                self._bd.force_close(made, "duplicate key: another task took it first")
                msg = f"{item.key!r} was taken at the same time by {first.id}"
                raise key_held(msg, (first.id,))
        except BdError as error:
            raise _failed(error) from error
        return made

    def update(self, held: Held, item: Item, /) -> Held:
        status, assignee = _fence(held)
        try:
            self._bd.update(
                held.id,
                title=item.title,
                description=_written(item.body),
                acceptance=item.acceptance or None,  # a done item may carry none: leave the task's own
                if_status=status,
                if_assignee=assignee,
            )
        except BdError as error:
            raise _failed(error) from error
        return replace(held, fingerprint=item.fingerprint)

    def close(self, held: Held, reason: str, /) -> Held:
        status, assignee = _fence(held)
        try:
            self._bd.force_close(held.id, reason, if_status=status, if_assignee=assignee)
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
            self._bd.comment(held.id, f"{text}\n\n{MARK}")
        except BdError as error:
            raise _failed(error) from error

    def history(self, held: Held, /) -> Sequence[Revision]:
        try:
            states = [
                Revision(r.at, r.title, _read(r.description), r.status == "closed", r.acceptance_criteria)
                for r in self._bd.history(held.id)
            ]
        except BdError as error:
            raise _failed(error) from error
        # bd's own states also differ by in_progress and open, which a text history does not show
        return [s for i, s in enumerate(states) if i == 0 or _shown(s) != _shown(states[i - 1])]

    def _written_in(self, bead: Bead) -> bool:
        """Someone other than this adapter commented: its own comments carry ``MARK`` and do not count."""
        if bead.comment_count == 0:
            return False
        return any(MARK not in c.text for c in self._bd.comments(bead.id))

    def _holders(self, key: str) -> Sequence[Bead]:
        """Every bead holding the key, the earliest first: the one that keeps it when two were made at once."""
        return sorted(self._bd.find(include_closed=True, external_ref=key), key=lambda b: (b.created_at, b.id))
