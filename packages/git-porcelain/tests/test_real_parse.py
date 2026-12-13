"""Worktree porcelain records must be complete and preserve literal paths."""

from __future__ import annotations

import signal
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from git_porcelain import GitUnavailable, real_parse
from git_porcelain.real_parse import (
    parse_cat_file_batch,
    parse_cat_file_blobs,
    parse_cat_file_object_outcomes,
    parse_cat_file_tree_outcomes,
    parse_cat_file_trees,
    parse_ls_tree,
    parse_ls_tree_root,
    parse_worktrees,
)

_HEAD = "a" * 40


@pytest.mark.parametrize("width", [40, 64])
@pytest.mark.parametrize("kind", ["blob", "tree", "commit", "tag"])
def test_cat_file_check_validates_object_metadata(width: int, kind: str) -> None:
    oid = "a" * width
    assert real_parse.parse_cat_file_check(f"{oid} {kind} 12\n".encode(), "HEAD:folder") == (oid, kind)
    assert real_parse.parse_cat_file_check(b"HEAD:folder missing\n", "HEAD:folder") is None


@pytest.mark.parametrize(
    "raw",
    [
        b"",
        b"HEAD:folder missing",
        b"other missing\n",
        b"a1 tree 12\n",
        b"a" * 40 + b" tree 12",
        b"a" * 40 + b" tree -1\n",
        b"a" * 40 + b" tree 12\nextra\n",
        b"a" * 40 + b" invalid 12\n",
    ],
)
def test_cat_file_check_refuses_malformed_metadata(raw: bytes) -> None:
    with pytest.raises(GitUnavailable, match="cat-file"):
        real_parse.parse_cat_file_check(raw, "HEAD:folder")


@pytest.mark.parametrize(
    ("record", "expected"),
    [
        (f"worktree /main\0HEAD {_HEAD}\0branch refs/heads/main\0\0", [(Path("/main"), _HEAD, "main")]),
        (f'worktree /quoted "é"\t\npath\0HEAD {_HEAD}\0detached\0\0', [(Path('/quoted "é"\t\npath'), _HEAD, None)]),
        (f"worktree /raw\udcff\0HEAD {_HEAD}\0detached\0\0", [(Path("/raw\udcff"), _HEAD, None)]),
        ("worktree /bare\0bare\0\0", [(Path("/bare"), None, None)]),
        (f"worktree /main\0HEAD {'0' * 40}\0branch refs/heads/main\0\0", [(Path("/main"), None, "main")]),
        (
            f"worktree /gone\0HEAD {_HEAD}\0detached\0prunable gitdir file points nowhere\0\0",
            [(Path("/gone"), _HEAD, None)],
        ),
    ],
)
def test_worktree_records_preserve_paths(record: str, expected: list[tuple[Path, str | None, str | None]]) -> None:
    assert parse_worktrees(record) == expected


@pytest.mark.parametrize(
    "record",
    [
        "",
        "worktree /partial",
        f"worktree /partial\0HEAD {_HEAD}\0detached\0",
        "worktree /partial\0\0",
        f"worktree /partial\0HEAD {_HEAD}\0\0",
        "worktree /partial\0HEAD invalid\0detached\0\0",
        f"worktree \0HEAD {_HEAD}\0detached\0\0",
        f"HEAD {_HEAD}\0detached\0\0",
        f"worktree /partial\0HEAD {_HEAD}\0HEAD {_HEAD}\0detached\0\0",
        f"worktree /partial\0HEAD {_HEAD}\0branch refs/heads/main\0detached\0\0",
        f"worktree /ok\0HEAD {_HEAD}\0detached\0\0worktree /partial\0",
    ],
)
def test_incomplete_or_malformed_worktree_records_raise(record: str) -> None:
    with pytest.raises(GitUnavailable, match="worktree list"):
        parse_worktrees(record)


@pytest.mark.parametrize(
    ("raw", "count", "expected"),
    [
        (b"", 0, []),
        (b"a1 blob 3\nx\ny\n", 1, [b"x\ny"]),
        (b"HEAD:my file missing\na1 blob 0\n\n", 2, [None, b""]),
        (b"a1 tree 5\n12345\nb2 blob 2\n\xff\n\n", 2, [None, b"\xff\n"]),
        (b"abc ambiguous\n", 1, [None]),
    ],
)
def test_cat_file_batch_records_keep_exact_bytes(raw: bytes, count: int, expected: list[bytes | None]) -> None:
    assert parse_cat_file_batch(raw, count) == expected


def test_cat_file_blobs_match_out_of_order_ids_and_duplicate_requests() -> None:
    assert parse_cat_file_blobs(b"b2 blob 0\n\na1 blob 3\nx\ny\n", ["a1", "b2", "a1"]) == {"a1": b"x\ny", "b2": b""}


@pytest.mark.parametrize("raw", [b"a1 missing\n", b"a1 blob 0\n\na1 blob 0\n\n", b"b2 blob 0\n\n", b"", b"a1 blob 3\nx\n"])
def test_cat_file_blobs_require_exactly_one_complete_blob_per_id(raw: bytes) -> None:
    with pytest.raises(GitUnavailable, match="cat-file"):
        parse_cat_file_blobs(raw, ["a1"])


@pytest.mark.parametrize("width", [20, 32])
def test_cat_file_trees_keep_literal_names_and_object_ids(width: int) -> None:
    oid = "a" * (width * 2)
    child = bytes(range(width))
    content = b"40000 [odd]*\t\xff\0" + child
    raw = f"{oid} tree {len(content)}\n".encode() + content + b"\n"
    assert parse_cat_file_trees(raw, [oid, oid]) == {oid: {"[odd]*\t\udcff": ("040000", child.hex())}}


@pytest.mark.parametrize(
    "raw",
    [b"a1 missing\n", b"a1 tree 0\n\na1 tree 0\n\n", b"b2 tree 0\n\n", b"a1 blob 0\n\n", b"", b"a1 tree 3\nx\n"],
)
def test_cat_file_trees_require_exactly_one_complete_tree_per_id(raw: bytes) -> None:
    with pytest.raises(GitUnavailable, match="cat-file"):
        parse_cat_file_trees(raw, ["a1"])


@pytest.mark.parametrize("width", [20, 32])
@pytest.mark.parametrize(
    "entries",
    [
        [(b"120000", b"x"), (b"100644", b"x")],
        [(b"100644", b"")],
        [(b"100644", b"a/b")],
        [(b"100644", b"a\0b")],
        [(b"100600", b"file")],
    ],
)
def test_cat_file_trees_refuse_malformed_names_and_modes(width: int, entries: list[tuple[bytes, bytes]]) -> None:
    oid = "a" * (width * 2)
    content = b"".join(mode + b" " + name + b"\0" + bytes([i + 1]) * width for i, (mode, name) in enumerate(entries))
    raw = f"{oid} tree {len(content)}\n".encode() + content + b"\n"
    with pytest.raises(GitUnavailable, match=oid):
        parse_cat_file_trees(raw, [oid])


@pytest.mark.parametrize("width", [20, 32])
@pytest.mark.parametrize("content", [b"100644 file", b"100644 file\0", b"broken\0"])
def test_cat_file_trees_refuse_incomplete_entries(width: int, content: bytes) -> None:
    oid = "a" * (width * 2)
    raw = f"{oid} tree {len(content)}\n".encode() + content + b"\n"
    with pytest.raises(GitUnavailable, match=oid):
        parse_cat_file_trees(raw, [oid])


def tree_parse_timed_out(signum: int, frame: object) -> None:
    msg = "tree parser did not terminate"
    raise TimeoutError(msg)


@pytest.mark.parametrize("width", [20, 32])
@given(
    names=st.lists(st.binary(min_size=1, max_size=40).filter(lambda name: b"\0" not in name and b"/" not in name), unique=True, max_size=20)
)
@settings(derandomize=True, max_examples=80)
def test_cat_file_trees_round_trip_arbitrary_names(width: int, names: list[bytes]) -> None:
    oid = "a" * (width * 2)
    content = b"".join(b"100644 " + name + b"\0" + bytes.fromhex(oid) for name in names)
    raw = f"{oid} tree {len(content)}\n".encode() + content + b"\n"
    listing = b"".join(f"100644 blob {oid}\t".encode() + name + b"\0" for name in names)
    previous = signal.signal(signal.SIGALRM, tree_parse_timed_out)
    signal.setitimer(signal.ITIMER_REAL, 0.1)
    try:
        expected = {oid: {name.decode("utf-8", "surrogateescape"): ("100644", oid) for name in names}}
        assert parse_ls_tree_root(listing.decode("utf-8", "surrogateescape"), oid) == expected[oid]
        recursive = b"".join(f"100644 blob {oid}\tfolder\udcff/".encode("utf-8", "surrogateescape") + name + b"\0" for name in names)
        assert parse_ls_tree(recursive.decode("utf-8", "surrogateescape"), oid) == {
            f"folder\udcff/{name}": entry for name, entry in expected[oid].items()
        }
        assert parse_cat_file_trees(raw, [oid]) == expected
        assert parse_cat_file_tree_outcomes(raw, [oid]) == expected
        assert parse_cat_file_object_outcomes(raw, [oid], b"tree") == {oid: content}
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)
