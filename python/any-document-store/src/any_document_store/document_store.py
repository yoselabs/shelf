from __future__ import annotations

import json
from dataclasses import dataclass
from itertools import starmap
from math import copysign
from typing import TYPE_CHECKING, Protocol, assert_never

from content_digest import digest, digest_bytes

from any_document_store.errors import DocumentStoreError

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Mapping, Sequence

type Plain = bool | int | float | str | list[Plain] | dict[str, Plain] | None


class FormatError(DocumentStoreError, ValueError):
    pass


class MemoMismatchError(DocumentStoreError, RuntimeError):
    pass


class CreateOnlyError(DocumentStoreError, ValueError):
    pass


@dataclass(frozen=True)
class Document:
    value: Plain
    body: str | None = None


@dataclass(frozen=True)
class MemoRejected:
    error: TypeError | ValueError | RecursionError


@dataclass(frozen=True)
class Unreadable:
    reason: str
    data: bytes
    error: ValueError


@dataclass(frozen=True)
class Stored:
    digest: str
    content: Document | Unreadable

    def value(self) -> Plain:
        if isinstance(self.content, Unreadable):
            raise self.content.error
        return self.content.value


@dataclass(frozen=True)
class View:
    id: str
    documents: Mapping[str, Stored]


class Format(Protocol):
    name: str
    suffix: str

    @property
    def stamp(self) -> str: ...

    def decode(self, data: bytes) -> Document: ...

    def encode(self, name: str, document: Document, /) -> bytes: ...


@dataclass(frozen=True)
class Put:
    id: str
    document: Document


@dataclass(frozen=True)
class Delete:
    id: str


class StaleError(DocumentStoreError, ValueError):
    def __init__(self, ids: Collection[str]) -> None:
        self.ids = frozenset(ids)
        super().__init__(f"stale records: {', '.join(sorted(ids))}")


class Store(Protocol):
    def get(self, ids: Collection[str] | None = None) -> Mapping[str, Stored]: ...

    def save(
        self, changes: Sequence[Put | Delete], *, seen: Mapping[str, str | None], accept: Callable[[], None] | None = None
    ) -> Mapping[str, str]: ...


class DocumentSource(Protocol):
    def files(self, at: str | None = None) -> Mapping[str, bytes]: ...


class Memo(Protocol):
    def get_many(self, keys: Collection[str]) -> Mapping[str, bytes]: ...

    def put_many(self, items: Mapping[str, bytes]) -> None: ...


class NoMemo:
    def get_many(self, keys: Collection[str]) -> Mapping[str, bytes]:
        _ = keys
        return {}

    def put_many(self, items: Mapping[str, bytes]) -> None:
        _ = items


@dataclass(frozen=True)
class Read:
    contents: Mapping[str, bytes]

    def files(self, at: str | None = None) -> Mapping[str, bytes]:
        if at is not None:
            message = f"files already read have no old state {at}"
            raise ValueError(message)
        return self.contents


class DocumentStore:
    def __init__(self, source: DocumentSource, codec: Format, memo: Memo, *, verify: bool) -> None:
        self.source, self.format, self.memo, self.verify = source, codec, memo, verify

    def read(self, at: str | None = None) -> View:
        files = {name: data for name, data in self.source.files(at).items() if name.endswith(self.format.suffix)}
        head = f"{self.format.name}\0{self.format.stamp}\0".encode()
        keys = {name: digest_bytes(head + data, length=64) for name, data in files.items()}
        known = self.memo.get_many(set(keys.values()))
        fresh: dict[str, bytes] = {}
        result: dict[str, Stored] = {}
        for name, data in files.items():
            key = keys[name]
            content = recalled(known[key]) if key in known else None
            if content is None:
                content = self.decoded(data)
                if isinstance(content, Document) and (text := remembered(content)) is not None:
                    fresh[key] = text
            elif self.verify:
                self.compare(name, content, self.decoded(data))
            result[name] = Stored(digest_bytes(data, length=64), content)
        self.memo.put_many(fresh)
        return View(digest(sorted([ascii(name), stored.digest] for name, stored in result.items()), length=64), result)

    def compare(self, name: str, recalled: Document, now: Document | Unreadable) -> None:
        if isinstance(now, Document) and now.body == recalled.body and identical(now.value, recalled.value):
            return
        raise MemoMismatchError(name)

    def decoded(self, data: bytes) -> Document | Unreadable:
        try:
            return self.format.decode(data)
        except ValueError as error:
            return Unreadable(str(error), data, error)


def remembered(document: Document) -> bytes | None:
    result = encode_memo(document)
    match result:
        case MemoRejected():
            return None
        case bytes() | None:
            return result
        case _:
            assert_never(result)


def recalled(text: bytes) -> Document | None:
    result = decode_memo(text)
    match result:
        case MemoRejected():
            return None
        case Document():
            return result
        case _:
            assert_never(result)


def encode_memo(document: Document) -> bytes | MemoRejected | None:
    try:
        if shares_a_container(document.value, set()):
            return None
        text = json.dumps([document.value, document.body], ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
    except (TypeError, ValueError, RecursionError) as error:
        return MemoRejected(error)
    found = decode_memo(text)
    match found:
        case MemoRejected():
            return found
        case Document():
            return text if found.body == document.body and identical(found.value, document.value) else None
        case _:
            assert_never(found)


def decode_memo(text: bytes) -> Document | MemoRejected:
    try:
        value, body = json.loads(text)
    except (TypeError, ValueError, RecursionError) as error:
        return MemoRejected(error)
    return Document(value, body)


def shares_a_container(value: object, seen: set[int]) -> bool:
    if not isinstance(value, (dict, list)):
        return False
    if id(value) in seen:
        return True
    seen.add(id(value))
    container: dict[object, object] | list[object] = value
    return any(shares_a_container(item, seen) for item in (container.values() if isinstance(container, dict) else container))


def identical(one: object, other: object) -> bool:
    if type(one) is not type(other):
        return False
    if isinstance(one, dict) and isinstance(other, dict):
        left: dict[object, object] = one
        right: dict[object, object] = other
        return list(left) == list(right) and all(identical(item, right[key]) for key, item in left.items())
    if isinstance(one, list) and isinstance(other, list):
        left_items: list[object] = one
        right_items: list[object] = other
        return len(left_items) == len(right_items) and all(starmap(identical, zip(left_items, right_items, strict=True)))
    if isinstance(one, float) and isinstance(other, float):
        return one == other and copysign(1.0, one) == copysign(1.0, other)
    return one == other
