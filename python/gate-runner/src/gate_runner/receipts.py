from __future__ import annotations

import fcntl
import json
from contextlib import contextmanager
from typing import TYPE_CHECKING

from atomic_io import atomic_write_json
from content_digest import digest

from gate_runner.suite_results import json_object, test_ids

if TYPE_CHECKING:
    from collections.abc import Generator
    from pathlib import Path

VERSION = 1
KEY_LENGTH = 32


def key(**parts: object) -> str:
    return digest(parts, length=KEY_LENGTH)


class Receipts:
    def __init__(self, path: Path, *, keep: int = 50) -> None:
        self._path = path
        self._keep = keep

    def has(self, name: str, key: str) -> bool:
        return key in self._recorded_passes().get(name, [])

    def remembers(self, name: str) -> bool:
        return bool(self._recorded_passes().get(name))

    def record(self, name: str, key: str) -> tuple[str, ...]:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._locked():
            receipts = self._recorded_passes()
            receipts[name] = [key, *(k for k in receipts.get(name, []) if k != key)][: self._keep]
            failures = self._failures()
            self._write(receipts, failures)
            return tuple(failures.get(name, {}).get(key, []))

    def record_failure(self, name: str, key: str, ids: list[str]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._locked():
            failures = self._failures()
            previous = failures.get(name, {})
            recent = {key: sorted(set(ids) | set(previous.get(key, [])))}
            recent.update((k, v) for k, v in previous.items() if k != key)
            failures[name] = dict(list(recent.items())[: self._keep])
            receipts = self._recorded_passes()
            if name in receipts:
                receipts[name] = [k for k in receipts[name] if k != key]
            self._write(receipts, failures)

    def _write(self, receipts: dict[str, list[str]], failures: dict[str, dict[str, list[str]]]) -> None:
        data: dict[str, object] = {"version": VERSION, "receipts": receipts}
        if failures:
            data["failures"] = failures
        atomic_write_json(self._path, data, indent=1)

    def _failures(self) -> dict[str, dict[str, list[str]]]:
        return {
            name: {key: test_ids(ids) for key, ids in json_object(keys).items()}
            for name, keys in json_object(self._read().get("failures")).items()
        }

    @contextmanager
    def _locked(self) -> Generator[None]:
        with self._path.with_name(self._path.name + ".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield

    def _read(self) -> dict[str, object]:
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return json_object(data)

    def _recorded_passes(self) -> dict[str, list[str]]:
        return {name: test_ids(keys) for name, keys in json_object(self._read().get("receipts")).items()}
