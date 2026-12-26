from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint import ratchet

if TYPE_CHECKING:
    from pathlib import Path

PATH = ".config/setting-ignores.json"


def held(repo: Path) -> frozenset[tuple[str, str]]:
    found = repo / PATH
    record = ratchet.read_record(found.read_text(encoding="utf-8") if found.is_file() else None)
    if not isinstance(record, dict):
        return frozenset()
    return frozenset((key.partition(" ")[0], key.partition(" ")[2]) for key in record)
