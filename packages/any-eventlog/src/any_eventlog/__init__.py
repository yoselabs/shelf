"""An append-only event log whose current state is a fold over its events.

State is never a field: it is ``reduce`` over the events, in ``(ts, event_id)`` order, with one
declared reducer per event kind. The kinds are a closed enum, so a line of an undeclared kind, a
malformed line in the middle of the file, or two lines that share an ``event_id`` but differ, fails the
read loudly (a reader that skips what it does not understand reports a state that never existed).

Order comes from ``ts`` and ``event_id``, never from position in the file, so a git merge that
interleaves appended lines (``merge=union``) and an exact duplicate line change nothing.
A last line without its newline is a write a crash tore: it is not an event, the fold ignores it, and
the next append removes it. The bytes on disk are :mod:`jsonl_log`'s.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from functools import reduce
from pathlib import Path
from typing import TYPE_CHECKING

import jsonl_log

if TYPE_CHECKING:
    from collections.abc import Mapping

__all__ = ["Event", "EventLog", "EventLogError", "Reducer"]

_FIELDS = ("event_id", "ts", "actor", "kind", "data")


class EventLogError(Exception):
    """A log that cannot be folded; carries the file and, when one line is at fault, its byte offset."""

    def __init__(self, message: str, *, source: Path, offset: int | None = None) -> None:
        where = f"{source}@{offset}" if offset is not None else str(source)
        super().__init__(f"{where}: {message}")
        self.source = source
        self.offset = offset


@dataclass(frozen=True)
class Event[K: StrEnum]:
    """One fact. ``ts`` is any string that sorts in time order (an ISO-8601 UTC stamp); ``event_id`` is unique."""

    event_id: str
    ts: str
    actor: str
    kind: K
    data: Mapping[str, object]


#: A reducer takes the state so far and an event of its kind and returns the next state; it refuses with ``ValueError``.
type Reducer[K: StrEnum, S] = Callable[[S, Event[K]], S]


@dataclass(frozen=True)
class _Line:
    """What one complete line decoded to: an event as raw fields, or the reason it is not one."""

    fields: Mapping[str, object] | None
    error: str


def _decode(raw: bytes) -> _Line:
    try:
        loaded = json.loads(raw.decode("utf-8"))
    except ValueError as exc:  # UnicodeDecodeError and JSONDecodeError are both ValueError
        return _Line(None, f"not valid JSON ({exc})")
    if not isinstance(loaded, dict):
        return _Line(None, f"expected a JSON object, found {type(loaded).__name__}")
    missing = [name for name in _FIELDS if name not in loaded]
    if missing:
        return _Line(None, f"missing field(s): {', '.join(missing)}")
    if not isinstance(loaded["data"], dict) or not all(isinstance(loaded[name], str) for name in _FIELDS[:4]):
        return _Line(None, "event_id, ts, actor, kind must be strings and data an object")
    return _Line(loaded, "")


class EventLog[K: StrEnum, S]:
    """The log in one file, the declared kinds and reducers, and the state they fold to.

    ``reducers`` must name every member of ``kinds`` and nothing else: a kind without a reducer cannot be
    declared, so there is no event the fold would have to guess about.
    """

    def __init__(
        self,
        path: Path | str,
        kinds: type[K],
        reducers: Mapping[K, Reducer[K, S]],
        initial: S,
    ) -> None:
        declared, wanted = set(reducers), set(kinds)
        if declared != wanted:
            names = sorted(str(kind) for kind in declared ^ wanted)
            msg = f"reducers and kinds must match exactly; differing: {', '.join(names)}"
            raise ValueError(msg)
        self.path = Path(path)
        self._kinds = kinds
        self._reducers = reducers
        self._initial = initial

    def append(self, event: Event[K]) -> None:
        """Write one event as one line. An ``event`` whose kind is not of this log's enum raises ``ValueError``."""
        if not isinstance(event.kind, self._kinds):
            msg = f"{event.kind!r} is not a kind of {self._kinds.__name__}"
            raise ValueError(msg)  # noqa: TRY004 -- a refused argument, not a type bug
        row: dict[str, object] = {
            "event_id": event.event_id,
            "ts": event.ts,
            "actor": event.actor,
            "kind": str(event.kind),
            "data": dict(event.data),
        }
        self._close_torn_tail()
        _ = jsonl_log.Jsonl(self.path).append(row)

    def events(self) -> tuple[Event[K], ...]:
        """Every event, in fold order, exact duplicates dropped. Raises :class:`EventLogError` on anything else unreadable."""
        entries, _ = jsonl_log.read_from(self.path, _decode)
        parsed: list[tuple[int, Mapping[str, object]]] = []
        for entry in entries:
            if entry.data.fields is None:
                raise EventLogError(entry.data.error, source=self.path, offset=entry.start)
            parsed.append((entry.start, entry.data.fields))
        parsed.sort(key=lambda item: (str(item[1]["ts"]), str(item[1]["event_id"])))
        seen: dict[str, Mapping[str, object]] = {}
        kept: list[Event[K]] = []
        for offset, fields in parsed:
            event_id = str(fields["event_id"])
            first = seen.get(event_id)
            if first is None:
                seen[event_id] = fields
                kept.append(self._event(fields, offset))
            elif first != fields:
                msg = f"event_id {event_id!r} appears twice with different content"
                raise EventLogError(msg, source=self.path, offset=offset)
        return tuple(kept)

    def state(self) -> S:
        """The fold of :meth:`events` from the initial state. A reducer's ``ValueError`` becomes an :class:`EventLogError`."""
        return reduce(self._step, self.events(), self._initial)

    def _step(self, state: S, event: Event[K]) -> S:
        try:
            return self._reducers[event.kind](state, event)
        except ValueError as exc:
            msg = f"{event.kind!r} event {event.event_id!r} refused: {exc}"
            raise EventLogError(msg, source=self.path) from exc

    def _event(self, fields: Mapping[str, object], offset: int) -> Event[K]:
        try:
            kind = self._kinds(fields["kind"])
        except ValueError as exc:
            msg = f"unknown kind {fields['kind']!r}"
            raise EventLogError(msg, source=self.path, offset=offset) from exc
        data = fields["data"]
        if not isinstance(data, dict):
            msg = "data is not an object"
            raise EventLogError(msg, source=self.path, offset=offset)
        return Event(str(fields["event_id"]), str(fields["ts"]), str(fields["actor"]), kind, data)

    def _close_torn_tail(self) -> None:
        """Cut a crash-torn last line off, so the next line is not glued to it."""
        size = jsonl_log.cursor.size(self.path)
        if size == 0:
            return
        with self.path.open("rb") as handle:
            _ = handle.seek(size - 1)
            if handle.read(1) == b"\n":
                return
        _, whole = jsonl_log.read_from(self.path, _decode)
        os.truncate(self.path, whole)
