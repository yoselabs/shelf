"""The app: one FastMCP registry, and each surface a view of it."""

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

#: The attribute an unbound verb (a class's function with `self` taken off, for its signature only) carries.
UNBOUND = "__unbound__"


class UnboundVerbError(DeclarationError):
    """A verb included as a class has no instance to run on: give `Cli` a `CliHooks.call`, or include an instance."""


@dataclass(frozen=True, slots=True)
class _Entry:
    """A declared verb as the app holds it before any registry exists."""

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
    """A registry tool or an entry: both have `tags`."""

    @property
    def tags(self) -> set[str]: ...


def _on(tool: _Tagged, surface: Surface) -> bool:
    """A tool is on a surface when it carries that tag, or carries no surface tag at all (a raw tool)."""
    surfaces = {t for t in tool.tags if t.startswith(TAG)}
    return not surfaces or f"{TAG}{surface}" in surfaces


def _advertised(tool: Tool) -> Tool:
    """The copy a client sees: the description on one line and none of verbs' own tags (a consumer's tags stay)."""
    update: JsonObject = {"tags": {t for t in tool.tags if not t.startswith(INTERNAL_PREFIXES)}}
    if tool.description:
        update["description"] = " ".join(tool.description.split())
    return tool.model_copy(update=update)


def _unbound(fn: Callable[..., object]) -> Callable[..., object]:
    """A class's verb with `self` taken off: its signature and declaration, and a body that says it has no instance."""
    sig = inspect.signature(fn)

    @functools.wraps(fn)
    async def _no_instance(**_: object) -> object:
        msg = f"{fn.__qualname__} was included as a class: it has no instance to run on"
        raise UnboundVerbError(msg)

    setattr(_no_instance, "__signature__", sig.replace(parameters=list(sig.parameters.values())[1:]))  # noqa: B010 - PEP 362's target
    setattr(_no_instance, UNBOUND, True)
    return _no_instance


def _cli_key(group: str | None, name: str) -> str:
    """The parser's key of a verb: its name with its group in front, so two groups may each have a `read`."""
    return name if group is None or name.startswith(f"{group}_") else f"{group}_{name}"


def _elicits(fn: Callable[..., object], context: type) -> bool:
    """Whether `fn` takes a `Context` (bare, optional or annotated): the one verb that may ask a client something."""
    try:
        hints = typing.get_type_hints(fn, include_extras=True)
    except (NameError, TypeError):
        return False

    def holds(hint: object) -> bool:
        if isinstance(hint, type):
            return issubclass(hint, context)
        return any(holds(arg) for arg in typing.get_args(hint))

    return any(holds(h) for h in hints.values())


def _tagged(fn: Callable[..., object], surface: str) -> Callable[..., object]:
    """`fn` that runs as `surface`, so `verbs.surface()` answers inside the verb."""
    from verbs._invoke import invoke  # noqa: PLC0415
    from verbs._surface import in_surface  # noqa: PLC0415

    @functools.wraps(fn)
    async def _run(**kwargs: object) -> object:
        with in_surface(surface):
            return await invoke(fn, kwargs)

    setattr(_run, "__signature__", inspect.signature(fn))  # noqa: B010 - PEP 362's introspection target, read by FastMCP
    return _run


class App:
    """`registry` is the only list of verbs; `server()`, `tools()` and the other surfaces are read from it each call.

    Policy is a parameter, not a constant: `wire` (trace id, logger, error text, defect text), `hint_for`, `shape`, `surfaces`.
    """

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
        """The FastMCP registry, built on first use (a CLI that never asks for it never imports FastMCP)."""
        if self._registry is None:
            from fastmcp import FastMCP  # noqa: PLC0415

            self._registry = FastMCP(self.name, version=self.version, instructions=self.instructions)
            for entry in self._entries:
                self._register(entry)
        return self._registry

    @property
    def wire(self) -> ErrorWire:
        """The error wire every surface of this app renders failures through (`ErrorWire(UnexpectedDefect)` unless given)."""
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
        assert self._registry is not None  # noqa: S101 - set before any entry is registered
        self._registry.add_tool(self._tool_of(entry))

    def add(self, verb: Callable[..., object], *, group: str | None) -> None:
        """Register a function or bound method declared with `verbs.read` or `verbs.write`; `group=None` says it is flat, on purpose."""
        if not hasattr(verb, STAMP):
            msg = f"{getattr(verb, '__qualname__', verb)!r} was not declared: decorate it with verbs.read or verbs.write"
            raise TypeError(msg)
        entry = _Entry(verb, group)
        self._entries.append(entry)
        if self._registry is not None:
            self._register(entry)

    def include(self, owner: object, *, group: str | None, description: str | None = None) -> None:
        """Register every declared method of `owner`, bound to it; or, given a class, their signatures only (see `UnboundVerbError`).

        `description` is the group's line of help; it defaults to the first line of the owner's docstring.
        """
        cls = owner if isinstance(owner, type) else type(owner)
        for attr in dir(cls):
            member = inspect.getattr_static(cls, attr)
            if hasattr(member, STAMP):
                self.add(_unbound(member) if isinstance(owner, type) else getattr(owner, attr), group=group)
        said = description or next(iter(inspect.cleandoc(cls.__doc__ or "").splitlines()), "")
        if group is not None and said and (description or group not in self._group_docs):
            self._group_docs[group] = said

    async def _declared_tools(self) -> list[Tool]:
        """The registry's tools, checked: hints set, and each one declared through `add` or `include` (raw ones are refused)."""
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
        """The registry's tools, checked; those on `surface` when given (a parameter marked `verbs.Only` for another surface is gone)."""
        return await self._surface_tools(surface)

    async def server(
        self,
        *,
        surface: Surface = "mcp",
        name: str | None = None,
        shared: object | None = None,
        **fastmcp: Any,  # pyrefly: ignore[explicit-any]  # boundary: FastMCP's own keywords, passed through
    ) -> FastMCP:
        """A FastMCP server of the verbs on `surface` (the MCP surface unless asked).

        `fastmcp` keywords go to `FastMCP(...)` (`lifespan=`, `auth=`).

        `shared` is what `app.cli(shared=Cls)` takes, here too: the class (its fields are optional arguments of every tool) or an
        instance (the server fixes them; the tools do not take them), and `verbs.shared()` answers it inside the verb.

        `surface` names any surface the app knows (an app's own `spoke`, say) and `name` the server's own name: the verbs keep their
        registry names there, and `shape` (the agent's) applies to the MCP surface only.

        Each tool is guarded by `self.wire`, its schema made lean, its description one line, its internal tags removed; `shape`
        may change it or return `None` to leave it out. Middleware (`middleware=` here, or `add_middleware` on the result)
        runs inside the error middleware, so a typed error it raises is rendered, not masked. The registry is checked first, so a
        raw tool in it is refused (`ForeignToolError`).
        """
        from verbs._registry import require_declared as check  # noqa: PLC0415

        tools = await self.tools(surface=surface)
        server = self._server_of(tools, surface, name, fastmcp, shared)
        await check(server)
        return server

    def build_tools(self, *, surface: Surface | None = None) -> list[Tool]:
        """`tools()` for a caller that is not async: the verbs on `surface` (all when none), built from the declarations alone."""
        return self._on_surface([self._tool_of(entry) for entry in self._entries], surface)

    def build_server(
        self,
        *,
        surface: Surface = "mcp",
        name: str | None = None,
        shared: object | None = None,
        **fastmcp: Any,  # pyrefly: ignore[explicit-any]  # boundary: FastMCP's own keywords, passed through
    ) -> FastMCP:
        """`server()` for a caller that is not async (a composition root, a test): built from the declarations alone.

        The registry is not read, so a raw tool in it is not seen here (`verbs.lint` bans adding one); every verb declares its
        four hints by construction, so nothing is left to check.
        """
        return self._server_of(self.build_tools(surface=surface), surface, name, fastmcp, shared)

    def _server_of(
        self,
        tools: list[Tool],
        surface: Surface,
        name: str | None,
        fastmcp: dict[str, Any],  # pyrefly: ignore[explicit-any]  # boundary: FastMCP's own keywords, passed through
        shared: object | None,
    ) -> FastMCP:
        from fastmcp import FastMCP  # noqa: PLC0415
        from fastmcp.tools import FunctionTool  # noqa: PLC0415

        from verbs._arg_errors import ArgumentErrorMiddleware  # noqa: PLC0415
        from verbs._middleware import ErrorMiddleware, UnknownToolMiddleware  # noqa: PLC0415
        from verbs._outcome import returns_outcome  # noqa: PLC0415
        from verbs._problem import render_fault  # noqa: PLC0415
        from verbs._schema import lean  # noqa: PLC0415
        from verbs._shared_params import with_shared  # noqa: PLC0415

        wire = self.wire
        own = tuple(fastmcp.pop("middleware", ()))
        server = FastMCP(name or self.name, version=self.version, instructions=self.instructions, **fastmcp)
        seen: set[str] = set()
        for tool in tools:
            # `shape` sees the declared tool and the guard goes around what it returns: a refusal raised by a function `shape`
            # wrapped is then a typed error on the wire, not FastMCP's text.
            shaped = self.shape(tool) if self.shape is not None and surface == "mcp" else tool
            if shaped is None:
                continue
            if isinstance(shaped, FunctionTool):
                schema = shaped.output_schema if returns_outcome(shaped.fn) else None  # an agent reads the exit code: its schema stays
                if shared is not None:
                    shaped = with_shared(shaped, shared)
                guarded = wire.guard(_tagged(shaped.fn, surface))
                shaped = shaped.model_copy(update={"fn": guarded, "parameters": lean(shaped.parameters), "output_schema": schema})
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
        """The CLI-surface verbs from the entries alone: no registry, so no FastMCP."""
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
        hooks: CliHooks | None = None,
        lenient: Lenient | None = None,
    ) -> Cli:
        """The argparse tree of the verbs on the CLI surface, checked: `<group> <verb> --flags`.

        Built from the declarations: the CLI starts without importing FastMCP unless a registry was already asked for.
        `shared` is a class whose parameters are flags of every verb, before or after the command (given twice, the first wins).
        `aliases` renames a verb's
        spelling (`{"entity_read": ("entity", "read")}`); `shortcuts` add a second one, `{"find": ("graph", "query")}` typed at
        the root or under any group that has no verb of that name (the first spelling keeps working); `commands` are the app's own
        non-verb commands (`serve`, `health`); `hooks` is how the app runs,
        prints and exits (`CliHooks`); `lenient` forgives an agent's spellings.
        """
        if self._registry is not None:
            await self._declared_tools()  # a raw tool in the registry is refused here too
        return self.build_cli(
            shared=shared,
            description=description,
            epilog=epilog,
            aliases=aliases,
            shortcuts=shortcuts,
            commands=commands,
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
        hooks: CliHooks | None = None,
        lenient: Lenient | None = None,
    ) -> Cli:
        """`cli()` for a caller that is not async (a composition root, a test): built from the declarations alone.

        The registry is not read, so a raw tool in it is not seen here (`verbs.lint` bans adding one).
        """
        from verbs._cli import Cli  # noqa: PLC0415

        verbs, names = self._cli_verbs(aliases or {})
        return Cli(
            verbs,
            shared=shared,
            descriptions=self._group_docs,
            commands=commands,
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
        """The private FastMCP server the API calls, built from the API-surface verbs: for `api()`, and for a test that calls it directly.

        Each tool is guarded: an untyped failure becomes a defect (trace id, log line, status 500); a typed error, and the
        failure of a verb that elicits (a surface without one to ask), leave as they are for the route to classify. `read_only`
        leaves out every verb that writes; `shape` is the API's own (the MCP one does not reach it); `middleware` is FastMCP's.
        """
        from fastmcp import FastMCP  # noqa: PLC0415
        from fastmcp.tools import FunctionTool  # noqa: PLC0415

        server = FastMCP(self.name, version=self.version, instructions=self.instructions)
        seen: set[str] = set()
        for tool in await self.tools(surface="api"):
            if read_only and not is_read(tool):
                continue
            # No output schema: FastMCP would wrap a list or scalar reply as {"result": ...}; the API replies with the value itself.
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
        """`fn` where an untyped failure is the wire's defect; typed errors, and a verb that elicits, are left to the route."""
        from a2effect import AppError  # noqa: PLC0415
        from fastmcp import Context  # noqa: PLC0415
        from mcp.shared.exceptions import McpError  # noqa: PLC0415

        from verbs._invoke import invoke  # noqa: PLC0415

        elicits = _elicits(fn, Context)
        wire = self.wire
        tagged = _tagged(fn, "api")

        @functools.wraps(fn)
        async def _api_guarded(**kwargs: object) -> object:
            try:
                return await invoke(tagged, kwargs)
            except Exception as exc:
                if isinstance(exc, AppError) and exc.kind != "bug":
                    raise
                if elicits and isinstance(exc, McpError | RuntimeError):
                    raise
                return wire.result(exc)

        setattr(_api_guarded, "__signature__", inspect.signature(fn))  # noqa: B010 - PEP 362's introspection target, read by FastMCP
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
        """The checked HTTP routes of the API-surface verbs, wrapped by `auth` (no default: an ungated API is not offered).

        `read_only`, `shape` and `middleware` are those of `api_server`; `prefix`, `same_origin` and `fallback` those of `verbs.mount`.
        """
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
        """The OpenAPI document of the API-surface verbs, as `GET /openapi.json` serves it, without mounting anything."""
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
        """Add the fixed `report_feedback` verb: OTLP/HTTP logs to `endpoint`, best-effort; `extra_instructions` extends its description.

        `group` and `surfaces` place it (it is not on the API unless asked); `service_name` is the `service.name` the logs carry.
        """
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
    """The two things a build check reads of a tool, from an entry."""

    name: str
    tags: set[str]
    fn: Callable[..., object]


__all__ = ["App", "UnboundVerbError"]
