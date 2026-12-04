"""canonical_json, the ASCII form of digest, and engine_digest through the public interface (carried over from task-loop)."""

from __future__ import annotations

import hashlib
import re

import pytest
from content_digest import UnhashedFileError, canonical_json, canonical_json_ascii, digest, digest_ascii, engine_digest, installed_digest

FILES = [("pkg/a.py", "sha256=aa"), ("pkg/b.py", "sha256=bb")]


def test_canonical_json_is_sorted_compact_utf8_bytes() -> None:
    assert canonical_json({"b": [1, 2], "a": "é"}) == '{"a":"é","b":[1,2]}'.encode()


def test_ascii_only_escapes_non_ascii_and_matches_json_dumps_default() -> None:
    assert canonical_json_ascii({"a": "é"}) == b'{"a":"\\u00e9"}'
    assert digest_ascii([["uv", "sync", "é"]], length=64) == hashlib.sha256(b'[["uv","sync","\\u00e9"]]').hexdigest()


def test_digest_keeps_non_ascii_where_digest_ascii_escapes_it() -> None:
    assert digest("é") != digest_ascii("é")
    assert digest("a") == digest_ascii("a")


def test_the_argv_digest_of_task_loop_is_the_full_ascii_digest() -> None:
    argv = ["uv", "run", "check"]
    assert digest_ascii(argv, length=64) == hashlib.sha256(b'["uv","run","check"]').hexdigest()


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), {1: "x"}, {"a": {2}}, b"raw", object()])
def test_canonical_json_refuses_what_json_cannot_say(bad: object) -> None:
    with pytest.raises((TypeError, ValueError)):
        canonical_json(bad)


def test_engine_digest_ignores_order_and_install_time_files() -> None:
    noise = [("pkg-1.dist-info/direct_url.json", "sha256=x"), ("../../bin/tl", None)]
    assert engine_digest([*FILES, *noise]) == engine_digest(reversed(FILES))


def test_engine_digest_changes_with_a_file_hash_or_path() -> None:
    base = engine_digest(FILES)
    assert engine_digest([("pkg/a.py", "sha256=changed"), FILES[1]]) != base
    assert engine_digest([("pkg/c.py", "sha256=aa"), FILES[1]]) != base


def test_engine_digest_refuses_an_unhashed_file() -> None:
    with pytest.raises(UnhashedFileError):
        engine_digest([*FILES, ("pkg/c.py", None)])


def test_installed_digest_is_a_stable_sha256() -> None:
    first = installed_digest()
    assert re.fullmatch(r"[0-9a-f]{64}", first)
    assert installed_digest() == first
