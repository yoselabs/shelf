from __future__ import annotations

import posixpath
import shlex
from typing import TYPE_CHECKING

from blueprint import code_files, owner_card
from blueprint.tools import ruff as ruff_tool

if TYPE_CHECKING:
    from collections.abc import Iterable

    from blueprint.model import Context

LIMIT = 60
_NOTE = 120


def _ruff_folder(ctx: Context, path: str) -> str:
    folder = posixpath.dirname(path)
    while folder:
        if any((ctx.repo / folder / name).is_file() for name in ruff_tool.FILES):
            return folder
        folder = posixpath.dirname(folder)
    return "."


def _sort_argv(project: str, names: list[str]) -> list[str]:
    return ruff_tool.uv_run(project, ruff_tool.SORT_IMPORTS, *names)


def sort(ctx: Context, files: Iterable[str]) -> tuple[list[str], str]:
    by_folder: dict[str, list[str]] = {}
    for path in sorted(code_files.writable(list(files), ctx.repo)):
        folder = _ruff_folder(ctx, path)
        by_folder.setdefault(folder, []).append(posixpath.relpath(path, folder))
    lines: list[str] = []
    for folder, names in by_folder.items():
        where = ctx.repo / folder
        argv = _sort_argv(str(where), names)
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
