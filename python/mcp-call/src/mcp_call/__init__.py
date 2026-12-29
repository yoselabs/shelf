from __future__ import annotations

import itertools
import json
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Self, cast

import httpx

if TYPE_CHECKING:
    from collections.abc import Mapping
    from types import TracebackType

_MAX_REDIRECTS = 3
PROTOCOL_VERSION = "2025-06-18"
_SESSION_HEADER = "mcp-session-id"
_VERSION_HEADER = "mcp-protocol-version"


class McpCallError(RuntimeError):
    def __init__(self, message: str, *, status: int | None = None, code: int | None = None, data: object = None) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.data = data


class EndpointRefused(McpCallError):  # noqa: N818
    pass


@dataclass(frozen=True)
class ServerInfo:
    name: str
    version: str | None
    protocol_version: str
    instructions: str | None = None


@dataclass(frozen=True)
class ToolResult:
    content: list[dict[str, object]] = field(default_factory=list)
    structured: dict[str, object] | None = None
    is_error: bool = False

    @property
    def text(self) -> str:
        return "".join(str(block.get("text", "")) for block in self.content if block.get("type") == "text")


class McpEndpoint:
    def __init__(
        self,
        url: str,
        *,
        headers: Mapping[str, str] | None = None,
        timeout: float = 30.0,
        client_name: str = "mcp-call",
        client_version: str = "0",
    ) -> None:
        self.url = url
        self._headers = dict(headers or {})
        self._timeout = timeout
        self._client_info = {"name": client_name, "version": client_version}
        self._http: httpx.Client | None = None
        self._session: str | None = None
        self._ids = itertools.count(1)
        self._server: ServerInfo | None = None

    @property
    def server(self) -> ServerInfo:
        if self._server is None:
            msg = "the session is not open: use the endpoint as a context manager first"
            raise McpCallError(msg)
        return self._server

    def __enter__(self) -> Self:
        self._http = httpx.Client(timeout=self._timeout, follow_redirects=True, max_redirects=_MAX_REDIRECTS)
        try:
            result = self._request("initialize", {"protocolVersion": PROTOCOL_VERSION, "capabilities": {}, "clientInfo": self._client_info})
            info = _obj(result.get("serverInfo"))
            self._server = ServerInfo(
                name=str(info.get("name", "")),
                version=_opt_str(info.get("version")),
                protocol_version=str(result.get("protocolVersion", PROTOCOL_VERSION)),
                instructions=_opt_str(result.get("instructions")),
            )
            self._notify("notifications/initialized")
        except BaseException:
            self.close()
            raise
        return self

    def __exit__(self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None) -> None:
        self.close()

    def close(self) -> None:
        if self._http is None:
            return
        try:
            if self._session is not None:
                self._http.delete(self.url, headers=self._send_headers())
        except httpx.HTTPError as exc:
            msg = f"ending the session at {self.url} failed: {exc}"
            raise McpCallError(msg) from exc
        finally:
            self._http.close()
            self._http = None

    def tools(self) -> list[dict[str, object]]:
        found: list[dict[str, object]] = []
        cursor: str | None = None
        while True:
            page = self._request("tools/list", {"cursor": cursor} if cursor else {})
            found += _objs(page.get("tools"))
            cursor = _opt_str(page.get("nextCursor"))
            if not cursor:
                return found

    def call(self, tool: str, arguments: Mapping[str, object] | None = None, *, timeout: float | None = None) -> ToolResult:
        result = self._request("tools/call", {"name": tool, "arguments": dict(arguments or {})}, timeout=timeout)
        structured = result.get("structuredContent")
        return ToolResult(
            content=_objs(result.get("content")),
            structured=_obj(structured) if isinstance(structured, dict) else None,
            is_error=bool(result.get("isError", False)),
        )

    def _send_headers(self) -> dict[str, str]:
        headers = {"accept": "application/json, text/event-stream", "content-type": "application/json", **self._headers}
        if self._session is not None:
            headers[_SESSION_HEADER] = self._session
        if self._server is not None:
            headers[_VERSION_HEADER] = self._server.protocol_version
        return headers

    def _post(self, message: dict[str, object], timeout: float | None) -> httpx.Response:
        if self._http is None:
            msg = "the session is not open: use the endpoint as a context manager first"
            raise McpCallError(msg)
        try:
            response = self._http.post(
                self.url, content=json.dumps(message), headers=self._send_headers(), timeout=timeout or self._timeout
            )
        except httpx.ConnectError as exc:
            msg = f"nothing accepted the connection at {self.url}"
            raise EndpointRefused(msg) from exc
        except httpx.HTTPError as exc:
            msg = f"the request to {self.url} failed: {exc}"
            raise McpCallError(msg) from exc
        if response.is_error:
            msg = f"{self.url} answered HTTP {response.status_code}: {response.text[:300]}"
            raise McpCallError(msg, status=response.status_code)
        if self._session is None and _SESSION_HEADER in response.headers:
            self._session = response.headers[_SESSION_HEADER]
        return response

    def _notify(self, method: str) -> None:
        self._post({"jsonrpc": "2.0", "method": method}, None)

    def _request(self, method: str, params: dict[str, object], *, timeout: float | None = None) -> dict[str, object]:
        request_id = next(self._ids)
        response = self._post({"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}, timeout)
        for message in _messages(response):
            if message.get("id") != request_id:
                continue
            if "error" in message:
                error = _obj(message["error"])
                msg = f"{method}: {error.get('message', 'error')}"
                code = error.get("code")
                raise McpCallError(msg, status=response.status_code, code=code if isinstance(code, int) else None, data=error.get("data"))
            return _obj(message.get("result"))
        msg = f"{method}: the server's reply held no answer to request {request_id}"
        raise McpCallError(msg, status=response.status_code)


def _obj(value: object) -> dict[str, object]:
    return cast("dict[str, object]", value) if isinstance(value, dict) else {}


def _objs(value: object) -> list[dict[str, object]]:
    return [cast("dict[str, object]", item) for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _opt_str(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _messages(response: httpx.Response) -> list[dict[str, object]]:
    kind = response.headers.get("content-type", "").split(";")[0].strip()
    if kind == "text/event-stream":
        found: list[dict[str, object]] = []
        data: list[str] = []
        for line in [*response.text.splitlines(), ""]:
            if line.startswith("data:"):
                data.append(line[5:].removeprefix(" "))
            elif line == "" and data:
                found.append(json.loads("\n".join(data)))
                data = []
        return found
    if not response.content:
        return []
    body = response.json()
    return body if isinstance(body, list) else [body]


__all__ = ["PROTOCOL_VERSION", "EndpointRefused", "McpCallError", "McpEndpoint", "ServerInfo", "ToolResult"]
