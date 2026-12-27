from __future__ import annotations

import json
import time
from dataclasses import replace
from typing import TYPE_CHECKING, assert_never

from beads_client import Bd, BdError, CloseOutcome, NewBead

from any_tracker.model import Claim, Held, Item, Revision, fingerprint
from any_tracker.tracker import TrackerError, failed, key_held, stale

if TYPE_CHECKING:
    from collections.abc import Sequence

    from beads_client import Bead


NO_BODY = "(no description)"
MARK = "[any-tracker]"


def _written(body: str) -> str:
    if body.strip() == NO_BODY:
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
    except (TypeError, ValueError):
        status = assignee = None
    if not isinstance(status, str) or not isinstance(assignee, str):
        msg = f"{held.id}: the version {held.version!r} was not read by this adapter"
        raise failed(msg)
    return status, assignee


def _failed(error: BdError) -> TrackerError:
    text = f"{error.kind}: {error.text}"
    return stale(text) if error.kind == "precondition" else failed(text)


def _close_refusal(outcome: CloseOutcome, msg: str) -> TrackerError:
    match outcome:
        case CloseOutcome.CLAIM_LOST | CloseOutcome.ALREADY_CLOSED:
            return stale(msg)
        case CloseOutcome.CLOSED | CloseOutcome.BLOCKED | CloseOutcome.MISSING:
            return failed(msg)
        case _:
            assert_never(outcome)


class BeadsTracker:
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
            if first.id != made:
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
                acceptance=item.acceptance,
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
        return [s for i, s in enumerate(states) if i == 0 or _shown(s) != _shown(states[i - 1])]

    def ready(self, label: str, /) -> Sequence[Held]:
        try:
            return [_held(b, written_in=self._written_in(b)) for b in self._bd.ready(label)]
        except BdError as error:
            raise _failed(error) from error

    def claim(self, task: Held, holder: str, /) -> Claim:
        self._acts_as(holder)
        try:
            if not self._bd.claim(task.id) and not self._retaken(task.id):
                msg = f"{task.id} is not free to claim"
                raise stale(msg)
        except BdError as error:
            raise _failed(error) from error
        return Claim(task.id, holder)

    def renew(self, claim: Claim, /) -> None:
        self._acts_as(claim.holder)
        try:
            self._still_held(claim)
            self._bd.heartbeat(claim.id)
        except BdError as error:
            raise _failed(error) from error

    def release(self, claim: Claim, /) -> None:
        self._acts_as(claim.holder)
        try:
            if not self._bd.unclaim(claim.id, if_assignee=claim.holder):
                msg = f"{claim.id} is no longer held by {claim.holder}"
                raise stale(msg)
        except BdError as error:
            raise _failed(error) from error

    def close_claimed(self, claim: Claim, reason: str, /) -> Held:
        self._acts_as(claim.holder)
        try:
            result = self._bd.close_owned(claim.id, reason, if_assignee=claim.holder)
            bead = self._bd.show(claim.id) if result.outcome is CloseOutcome.CLOSED else None
        except BdError as error:
            raise _failed(error) from error
        if bead is None:
            msg = f"{claim.id} was not closed: {result.outcome.value} {result.detail}".strip()
            raise _close_refusal(result.outcome, msg)
        return _held(bead, written_in=True)

    def _acts_as(self, holder: str) -> None:
        if holder != self._bd.actor:
            msg = f"this tracker acts as {self._bd.actor!r} and cannot claim for {holder!r}; use one tracker per holder"
            raise failed(msg)

    def _retaken(self, bead_id: str) -> bool:
        found = self._bd.show(bead_id)
        if found is None or found.status != "in_progress" or not found.lease_expired(time.time()):
            return False
        return bead_id in self._bd.reclaim(ids=[bead_id]) and self._bd.claim(bead_id)

    def _still_held(self, claim: Claim) -> None:
        found = self._bd.show(claim.id)
        if found is None or found.status != "in_progress" or found.assignee != claim.holder:
            msg = f"{claim.id} is no longer held by {claim.holder}"
            raise stale(msg)

    def _written_in(self, bead: Bead) -> bool:
        if bead.comment_count == 0:
            return False
        return any(MARK not in c.text for c in self._bd.comments(bead.id))

    def _holders(self, key: str) -> Sequence[Bead]:
        return sorted(self._bd.find(include_closed=True, external_ref=key), key=lambda b: (b.created_at, b.id))
