from __future__ import annotations

import json
from dataclasses import asdict, replace
from typing import TYPE_CHECKING, Protocol

from atomic_io import atomic_replace_json

from any_ticket_loop.model import Row, State

if TYPE_CHECKING:
    from pathlib import Path


class Store(Protocol):
    def read(self) -> State: ...

    def write(self, state: State) -> None: ...


class MemoryStore:
    def __init__(self) -> None:
        self._state = State()

    def read(self) -> State:
        return State(dict(self._state.rows), self._state.streak)

    def write(self, state: State) -> None:
        self._state = State(dict(state.rows), state.streak)


class JsonStore:
    """One file, replaced atomically on every write: after a crash the file is the old state or the new one, never half of either."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def read(self) -> State:
        if not self._path.exists():
            return State()
        data = json.loads(self._path.read_text(encoding="utf-8"))
        return State({k: Row(**v) for k, v in data["rows"].items()}, int(data["streak"]))

    def write(self, state: State) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        atomic_replace_json(self._path, {"rows": {k: asdict(r) for k, r in state.rows.items()}, "streak": state.streak}, indent=1, sort_keys=True)


def with_row(state: State, row: Row) -> State:
    return replace(state, rows={**state.rows, row.key: row})


def without(state: State, key: str) -> State:
    return replace(state, rows={k: r for k, r in state.rows.items() if k != key})
