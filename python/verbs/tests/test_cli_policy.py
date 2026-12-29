from __future__ import annotations

import subprocess
import sys
from dataclasses import dataclass
from typing import TYPE_CHECKING, Annotated

import pytest
from a2effect.errors import AuthError, InfrastructureError, InputError
from fastmcp import Client
from pydantic import Field
from verb_cli import POSITIONAL, Lenient

import verbs

if TYPE_CHECKING:
    from fastmcp.client.client import CallToolResult
    from verb_cli import FlagSpec


class BadError(InputError):
    kind = "input"
    code = "bad"
    http_status = 400


class DownError(InfrastructureError):
    kind = "infra"
    code = "down"
    http_status = 503


class NopeError(AuthError):
    kind = "auth"
    code = "nope"
    http_status = 401


@dataclass(frozen=True)
class Target:
    repo: Annotated[str, Field(description="the repository")] = "."


_Words = list[str] | None


class Tasks:
    @verbs.read(open_world=False)
    async def list(self, repo: str = ".", *, words: Annotated[_Words, POSITIONAL] = None) -> dict[str, object]:
        """List the tasks."""
        return {"repo": repo, "words": words}

    @verbs.read(open_world=False)
    def sync_count(self) -> int:
        """A plain function, not a coroutine."""
        return 3

    @verbs.read(open_world=False)
    async def check(self) -> verbs.Reply[dict[str, str]]:
        """Check: a verdict with an exit code."""
        return verbs.Reply({"verdict": "red"}, exit_code=1)

    @verbs.read(open_world=False)
    async def bad(self) -> str:
        """Refuse."""
        msg = "no good"
        raise BadError(msg, hint="try again")

    @verbs.read(open_world=False)
    async def down(self) -> str:
        """Fail on infrastructure."""
        msg = "gone"
        raise DownError(msg)

    @verbs.read(open_world=False)
    async def locked(self) -> str:
        """Fail on auth."""
        msg = "locked"
        raise NopeError(msg)

    @verbs.read(open_world=False)
    async def boom(self) -> str:
        """Crash."""
        msg = "private"
        raise RuntimeError(msg)

    @verbs.read(open_world=False)
    async def where(self, *, only_cli: Annotated[str, verbs.Only("cli")] = "x", only_mcp: Annotated[str, verbs.Only("mcp")] = "y") -> str:
        """Say which surface runs the verb."""
        return f"{verbs.surface()}:{only_cli}:{only_mcp}"


def _text(reply: CallToolResult) -> str:
    return str(getattr(reply.content[0], "text", ""))


def _app() -> verbs.App:
    app = verbs.App("tasks", version="1")
    app.include(Tasks(), group="task", description="Tasks of a repo.")
    return app


async def _run(
    app: verbs.App, argv: list[str], *, hooks: verbs.CliHooks | None = None, shared: type | None = None, lenient: Lenient | None = None
) -> int:
    return await (await app.cli(hooks=hooks, shared=shared, lenient=lenient)).run(argv, prog="t")


async def test_a_reply_prints_its_value_on_stdout_and_exits_with_its_code(capsys: pytest.CaptureFixture[str]) -> None:
    assert await _run(_app(), ["task", "check"]) == 1
    captured = capsys.readouterr()
    assert '"verdict":"red"' in captured.out
    assert captured.err == ""


async def test_a_reply_is_just_its_value_on_mcp_and_api() -> None:
    app = _app()
    async with Client(await app.server()) as client:
        reply = await client.call_tool("check", {})
    assert '"verdict"' in _text(reply)
    assert b"Reply" not in await app.openapi()


@pytest.mark.parametrize(("verb", "error"), [("bad", BadError), ("down", DownError), ("locked", NopeError), ("boom", None)])
async def test_the_default_exit_code_is_the_errors_own_or_one(
    verb: str, error: type[Exception] | None, capsys: pytest.CaptureFixture[str]
) -> None:
    expected = (getattr(error, "cli_exit_code", None) or 1) if error is not None else 1
    assert await _run(_app(), ["task", verb]) == expected
    capsys.readouterr()


async def test_the_app_maps_error_kinds_to_exit_codes_and_names_the_defect_code(capsys: pytest.CaptureFixture[str]) -> None:
    hooks = verbs.CliHooks(exit_codes={"input": 2, "auth": 77, "infra": 75}, defect_exit=70)
    app = _app()
    got = {v: await _run(app, ["task", v], hooks=hooks) for v in ("bad", "down", "locked", "boom")}
    capsys.readouterr()
    assert got == {"bad": 2, "down": 75, "locked": 77, "boom": 70}


async def test_a_bad_flag_is_a_message_and_exit_two_not_a_traceback(capsys: pytest.CaptureFixture[str]) -> None:
    class Model:
        @verbs.read(open_world=False)
        async def put(self, doc: dict[str, int]) -> str:
            """Put."""
            return "ok"

    app = verbs.App("m", version="1")
    app.include(Model(), group="m")
    assert await _run(app, ["m", "put", "--doc", "{nope"]) == 2
    assert "--doc" in capsys.readouterr().err


async def test_the_hooks_render_decide_the_exit_and_run_the_call(capsys: pytest.CaptureFixture[str]) -> None:
    calls: list[tuple[str, dict[str, object]]] = []

    async def call(name: str, kwargs: dict[str, object]) -> object:
        calls.append((name, kwargs))
        return {"remote": True}

    hooks = verbs.CliHooks(
        call=call,
        render=lambda name, value: f"<{name} {value}>",
        exit_for=lambda _name, value: 4 if isinstance(value, dict) and value.get("remote") else 0,
        render_error=lambda exc: f"E:{exc}",
    )
    assert await _run(_app(), ["task", "list", "--repo", "/r"], hooks=hooks) == 4
    assert capsys.readouterr().out == "<list {'remote': True}>\n"
    assert calls == [("list", {"repo": "/r"})]
    assert await _run(_app(), ["task", "bad"], hooks=verbs.CliHooks(render_error=lambda exc: f"E:{exc}")) == BadError.cli_exit_code
    assert capsys.readouterr().err.strip() == "E:no good"


async def test_help_and_parsing_need_no_instance_but_running_does() -> None:
    app = verbs.App("tasks", version="1")
    app.include(Tasks, group="task")
    cli = await app.cli()
    assert cli.parse(["task", "list", "--repo", "/r"]).kwargs["repo"] == "/r"
    with pytest.raises(verbs.UnboundVerbError, match="list"):
        await cli.run(["task", "list"])


async def test_shared_flags_go_before_or_after_the_command(capsys: pytest.CaptureFixture[str]) -> None:
    class Repo:
        @verbs.read(open_world=False)
        async def show(self, target: Target, what: str = "x") -> str:
            """Show."""
            return f"{target.repo}:{what}"

    app = verbs.App("r", version="1")
    app.include(Repo(), group=None)
    assert await _run(app, ["--repo", "/a", "show", "--what", "w"], shared=Target) == 0
    assert await _run(app, ["show", "--what", "w", "--repo", "/b"], shared=Target) == 0
    out = capsys.readouterr().out
    assert "/a:w" in out
    assert "/b:w" in out


async def test_a_hook_reads_the_shared_flags_of_a_class_bound_cli(capsys: pytest.CaptureFixture[str]) -> None:

    class Flags:
        def __init__(self, home: str = ".") -> None:
            self.home = home

    class Cmds:
        @verbs.read(open_world=False)
        async def go(self) -> str:
            """Go."""
            return "x"

    app = verbs.App("c", version="1")
    app.include(Cmds, group="c")
    seen: list[Flags] = []

    async def call(name: str, kwargs: dict[str, object]) -> object:
        seen.append(verbs.shared())
        return {"name": name}

    hooks = verbs.CliHooks(call=call, render=lambda _name, _value: f"home={verbs.shared().home}")
    assert await _run(app, ["--home", "/s", "c", "go"], hooks=hooks, shared=Flags) == 0
    assert [f.home for f in seen] == ["/s"]
    assert capsys.readouterr().out == "home=/s\n"
    assert verbs.shared() is None


async def test_a_shortcut_is_a_second_spelling_at_the_root_and_under_any_group() -> None:
    class Cmds:
        @verbs.read(open_world=False)
        async def go(self, x: str = "a") -> str:
            """Go."""
            return x

    class Other:
        @verbs.read(open_world=False)
        async def stay(self) -> str:
            """Stay."""
            return "s"

    app = verbs.App("c", version="1")
    app.include(Cmds(), group="c")
    app.include(Other(), group="o")
    cli = await app.cli(shortcuts={"run": ("c", "go")})
    for words in (["run", "--x", "z"], ["c", "go", "--x", "z"], ["o", "run", "--x", "z"]):
        assert cli.resolve(words) == ("go", {"x": "z"})
    assert cli.parse(["o", "stay"]).name == "stay"


async def test_root_texts_group_description_aliases_and_commands(capsys: pytest.CaptureFixture[str]) -> None:
    seen: list[str] = []

    def hello(*, name: str = "world") -> int:
        seen.append(name)
        return 7

    app = _app()
    cli = await app.cli(description="Tasks app.", epilog="See docs.", aliases={"list": ("ls", "all")}, commands={"hello": hello})
    with pytest.raises(SystemExit):
        cli.parser(prog="t").parse_args(["-h"])
    out = capsys.readouterr().out
    assert "Tasks app." in out
    assert "See docs." in out
    assert "Tasks of a repo." in out
    assert await cli.run(["ls", "all"]) == 0
    assert await cli.run(["hello", "--name", "x"]) == 0
    assert seen == ["x"]
    assert '"repo"' in capsys.readouterr().out


async def test_a_commands_help_can_be_given_as_data(capsys: pytest.CaptureFixture[str]) -> None:
    def hello() -> None:
        return None

    cli = await _app().cli(commands={"hello": hello}, command_docs={"hello": "Greets the world."})
    with pytest.raises(SystemExit):
        cli.parser(prog="t").parse_args(["-h"])
    assert "Greets the world." in capsys.readouterr().out
    with pytest.raises(verbs.DeclarationError, match="hello"):
        await _app().cli(commands={"hello": hello}, command_docs={})


async def test_a_command_may_set_the_exit_code_with_a_reply(capsys: pytest.CaptureFixture[str]) -> None:
    def health() -> verbs.Reply[str]:
        return verbs.Reply("degraded", exit_code=1)

    cli = await _app().cli(commands={"health": health})
    assert await cli.run(["health"]) == 1
    assert "degraded" in capsys.readouterr().out


async def test_a_list_of_words_is_a_variadic_positional_and_the_lenient_reader_forgives(capsys: pytest.CaptureFixture[str]) -> None:
    app = _app()
    assert await _run(app, ["task", "list", "--repo", "/r", "a", "b"]) == 0
    assert '"words":["a","b"]' in capsys.readouterr().out
    assert await _run(app, ["task", "list", "repo=/z"], lenient=Lenient()) == 0
    assert '"repo":"/z"' in capsys.readouterr().out


async def test_an_app_refusal_of_a_word_for_an_object_flag_is_a_typed_error_with_the_apps_exit_code(
    capsys: pytest.CaptureFixture[str],
) -> None:
    class Meta:
        @verbs.write(destructive=False, idempotent=True, open_world=False)
        async def tag(self, meta: dict[str, str] | None = None) -> dict[str, str] | None:
            """Tag."""
            return meta

    def refuse(spec: FlagSpec, text: str) -> Exception | None:
        return BadError(f"{spec.flag} takes an object, not {text!r}")

    app = verbs.App("t", version="1")
    app.include(Meta(), group="meta")
    cli = await app.cli(lenient=Lenient(refuse=refuse), hooks=verbs.CliHooks(exit_codes={"input": 9}))
    assert await cli.run(["meta", "tag", "meta=oops"], prog="t") == 9
    assert "--meta takes an object" in capsys.readouterr().err
    assert await cli.run(["meta", "tag", "--meta", '{"a": "b"}'], prog="t") == 0


async def test_a_sync_verb_runs_on_every_surface() -> None:
    app = _app()
    assert await _run(app, ["task", "sync_count"]) == 0
    async with Client(await app.server()) as client:
        assert _text(await client.call_tool("sync_count", {})) == "3"
    server = await app.api_server()
    async with Client(server) as client:
        assert _text(await client.call_tool("sync_count", {})) == "3"


async def test_a_verb_sees_its_surface_and_a_parameter_can_belong_to_one() -> None:
    app = _app()
    async with Client(await app.server()) as client:
        mcp = _text(await client.call_tool("where", {}))
        schema = next(t for t in await client.list_tools() if t.name == "where").inputSchema["properties"]
    assert mcp == "mcp:x:y"
    assert set(schema) == {"only_mcp"}
    cli = await app.cli()
    assert {f.dest for f in cli.groups["task"].specs("where")} == {"only_cli"}
    assert verbs.surface() is None


def test_declaring_and_building_the_cli_do_not_import_fastmcp() -> None:
    code = (
        "import asyncio, sys, verbs\n"
        "class A:\n"
        "    @verbs.read(open_world=False)\n"
        "    async def f(self, x: int = 1) -> int:\n"
        "        '''F.'''\n"
        "        return x\n"
        "app = verbs.App('a', version='1')\n"
        "app.include(A, group='g')\n"
        "cli = asyncio.run(app.cli())\n"
        "cli.parse(['g', 'f', '--x', '2'])\n"
        "assert 'fastmcp' not in sys.modules, 'fastmcp was imported'\n"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
