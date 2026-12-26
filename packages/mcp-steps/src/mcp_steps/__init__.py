from __future__ import annotations

import json
from typing import TYPE_CHECKING, Final, Protocol, TypeAlias, cast

if TYPE_CHECKING:
    import asyncio
    from collections.abc import Callable, Coroutine

    from fastmcp.client.client import CallToolResult

__all__ = ["AGENT", "SOMEONE_ELSE", "ClientSlice", "JsonObject", "McpSessions", "McpWorld", "refusal_of", "result_of"]

JsonObject: TypeAlias = dict[str, object]
AGENT: Final = "the agent"
SOMEONE_ELSE: Final = "someone else"


class ClientSlice(Protocol):
    def __aenter__(self) -> Coroutine[object, object, object]: ...
    def __aexit__(self, exc_type: object, exc_val: object, exc_tb: object) -> Coroutine[object, object, object]: ...
    def call_tool(self, name: str, arguments: JsonObject, *, raise_on_error: bool) -> Coroutine[object, object, CallToolResult]: ...


class McpWorld(Protocol):
    def prepare(self, tool: str, args: JsonObject) -> JsonObject: ...

    def call(self, tool: str, args: JsonObject, actor: str = AGENT) -> JsonObject | None: ...


def _text(block: object) -> str | None:
    text = getattr(block, "text", None)
    return text if isinstance(text, str) else None


def refusal_of(result: CallToolResult) -> JsonObject:
    body: object = result.structured_content
    if not isinstance(body, dict):
        text = _text(result.content[0]) if result.content else None
        try:
            body = json.loads(text) if text is not None else dict[str, object]()
        except json.JSONDecodeError:
            return {"message": text}
    error = body.get("error", body) if isinstance(body, dict) else {"message": str(body)}
    return cast("JsonObject", error) if isinstance(error, dict) else {"message": str(error)}


def result_of(result: CallToolResult) -> JsonObject:
    out: JsonObject = dict(result.structured_content or {})
    out["notices"] = [text for block in result.content[1:] if (text := _text(block)) is not None]
    return out


class McpSessions:
    def __init__(
        self,
        runner: asyncio.Runner,
        connect: Callable[[str], ClientSlice],
        *,
        refusal: Callable[[CallToolResult], JsonObject] = refusal_of,
    ) -> None:
        self.runner = runner
        self.connect = connect
        self.refusal = refusal
        self.sessions: dict[str, ClientSlice] = {}
        self.last: JsonObject | None = None
        self.error: JsonObject | None = None

    def session(self, actor: str = AGENT) -> ClientSlice:
        if actor not in self.sessions:
            client = self.connect(actor)
            self.runner.run(client.__aenter__())
            self.sessions[actor] = client
        return self.sessions[actor]

    def prepare(self, tool: str, args: JsonObject) -> JsonObject:  # noqa: ARG002
        return args

    def ask(self, tool: str, args: JsonObject, actor: str = AGENT) -> tuple[JsonObject | None, JsonObject | None]:
        result = self.runner.run(self.session(actor).call_tool(tool, args, raise_on_error=False))
        if result.is_error:
            return None, self.refusal(result)
        return result_of(result), None

    def call(self, tool: str, args: JsonObject, actor: str = AGENT) -> JsonObject | None:
        self.last, self.error = self.ask(tool, args, actor)
        return self.last

    def close(self) -> None:
        for client in list(self.sessions.values())[::-1]:
            self.runner.run(client.__aexit__(None, None, None))
        self.sessions.clear()
