from __future__ import annotations

import posixpath
import shlex
from typing import TYPE_CHECKING

from blueprint import code_files
from blueprint.stacks.node import node_gate
from blueprint.stacks.node.tools import biome as biome_tool

if TYPE_CHECKING:
    from blueprint.model import Context
    from blueprint.tools import Covered

LIMIT = 60
_NOTE = 120


def command(folder: str, name: str) -> str:
    line = f"{node_gate.RUN} {biome_tool.FORMAT} {shlex.quote(name)}"
    return line if folder == "." else f"cd {shlex.quote(folder)} && {line}"


def settle(ctx: Context, written: tuple[Covered, ...]) -> tuple[list[str], str]:
    lines: list[str] = []
    notes: list[str] = []
    for item in written:
        for name in item.paths:
            rel = posixpath.normpath(f"{item.folder}/{name}")
            if code_files.blueprint_owned(rel) or not code_files.authored([rel], ctx.repo):
                continue
            line, note = _format_one(ctx, item.folder, name)
            lines.append(line)
            notes += [note] if note else []
    return lines, "; ".join(notes)


def _format_one(ctx: Context, folder: str, name: str) -> tuple[str, str]:
    named = f"{folder}/{name}".removeprefix("./")
    argv = [*node_gate.RUN.split(), *biome_tool.FORMAT.split(), name]
    done = ctx.run_fresh(*argv, timeout=LIMIT, cwd=ctx.repo / folder)
    if done is not None and done.returncode == 0:
        return f"apply: {named} formatted by the repo's Biome", ""
    if done is None:
        seen = any(a[0] == argv[0] for a, _ in ctx.timeouts)
        why = f"{argv[0]} did not answer within {LIMIT}s" if seen else f"{argv[0]} is not on PATH"
    else:
        words = next((ln.strip() for ln in (done.stderr + done.stdout).splitlines() if ln.strip()), f"exit {done.returncode}")
        why = f"Biome ran but could not format it: {words[:_NOTE]}"
    text = f"apply: {named} not checked against Biome's format: {why}; run `{command(folder, name)}`, then `just check`"
    return text, f"{named} not formatted by Biome"
