"""The query round-trip guard: every GET operation's arguments survive the query string, in any order."""

from __future__ import annotations

from typing import Any, Literal, overload
from urllib.parse import urlencode

import pytest
from fastmcp import FastMCP
from verbs import MAX_QUERY
from verbs.testing_query import assert_query_round_trip, decode_query, encode_query

READ_ONLY = {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False}


def _server() -> FastMCP:
    app = FastMCP("demo")

    def find(text: str, limit: int = 10, ratio: float = 1.0, kind: Literal["a", "b"] | None = None, exact: bool = False) -> dict[str, str]:
        """Find."""
        return {}

    @overload
    def read(*, ref: str) -> dict[str, str]: ...
    @overload
    def read(*, slug: str, depth: int) -> dict[str, str]: ...
    def read(*, ref: str | None = None, slug: str | None = None, depth: int | None = None) -> dict[str, str]:
        """Read."""
        return {}

    def query(where: dict[str, Any]) -> dict[str, str]:  # Any: a JSON filter, so a POST
        """An object input: never a GET."""
        return {}

    def write(note: str) -> dict[str, str]:
        """A write: never a GET."""
        return {}

    for fn in (find, read, query):
        app.tool(fn, output_schema=None, annotations=READ_ONLY)
    app.tool(write, output_schema=None)
    return app


async def test_every_get_operation_of_a_server_round_trips() -> None:
    assert await assert_query_round_trip(_server()) == ["find", "read", "read_2"]


async def test_the_encoder_is_canonical_and_decode_inverts_it() -> None:
    schema = {"properties": {"q": {"type": "string"}, "n": {"type": "integer"}, "ok": {"type": "boolean"}, "r": {"type": "number"}}}
    args = {"q": "a b&c=d/é?+%#", "n": -3, "ok": False, "r": 2.5}
    assert encode_query(dict(reversed(args.items()))) == encode_query(args)
    assert decode_query(encode_query(args), schema) == args


async def test_an_encoder_that_follows_argument_order_is_refused() -> None:
    with pytest.raises(AssertionError, match="order"):
        await assert_query_round_trip(
            _server(), encode=lambda args: urlencode([(k, str(v).lower() if isinstance(v, bool) else v) for k, v in args.items()])
        )


async def test_an_encoder_that_spells_a_boolean_another_way_is_refused() -> None:
    with pytest.raises(AssertionError, match="exact"):
        await assert_query_round_trip(_server(), encode=lambda args: urlencode(sorted(args.items())))


async def test_an_encoder_that_drops_an_empty_value_is_refused() -> None:
    with pytest.raises(AssertionError, match="text"):
        await assert_query_round_trip(_server(), encode=lambda args: encode_query({k: v for k, v in args.items() if v != ""}))


async def test_an_example_the_route_would_refuse_as_too_long_is_refused() -> None:
    with pytest.raises(AssertionError, match=str(MAX_QUERY)):
        await assert_query_round_trip(_server(), examples={"find": [{"text": "x" * MAX_QUERY}]})


async def test_an_example_is_checked_with_the_generated_ones() -> None:
    with pytest.raises(AssertionError, match="decode"):
        await assert_query_round_trip(_server(), examples={"read": [{"ref": 5}]})  # not a string: cannot come back as one
