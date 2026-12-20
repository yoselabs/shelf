"""After apply writes a Biome config file, the repo's own Biome settles its layout (shelf-nbmm.195).

The `stack.hidden-files` fix rewrites `files.includes` as plain text; how Biome prints that array (one line, one entry a line, past
which column) is Biome's decision, so the file is written compactly and `biome format --write` is asked, over exactly that file. It
runs where the gate runs Biome (the node folder, through the package runner), offline, within a bounded time. Biome not runnable
(no runner, not installed, no answer) is told as not-checked with the command to run; it never says formatted when it did not run.
"""

from __future__ import annotations

import shlex
from typing import TYPE_CHECKING

from blueprint import node_gate
from blueprint.tools import biome as biome_tool

if TYPE_CHECKING:
    from blueprint.model import Context
    from blueprint.tools import Covered

LIMIT = 60  # seconds Biome may take over one config file
_NOTE = 120  # characters of Biome's own words shown when it could not run


def command(folder: str, name: str) -> str:
    """The shell line that formats `name` in `folder`: what the card tells the owner to run."""
    line = f"{node_gate.RUN} {biome_tool.FORMAT} {shlex.quote(name)}"
    return line if folder == "." else f"cd {shlex.quote(folder)} && {line}"


def settle(ctx: Context, written: tuple[Covered, ...]) -> tuple[list[str], str]:
    """Format each written config: (the lines apply prints, the clause for the closing line; empty when every one was formatted)."""
    lines: list[str] = []
    notes: list[str] = []
    for item in written:
        for name in item.paths:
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
