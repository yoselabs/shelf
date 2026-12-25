from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

Migration = Callable[[dict[str, object]], dict[str, object]]


class UnknownVersionError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class Versioned:
    current: int
    migrations: Mapping[int, Migration] = field(default_factory=dict)
    key: str = "version"

    def __post_init__(self) -> None:
        if self.current < 1:
            message = f"current version {self.current} must be at least 1"
            raise ValueError(message)
        sources = sorted(self.migrations)
        if sources and (sources[0] < 1 or sources != list(range(sources[0], self.current))):
            message = f"migration sources {sources} must run from one version up to {self.current - 1} with no gap"
            raise ValueError(message)

    @property
    def readable(self) -> tuple[int, ...]:
        return (*sorted(self.migrations), self.current)

    def stamp(self, body: Mapping[str, object]) -> dict[str, object]:
        return {self.key: self.current, **body}

    def read(self, raw: Mapping[str, object]) -> dict[str, object]:
        found = raw.get(self.key) if isinstance(raw, Mapping) else None
        if type(found) is not int or found not in self.readable:
            raise UnknownVersionError(self._refusal(found, present=isinstance(raw, Mapping) and self.key in raw))
        body = {k: v for k, v in raw.items() if k != self.key}
        for step in range(found, self.current):
            body = self.migrations[step](body)
        return body

    def _refusal(self, found: object, *, present: bool) -> str:
        readable = ", ".join(map(str, self.readable))
        what = f"stored version {found!r}" if present else f"no {self.key!r} version key"
        newer = " (newer than this reader: update it)" if type(found) is int and found > self.current else ""
        return f"{what}{newer}; readable: {readable}; current: {self.current}"
