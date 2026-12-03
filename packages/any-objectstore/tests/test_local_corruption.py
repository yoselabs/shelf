"""LocalStore specifics: a flipped byte is caught by verify and read; a half-put object reads as absent."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from any_objectstore import HashMismatchError, LocalStore

if TYPE_CHECKING:
    from pathlib import Path


def test_a_corrupted_object_fails_verify_and_read(tmp_path: Path) -> None:
    store = LocalStore(tmp_path)
    store.put("k", b"good bytes")
    (tmp_path / "k").write_bytes(b"bad  bytes")
    assert store.verify("k") is False
    with pytest.raises(HashMismatchError):
        store.read("k")


def test_an_object_without_its_sidecar_was_never_put_and_a_put_finishes_it(tmp_path: Path) -> None:
    store = LocalStore(tmp_path)
    (tmp_path / "half").write_bytes(b"partial")
    assert store.stat("half") is None
    assert store.put("half", b"partial").created is True
    assert store.verify("half") is True
