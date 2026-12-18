"""A repo with GitHub workflows lints them: actionlint pinned in mise.toml, run by the gate beside a pinned-SHA check on every `uses:`.

Its own plugin (`workflows`): it reads the gate and the mise pins, so switching either off switches it off. The step is rendered by
`blueprint gate render` only when a workflow exists (`blueprint.workflows_gate`); a repo with none has no row.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from blueprint import gate_graph, workflow_pins
from blueprint.model import check, failing, not_applicable, passing
from blueprint.tools import mise as mise_tool

if TYPE_CHECKING:
    from blueprint.model import Context, Finding

_PIN = re.compile(r"^\s*[\"']?[\w:/.@-]*actionlint[\w/.@-]*[\"']?\s*=", re.MULTILINE)
_RUNS = (
    ("actionlint", re.compile(r"\bactionlint\b")),
    ("blueprint.workflow_pins (every `uses:` pinned to a SHA)", re.compile(r"workflow_pins")),
)


@check(
    "workflows.lint", "a repo with GitHub workflows pins actionlint in mise.toml and its gate runs it and the pinned-SHA check on `uses:`"
)
def lint(ctx: Context) -> Finding:
    """Read `.github/workflows`, mise.toml and the gate's text; no network. Rendered by `blueprint gate render` (the `workflows` step)."""
    files = workflow_pins.workflow_files(ctx.repo)
    if not files:
        return not_applicable("no .github/workflows/*.yml")
    if not _PIN.search(ctx.read(mise_tool.CONFIG) or ""):
        return failing(
            f"{len(files)} workflow(s) and no actionlint pin in mise.toml (ADR 0024: every tool the repo runs is pinned)",
            'add `actionlint = "<version>"` under [tools] in .config/mise.toml, then `mise lock`; '
            "`uv run blueprint gate render` adds the step",
        )
    gate = gate_graph.load(ctx)
    text = gate.text if gate else ""
    missing = [name for name, regex in _RUNS if not regex.search(text)]
    if missing:
        return failing(
            f"{len(files)} workflow(s), but the gate does not run {' or '.join(missing)}",
            "`uv run blueprint gate render` renders the `workflows` step (actionlint and the pin check) once a workflow exists",
        )
    return passing(f"{len(files)} workflow(s); actionlint pinned and run, every `uses:` checked for a SHA")
