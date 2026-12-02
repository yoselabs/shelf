"""The stale-304 guard: after every write, a conditional GET with the old ETag is a 200 with a new ETag, never a 304."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from fastmcp import FastMCP
from pydantic import BaseModel
from verbs.testing_stale304 import assert_writes_invalidate_reads

if TYPE_CHECKING:
    from collections.abc import Callable

READ_HINTS = {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False}
READ = {"words": {"text": "a"}}
WRITES = {"add": {"word": "x"}, "clear": {}}

CHANGES = {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False, "openWorldHint": False}


class Words(BaseModel):
    words: list[str]


class Fake:
    """An app's state with a fake revision counter. `bumps` names the writes that move it; the others forget."""

    def __init__(self, bumps: set[str]) -> None:
        self.words: list[str] = []
        self.revision = 0
        self.bumps = bumps

    def _wrote(self, name: str) -> None:
        if name in self.bumps:
            self.revision += 1

    def server(self) -> FastMCP:
        app = FastMCP("fake")

        def words(text: str) -> Words:
            """The words containing `text`."""
            return Words(words=[w for w in self.words if text in w])

        def add(word: str) -> Words:
            """Add a word."""
            self.words.append(word)
            self._wrote("add")
            return Words(words=self.words)

        def clear() -> Words:
            """Forget every word."""
            self.words.clear()
            self._wrote("clear")
            return Words(words=[])

        app.tool(
            words,
            output_schema=None,
            annotations=READ_HINTS,
        )
        for fn in (add, clear):
            app.tool(fn, output_schema=None, annotations=CHANGES)
        return app

    def etag(self) -> str:
        return f"r{self.revision}"


def fake(bumps: set[str]) -> tuple[Fake, FastMCP, Callable[[], str]]:
    state = Fake(bumps)
    return state, state.server(), state.etag


async def test_every_write_that_moves_the_revision_passes() -> None:
    _, server, etag = fake({"add", "clear"})
    await assert_writes_invalidate_reads(server, etag=etag, reads=READ, writes=WRITES)


async def test_a_write_that_forgets_the_revision_is_a_stale_304_and_is_named() -> None:
    _, server, etag = fake({"add"})
    with pytest.raises(AssertionError, match=r"stale 304.*'clear'.*'words'"):
        await assert_writes_invalidate_reads(server, etag=etag, reads=READ, writes=WRITES)


async def test_a_write_without_sample_arguments_is_refused_not_skipped() -> None:
    _, server, etag = fake({"add", "clear"})
    with pytest.raises(AssertionError, match=r"write 'clear' has no sample arguments"):
        await assert_writes_invalidate_reads(server, etag=etag, reads=READ, writes={"add": {"word": "x"}})


async def test_samples_for_a_tool_that_is_not_a_write_are_refused() -> None:
    _, server, etag = fake({"add", "clear"})
    with pytest.raises(AssertionError, match=r"'nope' is not a write"):
        await assert_writes_invalidate_reads(server, etag=etag, reads=READ, writes=WRITES | {"nope": {}})


async def test_a_read_that_is_not_a_get_read_is_refused() -> None:
    _, server, etag = fake({"add", "clear"})
    with pytest.raises(AssertionError, match=r"'add' is not a GET read"):
        await assert_writes_invalidate_reads(server, etag=etag, reads={"add": {"word": "x"}}, writes=WRITES)


async def test_no_reads_is_refused() -> None:
    _, server, etag = fake({"add", "clear"})
    with pytest.raises(AssertionError, match="no reads"):
        await assert_writes_invalidate_reads(server, etag=etag, reads={}, writes=WRITES)


async def test_a_write_that_fails_is_reported_not_taken_for_a_pass() -> None:
    _, server, etag = fake({"add", "clear"})

    def boom() -> Words:
        """A write that always fails."""
        msg = "no"
        raise ValueError(msg)

    server.tool(boom, output_schema=None, annotations=CHANGES)
    with pytest.raises(AssertionError, match=r"write 'boom' answered 500"):
        await assert_writes_invalidate_reads(server, etag=etag, reads=READ, writes=WRITES | {"boom": {}})
