from __future__ import annotations

import re
import shlex
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint.stack_manifests import python_stack_folder

if TYPE_CHECKING:
    from blueprint.model import Context

ROOT = ".pre-commit-config.yaml"
MOVED = ".config/pre-commit-config.yaml"
MOVED_INSTALL = f"prek install -c {MOVED}"
RECIPE = Path(__file__).with_name("recipes") / "pre-commit-config.yaml"
SHARED_HOOKS = (
    "installing or removing hooks changes the shared git directory for every worktree; "
    "coordinate with the repository coordinator before running hook commands"
)
_UV_RUN = re.compile(r"\buv run (?!--project)")


def recipe_text(repo: Path) -> str:
    text = RECIPE.read_text(encoding="utf-8")
    folder = python_stack_folder(repo)
    if folder == ".":
        return text
    named = f"uv run --project {shlex.quote(folder)} "
    return "".join(_UV_RUN.sub(named, ln) if ln.lstrip().startswith("entry:") else ln for ln in text.splitlines(keepends=True))


def locate(repo: Path) -> str:
    if (repo / MOVED).is_file() or not (repo / ROOT).is_file():
        return MOVED
    return ROOT


def install_command(repo: Path) -> str:
    return "prek install" if locate(repo) == ROOT else MOVED_INSTALL


def read(ctx: Context) -> str | None:
    return ctx.read(locate(ctx.repo))


_TYPES = re.compile(
    r"^default_install_hook_types:[ \t]*(?:\[(?P<flow>[^\]]*)\]|(?P<rest>.*)\n(?P<block>(?:[ \t]*-[ \t]*\S+[ \t]*\n?)*))", re.MULTILINE
)


def install_types(config: str) -> tuple[str, ...]:
    found = _TYPES.search(config)
    if found is None:
        return ("pre-commit",)
    if found["flow"] is not None:
        items = found["flow"].split(",")
    else:
        items = [found["rest"], *(ln.strip().removeprefix("-") for ln in found["block"].splitlines())]
    return tuple(t for i in items if (t := i.split("#", 1)[0].strip().strip("\"'")))


def install_argv(repo: Path) -> list[str]:
    return shlex.split(install_command(repo))


def config_to_write(repo: Path) -> dict[str, str]:
    where = locate(repo)
    return {} if (repo / where).is_file() else {where: recipe_text(repo)}
