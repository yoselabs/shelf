"""`stack.hidden-files`: every ignore that keeps a file out of the lint and type gates has a written reason."""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from blueprint import hidden_files, hidden_files_fix
from blueprint.fix import Fix
from blueprint.model import FixedBy, check, failing, not_applicable, passing
from blueprint.profile import load_state

if TYPE_CHECKING:
    from blueprint.model import Context, Finding


def _widen_lint_coverage(ctx: Context) -> Fix | None:
    """Hidden files: Biome reads the code folders it missed, a ruff exclude the defaults already serve goes (D2b)."""
    found = hidden_files_fix.edits(ctx.repo)
    return Fix(edits=found) if found else None


@check(
    "stack.hidden-files",
    "every ignore, exclude and skip-header that hides files from the lint and type gates has a written reason",
    layer="stack",
    fix=_widen_lint_coverage,
)
def hidden_files_row(ctx: Context) -> Finding:
    """List what hides files (ruff, pyrefly, Biome, tsconfig, file headers) and name each with no reason in the allow file.

    Runs in the gate: it replaced the `blind-spots` gate step (canary copies of every tracked file, ~26 s a run) with a read of the config
    and one `git grep` (~0.6 s), so a new silent exclusion fails at commit and not at the next audit.
    The lesson stays: shelf beads j4qq and 66d2 had 312 production files skipped by the type gate, unseen.
    """
    nodes = any(m.stack == "node" for m in load_state(ctx.repo).modules)
    if "python-uv" not in ctx.profile.stacks and not nodes:
        return not_applicable("no python or node stack, so no lint or type gate to hide a file from")
    lines = hidden_files.problems(ctx.repo, ctx.today or date.today())  # noqa: DTZ011 -- a calendar date in the owner's zone
    if not lines:
        return passing(f"{len(hidden_files.found(ctx.repo))} hidden by an ignore, each with a reason in {hidden_files.ALLOW_FILE}")
    return failing(
        hidden_files.summary(lines),
        f"close the exclusion, or give it a one-line reason in {hidden_files.ALLOW_FILE}",
        FixedBy.OWNER,
    )
