"""A file database holding one question table, opened through sqlite-store like an application would."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from any_clock import SequenceIds
from any_clock.testing import FakeClock
from sqlite_store import Schema, Store, clear_filesystem_cache

from any_question import Questions, questions_ddl

if TYPE_CHECKING:
    from collections.abc import Callable, Generator
    from pathlib import Path


@pytest.fixture
def schema() -> Schema:
    return Schema(version=1, ddl=questions_ddl("question"), steps={}, name="question test", revisioned=frozenset({"question"}))


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return tmp_path / "questions.db"


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock(now=1000.0)


@pytest.fixture
def open_questions(schema: Schema, path: Path, clock: FakeClock) -> Generator[Callable[[], Questions]]:
    """Each call is a restart: a new store opens the same file while the old one is left as a crash leaves it, never closed."""
    stores: list[Store] = []
    ids = SequenceIds()  # one counter across restarts, so an id is never issued twice

    def reopen() -> Questions:
        store = Store(schema)
        stores.append(store)
        return Questions(store.connection(path), "question", clock=clock.clock, ids=ids)

    clear_filesystem_cache()
    yield reopen
    for store in stores:
        store.close_shared()
    clear_filesystem_cache()


@pytest.fixture
def questions(open_questions: Callable[[], Questions]) -> Questions:
    return open_questions()
