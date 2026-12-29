from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from any_document_store import FilesStore, MemoryStore, Store
from any_document_store_tests.store_support import YAML, settings

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path


@pytest.fixture(params=["memory", "files"])
def store_factory(request: pytest.FixtureRequest, tmp_path: Path) -> Callable[[], Store]:
    def create() -> Store:
        if request.param == "memory":
            return MemoryStore(YAML, create_only=lambda name: name.startswith("history/"))
        return FilesStore(tmp_path / "base", settings(tmp_path / "base"))

    return create
