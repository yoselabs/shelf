from __future__ import annotations

import re
import shlex
from typing import TYPE_CHECKING

from blueprint import own_recipes, sample_data
from blueprint.model_walk import is_skipped, walk
from blueprint.projects import fixture_roots

if TYPE_CHECKING:
    from pathlib import Path

_OWN = re.compile(r"(?m)^@?shell-test(?:\s[^\n:=]*)?:(?!=)")


def files(repo: Path, skip: tuple[str, ...] = ()) -> list[str]:
    roots = fixture_roots(repo)
    found = []
    for pattern in ("*.bats", "*.sh"):
        for path in walk(repo, pattern, skip=skip):
            rel = path.relative_to(repo).as_posix()
            test = (
                path.suffix == ".bats"
                or rel.startswith(("deploy/tests/", "tests/shell/"))
                or path.name.startswith("test_")
                or path.stem.endswith("_test")
            )
            if test and sample_data.position(rel, roots) is None and not is_skipped(rel, (".beads",)):
                found.append(rel)
    return sorted(found)


def recipe(paths: list[str]) -> str:
    commands = []
    for path in paths:
        interpreter = "bats" if path.endswith(".bats") else "bash"
        commands.append(f"    {interpreter} {shlex.quote(path)}\n")
    return "\n[group('gate')]\nshell-test:\n" + "".join(commands)


def _tests_to_render(repo: Path, skip: tuple[str, ...]) -> list[str]:
    if _OWN.search(own_recipes.own_recipe_text(repo)):
        return []
    return files(repo, skip)


def steps(repo: Path, group: tuple[str, ...], skip: tuple[str, ...]) -> tuple[str, ...]:
    return (*group, "shell-test") if _tests_to_render(repo, skip) else group


def template(repo: Path, name: str, text: str, skip: tuple[str, ...]) -> str:
    if name == "shell" and (paths := _tests_to_render(repo, skip)):
        return text + recipe(paths)
    return text
