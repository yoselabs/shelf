"""One contract, every backend: the same calls give the same answers on a directory, a fake S3 and a real S3 protocol."""

from __future__ import annotations

import hashlib
import io
from typing import TYPE_CHECKING

import pytest
from any_objectstore import HashMismatchError, KeyExistsDifferentError, ObjectMissingError, ObjectStore

if TYPE_CHECKING:
    from pathlib import Path


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def test_put_bytes_creates_once_and_reports_size_and_hash(store: ObjectStore) -> None:
    first = store.put("a/b.bin", b"hello")
    second = store.put("a/b.bin", b"hello")
    assert (first.created, first.size, first.sha256) == (True, 5, _sha(b"hello"))
    assert (second.created, second.size) == (False, 5)
    info = store.stat("a/b.bin")
    assert info is not None
    assert (info.size, info.sha256) == (5, _sha(b"hello"))


def test_put_never_replaces_a_different_body(store: ObjectStore) -> None:
    store.put("k", b"one")
    with pytest.raises(KeyExistsDifferentError):
        store.put("k", b"two")
    assert store.read("k") == b"one"


def test_put_refuses_bytes_that_do_not_match_the_given_hash(store: ObjectStore) -> None:
    with pytest.raises(HashMismatchError):
        store.put("k", b"data", sha256=_sha(b"other"))
    assert not store.exists("k")


def test_put_accepts_a_path_and_a_stream(store: ObjectStore, tmp_path: Path) -> None:
    f = tmp_path / "src.bin"
    f.write_bytes(b"from a file" * 1000)
    store.put("p", f, sha256=_sha(f.read_bytes()))
    store.put("s", io.BytesIO(b"from a stream"))
    assert store.read("p") == f.read_bytes()
    assert store.read("s") == b"from a stream"


def test_stat_of_an_absent_key_is_none_and_read_raises(store: ObjectStore) -> None:
    assert store.stat("nope") is None
    assert not store.exists("nope")
    with pytest.raises(ObjectMissingError):
        store.read("nope")


def test_download_writes_the_file_atomically_and_verified(store: ObjectStore, tmp_path: Path) -> None:
    store.put("d/x", b"payload")
    dest = store.download("d/x", tmp_path / "out" / "x.bin")
    assert dest.read_bytes() == b"payload"
    assert [p.name for p in dest.parent.iterdir()] == ["x.bin"]


def test_list_walks_a_prefix_in_key_order_across_pages(store: ObjectStore) -> None:
    for name in ["s/c", "s/a", "s/b", "t/z", "s/d"]:
        store.put(name, name.encode())
    assert [o.key for o in store.list("s/")] == ["s/a", "s/b", "s/c", "s/d"]
    assert [o.size for o in store.list("t/")] == [3]
    assert list(store.list("none/")) == []


def test_verify_is_true_for_an_intact_object(store: ObjectStore) -> None:
    store.put("v", b"intact")
    assert store.verify("v") is True


def test_verify_of_an_absent_key_raises(store: ObjectStore) -> None:
    with pytest.raises(ObjectMissingError):
        store.verify("nope")


@pytest.mark.parametrize("key", ["", "/abs", "a//b", "../x", "a/../b", "a/./b", "a\\b", "x.sha256"])
def test_unsafe_keys_are_refused(store: ObjectStore, key: str) -> None:
    with pytest.raises(ValueError, match="key"):
        store.put(key, b"x")
