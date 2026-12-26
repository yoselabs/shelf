from __future__ import annotations

import functools
import inspect
import typing
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol

from a2effect import UnexpectedDefect

from verbs._declare import GROUP_TAG, INTERNAL_PREFIXES, STAMP, TAG, Declared, Surface, is_read
from verbs._registry import (
    DeclarationError,
    ForeignToolError,
    require_declared,
    require_grouped,
    require_known_surfaces,
    require_unique,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

    from a2effect import AppError
    from fastmcp import FastMCP
    from fastmcp.server.middleware import Middleware
    from fastmcp.tools import Tool
    from starlette.applications import Starlette
    from starlette.requests import Request
    from starlette.types import ASGIApp
    from verb_cli import Lenient

    from verbs._cli import Cli, CliHooks
    from verbs._jsondoc import JsonObject
    from verbs._wire import ErrorWire

UNBOUND = "__unbound__"


class UnboundVerbError(DeclarationError):
    pass


@dataclass(frozen=True, slots=True)
class _Entry:
    fn: Callable[..., object]
    group: str | None

    @property
    def declared(self) -> Declared:
        return getattr(self.fn, STAMP)  # type: ignore[no-any-return]

    @property
    def name(self) -> str:
        return self.declared.name or self.fn.__name__

    @property
    def tags(self) -> set[str]:
        return {*self.declared.tags, *([f"{GROUP_TAG}{self.group}"] if self.group is not None else [])}


class _Tagged(Protocol):
    @property
    def tags(self) -> set[str]: ...


def _on(tool: _Tagged, surface: Surface) -> bool:
    surfaces = {t for t in tool.tags if t.startswith(TAG)}
    return not surfaces or f"{TAG}{surface}" in surfaces


def _advertised(tool: Tool) -> Tool:
    update: JsonObject = {"tags": {t for t in tool.tags if not t.startswith(INTERNAL_PREFIXES)}}
    if tool.description:
        update["description"] = " ".join(tool.description.split())
    return tool.model_copy(update=update)


def _unbound(fn: Callable[..., object]) -> Callable[..., object]:
    sig = inspect.signature(fn)

    @functools.wraps(fn)
    async def _no_instance(**_: object) -> object:
        msg = f"{fn.__qualname__} was included as a class: it has no instance to run on"
        raise UnboundVerbError(msg)

    setattr(_no_instance, "__signature__", sig.replace(parameters=list(sig.parameters.values())[1:]))  # noqa: B010
    setattr(_no_instance, UNBOUND, True)
    return _no_instance


def _cli_key(group: str | None, name: str) -> str:
    return name if group is None or name.startswith(f"{group}_") else f"{group}_{name}"


def _elicits(fn: Callable[..., object], context: type) -> bool:
    try:
        hints = typing.get_type_hints(fn, include_extras=True)
    except (NameError, TypeError):
        return False

    def holds(hint: object) -> bool:
        if isinstance(hint, type):
            return issubclass(hint, context)
        return any(holds(arg) for arg in typing.get_args(hint))

    return any(holds(h) for h in hints.values())


class App:
    def __init__(
        self,
        name: str,
        *,
        version: str,
        instructions: str | None = None,
        hint_for: Callable[[str, str], str | None] | None = None,
        shape: Callable[[Tool], Tool | None] | None = None,
        wire: ErrorWire | None = None,
        surfaces: tuple[str, ...] = (),
    ) -> None:
        self.name = name
        self.version = version
        self.instructions = instructions
        self.hint_for = hint_for
        self.shape = shape
        self.extra_surfaces = surfaces
        self._wire = wire
        self._entries: list[_Entry] = []
        self._registry: FastMCP | None = None
        self._group_docs: dict[str, str] = {}

    @property
    def registry(self) -> FastMCP:
        if self._registry is None:
            from fastmcp import FastMCP  # noqa: PLC0415

            self._registry = FastMCP(self.name, version=self.version, instructions=self.instructions)
            for entry in self._entries:
                self._register(entry)
        return self._registry

    @property
    def wire(self) -> ErrorWire:
        if self._wire is None:
            from verbs._wire import ErrorWire  # noqa: PLC0415

            self._wire = ErrorWire(UnexpectedDefect)
        return self._wire

    @staticmethod
    def _tool_of(entry: _Entry) -> Tool:
        from fastmcp.tools import FunctionTool  # noqa: PLC0415

        declared = entry.declared
        return FunctionTool.from_function(
            entry.fn,
            name=declared.name,
            title=declared.title,
            description=declared.description,
            tags=entry.tags,
            annotations=declared.annotations(),
        )

    def _register(self, entry: _Entry) -> None:
        assert self._registry is not None  # noqa: S101
        self._registry.add_tool(self._tool_of(entry))

    def add(self, verb: Callable[..., object], *, group: str | None) -> None:
        if not hasattr(verb, STAMP):
            msg = f"{getattr(verb, '__qualname__', verb)!r} was not declared: decorate it with verbs.read or verbs.write"
            raise TypeError(msg)
        entry = _Entry(verb, group)
        self._entries.append(entry)
        if self._registry is not None:
            self._register(entry)

    def include(self, owner: object, *, group: str | None, description: str | None = None) -> None:
        cls = owner if isinstance(owner, type) else type(owner)
        for attr in dir(cls):
            member = inspect.getattr_static(cls, attr)
            if hasattr(member, STAMP):
                self.add(_unbound(member) if isinstance(owner, type) else getattr(owner, attr), group=group)
        said = description or next(iter(inspect.cleandoc(cls.__doc__ or "").splitlines()), "")
        if group is not None and said and (description or group not in self._group_docs):
            self._group_docs[group] = said

    async def _declared_tools(self) -> list[Tool]:
        await require_declared(self.registry)
        every = list(await self.registry.list_tools())
        foreign = sorted({t.name for t in every} - {e.name for e in self._entries})
        if foreign:
            msg = f"in the registry but not declared through App.add or App.include: {', '.join(foreign)}"
            raise ForeignToolError(msg)
        return every

    async def _surface_tools(self, surface: Surface | None) -> list[Tool]:
        return self._on_surface(await self._declared_tools(), surface)

    def _on_surface(self, every: list[Tool], surface: Surface | None) -> list[Tool]:
        from verbs._shape import drop_params, only_names  # noqa: PLC0415

        require_known_surfaces(every, self.extra_surfaces)
        require_grouped(every)
        on = [t for t in every if surface is None or _on(t, surface)]
        if surface is None:
            return on
        out: list[Tool] = []
        for tool in on:
            names = only_names(tool.fn, surface) if hasattr(tool, "fn") else ()
            out.append(drop_params(tool, *names) if names else tool)
        return out

    async def tools(self, *, surface: Surface | None = None) -> list[Tool]:
        return await self._surface_tools(surface)

    async def server(
        self,
        *,
        surface: Surface = "mcp",
        name: str | None = None,
        shared: object | None = None,
        **fastmcp: Any,  # pyrefly: ignore[explicit-any]
    ) -> FastMCP:
        from verbs._registry import require_declared as check  # noqa: PLC0415

        tools = await self.tools(surface=surface)
        server = self._server_of(tools, surface, name, fastmcp, shared)
        await check(server)
        return server

    def build_tools(self, *, surface: Surface | None = None) -> list[Tool]:
        return self._on_surface([self._tool_of(entry) for entry in self._entries], surface)

    def build_server(
        self,
        *,
        surface: Surface = "mcp",
        name: str | None = None,
        shared: object | None = None,
        **fastmcp: Any,  # pyrefly: ignore[explicit-any]
    ) -> FastMCP:
        return self._server_of(self.build_tools(surface=surface), surface, name, fastmcp, shared)

    def _server_of(
        self,
        tools: list[Tool],
        surface: Surface,
        name: str | None,
        fastmcp: dict[str, Any],  # pyrefly: ignore[explicit-any]
        shared: object | None,
    ) -> FastMCP:
        from fastmcp import FastMCP  # noqa: PLC0415
        from fastmcp.tools import FunctionTool  # noqa: PLC0415

        from verbs._arg_errors import ArgumentErrorMiddleware  # noqa: PLC0415
        from verbs._mcp_tool import mcp_tool  # noqa: PLC0415
        from verbs._middleware import ErrorMiddleware, UnknownToolMiddleware  # noqa: PLC0415
        from verbs._problem import render_fault  # noqa: PLC0415

        wire = self.wire
        own = tuple(fastmcp.pop("middleware", ()))
        server = FastMCP(name or self.name, version=self.version, instructions=self.instructions, **fastmcp)
        seen: set[str] = set()
        for tool in tools:
            shaped = self.shape(tool) if self.shape is not None and surface == "mcp" else tool
            if shaped is None:
                continue
            if isinstance(shaped, FunctionTool):
                shaped = mcp_tool(shaped, surface, wire, shared)
            require_unique(seen, shaped.name, surface)
            server.add_tool(_advertised(shaped))
        server.add_middleware(ErrorMiddleware(wire))
        server.add_middleware(UnknownToolMiddleware(wire))
        server.add_middleware(ArgumentErrorMiddleware(lambda fault: wire.result(render_fault(fault, self.hint_for))))
        for each in own:
            server.add_middleware(each)
        return server

    def _cli_verbs(
        self, aliases: Mapping[str, tuple[str | None, str]]
    ) -> tuple[dict[str, tuple[str | None, Callable[..., object]]], dict[int, str]]:
        from verbs._shape import only_names, without  # noqa: PLC0415

        light = [_Light(e.name, e.tags, e.fn) for e in self._entries]
        require_known_surfaces(light, self.extra_surfaces)  # type: ignore[arg-type]
        require_grouped(light)  # type: ignore[arg-type]
        verbs: dict[str, tuple[str | None, Callable[..., object]]] = {}
        names: dict[int, str] = {}
        for entry, tool in zip(self._entries, light, strict=True):
            if not _on(tool, "cli"):
                continue
            only = only_names(entry.fn, "cli")
            fn = without(entry.fn, only, what=entry.name) if only else entry.fn
            group, name = aliases.get(entry.name, (entry.group, entry.name))
            verbs[_cli_key(group, name)] = (group, fn)
            names[id(fn)] = entry.name
        return verbs, names

    async def cli(
        self,
        *,
        shared: type | None = None,
        description: str | None = None,
        epilog: str | None = None,
        aliases: Mapping[str, tuple[str | None, str]] | None = None,
        shortcuts: Mapping[str, tuple[str, str]] | None = None,
        commands: Mapping[str, Callable[..., object]] | None = None,
        command_docs: Mapping[str, str] | None = None,
        hooks: CliHooks | None = None,
        lenient: Lenient | None = None,
    ) -> Cli:
        if self._registry is not None:
            await self._declared_tools()
        return self.build_cli(
            shared=shared,
            description=description,
            epilog=epilog,
            aliases=aliases,
            shortcuts=shortcuts,
            commands=commands,
            command_docs=command_docs,
            hooks=hooks,
            lenient=lenient,
        )

    def build_cli(
        self,
        *,
        shared: type | None = None,
        description: str | None = None,
        epilog: str | None = None,
        aliases: Mapping[str, tuple[str | None, str]] | None = None,
        shortcuts: Mapping[str, tuple[str, str]] | None = None,
        commands: Mapping[str, Callable[..., object]] | None = None,
        command_docs: Mapping[str, str] | None = None,
        hooks: CliHooks | None = None,
        lenient: Lenient | None = None,
    ) -> Cli:
        from verbs._cli import Cli  # noqa: PLC0415

        verbs, names = self._cli_verbs(aliases or {})
        return Cli(
            verbs,
            shared=shared,
            descriptions=self._group_docs,
            commands=commands,
            command_docs=command_docs,
            hooks=hooks,
            lenient=lenient,
            names=names,
            shortcuts=shortcuts,
            description=description,
            epilog=epilog,
            wire=self._wire,
        )

    async def api_server(
        self,
        *,
        read_only: bool = False,
        shape: Callable[[Tool], Tool | None] | None = None,
        middleware: Sequence[Middleware] = (),
    ) -> FastMCP:
        from fastmcp import FastMCP  # noqa: PLC0415
        from fastmcp.tools import FunctionTool  # noqa: PLC0415

        server = FastMCP(self.name, version=self.version, instructions=self.instructions)
        seen: set[str] = set()
        for tool in await self.tools(surface="api"):
            if read_only and not is_read(tool):
                continue
            tool = tool.model_copy(update={"output_schema": None})  # noqa: PLW2901
            if isinstance(tool, FunctionTool):
                tool = tool.model_copy(update={"fn": self._api_guard(tool.fn)})  # noqa: PLW2901
            shaped = shape(tool) if shape is not None else tool
            if shaped is not None:
                require_unique(seen, shaped.name, "api")
                server.add_tool(shaped)
        for each in middleware:
            server.add_middleware(each)
        return server

    def _api_guard(self, fn: Callable[..., object]) -> Callable[..., object]:
        from a2effect import AppError  # noqa: PLC0415
        from fastmcp import Context  # noqa: PLC0415
        from mcp.shared.exceptions import McpError  # noqa: PLC0415

        from verbs._invoke import invoke, tagged  # noqa: PLC0415

        elicits = _elicits(fn, Context)
        wire = self.wire
        as_api = tagged(fn, "api")

        @functools.wraps(fn)
        async def _api_guarded(**kwargs: object) -> object:
            try:
                return await invoke(as_api, kwargs)
            except Exception as exc:
                if isinstance(exc, AppError) and exc.kind != "bug":
                    raise
                if elicits and isinstance(exc, McpError | RuntimeError):
                    raise
                return wire.result(exc)

        setattr(_api_guarded, "__signature__", inspect.signature(fn))  # noqa: B010
        return _api_guarded

    async def api(
        self,
        *,
        auth: Callable[[ASGIApp], ASGIApp],
        etag: Callable[[], str] | None = None,
        errors: Mapping[str, type[AppError]] | None = None,
        read_only: bool = False,
        shape: Callable[[Tool], Tool | None] | None = None,
        middleware: Sequence[Middleware] = (),
        prefix: str = "/v1",
        same_origin: Callable[[Request], bool] | None = None,
        fallback: ASGIApp | None = None,
    ) -> ASGIApp:
        from verbs._api import mount  # noqa: PLC0415

        server = await self.api_server(read_only=read_only, shape=shape, middleware=middleware)
        routes: Starlette = await mount(
            server,
            etag=etag,
            errors=errors,
            title=self.name,
            version=self.version,
            prefix=prefix,
            same_origin=same_origin,
            fallback=fallback,
        )
        return auth(routes)

    async def openapi(self, *, prefix: str = "/v1") -> bytes:
        from verbs._api import document  # noqa: PLC0415

        return await document(await self.api_server(), title=self.name, version=self.version, prefix=prefix)

    def feedback(
        self,
        *,
        endpoint: str,
        api_key: str,
        extra_instructions: str | None = None,
        group: str | None = None,
        surfaces: tuple[str, ...] = ("mcp", "cli"),
        service_name: str = "mcp-feedback",
    ) -> None:
        from verbs._feedback import register  # noqa: PLC0415

        register(
            self,
            endpoint=endpoint,
            api_key=api_key,
            extra_instructions=extra_instructions,
            group=group,
            surfaces=surfaces,
            service_name=service_name,
        )


@dataclass(frozen=True, slots=True)
class _Light:
    name: str
    tags: set[str]
    fn: Callable[..., object]


__all__ = ["App", "UnboundVerbError"]
