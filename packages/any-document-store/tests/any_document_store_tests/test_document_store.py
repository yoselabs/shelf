from __future__ import annotations

import json
from dataclasses import replace
from typing import TYPE_CHECKING, Never, override

import pytest
from hypothesis import given
from hypothesis import strategies as st

from any_document_store import (
    Document,
    DocumentStore,
    MemoMismatchError,
    NoMemo,
    Plain,
    Read,
    Unreadable,
    identical,
    recalled,
    remembered,
)
from any_document_store.document_store import MemoRejected, decode_memo, encode_memo
from any_document_store_tests.store_support import YAML, TinyYAML

if TYPE_CHECKING:
    from collections.abc import Collection, Mapping


class MemoryMemo:
    def __init__(self) -> None:
        self.contents: dict[str, bytes] = {}

    def get_many(self, keys: Collection[str]) -> Mapping[str, bytes]:
        return {key: self.contents[key] for key in keys if key in self.contents}

    def put_many(self, items: Mapping[str, bytes]) -> None:
        self.contents.update(items)


def test_read_filters_suffix_keeps_raw_errors_and_has_content_identity() -> None:
    files = {"good.yml": b"[1, 2]\n", "bad.yml": b"[broken", "ignored.txt": b"other"}
    source = Read(files)
    store = DocumentStore(source, YAML, NoMemo(), verify=False)
    first = store.read()
    assert set(first.documents) == {"good.yml", "bad.yml"}
    assert first.documents["good.yml"].value() == [1, 2]
    bad = first.documents["bad.yml"]
    assert isinstance(bad.content, Unreadable)
    assert bad.content.data == b"[broken"
    with pytest.raises(ValueError, match=r".*") as caught:
        bad.value()
    assert caught.value is bad.content.error
    assert first.id == store.read().id
    files["good.yml"] = b"[1, 3]\n"
    assert first.id != store.read().id
    with pytest.raises(ValueError, match="files already read have no old state revision"):
        source.files("revision")


def test_memo_is_keyed_by_format_stamp_and_bytes_and_verification_detects_mismatch() -> None:
    class CountingFormat(TinyYAML):
        def __init__(self) -> None:
            self.calls = 0

        @override
        def decode(self, data: bytes) -> Document:
            self.calls += 1
            return super().decode(data)

    codec, memo = CountingFormat(), MemoryMemo()
    source = Read({"one.yml": b"1\n", "same.yml": b"1\n"})
    store = DocumentStore(source, codec, memo, verify=False)
    first = store.read()
    assert codec.calls == 2
    assert store.read() == first
    assert codec.calls == 2
    assert len(memo.contents) == 1
    assert DocumentStore(source, codec, memo, verify=True).read() == first
    assert codec.calls == 4
    key = next(iter(memo.contents))
    memo.contents[key] = b"[2,null]"
    with pytest.raises(MemoMismatchError, match=r"one\.yml"):
        DocumentStore(source, codec, memo, verify=True).read()
    codec.stamp = "2"
    assert store.read() == first
    assert codec.calls == 7


@pytest.mark.parametrize("value", [None, True, 2, -0.0, "é", [1, {"b": False}], {"z": 1, "a": 2}])
def test_memo_round_trip_preserves_types_order_signed_zero_and_body(value: Plain) -> None:
    document = Document(value, "body\n")
    encoded = remembered(document)
    assert encoded is not None
    recovered = recalled(encoded)
    assert recovered is not None
    assert identical(recovered.value, value)
    assert recovered.body == document.body
    assert remembered(replace(document, body=None)) is not None


@pytest.mark.parametrize("value", [float("nan"), float("inf")])
def test_nonfinite_values_are_not_remembered(value: float) -> None:
    assert remembered(Document(value)) is None


def test_shared_and_recursive_containers_are_not_remembered() -> None:
    shared: list[Plain] = [1]
    assert remembered(Document([shared, shared])) is None
    shared.append(shared)
    assert remembered(Document(shared)) is None


@pytest.mark.parametrize("data", [b"broken", b"[]", b"[1]", b"[1,2,3]"])
def test_invalid_memo_is_a_miss(data: bytes) -> None:
    assert recalled(data) is None


@pytest.mark.parametrize("data", [b"broken", b"[]", b"[1]", b"[1,2,3]", b"\xff"])
def test_memo_rejection_retains_the_decoding_failure(data: bytes) -> None:
    result = decode_memo(data)
    assert isinstance(result, MemoRejected)
    assert isinstance(result.error, ValueError)
    assert str(result.error)
    assert recalled(data) is None


@pytest.mark.parametrize("value", [float("nan"), float("inf"), "\ud800"])
def test_memo_rejection_retains_the_encoding_failure(value: Plain) -> None:
    document = Document(value)
    result = encode_memo(document)
    assert isinstance(result, MemoRejected)
    assert isinstance(result.error, ValueError)
    assert str(result.error)
    assert remembered(document) is None


@pytest.mark.parametrize("operation", ["encoding", "decoding"])
@pytest.mark.parametrize("error", [TypeError("unsupported"), ValueError("invalid"), RecursionError("nested")])
def test_memo_conversion_retains_each_expected_failure(
    monkeypatch: pytest.MonkeyPatch, operation: str, error: TypeError | ValueError | RecursionError
) -> None:
    def fail(*_args: object, **_kwargs: object) -> Never:
        raise error

    monkeypatch.setattr(json, "dumps" if operation == "encoding" else "loads", fail)
    result = encode_memo(Document(1)) if operation == "encoding" else decode_memo(b"[1,null]")
    assert isinstance(result, MemoRejected)
    assert result.error is error
    if operation == "encoding":
        assert remembered(Document(1)) is None
    else:
        assert recalled(b"[1,null]") is None


@pytest.mark.parametrize("operation", ["encoding", "decoding"])
def test_memo_conversion_propagates_unexpected_failures(monkeypatch: pytest.MonkeyPatch, operation: str) -> None:
    error = RuntimeError("conversion defect")

    def fail(*_args: object, **_kwargs: object) -> Never:
        raise error

    def convert() -> bytes | Document | None:
        return remembered(Document(1)) if operation == "encoding" else recalled(b"[1,null]")

    monkeypatch.setattr(json, "dumps" if operation == "encoding" else "loads", fail)
    with pytest.raises(RuntimeError, match="conversion defect") as caught:
        convert()
    assert caught.value is error


def test_invalid_cached_memo_is_redecoded_and_replaced() -> None:
    class CountingFormat(TinyYAML):
        def __init__(self) -> None:
            self.calls = 0

        @override
        def decode(self, data: bytes) -> Document:
            self.calls += 1
            return super().decode(data)

    codec, memo = CountingFormat(), MemoryMemo()
    store = DocumentStore(Read({"a.yml": b"1\n"}), codec, memo, verify=True)
    before = store.read()
    key = next(iter(memo.contents))
    memo.contents[key] = b"broken"
    assert store.read() == before
    assert codec.calls == 2
    assert memo.contents[key] == b"[1,null]"


@given(
    value=st.integers(min_value=-(1 << 63), max_value=(1 << 63) - 1)
    | st.text()
    | st.lists(st.integers(min_value=-(1 << 63), max_value=(1 << 63) - 1)),
    body=st.text(),
)
def test_encode_memo_and_decode_memo_preserve_representable_documents(value: Plain, body: str) -> None:
    document = Document(value, body)
    result = encode_memo(document)
    assert isinstance(result, bytes)
    assert decode_memo(result) == document


@given(data=st.binary())
def test_decode_memo_returns_a_document_or_a_failure_with_its_cause(data: bytes) -> None:
    result = decode_memo(data)
    if isinstance(result, MemoRejected):
        assert isinstance(result.error, (TypeError, ValueError, RecursionError))
    else:
        assert isinstance(result, Document)


@pytest.mark.parametrize(("one", "other"), [(True, 1), (0.0, -0.0), ({"a": 1, "b": 2}, {"b": 2, "a": 1}), ([1], [1, 2])])
def test_identity_distinguishes_representations(one: Plain, other: Plain) -> None:
    assert not identical(one, other)
