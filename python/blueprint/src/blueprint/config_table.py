from __future__ import annotations

from datetime import date

from blueprint.config_unknown import Unknown, nearest


class Table:
    def __init__(self, data: object, at: str) -> None:
        self._data: dict[str, object] = {str(k): v for k, v in data.items()} if isinstance(data, dict) else {}
        self._at = at
        self._taken: set[str] = set()
        self._asked: set[str] = set()
        self._children: list[Table] = []

    def _take(self, key: str) -> object:
        self._asked.add(key)
        self._taken.add(key)
        return self._data.get(key)

    def _path(self, key: str) -> str:
        return f"{self._at}.{key}" if self._at else key

    def text(self, key: str) -> str:
        value = self._take(key)
        return value if isinstance(value, str) else ""

    def texts(self, key: str) -> tuple[str, ...]:
        value = self._take(key)
        items: list[object] = value if isinstance(value, list) else []
        return tuple(v for v in items if isinstance(v, str)) if all(isinstance(v, str) for v in items) else ()

    def flag(self, key: str) -> bool:
        return self._take(key) is True

    def number(self, key: str) -> float | None:
        value = self._take(key)
        return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None

    def count(self, key: str) -> int | None:
        value = self._take(key)
        return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None

    def day(self, key: str) -> date | None:
        value = self._take(key)
        return value if isinstance(value, date) else None

    def raw(self, key: str) -> object:
        return self._take(key)

    def table(self, key: str) -> Table:
        child = Table(self._take(key), self._path(key))
        self._children.append(child)
        return child

    def tables(self, key: str) -> tuple[Table, ...]:
        value = self._take(key)
        items: list[object] = value if isinstance(value, list) else []
        found = tuple(Table(v, f"{self._path(key)}[{i}]") for i, v in enumerate(items, 1) if isinstance(v, dict))
        self._children += found
        return found

    def names(self) -> tuple[str, ...]:
        self._taken |= set(self._data)
        return tuple(self._data)

    def texts_map(self, key: str) -> dict[str, str]:
        child = self.table(key)
        return {k: v for k in child.names() if isinstance(v := child.raw(k), str)}

    def unknown(self) -> list[Unknown]:
        mine = [
            Unknown(self._path(k), nearest(k, self._asked, f"{self._at}." if self._at else "")) for k in self._data if k not in self._taken
        ]
        return [*mine, *(p for c in self._children for p in c.unknown())]
