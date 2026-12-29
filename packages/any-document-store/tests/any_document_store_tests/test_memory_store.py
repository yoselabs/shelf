from __future__ import annotations

from collections import UserDict
from typing import TYPE_CHECKING, Never, override

import any_yaml
import pytest
from content_digest import digest_bytes

from any_document_store.document_store import Document, Put
from any_document_store.memory_store import MemoryStore
from any_document_store_tests.store_support import YAML

if TYPE_CHECKING:
    from collections.abc import ItemsView


def test_save_reads_only_seen_bytes_without_decoding(monkeypatch: pytest.MonkeyPatch) -> None:
    store = MemoryStore(YAML, create_only=lambda name: False)
    saved = store.save([Put("changed", Document(1)), Put("relied", Document(2))], seen={"changed": None, "relied": None})
    store.contents["unrelated"] = b"[unreadable YAML"

    class GuardedContents(UserDict[str, bytes]):
        @override
        def __getitem__(self, key: str) -> bytes:
            assert key != "unrelated"
            return super().__getitem__(key)

        @override
        def items(self) -> ItemsView[str, bytes]:
            pytest.fail("save iterated all records")

    store.contents = GuardedContents(store.contents)

    def decode(_text: str) -> Never:
        pytest.fail("save decoded a record")

    with monkeypatch.context() as patch:
        patch.setattr(any_yaml, "load_plain", decode)
        assert store.save([Put("changed", Document(3))], seen=saved) == {
            "changed": digest_bytes(YAML.encode("changed", Document(3)), length=64)
        }
    assert store.get({"changed"})["changed"].content == Document(3)
