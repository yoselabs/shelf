"""After apply moves an import, the repo's own ruff puts the import block back in its sorted place (shelf-nbmm.201).

The rename rewrite changes a module name and nothing else, so `from layered_config.env import X` can sit where `settings_base` sorted:
the repo's lint step then fails `unsorted-imports`. Apply asks the repo's ruff (its isort rules and settings) over exactly the files the
rewrite touched, offline and within a bounded time. Ruff not runnable, or not content, is a refusal with the exact command: the
caller puts every file back, because a rewrite left unsorted is a gate the owner finds red.
"""

from __future__ import annotations

import posixpath
import shlex
from typing import TYPE_CHECKING

from blueprint import owner_card
from blueprint.tools import ruff as ruff_tool

if TYPE_CHECKING:
    from collections.abc import Iterable

    from blueprint.model import Context

LIMIT = 60  # seconds ruff may take over the files of one folder
_NOTE = 120  # characters of ruff's own words shown when it could not run


def _ruff_folder(ctx: Context, path: str) -> str:
    """The folder of the nearest `pyproject.toml` or ruff config above `path` ("." at the root): where the repo's ruff is run from."""
    folder = posixpath.dirname(path)
    while folder:
        if any((ctx.repo / folder / name).is_file() for name in ruff_tool.FILES):
            return folder
        folder = posixpath.dirname(folder)
    return "."


def _sort_argv(project: str, names: list[str]) -> list[str]:
    return ruff_tool.uv_run(project, ruff_tool.SORT_IMPORTS, *names)


def sort(ctx: Context, files: Iterable[str]) -> tuple[list[str], str]:
    """Sort the imports of `files` with the repo's ruff: (the lines apply prints, a card when it could not; empty when done)."""
    by_folder: dict[str, list[str]] = {}
    for path in sorted(files):
        folder = _ruff_folder(ctx, path)
        by_folder.setdefault(folder, []).append(posixpath.relpath(path, folder))
    lines: list[str] = []
    for folder, names in by_folder.items():
        where = ctx.repo / folder
        argv = _sort_argv(str(where), names)  # absolute: the process may stand in another checkout, and `where` is its own cwd
        done = ctx.run_fresh(*argv, timeout=LIMIT, cwd=where)
        if done is not None and done.returncode == 0:
            lines.append(f"apply: imports sorted by the repo's ruff in {', '.join(names)}")
            continue
        if done is None:
            seen = any(a[0] == argv[0] for a, _ in ctx.timeouts)
            why = f"uv did not answer within {LIMIT}s" if seen else "uv is not on PATH"
        else:
            words = next((ln.strip() for ln in (done.stderr + done.stdout).splitlines() if ln.strip()), f"exit {done.returncode}")
            why = f"ruff could not sort them: {words[:_NOTE]}"
        return lines, _card(folder, names, why)
    return lines, ""


def _card(folder: str, names: list[str], why: str) -> str:
    command = ruff_tool.in_folder(folder, " ".join(shlex.quote(a) for a in _sort_argv(".", names)))
    card = owner_card.Card(
        "stack.shelf-renamed-imports",
        f"the moved imports could not be sorted ({why}); apply put every file back",
        tuple(f"{folder}/{n}".removeprefix("./") for n in names),
        (
            owner_card.Option(
                "make ruff runnable",
                "apply moves the imports and sorts them in one go",
                f"{ruff_tool.in_folder(folder, ruff_tool.SETUP)}, then `blueprint apply` again",
            ),
            owner_card.Option(
                "sort by hand",
                "move the import yourself; the row is gone once no import names the old module",
                f"edit each file, then run `{command}`",
            ),
        ),
        "nothing is recorded: the files are as before the apply",
    )
    return owner_card.render(card)
