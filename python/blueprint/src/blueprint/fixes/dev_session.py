from __future__ import annotations

import re
from typing import TYPE_CHECKING

from blueprint import shelf_snapshot, shelf_sources
from blueprint.concerns.dev import session as dev_session_row
from blueprint.fix import Fix

if TYPE_CHECKING:
    from collections.abc import Callable

    from blueprint.model import Context


def _pin_as_tag(name: str, tag: str) -> Callable[[str], str]:
    line = re.compile(rf'^({re.escape(name)} = \{{.*?)\brev = "{re.escape(tag)}"', re.MULTILINE)
    return lambda text: line.sub(rf'\1tag = "{tag}"', text)


def add_any_dev(ctx: Context) -> Fix | None:
    pyproject, folder = ctx.py("pyproject.toml"), ctx.py_folder()
    if not (ctx.repo / pyproject).is_file() or dev_session_row.has_dependency(ctx, pyproject):
        return None
    tag = shelf_sources.snapshot_tag()
    where = [] if folder == "." else ["--directory", folder]
    directory = shelf_snapshot.subdirectory(dev_session_row.PACKAGE)
    reference = f"{dev_session_row.PACKAGE} @ git+{shelf_sources.canonical_url()}@{tag}#subdirectory={directory}"
    return Fix(
        commands=[["uv", "add", *where, "--group", "dev", reference]],
        edits={pyproject: _pin_as_tag(dev_session_row.PACKAGE, tag)},
        after=[["uv", "lock", *where]],
    )
