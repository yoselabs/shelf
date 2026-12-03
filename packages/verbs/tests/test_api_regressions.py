"""Regressions found by the a2kay adoption (verbs 0.1.2): wire-aliased overload params, and an empty list reply."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Annotated, overload

import httpx
import pytest
import verbs
from fastmcp import FastMCP
from pydantic import Field

if TYPE_CHECKING:
    from starlette.types import ASGIApp

READ = {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False}


@pytest.fixture
def server() -> FastMCP:
    app = FastMCP("regress")

    @overload
    def query(*, type_: Annotated[str, Field(alias="type")]) -> list[str]: ...
    @overload
    def query(*, text: str) -> list[str]: ...
    def query(*, type_: Annotated[str | None, Field(alias="type")] = None, text: str | None = None) -> list[str]:
        """List matching names."""
        return []

    app.tool(
        query,
        output_schema=None,
        annotations=READ,
    )
    return app


async def test_a_param_with_a_python_keyword_name_keeps_its_wire_name_in_every_overload(server: FastMCP) -> None:
    schemas = json.loads(await verbs.document(server))["components"]["schemas"]
    assert "type" in schemas["query_args"]["properties"], schemas["query_args"]
    assert schemas["query_args"]["required"] == ["type"]
    assert schemas["query_2_args"]["required"] == ["text"]


async def test_a_list_tool_with_nothing_to_list_answers_an_empty_list(server: FastMCP) -> None:
    app: ASGIApp = await verbs.mount(server, etag=lambda: "r1", errors={})
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://app.test") as client:
        reply = await client.post("/v1/query", json={"type": "x"}, headers={"Origin": "http://app.test"})
    assert reply.status_code == 200, reply.text
    assert reply.json() == []
