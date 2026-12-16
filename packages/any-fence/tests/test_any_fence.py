"""The fence on a real SQLite file: who may write after whom."""

from __future__ import annotations

import sqlite3
import threading
from typing import TYPE_CHECKING

import pytest

import any_fence

if TYPE_CHECKING:
    from pathlib import Path


def _fence(tmp_path: Path) -> any_fence.Fence:
    return any_fence.connect(str(tmp_path / "fence.db"))


def test_the_newest_taker_may_write_and_the_older_one_may_not(tmp_path: Path) -> None:
    fence = _fence(tmp_path)
    first = fence.take("issue-7", "worker-a")
    second = fence.take("issue-7", "worker-b")
    fence.check(second)
    with pytest.raises(any_fence.FencedError, match="worker-a holds generation 1"):
        fence.check(first)


def test_a_fenced_claim_never_matches_again(tmp_path: Path) -> None:
    fence = _fence(tmp_path)
    first = fence.take("k", "a")
    fence.take("k", "b")
    fence.take("k", "c")
    assert fence.stale(first) != ""


def test_keys_are_independent(tmp_path: Path) -> None:
    fence = _fence(tmp_path)
    one = fence.take("one", "a")
    fence.take("two", "b")
    assert fence.stale(one) == ""


def test_two_connections_to_one_file_agree_on_who_is_newest(tmp_path: Path) -> None:
    path = str(tmp_path / "fence.db")
    a, b = any_fence.connect(path), any_fence.connect(path)
    first = a.take("k", "a")
    second = b.take("k", "b")
    assert a.stale(first) != ""
    assert b.stale(second) == ""


def test_concurrent_takes_never_share_a_generation(tmp_path: Path) -> None:
    path = str(tmp_path / "fence.db")
    any_fence.connect(path)  # create the table once
    seen: list[int] = []
    lock = threading.Lock()

    def worker() -> None:
        fence = any_fence.connect(path)
        for _ in range(25):
            claim = fence.take("k", "w")
            with lock:
                seen.append(claim.generation)

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(seen) == list(range(1, 101))


class _Broken:
    def read(self, key: str) -> int | None:
        message = "disk I/O error"
        raise sqlite3.OperationalError(message)

    def bump(self, key: str) -> int:
        return 1


def test_a_store_that_cannot_be_read_refuses() -> None:
    fence = any_fence.Fence(_Broken())
    claim = fence.take("k", "a")
    with pytest.raises(any_fence.FencedError, match="cannot be read"):
        fence.check(claim)


class _Empty:
    def read(self, key: str) -> int | None:
        return None

    def bump(self, key: str) -> int:
        return 3


def test_a_key_the_store_has_no_generation_for_is_not_refused() -> None:
    fence = any_fence.Fence(_Empty())
    assert fence.stale(fence.take("gone", "a")) == ""


def test_an_offline_claim_refuses_nothing_and_reads_no_store() -> None:
    fence = any_fence.Fence(_Broken())
    fence.check(fence.offline("k", "dry-run"))


def test_a_claim_cannot_be_made_by_hand() -> None:
    with pytest.raises(TypeError, match=r"Fence\.take"):
        any_fence.Claim("k", "a", 1, is_offline=False, _mint=object())
