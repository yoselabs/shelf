# mcp-call CHANGELOG

- unreleased: breaking (types only)  ⇒  `ToolResult.content` `list[dict[str, Any]]` ⇒ `list[dict[str, object]]`; `ToolResult.structured` `dict[str, Any] | None` ⇒ `dict[str, object] | None`; `tools()` `list[dict[str, Any]]` ⇒ `list[dict[str, object]]`

## mcp-call-v0.2.0

- Redirect policy implicit (`follow_redirects=True`, httpx's 20 hops) => explicit and bounded: still followed (a 307 moves `/mcp/` to `/mcp`), at most 3 hops. Timeout was already explicit. No response body cap: replies are small JSON-RPC bodies read whole; a cap would bound nothing the library buffers anyway.

- 0.3.0: BREAKING  ⇒  `McpEndpoint.close()` raises `McpCallError` when the session DELETE fails (the connection is still closed); was silent
