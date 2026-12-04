"""LocalStore specifics: a flipped byte is caught by verify and read; a half-put object reads as absent."""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

import pytest
from any_objectstore import HashMismatchError, LocalStore

if TYPE_CHECKING:
    from collections.abc import Iterator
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


def _put_tree(store: LocalStore, keys: list[str]) -> None:
    for key in keys:
        store.put(key, key.encode())


def test_a_directory_prefix_lists_only_that_directory(tmp_path: Path) -> None:
    store = LocalStore(tmp_path)
    _put_tree(store, ["sessions/a/1.json", "sessions/a/sub/2.json", "sessions/b/3.json", "other/4.json"])
    assert [o.key for o in store.list("sessions/a/")] == ["sessions/a/1.json", "sessions/a/sub/2.json"]


def test_a_partial_name_prefix_lists_every_directory_it_matches(tmp_path: Path) -> None:
    store = LocalStore(tmp_path)
    _put_tree(store, ["sessions/abc/x.json", "sessions/abx/y.json", "sessions/zzz/z.json", "sessions/ab", "sessions/a"])
    assert [o.key for o in store.list("sessions/ab")] == ["sessions/ab", "sessions/abc/x.json", "sessions/abx/y.json"]


def test_a_prefix_in_a_missing_directory_lists_nothing(tmp_path: Path) -> None:
    store = LocalStore(tmp_path)
    _put_tree(store, ["sessions/a/1.json"])
    assert list(store.list("nope/")) == []
    assert list(store.list("sessions/a/1.json/deeper/")) == []
    assert list(store.list("../")) == []
    assert list(store.list("/")) == []


def test_a_prefix_list_equals_a_filter_over_the_full_listing(tmp_path: Path) -> None:
    store = LocalStore(tmp_path)
    _put_tree(store, ["a-b", "a/b", "a/b-c", "a/bb/c", "ab/c", "b", "d/e/f", "d/e-f", "d.x/y"])
    (tmp_path / ".hidden").write_bytes(b"x")
    (tmp_path / "a" / "nosidecar").write_bytes(b"x")
    everything = [(o.key, o.size) for o in store.list("")]
    assert [k for k, _ in everything] == sorted(k for k, _ in everything)
    assert "a/nosidecar" not in dict(everything)
    assert ".hidden" not in dict(everything)
    for prefix in ["", "a", "a/", "a/b", "a-", "ab", "d", "d/", "d/e", "d.", "d/e/", "zz", "a/bb/"]:
        assert [(o.key, o.size) for o in store.list(prefix)] == [e for e in everything if e[0].startswith(prefix)], prefix


def test_a_prefix_list_does_not_scan_unrelated_directories(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store = LocalStore(tmp_path)
    _put_tree(store, [f"sessions/{n:03d}/m.json" for n in range(60)])
    scanned: list[str] = []
    real = os.scandir

    def counting(path: str | os.PathLike[str]) -> Iterator[os.DirEntry[str]]:
        scanned.append(os.fspath(path))
        return real(path)

    monkeypatch.setattr(os, "scandir", counting)
    assert [o.key for o in store.list("sessions/007/")] == ["sessions/007/m.json"]
    assert len(scanned) <= 2
    scanned.clear()
    assert len(list(store.list("sessions/00"))) == 10
    assert len(scanned) <= 1 + 10
