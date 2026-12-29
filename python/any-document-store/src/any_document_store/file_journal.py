from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Never

import any_yaml
from atomic_io import atomic_write_bytes, fsync_directory

from any_document_store.errors import DocumentStoreError

if TYPE_CHECKING:
    from collections.abc import Callable

    from any_document_store.document_store import Document, Plain


ENVELOPE_SIZE = 3


class ReloadRefusedError(DocumentStoreError, ValueError):
    pass


@dataclass(frozen=True)
class UndoImage:
    before: tuple[bytes, int] | None
    after: str | None


@dataclass
class UndoRecord:
    mutable: dict[Path, UndoImage]
    missing: set[Path]
    planned: set[Path]
    witnesses: dict[Path, tuple[int, int]]
    directories: set[Path]

    def paths(self) -> set[Path]:
        return set(self.mutable) | self.missing | self.planned | set(self.witnesses) | self.directories


def encode(record: UndoRecord, envelope: str) -> bytes:
    body: Plain = {
        "mutable": {
            str(path): {
                "before": None if image.before is None else {"bytes": image.before[0].hex(), "mode": image.before[1]},
                "after": image.after,
            }
            for path, image in sorted(record.mutable.items())
        },
        "missing": [str(path) for path in sorted(record.missing)],
        "planned": [str(path) for path in sorted(record.planned)],
        "witnesses": {str(path): {"dev": dev, "ino": ino} for path, (dev, ino) in sorted(record.witnesses.items())},
        "directories": [str(path) for path in sorted(record.directories)],
    }
    return any_yaml.dump([envelope, 1, body]).encode("utf-8")


def invalid(message: str) -> Never:
    raise ValueError(message)


def mapping(value: Plain, keys: set[str] | None = None) -> dict[str, Plain]:
    if not isinstance(value, dict) or (keys is not None and value.keys() != keys):
        invalid("invalid mapping fields")
    return dict(value)


def path_value(value: Plain) -> Path:
    if not isinstance(value, str) or not value or not Path(value).is_absolute() or ".." in Path(value).parts:
        invalid("invalid absolute path")
    return Path(value)


def path_set(value: Plain) -> set[Path]:
    if not isinstance(value, list):
        invalid("invalid path list")
    paths = {path_value(item) for item in value}
    if len(paths) != len(value):
        invalid("duplicate path")
    return paths


def integer(value: Plain, *, maximum: int | None = None) -> int:
    if type(value) is not int or value < 0 or (maximum is not None and value > maximum):
        invalid("invalid integer")
    return value


def image_value(value: Plain) -> UndoImage:
    item = mapping(value, {"before", "after"})
    before = None
    if item["before"] is not None:
        saved = mapping(item["before"], {"bytes", "mode"})
        raw = saved["bytes"]
        if not isinstance(raw, str) or re.fullmatch(r"(?:[0-9a-f]{2})*", raw) is None:
            invalid("invalid before bytes")
        before = bytes.fromhex(raw), integer(saved["mode"], maximum=0o7777)
    after = item["after"]
    if after is not None and (not isinstance(after, str) or re.fullmatch(r"[0-9a-f]{64}", after) is None):
        invalid("invalid after digest")
    if before is None and after is None:
        invalid("absent before and after")
    return UndoImage(before, after)


def decode_record(raw: Plain, envelope: str) -> UndoRecord:
    if not isinstance(raw, list) or len(raw) != ENVELOPE_SIZE or raw[0] != envelope or type(raw[1]) is not int or raw[1] != 1:
        invalid("unsupported envelope or version")
    body = mapping(raw[2], {"mutable", "missing", "planned", "witnesses", "directories"})
    mutable = {path_value(name): image_value(value) for name, value in mapping(body["mutable"]).items()}
    witnesses = {}
    for name, value in mapping(body["witnesses"]).items():
        witness = mapping(value, {"dev", "ino"})
        witnesses[path_value(name)] = integer(witness["dev"]), integer(witness["ino"])
    record = UndoRecord(mutable, path_set(body["missing"]), path_set(body["planned"]), witnesses, path_set(body["directories"]))
    if not witnesses.keys() <= record.planned or record.planned & mutable.keys():
        invalid("inconsistent destinations")
    return record


def decode(data: bytes, journal: Path, envelope: str, *, parse: Callable[[bytes], Document], invalid_journal: str) -> UndoRecord:
    try:
        record = decode_record(parse(data).value, envelope)
    except (ValueError, TypeError) as error:
        message = f"publication journal {journal} is {invalid_journal}: {error}"
        raise ReloadRefusedError(message) from error
    else:
        return record


def retain_undo(journal: Path, record: UndoRecord, envelope: str) -> None:
    atomic_write_bytes(journal, encode(record, envelope))


def forget_undo(journal: Path) -> None:
    journal.unlink()
    fsync_directory(journal.parent)
