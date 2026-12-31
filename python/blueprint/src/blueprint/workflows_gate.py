from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint import config, gate_py, workflow_pins
from blueprint.gate_step import RENDERED_HEADER, Part, Step

if TYPE_CHECKING:
    from pathlib import Path

STEP = "workflows"


def part(repo: Path) -> Part | None:
    if not workflow_pins.workflow_files(repo) and not config.state(repo)[0].image.image:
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
