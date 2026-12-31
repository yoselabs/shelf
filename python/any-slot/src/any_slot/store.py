from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from pydantic import TypeAdapter, ValidationError

from any_slot.errors import StateDamagedError

if TYPE_CHECKING:
    from pathlib import Path

__all__ = ["Store", "Verdict"]


@dataclass(frozen=True, slots=True)
class Verdict:
    at: float
    ok: bool
    step: str
    output: str


_FLOATS = TypeAdapter(list[float])
_STRINGS = TypeAdapter(list[str])
_VERDICT = TypeAdapter(Verdict)


class Store:
    def __init__(self, root: Path) -> None:
        self._root = root

    def retired(self) -> list[float]:
        return self._read(self._root / "breaker.json", _FLOATS, [])

    def add_retired(self, when: float) -> None:
        self._save(self._root / "breaker.json", _FLOATS.dump_json([*self.retired(), when]))

    def finished(self) -> frozenset[str]:
        return frozenset(self._read(self._root / "finished.json", _STRINGS, []))

    def add_finished(self, ticket: str) -> None:
        self._save(self._root / "finished.json", _STRINGS.dump_json(sorted(self.finished() | {ticket})))

    def verdict(self, commit: str) -> Verdict | None:
        return self._read(self._root / "probe" / f"{commit}.json", _VERDICT, None)

    def add_verdict(self, commit: str, verdict: Verdict) -> None:
        self._save(self._root / "probe" / f"{commit}.json", _VERDICT.dump_json(verdict))

    @staticmethod
    def _read[T, D](path: Path, adapter: TypeAdapter[T], default: D) -> T | D:
        try:
            return adapter.validate_json(path.read_bytes())
        except FileNotFoundError:
            return default
        except ValidationError as exc:
            raise StateDamagedError(str(path), exc.errors()[0]["msg"]) from exc

    @staticmethod
    def _save(path: Path, data: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        scratch = path.with_name(f"{path.name}.tmp")
        scratch.write_bytes(data)
        scratch.replace(path)
