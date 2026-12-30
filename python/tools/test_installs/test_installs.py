from __future__ import annotations

import os
import shlex
import shutil
import subprocess
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from collections.abc import Iterator

_TOOLS = frozenset({"uv", "uvx", "pnpm", "npm", "mise"})
_ACTIONS = frozenset({"install", "i", "ci", "add", "lock", "sync"})
_SHELL_COMMAND_AT = 2


def _shell_commands(script: str) -> list[list[str]]:
    lexer = shlex.shlex(script, posix=True, punctuation_chars=";&|()")
    lexer.whitespace_split = True
    commands: list[list[str]] = [[]]
    for word in lexer:
        if set(word) <= set(";&|()"):
            commands.append([])
        else:
            commands[-1].append(word)
    return [command for command in commands if command]


def _env_command(words: list[str]) -> list[str]:
    pending = words[1:]
    while pending:
        first = pending[0]
        if first in {"-u", "--unset", "-C", "--chdir"}:
            pending = pending[2:]
        elif first.startswith("-") or "=" in first:
            pending = pending[1:]
        else:
            break
    return pending


def _arguments(argv: object) -> list[str]:
    if isinstance(argv, str):
        return shlex.split(argv)
    if isinstance(argv, Sequence):
        return list(map(str, argv))
    return []


def reject_install(argv: object, env: object, fake_root: Path, *, local_tools: frozenset[str] = frozenset(), cwd: object = None) -> None:
    words = _arguments(argv)
    if not words:
        return
    tool = Path(words[0]).name
    if tool in {"sh", "bash", "zsh"} and len(words) > _SHELL_COMMAND_AT and words[1].startswith("-") and "c" in words[1]:
        for command in _shell_commands(words[2]):
            reject_install(command, env, fake_root, local_tools=local_tools, cwd=cwd)
        return
    if tool == "env":
        reject_install(_env_command(words), env, fake_root, local_tools=local_tools, cwd=cwd)
        return
    if tool not in _TOOLS or (tool != "uvx" and not _ACTIONS.intersection(words[1:])):
        return
    environment = env if isinstance(env, Mapping) else os.environ
    local_metadata = (
        tool == "uv"
        and tool in local_tools
        and len(words) > 1
        and words[1] in {"add", "lock"}
        and environment.get("UV_OFFLINE") == "1"
        and environment.get("UV_NO_SYNC") == "1"
        and isinstance(cwd, (str, Path))
        and Path(cwd).resolve().is_relative_to(fake_root.resolve())
        and not any("https://" in word or "http://" in word for word in words)
    )
    if local_metadata:
        return
    path = shutil.which(words[0], path=str(environment.get("PATH", "")))
    if path and Path(path).resolve().is_relative_to(fake_root.resolve()) and Path(path).read_bytes().startswith(b"#!"):
        return
    message = f"real package install forbidden in tests: {shlex.join(words)}; fake the executable at the process boundary"
    raise AssertionError(message)


def _guarded(real_init: Callable[..., None], fake_root: Path, local_tools: frozenset[str]) -> Callable[..., None]:
    def init(popen: subprocess.Popen[bytes], args: object, *rest: object, **kwargs: object) -> None:
        reject_install(args, kwargs.get("env"), fake_root, local_tools=local_tools, cwd=kwargs.get("cwd"))
        real_init(popen, args, *rest, **kwargs)

    return init


@pytest.fixture(name="_no_real_package_installs")
def no_real_package_installs(tmp_path_factory: pytest.TempPathFactory, request: pytest.FixtureRequest) -> Iterator[None]:
    marker = request.node.get_closest_marker("local_tool_metadata")
    local_tools = frozenset(str(tool) for tool in marker.args) if marker else frozenset()
    with pytest.MonkeyPatch.context() as patch:
        root = tmp_path_factory.getbasetemp().parent
        patch.setattr(subprocess.Popen, "__init__", _guarded(subprocess.Popen.__init__, root, local_tools))
        yield
