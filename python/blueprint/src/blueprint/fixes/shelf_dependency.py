from __future__ import annotations

import re
from typing import TYPE_CHECKING

from blueprint import shelf_snapshot, shelf_sources
from blueprint.fix import Fix
from blueprint.shelf_dependency import has_dependency
from blueprint.tools import uv

if TYPE_CHECKING:
    from collections.abc import Callable

    from blueprint.model import Context


def _shelf_pin_as_tag(name: str, tag: str) -> Callable[[str], str]:
    line = re.compile(rf'^({re.escape(name)} = \{{.*?)\brev = "{re.escape(tag)}"', re.MULTILINE)
    return lambda text: line.sub(rf'\1tag = "{tag}"', text)


def add_shelf_dependency(ctx: Context, package: str) -> Fix | None:
    pyproject, folder = ctx.py(uv.PROJECT), ctx.py_folder()
    if not (ctx.repo / pyproject).is_file() or has_dependency(ctx, pyproject, package):
        return None
    tag = shelf_sources.snapshot_tag()
    where = [] if folder == "." else ["--directory", folder]
    directory = shelf_snapshot.subdirectory(package)
    reference = f"{package} @ git+{shelf_sources.canonical_url()}@{tag}#subdirectory={directory}"
    return Fix(
        commands=[[*uv.ADD, *where, "--group", "dev", reference]],
        edits={pyproject: _shelf_pin_as_tag(package, tag)},
        after=[[*uv.LOCK_COMMAND, *where]],
    )
