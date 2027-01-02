from __future__ import annotations

import sys
from typing import TYPE_CHECKING

from blueprint import hook_config
from blueprint.receipt import content_digest
from blueprint.stacks.node.concerns import biome_hook

if TYPE_CHECKING:
    from pathlib import Path


def inspect(repo: Path) -> biome_hook.Proposal:
    return biome_hook.inspect(repo, hook_config.locate(repo), content_digest)


def plan(repo: Path) -> tuple[str, ...]:
    return biome_hook.plan(repo, inspect(repo))


def pending(repo: Path) -> str:
    return biome_hook.pending(inspect(repo))


def approve(repo: Path, digest: str) -> int:
    relative = hook_config.locate(repo)
    proposal = biome_hook.inspect(repo, relative, content_digest)
    if not proposal.digest or digest != proposal.digest:
        sys.stderr.write(biome_hook.STALE)
        return 2
    (repo / relative).write_bytes(proposal.after)
    sys.stdout.write(biome_hook.APPLIED)
    return 0
