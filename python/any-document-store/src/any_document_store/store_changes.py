from __future__ import annotations

from typing import TYPE_CHECKING

from content_digest import digest_bytes

from any_document_store.document_store import CreateOnlyError, Delete, Put, StaleError

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

    from any_document_store.document_store import Format


def record_id(name: str) -> str:
    if not name or any(part in {"", ".", ".."} for part in name.split("/")) or "\\" in name or "\0" in name:
        message = f"invalid record id: {name!r}"
        raise ValueError(message)
    return name


def validate_changes(changes: Sequence[Put | Delete], seen: Mapping[str, str | None]) -> None:
    names = [record_id(change.id) for change in changes]
    for name in seen:
        record_id(name)
    if len(set(names)) != len(names):
        message = "duplicate record id in changes"
        raise ValueError(message)
    if missing := set(names) - seen.keys():
        message = f"changed records missing from seen: {', '.join(sorted(missing))}"
        raise ValueError(message)


def holds(change: Put | Delete, current: Mapping[str, str], codec: Format) -> bool:
    stored = current.get(change.id)
    if isinstance(change, Delete):
        return stored is None
    return stored is not None and stored == digest_bytes(codec.encode(change.id, change.document), length=64)


def pending_changes(
    changes: Sequence[Put | Delete],
    current: Mapping[str, str],
    seen: Mapping[str, str | None],
    create_only: Callable[[str], bool],
    codec: Format,
) -> list[Put | Delete]:
    pending = [change for change in changes if not holds(change, current, codec)]
    if not pending:
        return []
    if moved := {name for name, expected in seen.items() if current.get(name) != expected}:
        raise StaleError(moved)
    if immutable := {change.id for change in pending if create_only(change.id) and (change.id in current or isinstance(change, Delete))}:
        message = f"publication is create-only: {', '.join(sorted(immutable))}"
        raise CreateOnlyError(message)
    return pending


def put_digests(changes: Sequence[Put | Delete], current: Mapping[str, str]) -> dict[str, str]:
    return {change.id: current[change.id] for change in changes if isinstance(change, Put)}
