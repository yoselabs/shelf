"""`stack.mise-no-ranges`: no mise config the repo owns holds `latest` or a version range, under any file name (shelf-9g07).

pix ran out of memory on 2026-12-04: `"npm:@openchamber/web" = "latest"` in `images/devbox/mise-config.toml`, installed as
`/etc/mise/config.toml`. mise resolves `latest` over the network, here with `npm view`, and that `npm` was a mise shim: the lookup
re-entered mise, which looked `latest` up again, ~4,240 processes at ~40 MB each. An exact version needs no lookup.

`tool_pins` judges `mise.toml` only. A mise config can sit under any name (an image's file copied to `/etc/mise/`), so this reads
every tracked `.toml` that has a `[tools]` table. A file open costs ~20 ms under a file scanner: a name that is never a mise config
is skipped, and a file's text is tested for `tools` before it is parsed.
"""

from __future__ import annotations

import re
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from blueprint.concerns.mise.tool_pins import exact_version, floored
from blueprint.model import check, failing, not_applicable, passing, toml_table
from blueprint.tools import uv as uv_tool
from blueprint.tools.pyrefly import FILE as PYREFLY_FILE
from blueprint.tools.ruff import CONFIG_FILES as RUFF_CONFIG_FILES

if TYPE_CHECKING:
    from blueprint.model import Context, Finding

_FLOOR = re.compile(r"^>=\s*\d")
# Config files of other tools: never a mise config, so never opened.
_NOT_MISE = frozenset({"pyproject.toml", "Cargo.toml", uv_tool.CONFIG, *RUFF_CONFIG_FILES, PYREFLY_FILE, "blueprint.toml", "rustfmt.toml"})
_SHOWN = 6
_SPEC_TYPES = frozenset({str, dict, list})
_WHY = (
    "mise looks `latest` up over the network; for an `npm:` tool that is `npm view`, and when `npm` is a mise shim the lookup "
    "re-enters mise and starts again: on pix ~4,240 `npm view` processes at ~40 MB each ran the host out of memory (2026-12-04)"
)


def _tracked_toml(ctx: Context) -> list[str]:
    done = ctx.run("git", "ls-files", "-z", "--cached", "--others", "--exclude-standard")
    if done is None or done.returncode != 0:
        return []
    return sorted(
        p for p in done.stdout.split("\0") if p.endswith(".toml") and PurePosixPath(p).name not in _NOT_MISE and ctx.path(p).is_file()
    )


def _tools(ctx: Context, rel: str) -> dict[str, object]:
    """The entries of `rel`'s `[tools]` table that are mise specs (a string, a table or a list), empty when it has none.

    A scalar entry (`flags = true`) is no spec and is skipped, never hiding its neighbours; a table of only scalars is no mise config.
    """
    if "tools" not in (ctx.read(rel) or ""):
        return {}
    return {key: spec for key, spec in toml_table(ctx.toml(rel), "tools").items() if type(spec) in _SPEC_TYPES}


def _versions(spec: object) -> list[str]:
    """Each version a mise entry asks for: a string, the `version` of a table, the items of a list; empty text when it names none."""
    if isinstance(spec, dict):
        return [str(spec.get("version", ""))]
    if isinstance(spec, list):
        return [str(v) for v in spec] or [""]
    return [str(spec)]


def _unpinned(key: str, spec: object, machine_owned: frozenset[str]) -> list[str]:
    tail = re.split(r"[:/]", key)[-1]
    return [v for v in _versions(spec) if not exact_version(key, v) and not (tail in machine_owned and _FLOOR.match(v))]


@check(
    "stack.mise-no-ranges",
    "no mise config in the repo, under any file name, holds `latest` or a version range: mise looks it up over the network",
    layer="stack",
)
def mise_no_ranges(ctx: Context) -> Finding:
    """Read every tracked `.toml` with a `[tools]` table; no network. New checkpoints warn first (ADR 0018)."""
    machine_owned = floored()
    found: list[str] = []
    files = 0
    for rel in _tracked_toml(ctx):
        tools = _tools(ctx, rel)
        if not tools:
            continue
        files += 1
        found += [f"{rel}: {key} = {v!r}" for key, spec in tools.items() for v in _unpinned(key, spec, machine_owned)]
    if not files:
        return not_applicable("no mise config (a tracked .toml with a [tools] table)")
    if found:
        shown = "; ".join(found[:_SHOWN]) + (f"; and {len(found) - _SHOWN} more" if len(found) > _SHOWN else "")
        return failing(
            f"{len(found)} tool(s) not pinned exactly: {shown}. Why it matters: {_WHY}",
            "pin each to an exact published version (x.y.z for non-Python tools; `mise latest <tool>` prints the current one), "
            "then `mise lock` and commit; "
            "a file installed outside the repo (an image's `/etc/mise/config.toml`) is judged here too",
        )
    return passing(f"{files} mise config file(s), every tool pinned exactly")
