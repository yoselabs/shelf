"""The `workflows` gate step, rendered only when `.github/workflows/` holds a workflow (`blueprint gate render`).

actionlint (pinned in `.config/mise.toml`) lints every tracked workflow; `python -m blueprint.workflow_pins` fails any `uses:` that is not
a full commit SHA or an image digest. A repo with no workflow gets no step, no part and no row. The shelf itself has none (ADR 0027: no
repository has CI); the step is for a consumer that does. A missing actionlint is named (exit 2), never skipped.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint import gate_py, workflow_pins
from blueprint.gate_step import RENDERED_HEADER, Part, Step

if TYPE_CHECKING:
    from pathlib import Path

STEP = "workflows"


def part(repo: Path) -> Part | None:
    """The part with the one step, or None when the repo has no workflow file."""
    if not workflow_pins.workflow_files(repo):
        return None
    run = (
        'command -v actionlint >/dev/null || { echo "workflows: actionlint is not installed -- run just tools" >&2; exit 2; }',
        "rc=0",
        "git ls-files -z '.github/workflows/*.yml' '.github/workflows/*.yaml' | xargs -0 -r actionlint || rc=1",
        f"{gate_py.ENGINE} blueprint.workflow_pins || rc=1",
        'exit "$rc"',
    )
    doc = ("# GitHub workflows: actionlint (pinned in .config/mise.toml), and every `uses:` pinned to a SHA or a digest.",)
    return Part("workflows.just", RENDERED_HEADER, (Step(STEP, run, doc, attrs=("script",)),))
