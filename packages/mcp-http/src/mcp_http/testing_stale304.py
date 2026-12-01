"""A test helper: after every write, a conditional GET with the old ETag is a 200 with a new ETag, never a 304.

A stale 304 shows users old data after a write. The guard runs against a built server and the app's own ETag callback:

    await assert_writes_invalidate_reads(server, etag=vault.revision_tag, reads={"find": {"text": "a"}}, writes={"create": {...}})

`etag` must be the callback the app mounts with, over the state the tools write. `reads` maps a GET read tool to a query; `writes`
maps every write tool (not `readOnlyHint`) to sample arguments the tool accepts. A write with no sample is refused, not skipped.
A fake revision counter proves the guard; an app plugs in its real one (`etag=lambda: str(vault.revision)`).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import httpx
from fastmcp.tools import FunctionTool

import mcp_http
from mcp_http._ops import operations

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from fastmcp import FastMCP

__all__ = ["assert_writes_invalidate_reads"]


async def assert_writes_invalidate_reads(
    server: FastMCP,
    *,
    etag: Callable[[], str],
    reads: Mapping[str, Mapping[str, str]],
    writes: Mapping[str, Mapping[str, Any]],  # Any: JSON arguments
) -> None:
    """Raise `AssertionError` naming the write and the read when a write leaves a read answering 304 or repeating its ETag."""
    tools = [t for t in await server.list_tools() if isinstance(t, FunctionTool)]
    read_only = {t.name for t in tools if t.annotations and t.annotations.readOnlyHint}
    get_reads = {op.id for op in operations(tools) if op.get}
    write_ops = sorted(op.id for op in operations(tools) if op.tool not in read_only)
    _require(bool(reads), "no reads given: a write has nothing to invalidate")
    for name in reads:
        _require(name in get_reads, f"{name!r} is not a GET read of this server")
    for name in sorted(set(writes) - set(write_ops)):
        _require(False, f"{name!r} is not a write of this server")  # noqa: FBT003
    for name in write_ops:
        _require(name in writes, f"write {name!r} has no sample arguments: give it one, a write is never skipped")

    app = await mcp_http.mount(server, etag=etag)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://app.test") as http:
        for write in write_ops:
            for read, query in reads.items():
                await _check(http, write, writes[write], read, query)


async def _check(
    http: httpx.AsyncClient, write: str, arguments: Mapping[str, Any], read: str, query: Mapping[str, str]
) -> None:  # Any: JSON
    first = await http.get(f"/v1/{read}", params=dict(query))
    old = first.headers.get("etag")
    _require(first.status_code == 200 and old is not None, f"read {read!r} answered {first.status_code} with no ETag before the write")
    done = await http.post(f"/v1/{write}", json=dict(arguments))
    _require(done.is_success, f"write {write!r} answered {done.status_code}: {done.text}")
    again = await http.get(f"/v1/{read}", params=dict(query), headers={"If-None-Match": old or ""})
    _require(again.status_code != 304, f"stale 304: after write {write!r}, read {read!r} still answered 304 to the old ETag")
    _require(again.status_code == 200, f"after write {write!r}, read {read!r} answered {again.status_code}, not 200")
    _require(again.headers.get("etag") != old, f"after write {write!r}, read {read!r} answered 200 with the old ETag")


def _require(condition: bool, message: str) -> None:  # noqa: FBT001 - a bare assertion helper
    if not condition:
        raise AssertionError(message)
