"""The fix of row `dev.session-declared`: the `any-dev` dev dependency from the shelf snapshot tag."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from blueprint import shelf_sources
from blueprint.concerns.dev import session as dev_session_row
from blueprint.fix import Fix

if TYPE_CHECKING:
    from collections.abc import Callable

    from blueprint.model import Context


def _pin_as_tag(name: str, tag: str) -> Callable[[str], str]:
    """`uv add name @ git+url@tag` records the tag as `rev`; the shelf spelling is `tag` (a no-op when the entry is not there yet)."""
    line = re.compile(rf'^({re.escape(name)} = \{{.*?)\brev = "{re.escape(tag)}"', re.MULTILINE)
    return lambda text: line.sub(rf'\1tag = "{tag}"', text)


def add_any_dev(ctx: Context) -> Fix | None:
    """The `any-dev` dev dependency from the shelf snapshot tag, as a PEP 508 direct reference (every uv takes it, `--git` is newer).

    `uv add` writes `rev = "<tag>"`, so the entry is rewritten to the shelf's `tag =` spelling and the lock refreshed after it.
    """
    pyproject, folder = ctx.py("pyproject.toml"), ctx.py_folder()
    if not (ctx.repo / pyproject).is_file() or dev_session_row.has_dependency(ctx, pyproject):
        return None
    tag = shelf_sources.snapshot_tag()
    where = [] if folder == "." else ["--directory", folder]
    reference = f"{dev_session_row.PACKAGE} @ git+{shelf_sources.canonical_url()}@{tag}#subdirectory=packages/{dev_session_row.PACKAGE}"
    return Fix(
        commands=[["uv", "add", *where, "--group", "dev", reference]],
        edits={pyproject: _pin_as_tag(dev_session_row.PACKAGE, tag)},
        after=[["uv", "lock", *where]],
    )
