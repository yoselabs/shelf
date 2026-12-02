"""One registry: a verb is declared once, with its four hints, and every surface reads the same tool list."""

from __future__ import annotations

import subprocess
import sys
from typing import Annotated

import pytest
import verbs
from fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field

HINTS = ("readOnlyHint", "destructiveHint", "idempotentHint", "openWorldHint")


class Notes:
    slug = "note"

    @verbs.read(open_world=False)
    async def get(self, note_id: Annotated[str, Field(description="which note")]) -> str:
        """Read a note."""
        return note_id

    @verbs.write(destructive=True, idempotent=True, open_world=False, surfaces=("mcp", "cli"))
    async def drop(self, note_id: str) -> str:
        """Delete a note."""
        return note_id

    @verbs.write(destructive=False, idempotent=False, open_world=False, surfaces=("cli",), name="add_note")
    async def add(self, text: str) -> str:
        """Add a note."""
        return text


def _app() -> verbs.App:
    app = verbs.App("demo", version="1")
    app.include(Notes(), group="note")
    return app


async def test_declared_verbs_carry_all_four_hints_set() -> None:
    tools = {t.name: t for t in await _app().tools()}
    assert set(tools) == {"get", "drop", "add_note"}
    for tool in tools.values():
        assert tool.annotations is not None
        assert all(getattr(tool.annotations, h) is not None for h in HINTS)
    assert tools["get"].annotations.readOnlyHint is True  # type: ignore[union-attr]
    assert tools["get"].annotations.idempotentHint is True  # type: ignore[union-attr]
    assert tools["drop"].annotations.destructiveHint is True  # type: ignore[union-attr]
    assert tools["add_note"].annotations.idempotentHint is False  # type: ignore[union-attr]


async def test_each_surface_lists_only_its_own_tools() -> None:
    app = _app()
    assert {t.name for t in await (await app.server()).list_tools()} == {"get", "drop"}
    assert {t.name for t in await app.tools(surface="cli")} == {"get", "drop", "add_note"}
    assert {t.name for t in await app.tools(surface="api")} == {"get"}


async def test_a_raw_tool_with_full_hints_is_refused_on_every_surface() -> None:
    app = _app()

    @app.registry.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False))
    def raw() -> str:
        return "x"

    for surface in ("mcp", "cli", "api"):
        with pytest.raises(verbs.ForeignToolError, match="raw"):
            await app.tools(surface=surface)
    with pytest.raises(verbs.ForeignToolError, match="raw"):
        await app.cli()


@pytest.mark.parametrize("missing", HINTS)
async def test_a_raw_tool_missing_one_hint_fails_the_build_and_names_it(missing: str) -> None:
    app = _app()
    flags = dict.fromkeys(HINTS, False)
    flags[missing] = None  # type: ignore[assignment]

    @app.registry.tool(annotations=ToolAnnotations(**flags))  # type: ignore[arg-type]
    def raw() -> str:
        return "x"

    with pytest.raises(verbs.UndeclaredToolError) as caught:
        await app.server()
    assert "raw" in str(caught.value)
    assert missing in str(caught.value)


async def test_a_raw_tool_without_annotations_fails_every_surface() -> None:
    app = _app()

    @app.registry.tool
    def raw() -> str:
        return "x"

    for build in (app.server, app.tools):
        with pytest.raises(verbs.UndeclaredToolError):
            await build()


async def test_a_tool_added_after_the_build_fails_the_serve_check() -> None:
    app = _app()
    server = await app.server()

    @server.tool
    def late() -> str:
        return "x"

    with pytest.raises(verbs.UndeclaredToolError, match="late"):
        await verbs.require_declared(server)


async def test_require_declared_passes_a_server_of_declared_tools() -> None:
    await verbs.require_declared(await _app().server())


async def test_add_refuses_a_function_that_was_not_declared_with_verbs() -> None:
    def plain() -> str:
        return "x"

    with pytest.raises(TypeError, match=r"verbs\.read"):
        verbs.App("demo", version="1").add(plain, group=None)


async def test_a_server_built_by_hand_is_checked_too() -> None:
    server = FastMCP("hand")

    @server.tool
    def raw() -> str:
        return "x"

    with pytest.raises(verbs.UndeclaredToolError):
        await verbs.require_declared(server)


def test_importing_verbs_pulls_in_neither_fastmcp_nor_starlette() -> None:
    code = "import sys, verbs; bad = [m for m in ('fastmcp', 'starlette') if m in sys.modules]; print(bad); sys.exit(1 if bad else 0)"
    done = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stdout + done.stderr


def test_group_is_a_required_choice_not_a_default() -> None:
    app = verbs.App("demo", version="1")
    with pytest.raises(TypeError, match="group"):
        app.include(Notes())  # type: ignore[call-arg]


async def test_a_flat_tool_named_like_a_verb_of_an_existing_group_is_refused() -> None:
    class Stray:
        @verbs.read(open_world=False)
        async def note_count(self) -> int:
            """Count notes."""
            return 0

    app = _app()
    app.include(Stray(), group=None)
    for build in (app.tools, app.server, app.cli):
        with pytest.raises(verbs.UngroupedToolError, match="note_count"):
            await build()


async def test_a_flat_tool_with_an_underscore_and_no_such_group_is_fine() -> None:
    class Fine:
        @verbs.read(open_world=False)
        async def report_feedback(self) -> int:
            """Fine."""
            return 0

    app = _app()
    app.include(Fine(), group=None)
    assert "report_feedback" in {t.name for t in await app.tools()}
