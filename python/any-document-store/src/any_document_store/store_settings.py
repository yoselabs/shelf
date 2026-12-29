from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence
    from contextlib import AbstractContextManager
    from pathlib import Path

    from any_document_store.document_store import Format


@dataclass(frozen=True, kw_only=True)
class FileSettings:
    format: Format
    journal: Path
    envelope: str
    guard: Callable[[], AbstractContextManager[object]]
    create_only: Callable[[str], bool]
    retain: Callable[[Path], bool]
    prefix: str
    directories: tuple[str, ...] = ()
    validate: Callable[[set[Path]], None] | None = None
    files: Callable[[], Mapping[str, bytes]] | None = None
    prepare: Callable[[Sequence[Path]], Callable[[], None]] | None = None
    retention_order: Callable[[Path], tuple[bool, str]] = lambda path: (False, str(path))
    invalid_journal: str = "invalid or unsupported"
