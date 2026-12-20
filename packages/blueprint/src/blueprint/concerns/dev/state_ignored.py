"""`dev.state-ignored`: the session's state folder, `.cache/dev/` (lock, record, logs), is ignored by git."""

from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint.concerns.dev import surfaces
from blueprint.concerns.dev.verdict import STATUS
from blueprint.concerns.stacks.stack import PROVISIONAL_NOTE, provisional_finding
from blueprint.model import Finding, check, failing, not_applicable, passing

if TYPE_CHECKING:
    from blueprint.model import Context

ID = "dev.state-ignored"
_PROBE = ".cache/dev/session.json"


@check(ID, "the dev session's state folder `.cache/dev/` is ignored by git", layer="stack")
def judge(ctx: Context) -> Finding:
    """`git check-ignore` of a file the session writes (as `backlog.lock-ignored` asks it); a repo with no spec is not concerned."""
    if not surfaces.declared(ctx):
        return not_applicable("no .config/dev.toml: no dev session writes state here")
    done = ctx.run("git", "check-ignore", "-q", "--no-index", _PROBE)
    if done is None or done.returncode > 1:
        return ctx.not_a_repository()
    if done.returncode == 0:
        return passing(f".cache/dev/ is git-ignored{PROVISIONAL_NOTE}")
    return provisional_finding(
        STATUS,
        failing(
            ".cache/dev/ is not git-ignored: the session writes its lock, record and logs there, and they would show in `git status`",
            "add `.cache/` (or `.cache/dev/`) to .gitignore",
        ),
    )
