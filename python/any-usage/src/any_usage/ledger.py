from __future__ import annotations

import fcntl
import json
import os
import stat
from contextlib import contextmanager
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from any_usage.row import RESERVED, Row

if TYPE_CHECKING:
    from collections.abc import Generator
    from decimal import Decimal
    from pathlib import Path

_NOTE_KEYS = frozenset(("attempt_id", "disposition"))
_CHUNK = 1 << 16


class LedgerError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class _Note:
    attempt_id: str
    disposition: str

    def to_json(self) -> dict[str, str | int | float | bool | None]:
        return {"attempt_id": self.attempt_id, "disposition": self.disposition}


@dataclass(slots=True)
class _Entry:
    row: Row
    held: Decimal | None = None
    verdict: str | None = None

    @property
    def settled(self) -> bool:
        return self.row.state != RESERVED

    def folded(self) -> Row:
        row = self.row
        if self.settled and row.reserved_usd is None and self.held is not None:
            row = replace(row, reserved_usd=self.held)
        return row if self.verdict is None else replace(row, disposition=self.verdict)


def _parse(line: bytes) -> Row | _Note:
    record: dict[str, object]
    match json.loads(line.decode("utf-8")):
        case dict() as loaded:
            record = loaded
        case _:
            message = "a ledger line must be a JSON object"
            raise ValueError(message)
    if record.keys() != _NOTE_KEYS:
        return Row.from_json(record)
    attempt_id: object = record["attempt_id"]
    disposition: object = record["disposition"]
    if not isinstance(attempt_id, str) or not isinstance(disposition, str) or not attempt_id or not disposition:
        message = "an annotation needs an attempt_id and a disposition, both non-empty strings"
        raise ValueError(message)
    return _Note(attempt_id, disposition)


def _apply(entries: dict[str, _Entry], record: Row | _Note) -> bool:
    entry = entries.get(record.attempt_id)
    if isinstance(record, _Note):
        if entry is None or not entry.settled:
            message = f"attempt {record.attempt_id} is not settled, so it cannot be annotated"
            raise LedgerError(message)
        changed = entry.folded().disposition != record.disposition
        entry.verdict = record.disposition
        return changed
    if entry is None:
        entries[record.attempt_id] = _Entry(record, held=None if record.state != RESERVED else record.reserved_usd)
        return True
    if record.state == RESERVED:
        message = f"attempt {record.attempt_id} is already in the ledger"
        raise LedgerError(message)
    if entry.settled:
        if entry.row != record:
            message = f"conflicting attempt evidence for {record.attempt_id}"
            raise LedgerError(message)
        return False
    entry.row = record
    return True


def _read_all(descriptor: int) -> bytes:
    chunks: list[bytes] = []
    offset = 0
    while chunk := os.pread(descriptor, _CHUNK, offset):
        chunks.append(chunk)
        offset += len(chunk)
    return b"".join(chunks)


class Ledger:
    def __init__(self, path: Path) -> None:
        self._path = path

    @property
    def path(self) -> Path:
        return self._path

    def reserve(self, row: Row) -> Row:
        if row.state != RESERVED:
            message = f"a reservation has state {RESERVED!r}, got {row.state!r}"
            raise ValueError(message)
        return self._record(row)

    def settle(self, row: Row) -> Row:
        if row.state == RESERVED:
            message = "a settled row cannot have state 'reserved'"
            raise ValueError(message)
        return self._record(row)

    def annotate(self, attempt_id: str, disposition: str) -> Row:
        if not disposition:
            message = "disposition must not be empty"
            raise ValueError(message)
        return self._record(_Note(attempt_id, disposition))

    def read(self) -> tuple[Row, ...]:
        with self._opened(os.O_RDONLY, fcntl.LOCK_SH) as descriptor:
            entries, _ = self._fold(b"" if descriptor is None else _read_all(descriptor), strict=True)
        return tuple(entry.folded() for entry in entries.values())

    def salvage(self) -> tuple[tuple[Row, ...], tuple[int, ...]]:
        with self._opened(os.O_RDONLY, fcntl.LOCK_SH) as descriptor:
            entries, bad = self._fold(b"" if descriptor is None else _read_all(descriptor), strict=False)
        return tuple(entry.folded() for entry in entries.values()), tuple(bad)

    def _record(self, record: Row | _Note) -> Row:
        self._path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with self._opened(os.O_RDWR | os.O_APPEND | os.O_CREAT, fcntl.LOCK_EX) as descriptor:
            if descriptor is None:
                message = f"{self._path}: the ledger vanished while it was being opened"
                raise LedgerError(message)
            entries, _ = self._fold(_read_all(descriptor), strict=True)
            if isinstance(record, _Note) and record.attempt_id not in entries:
                raise KeyError(record.attempt_id)
            if _apply(entries, record):
                line = (json.dumps(record.to_json(), sort_keys=True, allow_nan=False) + "\n").encode("utf-8")
                while line:
                    line = line[os.write(descriptor, line) :]
                os.fsync(descriptor)
        return entries[record.attempt_id].folded()

    def _fold(self, raw: bytes, *, strict: bool) -> tuple[dict[str, _Entry], list[int]]:
        entries: dict[str, _Entry] = {}
        bad: list[int] = []
        *whole, torn = raw.split(b"\n")
        for number, line in enumerate(whole, 1):
            try:
                _apply(entries, _parse(line))
            except ValueError as error:
                if strict:
                    message = f"{self._path}:{number}: {error}"
                    raise LedgerError(message) from error
                bad.append(number)
        if torn:
            if strict:
                message = f"{self._path}:{len(whole) + 1}: torn line, no newline at its end"
                raise LedgerError(message)
            bad.append(len(whole) + 1)
        return entries, bad

    @contextmanager
    def _opened(self, flags: int, lock: int) -> Generator[int | None]:
        try:
            descriptor = os.open(self._path, flags | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
        except FileNotFoundError:
            yield None
            return
        except OSError as error:
            message = f"{self._path}: cannot open the ledger ({error.strerror}); a symlink is refused"
            raise LedgerError(message) from error
        try:
            if not stat.S_ISREG(os.fstat(descriptor).st_mode):
                message = f"{self._path}: the ledger must be a regular file"
                raise LedgerError(message)
            fcntl.flock(descriptor, lock)
            yield descriptor
        finally:
            os.close(descriptor)
