from __future__ import annotations

import json
import time
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Literal, assert_never

from beads_client import Bd, BdError, CloseOutcome, NewBead

from any_tracker.graph import reaches
from any_tracker.model import Claim, Held, Item, Revision, fingerprint
from any_tracker.tracker import TrackerError, cycle, failed, key_held, stale

if TYPE_CHECKING:
    from collections.abc import Sequence

    from beads_client import Bead


NO_BODY = "(no description)"
MARK = "[any-tracker]"
PARKED = "parked"
BLOCKS = "blocks"


@dataclass(frozen=True)
class Graph:
    parent: str = ""
    needs: tuple[str, ...] = ()
    blocked_by: tuple[str, ...] = ()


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


def _status(bead: Bead) -> Literal["open", "in_progress", "closed"]:
    return "closed" if bead.status == "closed" else "in_progress" if bead.status == "in_progress" else "open"


def _parked(bead: Bead) -> str:
    value = bead.metadata.get(PARKED, "")
    return value if isinstance(value, str) else ""


def _held(bead: Bead, *, written_in: bool, graph: Graph = Graph()) -> Held:
    touched = bool(bead.assignee) or bead.status == "in_progress" or written_in
    return Held(
        bead.id,
        bead.external_ref,
        fingerprint(bead.title, _read(bead.description), bead.acceptance_criteria),
        closed=bead.status == "closed",
        touched=touched,
        version=_version(bead.status, bead.assignee),
        close_reason=bead.close_reason,
        status=_status(bead),
        parent=graph.parent,
        needs=graph.needs,
        blocked_by=graph.blocked_by,
        holder=bead.assignee,
        lapsed=bead.status == "in_progress" and bead.lease_expired(time.time()),
        parked=_parked(bead),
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
            parent, needs = self._named(item)
            made = self._bd.create(
                NewBead(
                    item.title,
                    description=_written(item.body),
                    acceptance_criteria=item.acceptance,
                    labels=item.labels,
                    external_ref=item.key,
                    parent=parent,
                    deps=needs,
                    no_inherit_labels=True,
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
            return [_held(b, written_in=self._written_in(b)) for b in self._bd.ready(label) if not _parked(b)]
        except BdError as error:
            raise _failed(error) from error

    def children(self, parent_key: str, /) -> Sequence[Held]:
        try:
            return self._held_children(self._one(parent_key))
        except BdError as error:
            raise _failed(error) from error

    def _held_children(self, parent: Bead) -> Sequence[Held]:
        kids = self._bd.find(include_closed=True, parent=parent.id)
        known = {b.id: b.external_ref for b in kids} | {parent.id: parent.external_ref}
        shown = self._bd.show_many([b.id for b in kids])
        return sorted((self._read(shown[b.id], known) for b in kids), key=lambda h: h.key)

    def add_need(self, task: Held, on: Held, /) -> Held:
        try:
            return self._added(task, on)
        except BdError as error:
            raise _failed(error) from error

    def _added(self, task: Held, on: Held) -> Held:
        shown = self._bd.show_many([task.id, on.id])
        now, other = shown[task.id], shown[on.id]
        if now.parent != other.parent or not now.parent:
            msg = f"{now.external_ref!r} and {other.external_ref!r} do not share a parent"
            raise failed(msg)
        parent = self._bead(now.parent)
        kids = {h.key: h for h in self._held_children(parent)}
        if other.external_ref in kids[now.external_ref].needs:
            return kids[now.external_ref]
        if now.id == other.id or reaches({k: h.needs for k, h in kids.items()}, other.external_ref, now.external_ref):
            msg = f"{now.external_ref!r} needing {other.external_ref!r} would close a cycle"
            raise cycle(msg)
        self._bd.add_dep(now.id, other.id)
        return self._read(self._bead(now.id), {parent.id: parent.external_ref, other.id: other.external_ref})

    def drop_need(self, task: Held, on: Held, /) -> Held:
        try:
            self._bd.remove_dep(task.id, on.id)
            return self._read(self._bead(task.id))
        except BdError as error:
            raise _failed(error) from error

    def unpark(self, task: Held, /) -> Held:
        try:
            bead = self._bead(task.id)
            if not _parked(bead):
                msg = f"{task.id} is not parked"
                raise stale(msg)
            self._bd.update(task.id, unset_metadata=[PARKED], if_status=bead.status, if_assignee=bead.assignee)
            return self._read(self._bead(task.id))
        except BdError as error:
            raise _failed(error) from error

    def park(self, claim: Claim, reason: str, /) -> Held:
        self._acts_as(claim.holder)
        note = " ".join(reason.split())[:200] or "parked"
        try:
            self._still_held(claim)
            self._bd.update(claim.id, set_metadata={PARKED: note}, if_assignee=claim.holder)
            if not self._bd.unclaim(claim.id, if_assignee=claim.holder):
                msg = f"{claim.id} is no longer held by {claim.holder}"
                raise stale(msg)
            return self._read(self._bead(claim.id))
        except BdError as error:
            raise _failed(error) from error

    def claim(self, task: Held, holder: str, /) -> Claim:
        self._acts_as(holder)
        try:
            self._free(task.id)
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

    def _free(self, bead_id: str) -> None:
        found = self._bd.show(bead_id)
        if found is not None and (_parked(found) or self._unclosed(found)):
            msg = f"{bead_id} is parked or waits on tasks that are not closed"
            raise stale(msg)

    def _bead(self, bead_id: str) -> Bead:
        found = self._bd.show(bead_id)
        if found is None:
            msg = f"{bead_id} does not exist"
            raise failed(msg)
        return found

    def _one(self, key: str) -> Bead:
        every = self._holders(key)
        holders = [b for b in every if b.status != "closed"] or list(every)
        if not holders:
            msg = f"no task holds the key {key!r}"
            raise failed(msg)
        return holders[0]

    def _named(self, item: Item) -> tuple[str, tuple[str, ...]]:
        if not item.parent:
            if item.needs:
                msg = f"{item.key!r} needs tasks but has no parent"
                raise failed(msg)
            return "", ()
        parent = self._one(item.parent).id
        siblings = {b.external_ref: b.id for b in self._bd.find(include_closed=True, parent=parent)}
        if outside := [k for k in item.needs if k not in siblings]:
            msg = f"{item.key!r} needs {outside} outside its parent {item.parent!r}"
            raise failed(msg)
        return parent, tuple(siblings[k] for k in item.needs)

    def _unclosed(self, bead: Bead) -> Sequence[str]:
        blocking = [d for d in bead.dependencies if d.type == BLOCKS]
        unknown = [d.id for d in blocking if not d.status]
        later = self._bd.show_many(unknown) if unknown else {}
        return [d.id for d in blocking if (d.status or later[d.id].status) != "closed"]

    def _read(self, bead: Bead, known: dict[str, str] | None = None) -> Held:
        keys: dict[str, str] = dict(known or {})
        blocking = [d for d in bead.dependencies if d.type == BLOCKS]
        wanted = [i for i in dict.fromkeys([bead.parent, *(d.id for d in blocking)]) if i and i not in keys]
        keys |= {i: b.external_ref for i, b in self._bd.show_many(wanted).items()}
        unclosed = set(self._unclosed(bead))
        needs = sorted(keys[d.id] for d in blocking)
        blocked = sorted(keys[i] for i in unclosed)
        graph = Graph(keys[bead.parent] if bead.parent else "", tuple(needs), tuple(blocked))
        return _held(bead, written_in=self._written_in(bead), graph=graph)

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
